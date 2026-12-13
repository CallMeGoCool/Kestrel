"""Budget and select conversation context for AERIS."""

from math import ceil
from typing import Any

from app.chat.context import build_chat_messages


class ContextBudgetError(ValueError):
    """Raised when mandatory context cannot fit the available budget."""


def estimate_tokens(
    messages: list[dict[str, Any]],
    characters_per_token: int = 4,
) -> int:
    """
    Estimate message tokens using a lightweight character-based heuristic.

    This is an approximation, not the model's exact tokenizer.
    Four characters per token is the initial default.
    """

    if (
        not isinstance(characters_per_token, int)
        or isinstance(characters_per_token, bool)
        or characters_per_token < 1
    ):
        raise ValueError("characters_per_token must be a positive integer.")

    total = 0

    for message in messages:
        content = message.get("content", "")

        if not isinstance(content, str):
            continue

        if not content:
            continue

        total += ceil(len(content) / characters_per_token)
        total += 4  # Approximate per-message formatting overhead.

    return total


def calculate_input_budget(
    context_length: int,
    output_reserve: int = 1024,
    safety_margin: int = 256,
) -> int:
    """Calculate the tokens available for input messages."""

    values = {
        "context_length": context_length,
        "output_reserve": output_reserve,
        "safety_margin": safety_margin,
    }

    for name, value in values.items():
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
        ):
            raise ValueError(f"{name} must be an integer.")

    if context_length < 1:
        raise ValueError("context_length must be positive.")

    if output_reserve < 1:
        raise ValueError("output_reserve must be positive.")

    if safety_margin < 0:
        raise ValueError("safety_margin cannot be negative.")

    budget = context_length - output_reserve - safety_margin

    if budget < 1:
        raise ValueError("No input budget remains after reservations.")

    return budget


def _clean_history(
    history: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep only supported, non-empty conversation messages."""

    cleaned = []

    for message in history:
        if not isinstance(message, dict):
            continue

        role = message.get("role")
        content = message.get("content", "")

        if role not in {"user", "assistant"}:
            continue

        if not isinstance(content, str) or not content.strip():
            continue

        cleaned.append(message)

    return cleaned


def _history_after_summary(
    history: list[dict[str, Any]],
    summary: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Exclude messages already represented by the working summary."""

    if summary is None:
        return history

    checkpoint_id = summary.get("through_message_id")

    if not checkpoint_id:
        return history

    checkpoint_index = None

    for index, message in enumerate(history):
        if message.get("id") == checkpoint_id:
            checkpoint_index = index
            break

    if checkpoint_index is None:
        raise ValueError(
            "Summary checkpoint was not found in conversation history."
        )

    return history[checkpoint_index + 1:]


def _build_summary_message(
    summary: dict[str, Any] | None,
) -> dict[str, str] | None:
    """Format a working summary as historical context."""

    if summary is None:
        return None

    content = summary.get("content", "")

    if not isinstance(content, str) or not content.strip():
        return None

    return {
        "role": "system",
        "content": (
            "Historical conversation summary:\n\n"
            f"{content.strip()}\n\n"
            "This is a compressed summary of earlier conversation messages. "
            "Use it as historical context, but prioritize the user's "
            "current instructions and newer conversation messages."
        ),
    }


def _build_memory_message(
    memories: list[dict[str, Any]],
) -> dict[str, str] | None:
    """Format selected memories using the existing context formatter."""

    if not memories:
        return None

    messages = build_chat_messages(
        history=[],
        memories=memories,
    )

    return messages[0] if messages else None


def build_context_messages(
    history: list[dict[str, Any]],
    context_length: int,
    assistant_profile: dict[str, Any] | None = None,
    summary: dict[str, Any] | None = None,
    memories: list[dict[str, Any]] | None = None,
    output_reserve: int = 1024,
    safety_margin: int = 256,
    characters_per_token: int = 4,
) -> list[dict[str, str]]:
    """
    Build a model-ready context that fits the available input budget.

    Priority:
    1. Assistant instructions.
    2. Latest user message.
    3. Recent conversation messages.
    4. Working summary.
    5. Retrieved memories.

    Original conversation messages are never modified or deleted.
    """

    if not isinstance(history, list):
        raise ValueError("history must be a list.")

    if memories is not None and not isinstance(memories, list):
        raise ValueError("memories must be a list.")

    budget = calculate_input_budget(
        context_length=context_length,
        output_reserve=output_reserve,
        safety_margin=safety_margin,
    )

    profile_messages = build_chat_messages(
        history=[],
        assistant_profile=assistant_profile,
    )

    history_after_summary = _history_after_summary(
        history,
        summary,
    )

    available_history = _clean_history(history_after_summary)

    # The latest user message is mandatory.
    latest_user_index = None

    for index in range(len(available_history) - 1, -1, -1):
        if available_history[index]["role"] == "user":
            latest_user_index = index
            break

    if latest_user_index is None:
        raise ContextBudgetError(
            "No current user message is available in the conversation."
        )

    latest_user = available_history[latest_user_index]

    selected_history = [latest_user]

    selected_tokens = estimate_tokens(
        profile_messages + selected_history,
        characters_per_token,
    )

    if selected_tokens > budget:
        raise ContextBudgetError(
            "Assistant instructions and the latest user message "
            "exceed the available input budget."
        )

    # Preserve any messages after the latest user message, if present.
    # This is unusual during normal generation, but supports general use.
    for message in available_history[latest_user_index + 1:]:
        candidate = selected_history + [message]

        candidate_tokens = estimate_tokens(
            profile_messages + candidate,
            characters_per_token,
        )

        if candidate_tokens > budget:
            break

        selected_history = candidate

    # Add older messages, starting with the most recent.
    older_messages = available_history[:latest_user_index]

    for message in reversed(older_messages):
        candidate = [message] + selected_history

        candidate_tokens = estimate_tokens(
            profile_messages + candidate,
            characters_per_token,
        )

        if candidate_tokens > budget:
            break

        selected_history = candidate

    selected_messages = list(profile_messages)

    # Add the summary if it fits.
    summary_message = _build_summary_message(summary)

    if summary_message is not None:
        candidate = selected_messages + [summary_message] + selected_history

        if (
            estimate_tokens(candidate, characters_per_token)
            <= budget
        ):
            selected_messages.append(summary_message)

    # Add retrieved memories in their existing relevance order.
    selected_memories = []

    for memory in memories or []:
        if not isinstance(memory, dict):
            continue

        candidate_memories = selected_memories + [memory]
        memory_message = _build_memory_message(candidate_memories)

        if memory_message is None:
            continue

        candidate = (
            selected_messages
            + [memory_message]
            + selected_history
        )

        if (
            estimate_tokens(candidate, characters_per_token)
            <= budget
        ):
            selected_memories = candidate_memories

    memory_message = _build_memory_message(selected_memories)

    if memory_message is not None:
        selected_messages.append(memory_message)

    # Append conversation history last, in chronological order.
    selected_messages.extend(
        build_chat_messages(history=selected_history)
    )

    final_tokens = estimate_tokens(
        selected_messages,
        characters_per_token,
    )

    if final_tokens > budget:
        raise ContextBudgetError(
            "Context selection exceeded its calculated input budget."
        )

    return selected_messages