
"""Tests for the AERIS chat engine."""

import tempfile
import unittest
from pathlib import Path

from app.database import initialize_database
from app.chat.engine import stream_chat
from app.chat.conversations import (
    add_message,
    create_conversation,
    get_messages,
)
from app.chat.profiles import create_profile
from app.models.base import (
    ChatChunk,
    ModelProvider,
)



class FakeProvider(ModelProvider):
    """Simulated model provider for testing."""

    def __init__(self, chunks=None, context_length=None):
        self.chunks = chunks or [
            ChatChunk(content="Hello "),
            ChatChunk(content="from AERIS!"),
            ChatChunk(done=True, finish_reason="stop"),
        ]
        self.context_length = context_length
        self.request = None
        self.context_lookup_model = None

    async def get_context_length(self, model):
        self.context_lookup_model = model
        return self.context_length

    async def chat(self, request):
        self.request = request

        for chunk in self.chunks:
            yield chunk

    async def check_connection(self):
        return True

class ScriptedProvider(FakeProvider):
    """Provider that returns a different response for each request."""

    def __init__(self, responses, context_length=2048):
        super().__init__(context_length=context_length)
        self.responses = responses
        self.requests = []

    async def chat(self, request):
        self.request = request
        self.requests.append(request)

        index = len(self.requests) - 1
        response = self.responses[index]

        if isinstance(response, Exception):
            raise response

        for chunk in response:
            yield chunk


class ChatEngineTests(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.sqlite3"

        initialize_database(self.db_path)

        self.conversation = create_conversation(
            title="Engine test",
            model="test-model",
            path=self.db_path,
        )

        self.conversation_id = self.conversation["id"]

    def tearDown(self):
        self.temp_dir.cleanup()
        
 
    def add_long_history(self, count=20):
        """Create enough conversation history to trigger summarization."""

        messages = []

        for i in range(count):
            role = "user" if i % 2 == 0 else "assistant"

            message = add_message(
                conversation_id=self.conversation_id,
                role=role,
                content=(
                    f"Historical message {i}. "
                    + ("Important historical context. " * 5)
                ),
                path=self.db_path,
            )

            messages.append(message)

        return messages


    async def test_automatic_summarization_runs_before_chat(self):
        from app.chat.summaries import get_summary

        history = self.add_long_history()

        provider = ScriptedProvider(
            responses=[
                [
                    ChatChunk(
                        content="The conversation contains important historical context."
                    ),
                    ChatChunk(done=True),
                ],
                [
                    ChatChunk(content="Continuing our discussion."),
                    ChatChunk(done=True, finish_reason="stop"),
                ],
            ],
            context_length=2048,
        )

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Continue our discussion.",
            provider=provider,
            path=self.db_path,
        ):
            pass

        summary = get_summary(
            self.conversation_id,
            path=self.db_path,
        )

        self.assertIsNotNone(summary)

        # First request generates the summary.
        # Second request generates the normal chat response.
        self.assertEqual(len(provider.requests), 2)

        main_request = provider.requests[1]

        sent_content = "\n".join(
            message["content"]
            for message in main_request.messages
        )

        self.assertIn(
            "The conversation contains important historical context.",
            sent_content,
        )

        self.assertIn(
            "Continue our discussion.",
            sent_content,
        )

        # The recent history should remain available.
        self.assertIn(
            history[-1]["content"],
            sent_content,
        )

        # Previously summarized history should not be sent again.
        self.assertNotIn(
            history[0]["content"],
            sent_content,
        )
    
    async def test_summarization_failure_does_not_interrupt_chat(self):
        from app.chat.summaries import get_summary

        self.add_long_history()

        provider = ScriptedProvider(
            responses=[
                RuntimeError("Summarization model unavailable"),
                [
                    ChatChunk(content="Normal chat still works."),
                    ChatChunk(done=True, finish_reason="stop"),
                ],
            ],
            context_length=2048,
        )

        received = [
            chunk async for chunk in stream_chat(
                conversation_id=self.conversation_id,
                user_content="Please continue.",
                provider=provider,
                path=self.db_path,
            )
        ]

        self.assertEqual(len(provider.requests), 2)

        self.assertEqual(
            "".join(chunk.content for chunk in received),
            "Normal chat still works.",
        )

        summary = get_summary(
            self.conversation_id,
            path=self.db_path,
        )

        self.assertIsNone(summary)

        messages = get_messages(
            self.conversation_id,
            path=self.db_path,
        )

        self.assertEqual(messages[-1]["role"], "assistant")
        self.assertEqual(
            messages[-1]["content"],
            "Normal chat still works.",
        )
    
    async def test_automatic_summarization_updates_incrementally(self):
        from app.chat.summaries import get_summary

        self.add_long_history()

        provider = ScriptedProvider(
            responses=[
                [
                    ChatChunk(content="Initial conversation summary."),
                    ChatChunk(done=True),
                ],
                [
                    ChatChunk(content="First normal response."),
                    ChatChunk(done=True, finish_reason="stop"),
                ],
                [
                    ChatChunk(content="Updated conversation summary."),
                    ChatChunk(done=True),
                ],
                [
                    ChatChunk(content="Second normal response."),
                    ChatChunk(done=True, finish_reason="stop"),
                ],
            ],
            context_length=2048,
        )

        # First conversation turn.
        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="First new discussion.",
            provider=provider,
            path=self.db_path,
        ):
            pass

        first_summary = get_summary(
            self.conversation_id,
            path=self.db_path,
        )

        self.assertIsNotNone(first_summary)

        # Add enough new history to trigger another summarization.
        for i in range(12):
            add_message(
                conversation_id=self.conversation_id,
                role="user" if i % 2 == 0 else "assistant",
                content=(
                    f"New historical message {i}. "
                    + ("Additional important context. " * 5)
                ),
                path=self.db_path,
            )

        # Second conversation turn.
        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Second new discussion.",
            provider=provider,
            path=self.db_path,
        ):
            pass

        second_summary = get_summary(
            self.conversation_id,
            path=self.db_path,
        )

        self.assertEqual(len(provider.requests), 4)

        self.assertEqual(
            second_summary["id"],
            first_summary["id"],
        )

        self.assertEqual(
            second_summary["content"],
            "Updated conversation summary.",
        )

        self.assertNotEqual(
            second_summary["through_message_id"],
            first_summary["through_message_id"],
        )
    
    async def test_stream_and_save_response(self):
        provider = FakeProvider()

        received = [
            chunk async for chunk in stream_chat(
                conversation_id=self.conversation_id,
                user_content="Hello!",
                provider=provider,
                path=self.db_path,
            )
        ]

        self.assertEqual(len(received), 3)

        messages = get_messages(
            self.conversation_id,
            path=self.db_path,
        )

        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0]["role"], "user")
        self.assertEqual(messages[1]["role"], "assistant")
        self.assertEqual(
            messages[1]["content"],
            "Hello from AERIS!",
        )

    async def test_assistant_profile_is_loaded(self):
        profile = create_profile(
            name="Test assistant",
            system_prompt="You are a helpful test assistant.",
            path=self.db_path,
        )

        from app.chat.conversations import update_conversation

        update_conversation(
            self.conversation_id,
            assistant_profile_id=profile["id"],
            update_assistant=True,
            path=self.db_path,
        )

        provider = FakeProvider()

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Test",
            provider=provider,
            path=self.db_path,
        ):
            pass

        self.assertEqual(
            provider.request.messages[0]["role"],
            "system",
        )

        self.assertEqual(
            provider.request.messages[0]["content"],
            "You are a helpful test assistant.",
        )

    async def test_missing_conversation(self):
        provider = FakeProvider()

        with self.assertRaises(LookupError):
            async for _ in stream_chat(
                conversation_id="invalid-id",
                user_content="Hello",
                provider=provider,
                path=self.db_path,
            ):
                pass

    async def test_missing_model(self):
        from app.chat.conversations import update_conversation

        update_conversation(
            self.conversation_id,
            model=None,
            update_model=True,
            path=self.db_path,
        )

        provider = FakeProvider()

        with self.assertRaises(ValueError):
            async for _ in stream_chat(
                conversation_id=self.conversation_id,
                user_content="Hello",
                provider=provider,
                path=self.db_path,
            ):
                pass

    async def test_user_message_survives_generation_error(self):
        class FailingProvider(ModelProvider):

            async def chat(self, request):
                yield ChatChunk(content="Partial response")

                raise RuntimeError("Simulated failure")

            async def check_connection(self):
                return True

        provider = FailingProvider()

        with self.assertRaises(RuntimeError):
            async for _ in stream_chat(
                conversation_id=self.conversation_id,
                user_content="Hello",
                provider=provider,
                path=self.db_path,
            ):
                pass

        messages = get_messages(
            self.conversation_id,
            path=self.db_path,
        )

        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["role"], "user")


    async def test_model_context_length_is_discovered(self):
        provider = FakeProvider(context_length=8192)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Test context discovery",
            provider=provider,
            path=self.db_path,
        ):
            pass

        self.assertEqual(
            provider.context_lookup_model,
            "test-model",
        )
        self.assertEqual(
            provider.request.context_length,
            4096,
        )

    async def test_context_falls_back_when_metadata_unavailable(self):
        provider = FakeProvider(context_length=None)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Test fallback",
            provider=provider,
            path=self.db_path,
        ):
            pass

        self.assertEqual(
            provider.request.context_length,
            4096,
        )

    async def test_explicit_context_is_capped_by_model_limit(self):
        provider = FakeProvider(context_length=8192)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Test explicit context",
            provider=provider,
            options={"num_ctx": 16384},
            path=self.db_path,
        ):
            pass

        self.assertEqual(
            provider.request.context_length,
            8192,
        )

    async def test_output_reservation_uses_num_predict(self):
        from app.chat.context_manager import estimate_tokens

        provider = FakeProvider(context_length=4096)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Test output reservation",
            provider=provider,
            options={"num_predict": 2048},
            path=self.db_path,
        ):
            pass

        input_budget = (
            provider.request.context_length
            - 2048
            - 256
        )

        self.assertLessEqual(
            estimate_tokens(provider.request.messages),
            input_budget,
        )

    async def test_summary_checkpoint_excludes_old_history(self):
        from app.chat.summaries import create_summary

        old_message = add_message(
            conversation_id=self.conversation_id,
            role="user",
            content="This is old information that has been summarized.",
            path=self.db_path,
        )

        add_message(
            conversation_id=self.conversation_id,
            role="assistant",
            content="Acknowledged.",
            path=self.db_path,
        )

        create_summary(
            conversation_id=self.conversation_id,
            content="The user previously discussed old information.",
            through_message_id=old_message["id"],
            path=self.db_path,
        )

        provider = FakeProvider(context_length=4096)

        async for _ in stream_chat(
            conversation_id=self.conversation_id,
            user_content="Continue our discussion.",
            provider=provider,
            path=self.db_path,
        ):
            pass

        sent_content = "\n".join(
            message["content"]
            for message in provider.request.messages
        )

        self.assertNotIn(
            "This is old information that has been summarized.",
            sent_content,
        )

        self.assertIn(
            "The user previously discussed old information.",
            sent_content,
        )

        self.assertIn(
            "Continue our discussion.",
            sent_content,
        )



if __name__ == "__main__":
    unittest.main()
