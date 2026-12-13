
"""Tests for memory injection into AERIS chat context."""

import tempfile
import unittest
from pathlib import Path

from app.database import initialize_database
from app.chat.context import build_chat_messages
from app.chat.conversations import create_conversation, get_messages
from app.chat.engine import stream_chat
from app.memory.service import create_memory
from app.models.base import ChatChunk, ModelProvider


class FakeProvider(ModelProvider):

    def __init__(self):
        self.request = None

    async def chat(self, request):
        self.request = request

        yield ChatChunk(content="Hello from AERIS!")

        yield ChatChunk(
            done=True,
            finish_reason="stop",
        )

    async def check_connection(self):
        return True


class MemoryContextTests(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.sqlite3"

        initialize_database(self.db_path)

        conversation = create_conversation(
            title="Memory context test",
            model="test-model",
            path=self.db_path,
        )

        self.conversation_id = conversation["id"]

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_context_includes_memory_after_assistant_prompt(self):
        messages = build_chat_messages(
            history=[
                {"role": "user", "content": "Hello"}
            ],
            assistant_profile={
                "system_prompt": "You are AERIS."
            },
            memories=[
                {
                    "content": "The user prefers concise answers.",
                    "category": "preferences",
                }
            ],
        )

        self.assertEqual(
            [message["role"] for message in messages],
            ["system", "system", "user"],
        )

        self.assertEqual(
            messages[0]["content"],
            "You are AERIS.",
        )

        self.assertIn(
            "The user prefers concise answers.",
            messages[1]["content"],
        )

        self.assertEqual(
            messages[2]["content"],
            "Hello",
        )

    def test_empty_memories_add_no_extra_system_message(self):
        messages = build_chat_messages(
            history=[
                {"role": "user", "content": "Hello"}
            ],
            assistant_profile={
                "system_prompt": "You are AERIS."
            },
            memories=[],
        )

        self.assertEqual(
            [message["role"] for message in messages],
            ["system", "user"],
        )

    async def test_engine_retrieves_and_injects_memory(self):
        create_memory(
            "The user prefers concise answers.",
            conversation_id=self.conversation_id,
            category="preferences",
            path=self.db_path,
        )

        provider = FakeProvider()

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Please give me a concise explanation.",
            provider=provider,
            path=self.db_path,
        ):
            pass

        self.assertIsNotNone(provider.request)

        system_messages = [
            message["content"]
            for message in provider.request.messages
            if message["role"] == "system"
        ]

        self.assertTrue(
            any(
                "The user prefers concise answers." in content
                for content in system_messages
            )
        )

        # Memory context must not become a saved chat message.
        history = get_messages(
            self.conversation_id,
            path=self.db_path,
        )

        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["role"], "user")
        self.assertEqual(history[1]["role"], "assistant")


if __name__ == "__main__":
    unittest.main()
