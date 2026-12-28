import tempfile
import unittest
from pathlib import Path

from app.database import initialize_database
from app.chat.conversations import (
    create_conversation,
    list_conversations,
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


if __name__ == "__main__":
    unittest.main()
