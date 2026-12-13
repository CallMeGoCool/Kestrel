
import tempfile
import unittest
from pathlib import Path

from app.chat.profiles import create_profile
from app.database import initialize_database
from app.chat.conversations import (
    add_message,
    create_conversation,
    generate_conversation_title,
    delete_conversation,
    get_conversation,
    get_messages,
    list_conversations,
    rename_conversation,
    update_conversation,
)


class ChatTests(unittest.TestCase):

    def test_new_conversation_title_is_pending(self):
        conversation = create_conversation(
            path=self.db
        )

        self.assertEqual(
            conversation["title_status"],
            "pending",
        )

    def test_custom_initial_title_is_manual(self):
        conversation = create_conversation(
            title="My Research",
            path=self.db,
        )

        self.assertEqual(
            conversation["title_status"],
            "manual",
        )

    def test_generated_title_updates_pending_title(self):
        conversation = create_conversation(
            path=self.db
        )

        updated = generate_conversation_title(
            conversation["id"],
            "Understanding Neural Networks",
            path=self.db,
        )

        self.assertTrue(updated)

        result = get_conversation(
            conversation["id"],
            path=self.db,
        )

        self.assertEqual(
            result["title"],
            "Understanding Neural Networks",
        )
        self.assertEqual(
            result["title_status"],
            "generated",
        )

    def test_manual_rename_locks_title(self):
        conversation = create_conversation(
            path=self.db
        )

        rename_conversation(
            conversation["id"],
            "My Custom Title",
            path=self.db,
        )

        result = get_conversation(
            conversation["id"],
            path=self.db,
        )

        self.assertEqual(
            result["title"],
            "My Custom Title",
        )
        self.assertEqual(
            result["title_status"],
            "manual",
        )


    def test_model_update_preserves_assistant(self):
        assistant_id = self.create_test_profile("Assistant A")

        conversation = create_conversation(
            model="qwen3.5:4b-q8_0",
            assistant_profile_id=assistant_id,
            path=self.db,
        )

        updated = update_conversation(
            conversation["id"],
            model="ananya:latest",
            update_model=True,
            path=self.db,
        )

        self.assertEqual(updated["model"], "ananya:latest")
        self.assertEqual(
            updated["assistant_profile_id"],
            assistant_id,
        )

    def test_assistant_update_preserves_model(self):
        assistant_a = self.create_test_profile("Assistant A")
        assistant_b = self.create_test_profile("Assistant B")

        conversation = create_conversation(
            model="qwen3.5:4b-q8_0",
            assistant_profile_id=assistant_a,
            path=self.db,
        )

        updated = update_conversation(
            conversation["id"],
            assistant_profile_id=assistant_b,
            update_assistant=True,
            path=self.db,
        )

        self.assertEqual(
            updated["model"],
            "qwen3.5:4b-q8_0",
        )
        self.assertEqual(
            updated["assistant_profile_id"],
            assistant_b,
        )

    def test_assistant_can_be_cleared(self):
        assistant_id = self.create_test_profile("Assistant A")

        conversation = create_conversation(
            model="ananya:latest",
            assistant_profile_id=assistant_id,
            path=self.db,
        )

        updated = update_conversation(
            conversation["id"],
            assistant_profile_id=None,
            update_assistant=True,
            path=self.db,
        )

        self.assertIsNone(updated["assistant_profile_id"])
        self.assertEqual(updated["model"], "ananya:latest")


    def test_updating_settings_preserves_messages(self):
        conversation = create_conversation(path=self.db)

        add_message(
            conversation["id"],
            "user",
            "Hello AERIS",
            path=self.db,
        )

        update_conversation(
            conversation["id"],
            model="ananya:latest",
            update_model=True,
            path=self.db,
        )

        self.assertEqual(
            len(get_messages(conversation["id"], self.db)),
            1,
        )

    def test_update_missing_conversation_returns_none(self):
        result = update_conversation(
            "missing-conversation",
            model="ananya:latest",
            update_model=True,
            path=self.db,
        )

        self.assertIsNone(result)

    def test_update_requires_at_least_one_setting(self):
        conversation = create_conversation(path=self.db)

        with self.assertRaises(ValueError):
            update_conversation(
                conversation["id"],
                path=self.db,
            )



    def test_generated_title_cannot_overwrite_manual_title(self):
        conversation = create_conversation(
            path=self.db
        )

        rename_conversation(
            conversation["id"],
            "User Selected Title",
            path=self.db,
        )

        updated = generate_conversation_title(
            conversation["id"],
            "Automatic Title",
            path=self.db,
        )

        self.assertFalse(updated)

        result = get_conversation(
            conversation["id"],
            path=self.db,
        )

        self.assertEqual(
            result["title"],
            "User Selected Title",
        )

    def test_generated_title_cannot_be_overwritten_again(self):
        conversation = create_conversation(
            path=self.db
        )

        generate_conversation_title(
            conversation["id"],
            "First Generated Title",
            path=self.db,
        )

        updated = generate_conversation_title(
            conversation["id"],
            "Second Generated Title",
            path=self.db,
        )

        self.assertFalse(updated)

        result = get_conversation(
            conversation["id"],
            path=self.db,
        )

        self.assertEqual(
            result["title"],
            "First Generated Title",
        )



    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "aeris_test.sqlite3"
        initialize_database(self.db)

    def create_test_profile(self, name):
        profile = create_profile(
            name=name,
            path=self.db,
        )
        return profile["id"]

    def tearDown(self):
        self.temp.cleanup()

    def test_create_and_retrieve_conversation(self):
        conversation = create_conversation(
            title="My first chat",
            model="ananya",
            path=self.db,
        )

        self.assertTrue(conversation["id"])
        self.assertEqual(conversation["title"], "My first chat")
        self.assertEqual(conversation["model"], "ananya")

        retrieved = get_conversation(conversation["id"], self.db)
        self.assertEqual(retrieved["id"], conversation["id"])

    def test_rename_conversation(self):
        conversation = create_conversation(path=self.db)

        self.assertTrue(
            rename_conversation(
                conversation["id"],
                "Updated title",
                self.db,
            )
        )

        updated = get_conversation(conversation["id"], self.db)
        self.assertEqual(updated["title"], "Updated title")

    def test_save_and_retrieve_messages(self):
        conversation = create_conversation(path=self.db)

        first = add_message(
            conversation["id"],
            "user",
            "Hello AERIS",
            path=self.db,
        )

        second = add_message(
            conversation["id"],
            "assistant",
            "Hello! How can I help?",
            metadata={"model": "ananya"},
            path=self.db,
        )

        messages = get_messages(conversation["id"], self.db)

        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0]["id"], first["id"])
        self.assertEqual(messages[1]["id"], second["id"])
        self.assertEqual(messages[1]["metadata"]["model"], "ananya")

    def test_message_json_parts_round_trip(self):
        conversation = create_conversation(path=self.db)

        message = add_message(
            conversation["id"],
            "user",
            "Look at this image",
            parts=[{"type": "text", "text": "Look at this image"}],
            metadata={"source": "test"},
            path=self.db,
        )

        self.assertEqual(
            message["parts"][0]["type"],
            "text",
        )
        self.assertEqual(
            message["metadata"]["source"],
            "test",
        )

    def test_invalid_message_role_is_rejected(self):
        conversation = create_conversation(path=self.db)

        with self.assertRaises(ValueError):
            add_message(
                conversation["id"],
                "invalid-role",
                "This should fail",
                path=self.db,
            )

    def test_list_and_delete_conversations(self):
        first = create_conversation(title="First", path=self.db)
        second = create_conversation(title="Second", path=self.db)

        conversations = list_conversations(path=self.db)

        self.assertEqual(len(conversations), 2)

        add_message(first["id"], "user", "Delete me", path=self.db)

        self.assertTrue(delete_conversation(first["id"], path=self.db))
        self.assertIsNone(get_conversation(first["id"], self.db))
        self.assertEqual(len(get_messages(first["id"], self.db)), 0)

        remaining = list_conversations(path=self.db)
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["id"], second["id"])


if __name__ == "__main__":
    unittest.main()
