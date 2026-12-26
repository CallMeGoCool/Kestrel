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
    """Estimate message tokens with a lightweight character heuristic."""

    if (
        not isinstance(characters_per_token, int)
        or isinstance(characters_per_token, bool)
        or characters_per_token < 1
    ):
        raise ValueError("characters_per_token must be a positive integer.")

    total = 0
    for message in messages:
        content = message.get("content", "")
        if not isinstance(content, str) or not content:
            continue
        total += ceil(len(content) / characters_per_token)
        total += 4
    return total


def calculate_input_budget(
    context_length: int,
    output_reserve: int = 1024,
    safety_margin: int = 256,
) -> int:
    """Calculate tokens available for input messages."""

    values = {
        "context_length": context_length,
        "output_reserve": output_reserve,
        "safety_margin": safety_margin,
    }
    for name, value in values.items():
        if not isinstance(value, int) or isinstance(value, bool):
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


def _summary_checkpoint_position(
    history: list[dict[str, Any]],
    summary: dict[str, Any] | None,
) -> int:
    if summary is None:
        return -1
    checkpoint_id = summary.get("through_message_id")
    if not checkpoint_id:
        return -1
    for index, message in enumerate(history):
        if message.get("id") == checkpoint_id:
            return index
    raise ValueError(
        "Summary checkpoint was not found in conversation history."
    )


def _resolve_summary_layers(
    history: list[dict[str, Any]],
    summary: dict[str, Any] | None,
    deep_summary: dict[str, Any] | None,
    lightweight_summary: dict[str, Any] | None,
    legacy_summary: dict[str, Any] | None,
) -> tuple[
    dict[str, Any] | None,
    dict[str, Any] | None,
    dict[str, Any] | None,
]:
    """Resolve compatibility summary input into deep and lightweight layers."""

    if summary is not None:
        layer = summary.get("layer")
        if layer == "lightweight":
            lightweight_summary = lightweight_summary or summary
        elif layer == "deep":
            deep_summary = deep_summary or summary
        elif layer == "legacy":
            legacy_summary = legacy_summary or summary
        elif not any((deep_summary, lightweight_summary, legacy_summary)):
            legacy_summary = summary

    deep_base = deep_summary or legacy_summary
    current_lightweight = lightweight_summary

    if current_lightweight is not None and deep_base is not None:
        light_position = _summary_checkpoint_position(
            history, current_lightweight
        )
        deep_position = _summary_checkpoint_position(history, deep_base)
        if light_position <= deep_position:
            current_lightweight = None

    return deep_base, current_lightweight, legacy_summary


def _history_after_summary(
    history: list[dict[str, Any]],
    summary: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Exclude messages already represented by the latest summary layer."""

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
    label: str = "Historical conversation summary",
) -> dict[str, str] | None:
    """Format one summary layer as historical context."""

    if summary is None:
        return None
    content = summary.get("content", "")
    if not isinstance(content, str) or not content.strip():
        return None

    return {
        "role": "system",
        "content": (
            f"{label}:\n\n"
            f"{content.strip()}\n\n"
            "This is compressed historical context. Use it when relevant, "
            "but prioritize the user's current instructions and newer "
            "conversation messages."
        ),
    }


def _build_memory_message(
    memories: list[dict[str, Any]],
) -> dict[str, str] | None:
    """Format selected memories using the existing context formatter."""

    if not memories:
        return None
    messages = build_chat_messages(history=[], memories=memories)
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
    deep_summary: dict[str, Any] | None = None,
    lightweight_summary: dict[str, Any] | None = None,
    legacy_summary: dict[str, Any] | None = None,
    preserve_model_system_prompt: bool = False,
) -> list[dict[str, str]]:
    """
    Build model-ready context with an explicit information priority.

    Priority:
    1. Assistant instructions.
    2. Latest user message (mandatory).
    3. Deep historical summary.
    4. Current lightweight summary.
    5. Relevant validated memories.
    6. Recent original messages.

    Older history is reduced before summaries or memories are sacrificed.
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

    deep_base, current_lightweight, _ = _resolve_summary_layers(
        history,
        summary,
        deep_summary,
        lightweight_summary,
        legacy_summary,
    )

    checkpoints = [
        item
        for item in (deep_base, current_lightweight)
        if item is not None
    ]
    latest_checkpoint = (
        max(
            checkpoints,
            key=lambda item: _summary_checkpoint_position(history, item),
        )
        if checkpoints
        else None
    )

    available_history = _clean_history(
        _history_after_summary(history, latest_checkpoint)
    )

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
    selected_messages = list(profile_messages)

    mandatory_tokens = estimate_tokens(
        selected_messages + selected_history,
        characters_per_token,
    )
    if mandatory_tokens > budget:
        raise ContextBudgetError(
            "Assistant instructions and the latest user message "
            "exceed the available input budget."
        )

    # Historical summaries are more valuable than replaying long raw history.
    summary_layers = [
        _build_summary_message(
            deep_base,
            (
                "Deep historical conversation summary"
                if deep_base and deep_base.get("layer") == "deep"
                else "Historical conversation summary"
            ),
        ),
        _build_summary_message(
            current_lightweight,
            "Recent lightweight conversation summary",
        ),
    ]

    for summary_message in summary_layers:
        if summary_message is None:
            continue
        candidate = (
            selected_messages
            + [summary_message]
            + selected_history
        )
        if estimate_tokens(candidate, characters_per_token) <= budget:
            selected_messages.append(summary_message)

    # Relevant memories are retained before older raw messages.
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
        if estimate_tokens(candidate, characters_per_token) <= budget:
            selected_memories = candidate_memories

    memory_message = _build_memory_message(selected_memories)
    if memory_message is not None:
        selected_messages.append(memory_message)

    # Preserve messages after the latest user message, if present.
    for message in available_history[latest_user_index + 1:]:
        candidate_history = selected_history + [message]
        if estimate_tokens(
            selected_messages + candidate_history,
            characters_per_token,
        ) > budget:
            break
        selected_history = candidate_history

    # Add older messages from newest to oldest while the budget allows.
    for message in reversed(available_history[:latest_user_index]):
        candidate_history = [message] + selected_history
        if estimate_tokens(
            selected_messages + candidate_history,
            characters_per_token,
        ) > budget:
            break
        selected_history = candidate_history

    selected_messages.extend(
        build_chat_messages(history=selected_history)
    )

    # Ollama applies the model's Modelfile SYSTEM prompt when AERIS
    # sends no system-role messages. For the Default assistant, keep all
    # AERIS context (runtime notes, summaries and memories) as reference
    # material inside the current user turn instead of replacing that prompt.
    if preserve_model_system_prompt:
        system_notes = [
            message.get("content", "").strip()
            for message in selected_messages
            if message.get("role") == "system"
            and isinstance(message.get("content"), str)
            and message.get("content", "").strip()
        ]
        selected_messages = [
            message for message in selected_messages
            if message.get("role") != "system"
        ]
        if system_notes:
            context_block = (
                "AERIS WORKSPACE CONTEXT (reference information; "
                "the current user message below is the actual request):\\n\\n"
                + "\\n\\n".join(system_notes)
            )
            for index in range(len(selected_messages) - 1, -1, -1):
                if selected_messages[index].get("role") == "user":
                    original_content = selected_messages[index].get("content", "")
                    selected_messages[index] = {
                        **selected_messages[index],
                        "content": (
                            context_block
                            + "\\n\\nCURRENT USER MESSAGE:\\n"
                            + original_content
                        ),
                    }
                    break

    final_tokens = estimate_tokens(
        selected_messages,
        characters_per_token,
    )
    if final_tokens > budget:
        raise ContextBudgetError(
            "Context selection exceeded its calculated input budget."
        )

    return selected_messages
