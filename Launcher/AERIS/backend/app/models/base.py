
"""Base interfaces and data structures for AERIS model providers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncIterator


@dataclass
class ChatRequest:
    model: str
    messages: list[dict[str, Any]]
    options: dict[str, Any] = field(default_factory=dict)
    stream: bool = True
    think: bool | str | None = None
    keep_alive: str | int | None = None
    context_length: int | None = None


@dataclass
class ChatChunk:
    """Normalized response chunk from a model provider."""

    content: str = ""
    thinking: str = ""
    done: bool = False
    finish_reason: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


class ModelProvider(ABC):
    """Common interface for all AERIS inference providers."""
    async def get_context_length(
        self,
        model: str,
    ) -> int | None:
        """
        Return the model's supported context length.

        Providers that cannot determine this can return None.
        """

        return None

    @abstractmethod
    async def chat(
        self,
        request: ChatRequest,
    ) -> AsyncIterator[ChatChunk]:
        """Generate a response, optionally streaming chunks."""
        raise NotImplementedError

    @abstractmethod
    async def check_connection(self) -> bool:
        """Check whether the provider is reachable."""
        raise NotImplementedError
    
    
