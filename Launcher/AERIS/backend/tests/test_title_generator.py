
import unittest

from unittest.mock import AsyncMock, MagicMock

from app.chat.title_generator import (
    clean_title,
    generate_title,
)
from app.models.base import ChatChunk


class TitleGeneratorTests(unittest.TestCase):

    def test_clean_title(self):
        self.assertEqual(
            clean_title("## Understanding AERIS AI"),
            "Understanding AERIS AI",
        )

    def test_clean_title_removes_quotes(self):
        self.assertEqual(
            clean_title('"Building a Local AI Assistant"'),
            "Building a Local AI Assistant",
        )

    def test_clean_title_collapses_whitespace(self):
        self.assertEqual(
            clean_title("Understanding   Local   AI"),
            "Understanding Local AI",
        )

    def test_empty_title(self):
        self.assertEqual(clean_title("   "), "")

    def test_title_generation_and_saving(self):
        async def mock_chat(request):
            self.assertEqual(request.model, "ananya")
            self.assertFalse(request.stream)

            yield ChatChunk(
                content="Understanding Neural Networks",
                done=True,
            )

        provider = MagicMock()
        provider.chat = mock_chat

        save_title = MagicMock(return_value=True)

        async def run_test():
            import app.chat.title_generator as module

            original = module.generate_conversation_title
            module.generate_conversation_title = save_title

            try:
                result = await generate_title(
                    conversation_id="test-conversation",
                    model="ananya",
                    user_message="Explain neural networks",
                    assistant_response="Neural networks learn patterns.",
                    provider=provider,
                )
            finally:
                module.generate_conversation_title = original

            self.assertEqual(
                result,
                "Understanding Neural Networks",
            )

            save_title.assert_called_once()

        import asyncio
        asyncio.run(run_test())

    def test_manual_title_protection(self):
        async def mock_chat(request):
            yield ChatChunk(
                content="Automatic Title",
                done=True,
            )

        provider = MagicMock()
        provider.chat = mock_chat

        async def run_test():
            import app.chat.title_generator as module

            original = module.generate_conversation_title
            module.generate_conversation_title = MagicMock(
                return_value=False
            )

            try:
                result = await generate_title(
                    conversation_id="test-conversation",
                    model="ananya",
                    user_message="Hello",
                    assistant_response="Hello there!",
                    provider=provider,
                )
            finally:
                module.generate_conversation_title = original

            self.assertIsNone(result)

        import asyncio
        asyncio.run(run_test())


if __name__ == "__main__":
    unittest.main()
