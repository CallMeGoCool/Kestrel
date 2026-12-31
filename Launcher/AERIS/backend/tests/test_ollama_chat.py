
"""Tests for the AERIS Ollama chat provider."""

import json
import unittest
from unittest.mock import patch

import httpx

from app.models.base import ChatRequest, ChatChunk
from app.models.ollama_chat import (
    OllamaChatError,
    OllamaChatProvider,
)


class OllamaChatTests(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.provider = OllamaChatProvider(
            base_url="http://test-ollama",
            timeout=10,
        )

    async def test_streaming_response(self):
        """Streaming chunks are normalized correctly."""

        chunks = [
            {
                "message": {"role": "assistant", "content": "Hello"},
                "done": False,
            },
            {
                "message": {"role": "assistant", "content": " there!"},
                "done": False,
            },
            {
                "message": {"role": "assistant", "content": ""},
                "done": True,
                "prompt_eval_count": 10,
                "eval_count": 5,
                "total_duration": 1000,
            },
        ]

        async def mock_stream(*args, **kwargs):
            for chunk in chunks:
                yield json.dumps(chunk)

        class MockResponse:
            status_code = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def aiter_lines(self):
                async for line in mock_stream():
                    yield line

        class MockClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            def stream(self, *args, **kwargs):
                return MockResponse()

        request = ChatRequest(
            model="test-model",
            messages=[
                {"role": "user", "content": "Hi"}
            ],
        )

        with patch(
            "app.models.ollama_chat.httpx.AsyncClient",
            MockClient,
        ):
            results = [
                chunk async for chunk in self.provider.chat(request)
            ]

        self.assertEqual(len(results), 3)
        self.assertEqual(
            "".join(chunk.content for chunk in results),
            "Hello there!",
        )
        self.assertTrue(results[-1].done)
        self.assertEqual(results[-1].usage["eval_count"], 5)

    async def test_thinking_is_separate_from_content(self):
        """Thinking output is not mixed into visible content."""

        data = {
            "message": {
                "role": "assistant",
                "content": "Final answer.",
                "thinking": "Internal thinking text.",
            },
            "done": True,
        }

        class MockResponse:
            status_code = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def aiter_lines(self):
                yield json.dumps(data)

        class MockClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            def stream(self, *args, **kwargs):
                return MockResponse()

        request = ChatRequest(
            model="test-model",
            messages=[{"role": "user", "content": "Hi"}],
        )

        with patch(
            "app.models.ollama_chat.httpx.AsyncClient",
            MockClient,
        ):
            results = [
                chunk async for chunk in self.provider.chat(request)
            ]

        self.assertEqual(results[0].content, "Final answer.")
        self.assertEqual(
            results[0].thinking,
            "Internal thinking text.",
        )

    async def test_non_streaming_response(self):
        """Non-streaming responses are normalized."""

        data = {
            "message": {
                "role": "assistant",
                "content": "Complete response.",
            },
            "done": True,
            "eval_count": 12,
        }

        class MockResponse:
            status_code = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def aread(self):
                return json.dumps(data).encode("utf-8")

            def json(self):
                return data

        class MockClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            def stream(self, *args, **kwargs):
                return MockResponse()

        request = ChatRequest(
            model="test-model",
            messages=[{"role": "user", "content": "Hi"}],
            stream=False,
        )

        with patch(
            "app.models.ollama_chat.httpx.AsyncClient",
            MockClient,
        ):
            results = [
                chunk async for chunk in self.provider.chat(request)
            ]

        self.assertEqual(len(results), 1)
        self.assertEqual(
            results[0].content,
            "Complete response.",
        )
        self.assertTrue(results[0].done)
        self.assertEqual(results[0].usage["eval_count"], 12)

    async def test_empty_model_rejected(self):
        """Empty model names are rejected."""

        request = ChatRequest(
            model="",
            messages=[{"role": "user", "content": "Hi"}],
        )

        with self.assertRaises(ValueError):
            async for _ in self.provider.chat(request):
                pass

    async def test_empty_messages_rejected(self):
        """Empty message lists are rejected."""

        request = ChatRequest(
            model="test-model",
            messages=[],
        )

        with self.assertRaises(ValueError):
            async for _ in self.provider.chat(request):
                pass

    async def test_invalid_json_rejected(self):
        """Malformed streaming JSON raises a provider error."""

        class MockResponse:
            status_code = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def aiter_lines(self):
                yield "{invalid json"

        class MockClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            def stream(self, *args, **kwargs):
                return MockResponse()

        request = ChatRequest(
            model="test-model",
            messages=[{"role": "user", "content": "Hi"}],
        )

        with patch(
            "app.models.ollama_chat.httpx.AsyncClient",
            MockClient,
        ):
            with self.assertRaises(OllamaChatError):
                async for _ in self.provider.chat(request):
                    pass

    async def test_ollama_error_response(self):
        """Ollama error messages are propagated."""

        class MockResponse:
            status_code = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def aiter_lines(self):
                yield json.dumps({
                    "error": "Model not found"
                })

        class MockClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            def stream(self, *args, **kwargs):
                return MockResponse()

        request = ChatRequest(
            model="missing-model",
            messages=[{"role": "user", "content": "Hi"}],
        )

        with patch(
            "app.models.ollama_chat.httpx.AsyncClient",
            MockClient,
        ):
            with self.assertRaises(OllamaChatError):
                async for _ in self.provider.chat(request):
                    pass


if __name__ == "__main__":
    unittest.main()
