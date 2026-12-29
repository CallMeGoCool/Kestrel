"""Tests for startup memory backfill across older and short conversations."""

import tempfile
import unittest
from pathlib import Path

from app.database import initialize_database
from app.chat.conversations import add_message, create_conversation
from app.memory.jobs import enqueue_existing_conversations, list_maintenance_jobs


class MemoryBackfillTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "memory-backfill.sqlite3"
        initialize_database(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_short_legacy_conversation_is_queued_without_a_summary(self):
        conversation = create_conversation(
            title="Older short chat",
            model="test-model",
            path=self.db,
        )
        add_message(
            conversation["id"],
            "user",
            "I prefer concise answers.",
            path=self.db,
        )

        queued = enqueue_existing_conversations(
            limit=100,
            min_unprocessed_messages=10,
            path=self.db,
        )

        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0]["conversation_id"], conversation["id"])
        self.assertEqual(queued[0]["status"], "pending")

        jobs = list_maintenance_jobs(
            conversation_id=conversation["id"],
            path=self.db,
        )
        self.assertEqual(len(jobs), 1)

    def test_backfill_does_not_duplicate_an_active_job(self):
        conversation = create_conversation(
            title="Older chat",
            model="test-model",
            path=self.db,
        )
        add_message(conversation["id"], "user", "Remember this.", path=self.db)

        first = enqueue_existing_conversations(path=self.db)
        second = enqueue_existing_conversations(path=self.db)

        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)
        self.assertEqual(first[0]["id"], second[0]["id"])
        self.assertEqual(
            len(list_maintenance_jobs(conversation_id=conversation["id"], path=self.db)),
            1,
        )


if __name__ == "__main__":
    unittest.main()
