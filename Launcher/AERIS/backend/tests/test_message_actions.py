import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from app.database import connect, initialize_database
from app.chat.conversations import (
    add_message,
    create_conversation,
    delete_user_turn,
    edit_user_message,
    get_messages,
    prepare_assistant_retry,
)
from app.chat.summaries import create_summary


class MessageActionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "messages.sqlite3"
        initialize_database(self.db_path)
        self.conversation = create_conversation(
            title="Message actions", model="test-model", path=self.db_path
        )
        self.conversation_id = self.conversation["id"]

    def tearDown(self):
        self.temp_dir.cleanup()

    def add_turn(self, prompt, answer):
        user = add_message(self.conversation_id, "user", prompt, path=self.db_path)
        assistant = add_message(self.conversation_id, "assistant", answer, path=self.db_path)
        return user, assistant

    def test_edit_replaces_user_message_and_truncates_later_turns(self):
        first_user, first_assistant = self.add_turn("Original question", "Original answer")
        self.add_turn("A later question", "A later answer")
        create_summary(
            self.conversation_id,
            "Summary containing the old branch",
            first_assistant["id"],
            path=self.db_path,
            layer="lightweight",
        )

        edited = edit_user_message(
            self.conversation_id, first_user["id"], "Edited question", path=self.db_path
        )
        messages = get_messages(self.conversation_id, path=self.db_path)

        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["role"], "user")
        self.assertEqual(messages[0]["content"], "Edited question")
        self.assertEqual(messages[0]["id"], edited["id"])
        self.assertEqual(messages[0]["sequence_number"], 1)
        with connect(self.db_path) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM conversation_summaries WHERE conversation_id = ?",
                    (self.conversation_id,),
                ).fetchone()[0],
                0,
            )

    def test_delete_user_turn_preserves_later_turns(self):
        first_user, _ = self.add_turn("Delete me", "This answer goes too")
        second_user, second_assistant = self.add_turn("Keep me", "Keep this answer")

        self.assertTrue(delete_user_turn(
            self.conversation_id, first_user["id"], path=self.db_path
        ))
        messages = get_messages(self.conversation_id, path=self.db_path)
        self.assertEqual([item["id"] for item in messages], [second_user["id"], second_assistant["id"]])

    def test_retry_reuses_existing_user_message_and_truncates_branch(self):
        user, assistant = self.add_turn("Try again", "First answer")
        self.add_turn("Later prompt", "Later answer")

        retained = prepare_assistant_retry(
            self.conversation_id, assistant["id"], path=self.db_path
        )
        messages = get_messages(self.conversation_id, path=self.db_path)

        self.assertEqual(retained["id"], user["id"])
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["content"], "Try again")
        self.assertEqual(messages[0]["role"], "user")

    def test_delete_user_turn_cleans_memory_provenance_before_fk_nulling(self):
        user, _ = self.add_turn("Remove this sourced fact", "Acknowledged")
        memory_id = str(uuid4())
        source_id = str(uuid4())
        with connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO memories (id, content, scope) VALUES (?, ?, 'universal')",
                (memory_id, "A fact that should become outdated"),
            )
            conn.execute(
                "INSERT INTO memory_sources (id, memory_id, conversation_id, message_id, note) VALUES (?, ?, ?, ?, ?)",
                (source_id, memory_id, self.conversation_id, user["id"], "user_statement"),
            )

        self.assertTrue(delete_user_turn(
            self.conversation_id, user["id"], path=self.db_path
        ))
        with connect(self.db_path) as conn:
            status = conn.execute(
                "SELECT status FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()["status"]
            source_count = conn.execute(
                "SELECT COUNT(*) FROM memory_sources WHERE memory_id = ?", (memory_id,)
            ).fetchone()[0]
        self.assertEqual(status, "outdated")
        self.assertEqual(source_count, 0)

    def test_removed_source_message_marks_orphaned_memory_outdated(self):
        user, _ = self.add_turn("Remember this obsolete fact", "Acknowledged")
        memory_id = str(uuid4())
        source_id = str(uuid4())
        with connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO memories (id, content, scope) VALUES (?, ?, 'universal')",
                (memory_id, "An obsolete fact",),
            )
            conn.execute(
                "INSERT INTO memory_sources (id, memory_id, conversation_id, message_id, note) VALUES (?, ?, ?, ?, ?)",
                (source_id, memory_id, self.conversation_id, user["id"], "user_statement"),
            )

        edit_user_message(
            self.conversation_id, user["id"], "A different fact", path=self.db_path
        )
        with connect(self.db_path) as conn:
            status = conn.execute(
                "SELECT status FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()["status"]
            source_count = conn.execute(
                "SELECT COUNT(*) FROM memory_sources WHERE memory_id = ?", (memory_id,)
            ).fetchone()[0]
        self.assertEqual(status, "outdated")
        self.assertEqual(source_count, 0)


if __name__ == "__main__":
    unittest.main()
