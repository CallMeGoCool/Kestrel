
import tempfile
import unittest
from pathlib import Path

from app.database import connect, initialize_database
from app.chat.summaries import (
    create_summary,
    get_summary,
    get_summaries,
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

    def test_lightweight_and_deep_summaries_can_coexist(self):
        lightweight = create_summary(
            "c1",
            "Recent conversation developments",
            "m2",
            layer="lightweight",
            path=self.db,
        )

        deep = create_summary(
            "c1",
            "Consolidated historical context",
            "m3",
            layer="deep",
            path=self.db,
        )

        self.assertEqual(lightweight["layer"], "lightweight")
        self.assertEqual(deep["layer"], "deep")

        self.assertEqual(
            get_summary(
                "c1",
                path=self.db,
                layer="lightweight",
            )["content"],
            "Recent conversation developments",
        )

        self.assertEqual(
            get_summary(
                "c1",
                path=self.db,
                layer="deep",
            )["content"],
            "Consolidated historical context",
        )

    def test_default_summary_lookup_prefers_lightweight(self):
        create_summary(
            "c1",
            "Legacy context",
            "m2",
            layer="legacy",
            path=self.db,
        )

        create_summary(
            "c1",
            "Recent context",
            "m3",
            layer="lightweight",
            path=self.db,
        )

        summary = get_summary("c1", path=self.db)

        self.assertEqual(summary["layer"], "lightweight")
        self.assertEqual(summary["content"], "Recent context")

    def test_default_summary_lookup_falls_back_to_legacy(self):
        create_summary(
            "c1",
            "Preserved historical context",
            "m2",
            layer="legacy",
            path=self.db,
        )

        summary = get_summary("c1", path=self.db)

        self.assertEqual(summary["layer"], "legacy")

    def test_get_summaries_returns_all_layers(self):
        create_summary(
            "c1",
            "Lightweight",
            "m2",
            layer="lightweight",
            path=self.db,
        )

        create_summary(
            "c1",
            "Deep",
            "m3",
            layer="deep",
            path=self.db,
        )

        summaries = get_summaries("c1", path=self.db)

        self.assertEqual(
            {summary["layer"] for summary in summaries},
            {"lightweight", "deep"},
        )

    def test_update_summary_changes_only_selected_layer(self):
        create_summary(
            "c1",
            "Original lightweight",
            "m2",
            layer="lightweight",
            path=self.db,
        )

        create_summary(
            "c1",
            "Original deep",
            "m3",
            layer="deep",
            path=self.db,
        )

        updated = update_summary(
            "c1",
            "Updated deep",
            "m3",
            layer="deep",
            path=self.db,
        )

        self.assertEqual(updated["content"], "Updated deep")

        lightweight = get_summary(
            "c1",
            path=self.db,
            layer="lightweight",
        )

        deep = get_summary(
            "c1",
            path=self.db,
            layer="deep",
        )

        self.assertEqual(
            lightweight["content"],
            "Original lightweight",
        )

        self.assertEqual(
            deep["content"],
            "Updated deep",
        )

    def test_summary_checkpoints_use_message_sequences(self):
        summary = create_summary(
            "c1",
            "Initial summary",
            "m2",
            first_sequence=1,
            path=self.db,
        )

        self.assertEqual(summary["first_sequence"], 1)
        self.assertEqual(summary["through_sequence"], 2)

        updated = update_summary(
            "c1",
            "Updated summary",
            "m3",
            path=self.db,
        )

        self.assertEqual(updated["first_sequence"], 1)
        self.assertEqual(updated["through_sequence"], 3)

    def test_delete_summary_can_target_one_layer(self):
        create_summary(
            "c1",
            "Lightweight",
            "m2",
            layer="lightweight",
            path=self.db,
        )

        create_summary(
            "c1",
            "Deep",
            "m3",
            layer="deep",
            path=self.db,
        )

        self.assertTrue(
            delete_summary(
                "c1",
                path=self.db,
                layer="lightweight",
            )
        )

        self.assertIsNone(
            get_summary(
                "c1",
                path=self.db,
                layer="lightweight",
            )
        )

        self.assertIsNotNone(
            get_summary(
                "c1",
                path=self.db,
                layer="deep",
            )
        )

    def test_invalid_summary_layer_is_rejected(self):
        with self.assertRaises(ValueError):
            create_summary(
                "c1",
                "Invalid layer",
                "m2",
                layer="temporary",
                path=self.db,
            )

    def test_summary_starting_boundary_cannot_exceed_checkpoint(self):
        with self.assertRaises(ValueError):
            create_summary(
                "c1",
                "Invalid summary",
                "m2",
                first_sequence=3,
                path=self.db,
            )

if __name__ == "__main__":
    unittest.main()
