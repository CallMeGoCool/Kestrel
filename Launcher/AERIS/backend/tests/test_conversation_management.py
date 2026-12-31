import tempfile
import unittest
from pathlib import Path

from app.database import initialize_database
from app.chat.conversations import (
    create_conversation,
    list_conversations,
    search_conversations,
    add_message,
    set_conversation_pinned,
)


class ConversationManagementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "conversations.sqlite3"
        initialize_database(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_pinned_conversations_are_persisted_and_listed_first(self):
        first = create_conversation(title="First", path=self.db)
        second = create_conversation(title="Second", path=self.db)
        self.assertIsNotNone(set_conversation_pinned(first["id"], True, path=self.db))
        listed = list_conversations(path=self.db)
        self.assertEqual([item["id"] for item in listed[:2]], [first["id"], second["id"]])
        self.assertTrue(listed[0]["is_pinned"])
        set_conversation_pinned(first["id"], False, path=self.db)
        listed = list_conversations(path=self.db)
        self.assertFalse(any(item["is_pinned"] for item in listed))

    def test_pin_unknown_conversation_returns_none(self):
        self.assertIsNone(set_conversation_pinned("missing", True, path=self.db))

    def test_conversation_list_includes_last_message_preview(self):
        conversation = create_conversation(title="Preview test", path=self.db)
        add_message(conversation["id"], "user", "A useful recent message preview.", path=self.db)
        listed = list_conversations(path=self.db)
        self.assertEqual(listed[0]["last_message_preview"], "A useful recent message preview.")

    def test_search_finds_titles_and_message_contents(self):
        title_match = create_conversation(title="Project Atlas", path=self.db)
        content_match = create_conversation(title="Untitled notes", path=self.db)
        add_message(content_match["id"], "user", "Remember the observability dashboard.", path=self.db)
        results = search_conversations("observability", path=self.db)
        self.assertEqual([item["id"] for item in results], [content_match["id"]])
        self.assertIn("observability", results[0]["matched_message_preview"])
        title_results = search_conversations("Atlas", path=self.db)
        self.assertEqual([item["id"] for item in title_results], [title_match["id"]])

    def test_search_escapes_sql_wildcards(self):
        first = create_conversation(title="100% complete", path=self.db)
        create_conversation(title="100 percent complete", path=self.db)
        results = search_conversations("100%", path=self.db)
        self.assertEqual([item["id"] for item in results], [first["id"]])


if __name__ == "__main__":
    unittest.main()
