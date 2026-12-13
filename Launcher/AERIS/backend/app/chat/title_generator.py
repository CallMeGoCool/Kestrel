
"""AERIS — Automatic Conversation Title Generator.

Generates concise conversation titles using the conversation's
selected Ollama model.

This module does not handle chat streaming or message creation.
"""

import re

from app.chat.conversations import generate_conversation_title
from app.models.base import ChatRequest
from app.models.ollama_chat import (
    OllamaChatError,
    OllamaChatProvider,
)


TITLE_SYSTEM_PROMPT = """
You are a conversation title generator.

Your task is to create a short, meaningful title based on a
conversation's first user message and first assistant response.

Rules:
- Produce a title of approximately 3–7 words.
- Prefer English and Latin characters.
- Romanized Hindi, Tamil, Malayalam and other languages are allowed.
- Never switch to native Indian scripts unless explicitly requested
  in the conversation.
- Preserve the meaning of mixed-language conversations.
- Avoid generic titles such as "General Discussion".
- Do not add explanations, introductions or quotation marks.
- Return only the title.
"""


def clean_title(raw_title: str) -> str:
    """Clean and validate a generated title."""

    if not isinstance(raw_title, str):
        return ""

    title = raw_title.strip()

    # Remove common surrounding quotation marks.
    title = title.strip("\"'`“”‘’")

    # Remove accidental Markdown heading markers.
    title = re.sub(r"^#+\s*", "", title)

    # Collapse repeated whitespace.
    title = re.sub(r"\s+", " ", title).strip()

    # Remove trailing punctuation.
    title = title.rstrip(" .,:;!?-")

    # Keep titles reasonably short.
    if len(title) > 80:
        title = title[:80].rsplit(" ", 1)[0].rstrip(" .,:;!?-")

    return title


async def generate_title(
    conversation_id: str,
    model: str,
    user_message: str,
    assistant_response: str,
    db_path=None,
    provider=None,
) -> str | None:
    """
    Generate and save a conversation title.

    Returns:
        The generated title if successfully saved.
        None if generation fails or the title is no longer pending.
    """

    if not conversation_id:
        raise ValueError("Conversation ID cannot be empty.")

    if not model or not model.strip():
        raise ValueError("Model name cannot be empty.")

    if not user_message.strip():
        return None

    if not assistant_response.strip():
        return None

    provider = provider or OllamaChatProvider()

    request = ChatRequest(
        model=model.strip(),
        messages=[
            {
                "role": "system",
                "content": TITLE_SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": (
                    "Create a title for this conversation.\n\n"
                    f"User message:\n{user_message}\n\n"
                    f"Assistant response:\n{assistant_response}"
                ),
            },
        ],
        options={
            "temperature": 0.2,
            "num_predict": 40,
        },
        stream=False,
    )

    try:
        chunks = []

        async for chunk in provider.chat(request):
            if chunk.content:
                chunks.append(chunk.content)

        raw_title = "".join(chunks)
        title = clean_title(raw_title)

        if not title:
            return None

        saved = generate_conversation_title(
            conversation_id,
            title,
            path=db_path,
        )

        return title if saved else None

    except OllamaChatError:
        # Title generation should never break normal chat.
        return None
