"""Tests for the persistent conversation maintenance queue."""

import tempfile
import unittest
from pathlib import Path

from app.database import connect, initialize_database
from app.chat.conversations import add_message, create_conversation, delete_conversation
from app.chat.summaries import create_summary
from app.memory.jobs import (
    advance_memory_extraction_cursor,
    claim_next_maintenance_job,
    complete_maintenance_job,
    enqueue_conversation_maintenance,
    enqueue_existing_conversations,
    fail_maintenance_job,
    get_maintenance_state,
    list_maintenance_jobs,
    prune_completed_maintenance_jobs,
    recover_interrupted_jobs,
)


class MemoryJobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "jobs.sqlite3"
        initialize_database(self.db)
        self.first = create_conversation(
            title="First", model="test-model", path=self.db
        )
        self.second = create_conversation(
            title="Second", model="test-model", path=self.db
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_enqueue_is_deduplicated_per_conversation(self):
        first = enqueue_conversation_maintenance(
            self.first["id"], "model-a", path=self.db
        )
        second = enqueue_conversation_maintenance(
            self.first["id"], "model-b", priority=5, path=self.db
        )

        self.assertEqual(first["id"], second["id"])
        self.assertEqual(second["model"], "model-b")
        self.assertEqual(second["priority"], 5)
        self.assertEqual(
            len(list_maintenance_jobs(conversation_id=self.first["id"], path=self.db)),
            1,
        )

    def test_claim_uses_priority_and_increments_attempts(self):
        low = enqueue_conversation_maintenance(
            self.first["id"], "model", priority=20, path=self.db
        )
        high = enqueue_conversation_maintenance(
            self.second["id"], "model", priority=1, path=self.db
        )

        claimed = claim_next_maintenance_job(path=self.db)

        self.assertEqual(claimed["id"], high["id"])
        self.assertEqual(claimed["status"], "running")
        self.assertEqual(claimed["attempts"], 1)
        self.assertEqual(
            list_maintenance_jobs(status="pending", path=self.db)[0]["id"],
            low["id"],
        )

    def test_running_job_is_not_claimed_twice(self):
        job = enqueue_conversation_maintenance(
            self.first["id"], "model", path=self.db
        )
        claimed = claim_next_maintenance_job(path=self.db)

        self.assertEqual(claimed["id"], job["id"])
        self.assertIsNone(claim_next_maintenance_job(path=self.db))

    def test_complete_updates_job_and_conversation_state(self):
        enqueue_conversation_maintenance(
            self.first["id"], "model", path=self.db
        )
        claimed = claim_next_maintenance_job(path=self.db)

        self.assertTrue(
            complete_maintenance_job(claimed["id"], path=self.db)
        )

        stored = list_maintenance_jobs(
            conversation_id=self.first["id"],
            status="completed",
            path=self.db,
        )
        self.assertEqual(len(stored), 1)
        self.assertIsNotNone(
            get_maintenance_state(self.first["id"], path=self.db)["last_maintenance_at"]
        )
        self.assertIsNone(
            get_maintenance_state(self.first["id"], path=self.db)["last_error"]
        )

    def test_messages_added_during_running_job_schedule_follow_up(self):
        job = enqueue_conversation_maintenance(
            self.first["id"], "model", path=self.db
        )
        claimed = claim_next_maintenance_job(path=self.db)
        self.assertEqual(claimed["id"], job["id"])

        # Make the start boundary deterministic for this race-condition test.
        with connect(self.db) as conn:
            conn.execute(
                """
                UPDATE maintenance_jobs
                SET started_at = '2000-01-01T00:00:00.000Z'
                WHERE id = ?
                """,
                (job["id"],),
            )

        add_message(self.first["id"], "user", "A new request.", path=self.db)
        add_message(self.first["id"], "assistant", "A new response.", path=self.db)

        self.assertTrue(complete_maintenance_job(job["id"], path=self.db))
        pending = list_maintenance_jobs(
            conversation_id=self.first["id"],
            status="pending",
            path=self.db,
        )
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["id"], job["id"])

    def test_failure_returns_job_to_pending_for_retry(self):
        enqueue_conversation_maintenance(
            self.first["id"], "model", path=self.db
        )
        claimed = claim_next_maintenance_job(path=self.db)

        self.assertTrue(
            fail_maintenance_job(
                claimed["id"],
                "temporary model error",
                retry_delay_seconds=1,
                path=self.db,
            )
        )

        pending = list_maintenance_jobs(
            conversation_id=self.first["id"],
            status="pending",
            path=self.db,
        )
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["attempts"], 1)
        self.assertIn("temporary model error", pending[0]["error_text"])
        self.assertEqual(
            get_maintenance_state(self.first["id"], path=self.db)["last_error"],
            "temporary model error",
        )

    def test_failure_becomes_terminal_after_max_attempts(self):
        enqueue_conversation_maintenance(
            self.first["id"], "model", path=self.db
        )
        claimed = None
        for attempt in range(5):
            claimed = claim_next_maintenance_job(path=self.db)
            self.assertIsNotNone(claimed)
            if attempt < 4:
                fail_maintenance_job(
                    claimed["id"], "retry", retry_delay_seconds=1, path=self.db
                )
                # Make the retry immediately eligible for this deterministic test.
                with connect(self.db) as conn:
                    conn.execute(
                        """
                        UPDATE maintenance_jobs
                        SET next_attempt_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
                        WHERE id = ?
                        """,
                        (claimed["id"],),
                    )

        fail_maintenance_job(
            claimed["id"], "permanent error", path=self.db
        )
        failed = list_maintenance_jobs(
            conversation_id=self.first["id"],
            status="failed",
            path=self.db,
        )
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0]["attempts"], 5)

    def test_startup_sweep_queues_conversations_with_summary_backlog(self):
        for index in range(10):
            add_message(
                self.first["id"],
                "user" if index % 2 == 0 else "assistant",
                f"Backlog message {index}.",
                path=self.db,
            )
        for index in range(4):
            add_message(
                self.second["id"],
                "user" if index % 2 == 0 else "assistant",
                f"Short conversation {index}.",
                path=self.db,
            )

        queued = enqueue_existing_conversations(path=self.db)

        self.assertEqual(len(queued), 2)
        self.assertEqual(
            {job["conversation_id"] for job in queued},
            {self.first["id"], self.second["id"]},
        )
        self.assertTrue(all(job["model"] == "test-model" for job in queued))

    def test_startup_sweep_queues_unextracted_deep_summary(self):
        messages = [
            add_message(
                self.first["id"],
                "user" if index % 2 == 0 else "assistant",
                f"Deep history {index}.",
                path=self.db,
            )
            for index in range(4)
        ]
        create_summary(
            self.first["id"],
            "Deep summary.",
            messages[-1]["id"],
            layer="deep",
            path=self.db,
        )
        advance_memory_extraction_cursor(
            self.first["id"],
            2,
            path=self.db,
        )

        queued = enqueue_existing_conversations(path=self.db)

        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0]["conversation_id"], self.first["id"])

    def test_startup_sweep_queues_unextracted_lightweight_summary(self):
        messages = [
            add_message(
                self.first["id"],
                "user" if index % 2 == 0 else "assistant",
                f"Lightweight history {index}.",
                path=self.db,
            )
            for index in range(4)
        ]
        create_summary(
            self.first["id"],
            "Lightweight summary.",
            messages[-1]["id"],
            layer="lightweight",
            path=self.db,
        )

        queued = enqueue_existing_conversations(path=self.db)

        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0]["conversation_id"], self.first["id"])

    def test_startup_sweep_does_not_requeue_completed_conversations(self):
        messages = [
            add_message(
                self.first["id"],
                "user" if index % 2 == 0 else "assistant",
                f"History {index}.",
                path=self.db,
            )
            for index in range(10)
        ]
        create_summary(
            self.first["id"],
            "Summary.",
            messages[-1]["id"],
            layer="deep",
            path=self.db,
        )
        advance_memory_extraction_cursor(
            self.first["id"],
            messages[-1]["sequence_number"],
            path=self.db,
        )

        self.assertEqual(
            enqueue_existing_conversations(path=self.db),
            [],
        )

    def test_interrupted_jobs_are_recovered(self):
        enqueue_conversation_maintenance(
            self.first["id"], "model", path=self.db
        )
        claimed = claim_next_maintenance_job(path=self.db)
        self.assertEqual(claimed["status"], "running")

        recovered = recover_interrupted_jobs(path=self.db)

        self.assertEqual(recovered, 1)
        pending = list_maintenance_jobs(
            conversation_id=self.first["id"],
            status="pending",
            path=self.db,
        )
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["attempts"], 1)

    def test_memory_extraction_cursor_only_moves_forward(self):
        advance_memory_extraction_cursor(
            self.first["id"], 12, path=self.db
        )
        advance_memory_extraction_cursor(
            self.first["id"], 8, path=self.db
        )

        state = get_maintenance_state(self.first["id"], path=self.db)
        self.assertEqual(state["last_memory_sequence"], 12)

    def test_cursor_rejects_invalid_values(self):
        for value in (-1, True, 1.5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    advance_memory_extraction_cursor(
                        self.first["id"], value, path=self.db
                    )

    def test_delete_conversation_cascades_jobs_and_state(self):
        enqueue_conversation_maintenance(
            self.first["id"], "model", path=self.db
        )
        advance_memory_extraction_cursor(
            self.first["id"], 10, path=self.db
        )

        self.assertTrue(
            delete_conversation(self.first["id"], path=self.db)
        )
        self.assertEqual(
            list_maintenance_jobs(conversation_id=self.first["id"], path=self.db),
            [],
        )
        self.assertIsNone(
            get_maintenance_state(self.first["id"], path=self.db)
        )

    def test_invalid_job_inputs_are_rejected(self):
        with self.assertRaises(LookupError):
            enqueue_conversation_maintenance(
                "missing", "model", path=self.db
            )
        with self.assertRaises(ValueError):
            enqueue_conversation_maintenance(
                self.first["id"], "", path=self.db
            )
        with self.assertRaises(ValueError):
            list_maintenance_jobs(status="unknown", path=self.db)


if __name__ == "__main__":
    unittest.main()
