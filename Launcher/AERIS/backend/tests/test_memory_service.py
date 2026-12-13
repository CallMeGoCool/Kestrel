
import tempfile
import unittest
from pathlib import Path

from app.database import connect, initialize_database
from app.memory.service import (
    add_memory_source,
    create_memory,
    delete_memory,
    get_memory,
    list_memories,
    list_memory_sources,
    update_memory,
)


class MemoryServiceTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "memory_test.sqlite3"
        initialize_database(self.db)

        with connect(self.db) as conn:
            conn.execute(
                "INSERT INTO projects(id, name) VALUES('p1', 'Project One')"
            )
            conn.execute(
                "INSERT INTO projects(id, name) VALUES('p2', 'Project Two')"
            )
            conn.execute(
                """
                INSERT INTO conversations(id, title, project_id)
                VALUES
                    ('c1', 'Conversation One', 'p1'),
                    ('c2', 'Conversation Two', 'p1'),
                    ('c3', 'Conversation Three', 'p2'),
                    ('c4', 'Independent Conversation', NULL)
                """
            )
            conn.execute(
                """
                INSERT INTO messages(id, conversation_id, role, content)
                VALUES
                    ('m1', 'c1', 'user', 'Original message'),
                    ('m2', 'c2', 'user', 'Another message')
                """
            )

    def tearDown(self):
        self.temp.cleanup()

    def create(self, content, **kwargs):
        return create_memory(content, path=self.db, **kwargs)

    def test_create_and_get_universal_memory(self):
        memory = self.create(
            "I prefer concise answers.",
            scope="universal",
            importance=0.9,
            confidence=0.95,
        )

        retrieved = get_memory(
            memory["id"],
            conversation_id="c1",
            path=self.db,
        )

        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved["content"], "I prefer concise answers.")
        self.assertEqual(retrieved["scope"], "universal")
        self.assertAlmostEqual(retrieved["importance"], 0.9)
        self.assertAlmostEqual(retrieved["confidence"], 0.95)

    def test_universal_memory_is_visible_everywhere(self):
        memory = self.create(
            "Universal information.",
            scope="universal",
        )

        for conversation_id in ("c1", "c2", "c3", "c4"):
            retrieved = get_memory(
                memory["id"],
                conversation_id=conversation_id,
                path=self.db,
            )
            self.assertIsNotNone(retrieved)

    def test_project_memory_is_visible_only_inside_its_project(self):
        memory = self.create(
            "Project One architecture.",
            scope="project",
            project_id="p1",
        )

        self.assertIsNotNone(
            get_memory(memory["id"], conversation_id="c1", path=self.db)
        )
        self.assertIsNotNone(
            get_memory(memory["id"], conversation_id="c2", path=self.db)
        )

        self.assertIsNone(
            get_memory(memory["id"], conversation_id="c3", path=self.db)
        )
        self.assertIsNone(
            get_memory(memory["id"], conversation_id="c4", path=self.db)
        )

    def test_conversation_memory_is_visible_only_to_its_owner(self):
        memory = self.create(
            "Private conversation detail.",
            scope="conversation",
            conversation_id="c1",
        )

        self.assertIsNotNone(
            get_memory(memory["id"], conversation_id="c1", path=self.db)
        )

        for conversation_id in ("c2", "c3", "c4"):
            self.assertIsNone(
                get_memory(
                    memory["id"],
                    conversation_id=conversation_id,
                    path=self.db,
                )
            )

    def test_conversation_sees_universal_project_and_own_memories(self):
        universal = self.create(
            "Universal",
            scope="universal",
        )
        project = self.create(
            "Project",
            scope="project",
            project_id="p1",
        )
        own = self.create(
            "Private",
            scope="conversation",
            conversation_id="c1",
        )
        another = self.create(
            "Another conversation",
            scope="conversation",
            conversation_id="c2",
        )

        memories = list_memories(
            conversation_id="c1",
            path=self.db,
        )
        memory_ids = {memory["id"] for memory in memories}

        self.assertEqual(
            memory_ids,
            {universal["id"], project["id"], own["id"]},
        )
        self.assertNotIn(another["id"], memory_ids)

    def test_invalid_scope_ownership_is_rejected(self):
        with self.assertRaises(ValueError):
            self.create(
                "Invalid universal memory",
                scope="universal",
                conversation_id="c1",
            )

        with self.assertRaises(ValueError):
            self.create(
                "Missing project owner",
                scope="project",
            )

        with self.assertRaises(ValueError):
            self.create(
                "Invalid conversation ownership",
                scope="conversation",
                project_id="p1",
            )

    def test_invalid_owner_ids_are_rejected(self):
        with self.assertRaises(ValueError):
            self.create(
                "Unknown project",
                scope="project",
                project_id="missing",
            )

        with self.assertRaises(ValueError):
            self.create(
                "Unknown conversation",
                scope="conversation",
                conversation_id="missing",
            )

    def test_update_memory_and_metadata(self):
        memory = self.create(
            "Original content",
            scope="conversation",
            conversation_id="c1",
            metadata={"source": "test"},
        )

        updated = update_memory(
            memory["id"],
            {
                "content": "Updated content",
                "importance": 0.9,
                "confidence": 0.8,
                "metadata": {
                    "source": "test",
                    "updated": True,
                },
            },
            conversation_id="c1",
            path=self.db,
        )

        self.assertEqual(updated["content"], "Updated content")
        self.assertAlmostEqual(updated["importance"], 0.9)
        self.assertAlmostEqual(updated["confidence"], 0.8)
        self.assertEqual(
            updated["metadata"],
            {"source": "test", "updated": True},
        )

    def test_update_cannot_change_memory_scope(self):
        memory = self.create(
            "Private memory",
            scope="conversation",
            conversation_id="c1",
        )

        with self.assertRaises(ValueError):
            update_memory(
                memory["id"],
                {"scope": "universal"},
                conversation_id="c1",
                path=self.db,
            )

    def test_unauthorized_update_and_delete_are_blocked(self):
        memory = self.create(
            "Private memory",
            scope="conversation",
            conversation_id="c1",
        )

        updated = update_memory(
            memory["id"],
            {"content": "Unauthorized update"},
            conversation_id="c2",
            path=self.db,
        )

        deleted = delete_memory(
            memory["id"],
            conversation_id="c2",
            path=self.db,
        )

        self.assertIsNone(updated)
        self.assertFalse(deleted)

        original = get_memory(
            memory["id"],
            conversation_id="c1",
            path=self.db,
        )
        self.assertEqual(original["content"], "Private memory")

    def test_delete_memory(self):
        memory = self.create(
            "Temporary memory",
            scope="conversation",
            conversation_id="c1",
        )

        self.assertTrue(
            delete_memory(
                memory["id"],
                conversation_id="c1",
                path=self.db,
            )
        )

        self.assertIsNone(
            get_memory(
                memory["id"],
                conversation_id="c1",
                path=self.db,
            )
        )

        self.assertFalse(
            delete_memory(
                memory["id"],
                conversation_id="c1",
                path=self.db,
            )
        )

    def test_list_memories_filters_and_pagination(self):
        self.create(
            "Important",
            scope="universal",
            category="preference",
            importance=0.9,
        )
        self.create(
            "Less important",
            scope="universal",
            category="general",
            importance=0.2,
        )
        self.create(
            "Archived",
            scope="universal",
            category="preference",
            status="archived",
        )

        preferences = list_memories(
            category="preference",
            path=self.db,
        )

        self.assertEqual(len(preferences), 1)
        self.assertEqual(preferences[0]["content"], "Important")

        page = list_memories(
            status=None,
            limit=2,
            offset=1,
            path=self.db,
        )
        self.assertEqual(len(page), 2)

    def test_memory_source_round_trip(self):
        memory = self.create(
            "A fact from a conversation.",
            scope="conversation",
            conversation_id="c1",
        )

        source_id = add_memory_source(
            memory["id"],
            message_id="m1",
            note="Original user message",
            path=self.db,
        )

        sources = list_memory_sources(
            memory["id"],
            conversation_id="c1",
            path=self.db,
        )

        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["id"], source_id)
        self.assertEqual(sources[0]["conversation_id"], "c1")
        self.assertEqual(sources[0]["message_id"], "m1")
        self.assertEqual(sources[0]["note"], "Original user message")

    def test_provenance_access_respects_memory_scope(self):
        memory = self.create(
            "Private fact.",
            scope="conversation",
            conversation_id="c1",
        )

        with self.assertRaises(ValueError):
            add_memory_source(
                memory["id"],
                conversation_id="c2",
                path=self.db,
            )

        sources = list_memory_sources(
            memory["id"],
            conversation_id="c2",
            path=self.db,
        )
        self.assertEqual(sources, [])

    def test_project_context_mismatch_is_rejected(self):
        with self.assertRaises(ValueError):
            list_memories(
                conversation_id="c1",
                project_id="p2",
                path=self.db,
            )

    def test_invalid_scores_and_empty_content_are_rejected(self):
        with self.assertRaises(ValueError):
            self.create("")

        with self.assertRaises(ValueError):
            self.create("Invalid score", importance=1.5)

        with self.assertRaises(ValueError):
            self.create("Invalid confidence", confidence=-0.1)

    def test_metadata_must_be_json_serializable(self):
        with self.assertRaises(ValueError):
            self.create(
                "Invalid metadata",
                scope="universal",
                metadata={"bad": object()},
            )


if __name__ == "__main__":
    unittest.main()
