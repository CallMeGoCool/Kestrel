
import tempfile
import unittest
from pathlib import Path

from app.database import connect, initialize_database
from app.chat.summaries import (
    create_summary,
    get_summary,
    update_summary,
    delete_summary,
)


class SummaryTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "test.sqlite3"
        initialize_database(self.db)

        with connect(self.db) as conn:
            conn.execute(
                "INSERT INTO conversations(id, title) VALUES('c1', 'Test chat')"
            )
            conn.execute(
                "INSERT INTO conversations(id, title) VALUES('c2', 'Other chat')"
            )
            conn.execute(
                """
                INSERT INTO messages(id, conversation_id, role, content)
                VALUES
                    ('m1', 'c1', 'user', 'First message'),
                    ('m2', 'c1', 'assistant', 'First response'),
                    ('m3', 'c1', 'user', 'Second message'),
                    ('m4', 'c2', 'user', 'Other conversation')
                """
            )

    def tearDown(self):
        self.temp.cleanup()

    def test_create_summary(self):
        summary = create_summary(
            "c1",
            "Initial conversation summary",
            "m2",
            path=self.db,
        )

        self.assertEqual(summary["conversation_id"], "c1")
        self.assertEqual(summary["content"], "Initial conversation summary")
        self.assertEqual(summary["through_message_id"], "m2")
        self.assertEqual(summary["message_count"], 2)
        self.assertEqual(summary["metadata"], {})

    def test_get_summary(self):
        create_summary("c1", "Initial summary", "m2", path=self.db)

        summary = get_summary("c1", path=self.db)

        self.assertIsNotNone(summary)
        self.assertEqual(summary["content"], "Initial summary")

    def test_get_missing_summary(self):
        self.assertIsNone(get_summary("c1", path=self.db))

    def test_duplicate_summary_is_rejected(self):
        create_summary("c1", "First summary", "m2", path=self.db)

        with self.assertRaises(ValueError):
            create_summary("c1", "Second summary", "m3", path=self.db)

    def test_checkpoint_must_belong_to_conversation(self):
        with self.assertRaises(ValueError):
            create_summary(
                "c1",
                "Invalid summary",
                "m4",
                path=self.db,
            )

    def test_missing_conversation_is_rejected(self):
        with self.assertRaises(LookupError):
            create_summary(
                "missing",
                "Summary",
                "m1",
                path=self.db,
            )

    def test_empty_summary_is_rejected(self):
        with self.assertRaises(ValueError):
            create_summary("c1", "   ", "m2", path=self.db)

    def test_create_summary_with_metadata(self):
        summary = create_summary(
            "c1",
            "Initial summary",
            "m2",
            metadata={"source": "manual", "version": 1},
            path=self.db,
        )

        self.assertEqual(
            summary["metadata"],
            {"source": "manual", "version": 1},
        )

    def test_update_summary_advances_checkpoint(self):
        create_summary(
            "c1",
            "Initial summary",
            "m2",
            metadata={"source": "manual"},
            path=self.db,
        )

        updated = update_summary(
            "c1",
            "Updated summary",
            "m3",
            path=self.db,
        )

        self.assertEqual(updated["content"], "Updated summary")
        self.assertEqual(updated["through_message_id"], "m3")
        self.assertEqual(updated["message_count"], 3)

        # Existing metadata is preserved.
        self.assertEqual(
            updated["metadata"],
            {"source": "manual"},
        )

    def test_update_summary_rejects_backward_checkpoint(self):
        create_summary("c1", "Initial summary", "m2", path=self.db)

        with self.assertRaises(ValueError):
            update_summary(
                "c1",
                "Older summary",
                "m1",
                path=self.db,
            )

    def test_update_summary_without_existing_summary(self):
        result = update_summary(
            "c1",
            "Summary",
            "m2",
            path=self.db,
        )

        self.assertIsNone(result)

    def test_update_summary_replaces_metadata_when_provided(self):
        create_summary(
            "c1",
            "Initial summary",
            "m2",
            metadata={"source": "manual"},
            path=self.db,
        )

        updated = update_summary(
            "c1",
            "Updated summary",
            "m3",
            metadata={"source": "automatic"},
            path=self.db,
        )

        self.assertEqual(
            updated["metadata"],
            {"source": "automatic"},
        )

    def test_delete_summary(self):
        create_summary("c1", "Initial summary", "m2", path=self.db)

        self.assertTrue(delete_summary("c1", path=self.db))
        self.assertIsNone(get_summary("c1", path=self.db))

    def test_delete_missing_summary(self):
        self.assertFalse(delete_summary("c1", path=self.db))

    def test_original_messages_remain_unchanged(self):
        create_summary("c1", "Initial summary", "m2", path=self.db)

        update_summary(
            "c1",
            "Updated summary",
            "m3",
            path=self.db,
        )

        with connect(self.db) as conn:
            messages = conn.execute(
                """
                SELECT id, content
                FROM messages
                WHERE conversation_id = 'c1'
                ORDER BY created_at, rowid
                """
            ).fetchall()

        self.assertEqual(
            [(row["id"], row["content"]) for row in messages],
            [
                ("m1", "First message"),
                ("m2", "First response"),
                ("m3", "Second message"),
            ],
        )

    def test_summary_deletion_follows_conversation_deletion(self):
        create_summary("c1", "Initial summary", "m2", path=self.db)

        with connect(self.db) as conn:
            conn.execute(
                "DELETE FROM conversations WHERE id = 'c1'"
            )

            count = conn.execute(
                "SELECT COUNT(*) FROM conversation_summaries"
            ).fetchone()[0]

        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
