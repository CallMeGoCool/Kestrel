
import unittest

from app.chat.context import build_chat_messages


class TestBuildChatMessages(unittest.TestCase):

    def test_without_assistant(self):
        history = [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi!"},
        ]

        result = build_chat_messages(history)

        self.assertEqual(result, history)

    def test_with_assistant(self):
        profile = {
            "system_prompt": "You are a coding assistant."
        }

        history = [
            {"role": "user", "content": "Write Python code."}
        ]

        result = build_chat_messages(history, profile)

        self.assertEqual(result[0], {
            "role": "system",
            "content": "You are a coding assistant.",
        })

        self.assertEqual(result[1], history[0])

    def test_empty_assistant_prompt(self):
        profile = {"system_prompt": ""}

        history = [
            {"role": "user", "content": "Hello"}
        ]

        result = build_chat_messages(history, profile)

        self.assertEqual(result, history)

    def test_preserves_message_order(self):
        history = [
            {"role": "user", "content": "First"},
            {"role": "assistant", "content": "Second"},
            {"role": "user", "content": "Third"},
        ]

        result = build_chat_messages(history)

        self.assertEqual(
            [message["content"] for message in result],
            ["First", "Second", "Third"],
        )

    def test_excludes_system_and_tool_history(self):
        history = [
            {"role": "system", "content": "Old instructions"},
            {"role": "user", "content": "Hello"},
            {"role": "tool", "content": "Tool output"},
            {"role": "assistant", "content": "Hi"},
        ]

        result = build_chat_messages(history)

        self.assertEqual(
            result,
            [
                {"role": "user", "content": "Hello"},
                {"role": "assistant", "content": "Hi"},
            ],
        )

    def test_excludes_empty_messages(self):
        history = [
            {"role": "user", "content": ""},
            {"role": "assistant", "content": "   "},
            {"role": "user", "content": "Keep this"},
        ]

        result = build_chat_messages(history)

        self.assertEqual(
            result,
            [{"role": "user", "content": "Keep this"}],
        )


if __name__ == "__main__":
    unittest.main()
