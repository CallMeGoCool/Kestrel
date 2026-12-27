"""Tests for immutable hierarchical conversation summary segments."""

import tempfile
import unittest
from pathlib import Path

from app.database import connect, initialize_database
from app.chat.conversations import _invalidate_derived_state
from app.chat.summary_segments import (
    create_summary_segment,
    get_latest_summary_segment,
    list_summary_segments,
)


class SummarySegmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "segments.sqlite3"
        initialize_database(self.db)
        with connect(self.db) as conn:
            conn.execute(
                "INSERT INTO conversations(id, title) VALUES ('c1', 'First')"
            )
            conn.execute(
                "INSERT INTO conversations(id, title) VALUES ('c2', 'Second')"
            )
            for conversation_id in ("c1", "c2"):
                for sequence in range(1, 7):
                    conn.execute(
                        """
                        INSERT INTO messages(
                            id, conversation_id, sequence_number, role, content
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            f"{conversation_id}-m{sequence}",
                            conversation_id,
                            sequence,
                            "user" if sequence % 2 else "assistant",
                            f"Message {sequence}",
                        ),
                    )

    def tearDown(self):
        self.temp.cleanup()

    def test_quick_segments_can_be_consolidated_without_deleting_sources(self):
        first = create_summary_segment(
            "c1",
            "Quick summary for the first batch.",
            1,
            "c1-m2",
            tier="quick",
            path=self.db,
        )
        second = create_summary_segment(
            "c1",
            "Quick summary for the second batch.",
            3,
            "c1-m4",
            tier="quick",
            path=self.db,
        )

        deep = create_summary_segment(
            "c1",
            "Consolidated summary covering both quick batches.",
            1,
            "c1-m4",
            tier="deep",
            supersedes=[first["id"], second["id"]],
            metadata={"source_segment_ids": [first["id"], second["id"]]},
            path=self.db,
        )

        active = list_summary_segments("c1", path=self.db)
        archived = list_summary_segments(
            "c1",
            include_superseded=True,
            path=self.db,
        )
        latest = get_latest_summary_segment("c1", path=self.db)

        self.assertEqual([item["id"] for item in active], [deep["id"]])
        self.assertEqual(len(archived), 3)
        archived_by_id = {item["id"]: item for item in archived}
        self.assertTrue(archived_by_id[first["id"]]["superseded"])
        self.assertTrue(archived_by_id[second["id"]]["superseded"])
        self.assertFalse(archived_by_id[deep["id"]]["superseded"])
        self.assertEqual(latest["id"], deep["id"])
        self.assertEqual(deep["first_sequence"], 1)
        self.assertEqual(deep["through_sequence"], 4)

        with connect(self.db) as conn:
            source_count = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE conversation_id = 'c1'"
            ).fetchone()[0]
        self.assertEqual(source_count, 6)

    def test_segment_cannot_supersede_another_conversations_record(self):
        other = create_summary_segment(
            "c2",
            "Other conversation summary.",
            1,
            "c2-m2",
            tier="quick",
            path=self.db,
        )
        with self.assertRaises(ValueError):
            create_summary_segment(
                "c1",
                "Invalid cross-conversation consolidation.",
                1,
                "c1-m4",
                tier="deep",
                supersedes=[other["id"]],
                path=self.db,
            )

    def test_segment_cannot_move_its_range_backwards_or_overlap_outside(self):
        first = create_summary_segment(
            "c1",
            "A later quick summary.",
            3,
            "c1-m4",
            tier="quick",
            path=self.db,
        )
        with self.assertRaises(ValueError):
            create_summary_segment(
                "c1",
                "Invalid replacement range.",
                1,
                "c1-m2",
                tier="deep",
                supersedes=[first["id"]],
                path=self.db,
            )

    def test_original_messages_are_unchanged_by_segment_creation(self):
        with connect(self.db) as conn:
            before = conn.execute(
                """
                SELECT id, sequence_number, role, content
                FROM messages WHERE conversation_id = 'c1'
                ORDER BY sequence_number
                """
            ).fetchall()
        create_summary_segment(
            "c1",
            "Summary of the first two messages.",
            1,
            "c1-m2",
            tier="quick",
            path=self.db,
        )
        with connect(self.db) as conn:
            after = conn.execute(
                """
                SELECT id, sequence_number, role, content
                FROM messages WHERE conversation_id = 'c1'
                ORDER BY sequence_number
                """
            ).fetchall()
        self.assertEqual([tuple(row) for row in before], [tuple(row) for row in after])


    def test_editing_a_source_message_invalidates_only_affected_ranges(self):
        first = create_summary_segment(
            "c1",
            "Summary for messages one and two.",
            1,
            "c1-m2",
            tier="quick",
            path=self.db,
        )
        second = create_summary_segment(
            "c1",
            "Summary for messages three and four.",
            3,
            "c1-m4",
            tier="quick",
            path=self.db,
        )
        deep = create_summary_segment(
            "c1",
            "Deep summary for messages one through four.",
            1,
            "c1-m4",
            tier="deep",
            supersedes=[first["id"], second["id"]],
            path=self.db,
        )

        with connect(self.db) as conn:
            conn.execute("BEGIN IMMEDIATE")
            _invalidate_derived_state(conn, "c1", 3, [])

        active = list_summary_segments("c1", path=self.db)
        self.assertEqual([item["id"] for item in active], [first["id"]])
        self.assertNotIn(
            deep["id"],
            [item["id"] for item in list_summary_segments("c1", include_superseded=True, path=self.db)],
        )



if __name__ == "__main__":
    unittest.main()
