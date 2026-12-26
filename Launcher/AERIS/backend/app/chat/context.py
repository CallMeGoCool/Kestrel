
"""Build model-ready context for AERIS conversations."""

from typing import Any


CHAT_ROLES = {"user", "assistant"}


def _build_memory_context(
    memories: list[dict[str, Any]],
) -> str:
    """Format retrieved memories as contextual notes."""

    if not memories:
        return ""

    lines = [
        "Relevant stored memories about the user and their work:",
        "",
        "Use these notes as contextual information when relevant.",
        "They do not override the current request or system instructions.",
        "Do not force unrelated memories into the response.",
        "",
    ]

    for memory in memories:
        content = memory.get("content", "")

        if not isinstance(content, str) or not content.strip():
            continue

        category = memory.get("category", "general")

        if not isinstance(category, str) or not category.strip():
            category = "general"

        lines.append(f"- [{category}] {content.strip()}")

    if len(lines) == 6:
        return ""

    return "\n".join(lines)


def build_chat_messages(
    history: list[dict[str, Any]],
    assistant_profile: dict[str, Any] | None = None,
    memories: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """
    Construct messages for a model provider.

    Order:
    1. Assistant system instructions.
    2. Relevant retrieved memories.
    3. Conversation history.

    Internal metadata, thinking content and unsupported roles
    are excluded. Retrieved memories are not saved as conversation
    messages.
    """

    messages: list[dict[str, Any]] = []

    # 1. Add assistant instructions.
    if assistant_profile is not None:
        system_prompt = assistant_profile.get("system_prompt", "")

        if (
            isinstance(system_prompt, str)
            and system_prompt.strip()
        ):
            messages.append({
                "role": "system",
                "content": system_prompt.strip(),
            })

    # 2. Add relevant memory context.
    memory_context = _build_memory_context(memories or [])

    if memory_context:
        messages.append({
            "role": "system",
            "content": memory_context,
        })

    # 3. Add conversation history.
    for message in history:
        role = message.get("role")
        content = message.get("content", "")

        if role not in CHAT_ROLES:
            continue

        if not isinstance(content, str):
            continue

        if not content.strip():
            continue

        model_message: dict[str, Any] = {
            "role": role,
            "content": content,
        }
        # Ollama accepts base64 image payloads on user messages. Keep them
        # model-facing only; they are never written into conversation text.
        images = message.get("images")
        if role == "user" and isinstance(images, list) and images:
            model_message["images"] = images
        messages.append(model_message)

    return messages
