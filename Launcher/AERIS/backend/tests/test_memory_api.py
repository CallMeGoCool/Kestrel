"""Tests for local memory review and maintenance inspection endpoints."""

import os
import tempfile
import unittest
from pathlib import Path

from app.database import initialize_database
from app.chat.conversations import add_message, create_conversation
from app.api.memory import (
    CandidateReviewPayload,
    get_candidates,
    get_jobs,
    inspect_conversation_maintenance,
    review_candidate,
    retry_job,
)
from app.memory.candidates import create_memory_candidate
from app.memory.jobs import (
    claim_next_maintenance_job,
    enqueue_conversation_maintenance,
    fail_maintenance_job,
)


class MemoryApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "api.sqlite3"
        self.previous_db = os.environ.get("AERIS_DB_PATH")
        os.environ["AERIS_DB_PATH"] = str(self.db)
        initialize_database(self.db)
        self.conversation = create_conversation(
            title="API test", model="test-model", path=self.db
        )

    def tearDown(self):
        if self.previous_db is None:
            os.environ.pop("AERIS_DB_PATH", None)
        else:
            os.environ["AERIS_DB_PATH"] = self.previous_db
        self.temp.cleanup()

    async def test_candidate_list_and_review_endpoints(self):
        message = add_message(
            self.conversation["id"],
            "assistant",
            "Consider using SQLite.",
            path=self.db,
        )
        candidate = create_memory_candidate(
            "The project may use SQLite.",
            [{
                "message_id": message["id"],
                "quote": "Consider using SQLite.",
                "kind": "assistant_proposal",
            }],
            path=self.db,
        )

        result = await get_candidates(status="pending", limit=100)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["candidates"][0]["id"], candidate["id"])

        reviewed = await review_candidate(
            candidate["id"],
            CandidateReviewPayload(
                action="approve",
                note="Confirmed during review.",
            ),
        )
        self.assertEqual(
            reviewed["candidate"]["status"],
            "validated",
        )

    async def test_candidate_review_returns_404_for_missing_id(self):
        from fastapi import HTTPException

        with self.assertRaises(HTTPException) as raised:
            await review_candidate(
                "missing",
                CandidateReviewPayload(action="approve"),
            )
        self.assertEqual(raised.exception.status_code, 404)

    async def test_jobs_and_conversation_maintenance_inspection(self):
        job = enqueue_conversation_maintenance(
            self.conversation["id"],
            "test-model",
        )

        jobs = await get_jobs(
            conversation_id=self.conversation["id"],
            status="pending",
            limit=100,
        )
        self.assertEqual(jobs["count"], 1)
        self.assertEqual(jobs["jobs"][0]["id"], job["id"])

        state = await inspect_conversation_maintenance(
            self.conversation["id"]
        )
        self.assertEqual(state["conversation_id"], self.conversation["id"])
        self.assertIsNotNone(state["state"])

    async def test_failed_job_can_be_retried_through_api(self):
        from app.memory.jobs import list_maintenance_jobs

        enqueue_conversation_maintenance(
            self.conversation["id"],
            "test-model",
        )
        claimed = claim_next_maintenance_job(path=self.db)
        for attempt in range(5):
            fail_maintenance_job(
                claimed["id"],
                "temporary failure",
                retry_delay_seconds=1,
                path=self.db,
            )
            if attempt < 4:
                with __import__("app.database", fromlist=["connect"]).connect(self.db) as conn:
                    conn.execute(
                        """
                        UPDATE maintenance_jobs
                        SET next_attempt_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
                        WHERE id = ?
                        """,
                        (claimed["id"],),
                    )
                claimed = claim_next_maintenance_job(path=self.db)

        result = await retry_job(claimed["id"])
        self.assertEqual(result["job"]["status"], "pending")
        self.assertEqual(result["job"]["attempts"], 0)


if __name__ == "__main__":
    unittest.main()
