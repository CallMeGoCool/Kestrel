
"""Ollama chat provider for AERIS."""

import json
import os
from typing import AsyncIterator

import httpx

import asyncio
from app.models.ollama import get_model_context_length

from app.services.gpu_resource_manager import gpu_resources

from app.models.base import (
    ChatChunk,
    ChatRequest,
    ModelProvider,
)


class OllamaChatError(Exception):
    """Raised when Ollama chat generation fails."""


class OllamaChatProvider(ModelProvider):
    """Asynchronous Ollama chat implementation."""

    def __init__(
        self,
        base_url: str | None = None,
        # Normal turns retain the five-minute idle timeout. Thinking turns
        # receive a longer per-request timeout below.
        timeout: float = 300.0,
        thinking_timeout: float = 900.0,
    ):
        self.base_url = (
            base_url or os.getenv(
                "OLLAMA_BASE_URL",
                "http://127.0.0.1:11434",
            )
        ).rstrip("/")

        self.timeout = timeout
        self.thinking_timeout = thinking_timeout

    async def check_connection(self) -> bool:
        """Check whether Ollama is reachable."""

        try:
            async with httpx.AsyncClient(
                timeout=5.0
            ) as client:
                response = await client.get(
                    f"{self.base_url}/api/tags"
                )

                return response.status_code == 200

        except httpx.HTTPError:
            return False

    async def get_context_length(
        self,
        model: str,
    ) -> int | None:
        """Return the model's context capacity without blocking the event loop."""

        return await asyncio.to_thread(
            get_model_context_length,
            model,
            self.base_url,
        )

    async def chat(
        self,
        request: ChatRequest,
    ) -> AsyncIterator[ChatChunk]:
        """Generate a response from Ollama."""

        if not request.model or not request.model.strip():
            raise ValueError("Model name cannot be empty.")

        if not request.messages:
            raise ValueError("Messages cannot be empty.")

        payload = {
            "model": request.model,
            "messages": request.messages,
            "stream": request.stream,
        }

        if request.options:
            payload["options"] = request.options

        if request.think is not None:
            payload["think"] = request.think

        if request.keep_alive is not None:
            payload["keep_alive"] = request.keep_alive

        thinking_enabled = request.think is True or (
            isinstance(request.think, str)
            and request.think.strip().lower() not in {"", "off", "false", "0", "none"}
        )
        request_timeout = self.thinking_timeout if thinking_enabled else self.timeout

        try:
            async with gpu_resources.ollama_slot(timeout=request_timeout):
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(
                        request_timeout,
                        connect=10.0,
                    )
                ) as client:

                    async with client.stream(
                        "POST",
                        f"{self.base_url}/api/chat",
                        json=payload,
                    ) as response:

                        if response.status_code >= 400:
                            error_body = await response.aread()

                            raise OllamaChatError(
                                f"Ollama HTTP {response.status_code}: "
                                f"{error_body.decode('utf-8', errors='replace')}"
                            )

                        if request.stream:
                            async for line in response.aiter_lines():
                                if not line.strip():
                                    continue

                                try:
                                    data = json.loads(line)
                                except json.JSONDecodeError as exc:
                                    raise OllamaChatError(
                                        "Ollama returned invalid JSON."
                                    ) from exc

                                if "error" in data:
                                    raise OllamaChatError(data["error"])

                                message = data.get("message", {})

                                yield ChatChunk(
                                    content=message.get("content", ""),
                                    thinking=message.get("thinking", ""),
                                    done=data.get("done", False),
                                    finish_reason=(
                                        "stop" if data.get("done") else None
                                    ),
                                    usage={
                                        key: data[key]
                                        for key in (
                                            "prompt_eval_count",
                                            "eval_count",
                                            "total_duration",
                                            "load_duration",
                                        )
                                        if key in data
                                    },
                                    raw=data,
                                )

                                if data.get("done"):
                                    break

                        else:
                            # A response opened through client.stream() must be read
                            # before its JSON body can be decoded.
                            await response.aread()
                            data = response.json()

                            if "error" in data:
                                raise OllamaChatError(data["error"])

                            message = data.get("message", {})

                            yield ChatChunk(
                                content=message.get("content", ""),
                                thinking=message.get("thinking", ""),
                                done=data.get("done", True),
                                finish_reason="stop",
                                usage={
                                    key: data[key]
                                    for key in (
                                        "prompt_eval_count",
                                        "eval_count",
                                        "total_duration",
                                        "load_duration",
                                    )
                                    if key in data
                                },
                                raw=data,
                            )

        except httpx.HTTPError as exc:
            raise OllamaChatError(
                f"Could not communicate with Ollama: {exc}"
            ) from exc
