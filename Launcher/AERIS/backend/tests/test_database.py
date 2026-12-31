import sqlite3
import tempfile
import unittest
import json
from pathlib import Path

from app.database import connect, delete_conversation, get_setting, initialize_database, set_setting
from app.chat.conversations import add_message, get_messages, create_conversation

class DatabaseTests(unittest.TestCase):        
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "test.sqlite3"
        self.files = self.root / "data"
        self.files.mkdir()
        initialize_database(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_initialization_is_repeatable_and_foreign_keys_enabled(self):
        initialize_database(self.db)
        with connect(self.db) as conn:
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({'conversations','messages','conversation_summaries','memories','memory_sources','media','assistant_profiles','settings'} <= tables)

    def test_conversations_have_persistent_pin_state_and_default_unpinned_migration(self):
        conversation = create_conversation(title="Pin me", path=self.db)
        self.assertFalse(conversation["is_pinned"])
        with connect(self.db) as conn:
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(conversations)")}
            self.assertIn("is_pinned", columns)
            conn.execute("UPDATE conversations SET is_pinned = 1 WHERE id = ?", (conversation["id"],))
        from app.chat.conversations import get_conversation, set_conversation_pinned
        pinned = set_conversation_pinned(conversation["id"], True, path=self.db)
        self.assertTrue(pinned["is_pinned"])
        self.assertTrue(get_conversation(conversation["id"], path=self.db)["is_pinned"])
        initialize_database(self.db)
        self.assertTrue(get_conversation(conversation["id"], path=self.db)["is_pinned"])

    def test_delete_is_scoped_and_preserves_independent_memory_and_shared_media(self):
        owned = self.files / "owned.png"; owned.write_bytes(b"owned")
        shared = self.files / "shared.png"; shared.write_bytes(b"shared")
        with connect(self.db) as conn:
            conn.executescript("PRAGMA foreign_keys=ON;")
            conn.execute("INSERT INTO conversations(id,title) VALUES('c1','one'),('c2','two')")
            conn.execute("INSERT INTO messages(id,conversation_id,role,content) VALUES('m1','c1','user','original'),('m2','c2','user','keep')")
            conn.execute("INSERT INTO conversation_summaries(id,conversation_id,content) VALUES('s1','c1','summary')")
            conn.execute("""
                INSERT INTO memories(id, content, scope, conversation_id)
                VALUES
                    ('mc', 'temporary', 'conversation', 'c1'),
                    ('mi', 'independent', 'universal', NULL)
      """)
            conn.execute("INSERT INTO media(id,conversation_id,kind,storage_path) VALUES('f1','c1','upload',?)", (str(owned),))
            conn.execute("INSERT INTO media(id,kind,storage_path) VALUES('f2','other',?)", (str(shared),))
        self.assertTrue(delete_conversation('c1', self.db, self.files))
        self.assertFalse(owned.exists())
        self.assertTrue(shared.exists())
        with connect(self.db) as conn:
            self.assertEqual(list(map(tuple, conn.execute("SELECT id FROM conversations").fetchall())), [('c2',)])
            self.assertEqual(list(map(tuple, conn.execute("SELECT content FROM messages").fetchall())), [('keep',)])
            self.assertEqual(list(map(tuple, conn.execute("SELECT id FROM memories").fetchall())), [('mi',)])
            self.assertEqual(list(map(tuple, conn.execute("SELECT id FROM media").fetchall())), [('f2',)])
            self.assertEqual(conn.execute("SELECT count(*) FROM conversation_summaries").fetchone()[0], 0)

    def test_shared_file_with_other_conversation_reference_is_not_unlinked(self):
        shared = self.files / "same.png"; shared.write_bytes(b"shared")
        with connect(self.db) as conn:
            conn.execute("INSERT INTO conversations(id) VALUES('c1'),('c2')")
            conn.execute("INSERT INTO media(id,conversation_id,kind,storage_path) VALUES('a','c1','upload',?),('b','c2','upload',?)", (str(shared),str(shared)))
        delete_conversation('c1', self.db, self.files)
        self.assertTrue(shared.exists())


    def test_deletes_media_linked_only_through_message(self):
        image = self.files / "message_image.png"
        image.write_bytes(b"image")
    
        with connect(self.db) as conn:
            conn.execute(
                "INSERT INTO conversations(id) VALUES('c1')"
            )

            conn.execute(
                """
                INSERT INTO messages(id, conversation_id, role, content)
                VALUES('m1', 'c1', 'assistant', 'Generated an image')
                """
            )

            # conversation_id intentionally NULL.
            # Ownership comes through message_id.
            conn.execute(
                """
                INSERT INTO media(
                    id, message_id, kind, storage_path
                )
                VALUES('f1', 'm1', 'generated', ?)
                """,
                (str(image),)
            )

        self.assertTrue(delete_conversation('c1', self.db, self.files))
        self.assertFalse(image.exists())

        with connect(self.db) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM media").fetchone()[0],
                0
            )


    def test_settings_json_round_trip(self):
        set_setting('context', {'strategy':'balanced','recent_messages':20}, self.db)
        self.assertEqual(get_setting('context', path=self.db), {'strategy':'balanced','recent_messages':20})


    def test_conversation_can_belong_to_a_project(self):
        with connect(self.db) as conn:
            conn.execute(
                "INSERT INTO projects(id, name) VALUES('p1', 'AERIS')"
            )
            conn.execute(
                """
                INSERT INTO conversations(id, title, project_id)
                VALUES('c1', 'Architecture discussion', 'p1')
                """
            )

            row = conn.execute(
                "SELECT project_id FROM conversations WHERE id = 'c1'"
            ).fetchone()

        self.assertEqual(row["project_id"], "p1")


    def test_multiple_conversations_can_share_a_project(self):
        with connect(self.db) as conn:
            conn.execute(
                "INSERT INTO projects(id, name) VALUES('p1', 'AERIS')"
            )
            conn.execute(
                """
                INSERT INTO conversations(id, project_id)
                VALUES('c1', 'p1'), ('c2', 'p1')
                """
            )

            rows = conn.execute(
                """
                SELECT id, project_id
                FROM conversations
                ORDER BY id
                """
            ).fetchall()

        self.assertEqual(
            [(row["id"], row["project_id"]) for row in rows],
            [("c1", "p1"), ("c2", "p1")]
        )


    def test_deleting_project_preserves_conversations(self):
        with connect(self.db) as conn:
            conn.execute(
                "INSERT INTO projects(id, name) VALUES('p1', 'AERIS')"
            )
            conn.execute(
                """
                INSERT INTO conversations(id, project_id)
                VALUES('c1', 'p1')
                """
            )
            conn.execute(
                """
                INSERT INTO messages(id, conversation_id, role, content)
                VALUES('m1', 'c1', 'user', 'Keep this message')
                """
            )

            conn.execute(
                "DELETE FROM projects WHERE id = 'p1'"
            )

            conversation = conn.execute(
                "SELECT project_id FROM conversations WHERE id = 'c1'"
            ).fetchone()

            message = conn.execute(
                "SELECT content FROM messages WHERE id = 'm1'"
            ).fetchone()

        self.assertIsNotNone(conversation)
        self.assertIsNone(conversation["project_id"])
        self.assertEqual(message["content"], "Keep this message")


    def test_memory_migration_corrects_foreign_keys_and_preserves_data(self):
        legacy_db = self.root / "legacy.sqlite3"

        # Create the normal database structure first.
        initialize_database(legacy_db)

        with connect(legacy_db) as conn:
            conn.execute(
                "INSERT INTO conversations(id, title) VALUES('c1', 'Legacy chat')"
            )
            conn.execute("""
                INSERT INTO messages(id, conversation_id, role, content)
                VALUES('m1', 'c1', 'user', 'Original message')
            """)

            # Recreate an older memories table with the incorrect
            # ON DELETE SET NULL relationship.
            conn.execute("DROP TABLE memory_sources")
            conn.execute("DROP TABLE memories")

            conn.execute("""
                CREATE TABLE memories (
                    id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    scope TEXT NOT NULL DEFAULT 'conversation'
                        CHECK(scope IN ('universal', 'project', 'conversation')),
                    project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
                    conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
                    importance REAL NOT NULL DEFAULT 0.5,
                    confidence REAL NOT NULL DEFAULT 0.5,
                    status TEXT NOT NULL DEFAULT 'active',
                    expires_at TEXT,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL DEFAULT '2026-01-01',
                    updated_at TEXT NOT NULL DEFAULT '2026-01-01',
                    CHECK(
                        (scope = 'universal' AND project_id IS NULL AND conversation_id IS NULL)
                        OR
                        (scope = 'project' AND project_id IS NOT NULL AND conversation_id IS NULL)
                        OR
                        (scope = 'conversation' AND project_id IS NULL AND conversation_id IS NOT NULL)
                    )
                )
            """)

            # Source conversation already has the correct SET NULL rule.
            # This ensures the memory FK check alone triggers migration.
            conn.execute("""
                CREATE TABLE memory_sources (
                    id TEXT PRIMARY KEY,
                    memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
                    conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
                    message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
                    note TEXT,
                    created_at TEXT NOT NULL DEFAULT '2026-01-01'
                )
            """)

            conn.execute("""
                INSERT INTO memories(id, content, scope, conversation_id)
                VALUES('mc', 'Conversation memory', 'conversation', 'c1')
            """)

            conn.execute("""
                INSERT INTO memories(id, content, scope, conversation_id)
                VALUES('mu', 'Universal memory', 'universal', NULL)
            """)

            conn.execute("""
                INSERT INTO memory_sources(
                    id, memory_id, conversation_id, message_id, note
                )
                VALUES('s1', 'mu', 'c1', 'm1', 'Original provenance')
            """)

        # Run the migration.
        initialize_database(legacy_db)

        with connect(legacy_db) as conn:
            memory_fks = conn.execute(
                "PRAGMA foreign_key_list(memories)"
            ).fetchall()

            source_fks = conn.execute(
                "PRAGMA foreign_key_list(memory_sources)"
            ).fetchall()

            memory_action = next(
                row["on_delete"].upper()
                for row in memory_fks
                if row["table"] == "conversations"
                and row["from"] == "conversation_id"
            )

            source_action = next(
                row["on_delete"].upper()
                for row in source_fks
                if row["table"] == "conversations"
                and row["from"] == "conversation_id"
            )

            self.assertEqual(memory_action, "CASCADE")
            self.assertEqual(source_action, "SET NULL")

            # Verify memory IDs and content survived migration.
            memories = conn.execute("""
                SELECT id, content FROM memories ORDER BY id
            """).fetchall()

            self.assertEqual(
                [(row["id"], row["content"]) for row in memories],
                [
                    ("mc", "Conversation memory"),
                    ("mu", "Universal memory"),
                ],
            )

            source = conn.execute("""
                SELECT id, memory_id, conversation_id, message_id, note
                FROM memory_sources WHERE id = 's1'
            """).fetchone()

            self.assertEqual(source["memory_id"], "mu")
            self.assertEqual(source["conversation_id"], "c1")
            self.assertEqual(source["message_id"], "m1")
            self.assertEqual(source["note"], "Original provenance")

        # Check that migration is repeatable.
        initialize_database(legacy_db)

        # Delete the original conversation and verify deletion semantics.
        with connect(legacy_db) as conn:
            conn.execute("DELETE FROM conversations WHERE id = 'c1'")

            remaining_memories = conn.execute("""
                SELECT id FROM memories ORDER BY id
            """).fetchall()

            self.assertEqual(
                [row["id"] for row in remaining_memories],
                ["mu"],
            )

            source = conn.execute("""
                SELECT conversation_id, message_id, note
                FROM memory_sources WHERE id = 's1'
            """).fetchone()

            self.assertIsNotNone(source)
            self.assertIsNone(source["conversation_id"])
            self.assertIsNone(source["message_id"])
            self.assertEqual(source["note"], "Original provenance")

    def test_message_sequences_are_assigned_automatically(self):
        conversation = create_conversation(
            model="qwen3.5:4b-q8_0",
            path=self.db,
        )

        first = add_message(
            conversation["id"],
            role="user",
            content="First message",
            path=self.db,
        )

        second = add_message(
            conversation["id"],
            role="assistant",
            content="Second message",
            path=self.db,
        )

        third = add_message(
            conversation["id"],
            role="user",
            content="Third message",
            path=self.db,
        )

        self.assertEqual(first["sequence_number"], 1)
        self.assertEqual(second["sequence_number"], 2)
        self.assertEqual(third["sequence_number"], 3)

    def test_message_sequences_are_isolated_per_conversation(self):
        conversation_a = create_conversation(
            model="qwen3.5:4b-q8_0",
            path=self.db,
        )

        conversation_b = create_conversation(
            model="qwen3.5:4b-q8_0",
            path=self.db,
        )

        message_a = add_message(
            conversation_a["id"],
            role="user",
            content="Conversation A",
            path=self.db,
        )

        message_b = add_message(
            conversation_b["id"],
            role="user",
            content="Conversation B",
            path=self.db,
        )

        self.assertEqual(message_a["sequence_number"], 1)
        self.assertEqual(message_b["sequence_number"], 1)

    def test_get_messages_returns_sequence_order(self):
        conversation = create_conversation(
            model="qwen3.5:4b-q8_0",
            path=self.db,
        )

        with connect(self.db) as conn:
            # Insert messages deliberately out of sequence.
            for sequence, content in [
                (3, "Third"),
                (1, "First"),
                (2, "Second"),
            ]:
                conn.execute("""
                    INSERT INTO messages (
                        id,
                        conversation_id,
                        sequence_number,
                        role,
                        content
                    )
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    str(sequence),
                    conversation["id"],
                    sequence,
                    "user",
                    content,
                ))

        messages = get_messages(
            conversation["id"],
            path=self.db,
        )

        self.assertEqual(
            [message["content"] for message in messages],
            ["First", "Second", "Third"],
        )

    def test_direct_sql_insert_receives_next_sequence(self):
        conversation = create_conversation(
            model="qwen3.5:4b-q8_0",
            path=self.db,
        )

        with connect(self.db) as conn:
            for message_id in ["message-1", "message-2", "message-3"]:
                conn.execute("""
                    INSERT INTO messages (
                        id,
                        conversation_id,
                        role,
                        content
                    )
                    VALUES (?, ?, ?, ?)
                """, (
                    message_id,
                    conversation["id"],
                    "user",
                    message_id,
                ))

            rows = conn.execute("""
                SELECT sequence_number
                FROM messages
                WHERE conversation_id = ?
                ORDER BY sequence_number
            """, (conversation["id"],)).fetchall()

        self.assertEqual(
            [row["sequence_number"] for row in rows],
            [1, 2, 3],
        )

    def test_duplicate_message_sequence_is_rejected(self):
        conversation = create_conversation(
            model="qwen3.5:4b-q8_0",
            path=self.db,
        )

        add_message(
            conversation["id"],
            role="user",
            content="First message",
            path=self.db,
        )

        with self.assertRaises(sqlite3.IntegrityError):
            with connect(self.db) as conn:
                conn.execute("""
                    INSERT INTO messages (
                        id,
                        conversation_id,
                        sequence_number,
                        role,
                        content
                    )
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    "duplicate-message",
                    conversation["id"],
                    1,
                    "user",
                    "Duplicate",
                ))

    def test_message_sequence_migration_is_idempotent(self):
        conversation = create_conversation(
            model="qwen3.5:4b-q8_0",
            path=self.db,
        )

        first = add_message(
            conversation["id"],
            role="user",
            content="First",
            path=self.db,
        )

        second = add_message(
            conversation["id"],
            role="assistant",
            content="Second",
            path=self.db,
        )

        original_sequences = [
            first["sequence_number"],
            second["sequence_number"],
        ]

        initialize_database(self.db)

        with connect(self.db) as conn:
            rows = conn.execute("""
                SELECT sequence_number
                FROM messages
                WHERE conversation_id = ?
                ORDER BY sequence_number
            """, (conversation["id"],)).fetchall()

        self.assertEqual(
            [row["sequence_number"] for row in rows],
            original_sequences,
        )
        
    def test_legacy_messages_receive_chronological_sequences(self):
        conversation = create_conversation(
            model="qwen3.5:4b-q8_0",
            path=self.db,
        )

        conversation_id = conversation["id"]

        with connect(self.db) as conn:
            # Temporarily remove the sequence trigger so we can
            # simulate an old database containing unnumbered messages.
            conn.execute("""
                DROP TRIGGER IF EXISTS trg_messages_assign_sequence
            """)

            # Insert deliberately unordered legacy messages.
            conn.execute("""
                INSERT INTO messages (
                    id, conversation_id, role, content, created_at
                )
                VALUES
                    (?, ?, 'user', 'Later message',
                     '2026-01-03T10:00:00.000Z'),
                    (?, ?, 'user', 'Earlier message',
                     '2026-01-01T10:00:00.000Z'),
                    (?, ?, 'user', 'Same timestamp A',
                     '2026-01-02T10:00:00.000Z'),
                    (?, ?, 'user', 'Same timestamp B',
                     '2026-01-02T10:00:00.000Z')
            """, (
                "legacy-4", conversation_id,
                "legacy-1", conversation_id,
                "legacy-2", conversation_id,
                "legacy-3", conversation_id,
            ))

        # Reinitialisation should backfill missing sequence numbers.
        initialize_database(self.db)

        with connect(self.db) as conn:
            rows = conn.execute("""
                SELECT content, sequence_number
                FROM messages
                WHERE conversation_id = ?
                ORDER BY sequence_number
            """, (conversation_id,)).fetchall()

        self.assertEqual(
            [
                (row["content"], row["sequence_number"])
                for row in rows
            ],
            [
                ("Earlier message", 1),
                ("Same timestamp A", 2),
                ("Same timestamp B", 3),
                ("Later message", 4),
            ],
        )

    def test_summary_layer_schema_exists(self):
        with connect(self.db) as conn:
            columns = {
                row["name"]
                for row in conn.execute(
                    "PRAGMA table_info(conversation_summaries)"
                ).fetchall()
            }

        self.assertTrue({
            "layer",
            "first_sequence",
            "through_sequence",
        }.issubset(columns))

    def test_summary_active_layers_are_unique(self):
        conversation = create_conversation(
            model="qwen3.5:4b-q8_0",
            path=self.db,
        )

        with connect(self.db) as conn:
            conn.execute("""
                INSERT INTO conversation_summaries (
                    id,
                    conversation_id,
                    layer,
                    content
                )
                VALUES (?, ?, ?, ?)
            """, (
                "light-1",
                conversation["id"],
                "lightweight",
                "First lightweight summary",
            ))

            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO conversation_summaries (
                        id,
                        conversation_id,
                        layer,
                        content
                    )
                    VALUES (?, ?, ?, ?)
                """, (
                    "light-2",
                    conversation["id"],
                    "lightweight",
                    "Duplicate lightweight summary",
                ))

            # A deep summary must still be allowed.
            conn.execute("""
                INSERT INTO conversation_summaries (
                    id,
                    conversation_id,
                    layer,
                    content
                )
                VALUES (?, ?, ?, ?)
            """, (
                "deep-1",
                conversation["id"],
                "deep",
                "Deep summary",
            ))

    def test_summary_migration_is_repeatable(self):
        conversation = create_conversation(
            model="qwen3.5:4b-q8_0",
            path=self.db,
        )

        add_message(
            conversation["id"],
            role="user",
            content="Original message",
            path=self.db,
        )

        from app.chat.summaries import create_summary

        message = get_messages(
            conversation["id"],
            path=self.db,
        )[0]

        original = create_summary(
            conversation_id=conversation["id"],
            content="Existing summary content",
            through_message_id=message["id"],
            metadata={"source": "legacy-test"},
            path=self.db,
            layer="lightweight",
        )

        initialize_database(self.db)
        initialize_database(self.db)

        with connect(self.db) as conn:
            migrated = conn.execute("""
                SELECT *
                FROM conversation_summaries
                WHERE id = ?
            """, (original["id"],)).fetchone()

        self.assertEqual(
            migrated["content"],
            "Existing summary content",
        )
        self.assertEqual(
            migrated["through_message_id"],
            message["id"],
        )
        self.assertEqual(migrated["layer"], "lightweight")
        self.assertIsNone(migrated["first_sequence"])
        self.assertEqual(
            migrated["through_sequence"],
            message["sequence_number"],
        )
        self.assertEqual(
            json.loads(migrated["metadata_json"]),
            {"source": "legacy-test"},
        )
   
    def test_legacy_summary_schema_migrates_and_preserves_data(self):
        legacy_db = self.root / "legacy_summaries.sqlite3"

        # Start with the normal database so all other tables exist.
        initialize_database(legacy_db)

        with connect(legacy_db) as conn:
            conn.execute("""
                INSERT INTO conversations(id, title)
                VALUES('c1', 'Legacy conversation')
            """)

            # Recreate the old summary schema, before layered summaries
            # and sequence boundaries were introduced.
            conn.execute("DROP TABLE conversation_summaries")

            conn.execute("""
                CREATE TABLE conversation_summaries (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL
                        REFERENCES conversations(id) ON DELETE CASCADE,
                    content TEXT NOT NULL,
                    through_message_id TEXT,
                    message_count INTEGER NOT NULL DEFAULT 0
                        CHECK(message_count >= 0),
                    metadata_json TEXT NOT NULL DEFAULT '{}'
                        CHECK(json_valid(metadata_json)),
                    created_at TEXT NOT NULL DEFAULT
                        (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                    updated_at TEXT NOT NULL DEFAULT
                        (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                )
            """)

            conn.execute("""
                INSERT INTO conversation_summaries (
                    id,
                    conversation_id,
                    content,
                    through_message_id,
                    message_count,
                    metadata_json
                )
                VALUES (
                    's1',
                    'c1',
                    'Original legacy summary',
                    'old-message-id',
                    12,
                    '{"source": "legacy-database"}'
                )
            """)

        # Run the migration twice to verify both migration and idempotency.
        initialize_database(legacy_db)
        initialize_database(legacy_db)

        with connect(legacy_db) as conn:
            migrated = conn.execute("""
                SELECT *
                FROM conversation_summaries
                WHERE id = 's1'
            """).fetchone()

        self.assertEqual(migrated["layer"], "legacy")
        self.assertIsNone(migrated["first_sequence"])
        self.assertIsNone(migrated["through_sequence"])

        self.assertEqual(
            migrated["content"],
            "Original legacy summary",
        )
        self.assertEqual(
            migrated["through_message_id"],
            "old-message-id",
        )
        self.assertEqual(migrated["message_count"], 12)
        self.assertEqual(
            json.loads(migrated["metadata_json"]),
            {"source": "legacy-database"},
        )     


if __name__ == '__main__':
    unittest.main()
