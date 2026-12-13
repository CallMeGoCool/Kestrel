
"""Tests for AERIS memory retrieval."""

import tempfile
import unittest

from datetime import datetime, timezone
from pathlib import Path

from app.database import initialize_database
from app.chat.conversations import create_conversation
from app.memory.service import create_memory
from app.memory.retrieval import retrieve_memories


class MemoryRetrievalTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.sqlite3"

        initialize_database(self.db_path)

        conversation = create_conversation(
            title="Retrieval test",
            model="test-model",
            path=self.db_path,
        )

        self.conversation_id = conversation["id"]

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_test_memory(self, content, **kwargs):
        return create_memory(
            content,
            conversation_id=self.conversation_id,
            path=self.db_path,
            **kwargs,
        )

    def test_relevant_memory_is_retrieved(self):
        self.create_test_memory(
            "The user prefers Python for backend development."
        )

        results = retrieve_memories(
            "Help me with Python backend development",
            conversation_id=self.conversation_id,
            path=self.db_path,
        )

        self.assertEqual(len(results), 1)
        self.assertIn("Python", results[0]["content"])

    def test_irrelevant_memory_is_excluded(self):
        self.create_test_memory(
            "The user enjoys classical music."
        )

        results = retrieve_memories(
            "Explain database indexing",
            conversation_id=self.conversation_id,
            path=self.db_path,
        )

        self.assertEqual(results, [])

    def test_expired_memory_is_excluded(self):
        self.create_test_memory(
            "The user works with Python databases.",
            expires_at="2025-01-01T00:00:00Z",
        )

        results = retrieve_memories(
            "Python database development",
            conversation_id=self.conversation_id,
            now=datetime(2026, 1, 1, tzinfo=timezone.utc),
            path=self.db_path,
        )

        self.assertEqual(results, [])

    def test_duplicate_memories_are_removed(self):
        self.create_test_memory(
            "The user prefers Python for backend development."
        )

        self.create_test_memory(
            "The user prefers Python for backend development."
        )

        results = retrieve_memories(
            "Python backend development",
            conversation_id=self.conversation_id,
            path=self.db_path,
        )

        self.assertEqual(len(results), 1)

    def test_token_budget_is_respected(self):
        self.create_test_memory(
            "Python GPU backend development."
        )

        results = retrieve_memories(
            "Python GPU backend development",
            conversation_id=self.conversation_id,
            token_budget=1,
            path=self.db_path,
        )

        self.assertEqual(results, [])

    def test_max_memories_is_respected(self):
        self.create_test_memory(
            "Python backend development."
        )

        self.create_test_memory(
            "Python backend architecture."
        )

        results = retrieve_memories(
            "Python backend development architecture",
            conversation_id=self.conversation_id,
            max_memories=1,
            path=self.db_path,
        )

        self.assertLessEqual(len(results), 1)

    def test_retrieval_scores_are_returned(self):
        self.create_test_memory(
            "The user prefers Python development."
        )

        results = retrieve_memories(
            "Python development",
            conversation_id=self.conversation_id,
            path=self.db_path,
        )

        self.assertTrue(results)
        self.assertIn("retrieval_score", results[0])
        self.assertIn("relevance_score", results[0])
        self.assertIn("token_estimate", results[0])

    def test_empty_query_returns_no_memories(self):
        self.create_test_memory(
            "The user prefers Python development."
        )

        results = retrieve_memories(
            "the and or",
            conversation_id=self.conversation_id,
            path=self.db_path,
        )

        self.assertEqual(results, [])


if __name__ == "__main__":
    unittest.main()
