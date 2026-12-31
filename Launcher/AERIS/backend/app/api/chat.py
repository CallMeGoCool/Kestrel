"""AERIS API — Chat generation and streaming endpoints."""

import asyncio
import json
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.chat.conversations import get_conversation
from app.chat.engine import stream_chat
from app.models.ollama_chat import OllamaChatProvider
from app.services.chat_activity import chat_activity


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/chat",
    tags=["Chat"],
)

# Ollama provider is stateless, so it can be shared between requests.
provider = OllamaChatProvider()


class AttachmentSelectionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_id: str = Field(min_length=1, max_length=128)
    selected_table_data: str = Field(min_length=1, max_length=8000)


class ChatRequestPayload(BaseModel):
    """Settings supplied by the developer UI."""

    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1)

    think: bool | str | None = False

    options: dict = Field(default_factory=dict)

    keep_alive: str | int | None = "5m"

    web_search: bool = False

    persist_user_message: bool = True

    attachment_ids: list[str] = Field(default_factory=list, max_length=8)
    attachment_selections: list[AttachmentSelectionPayload] = Field(default_factory=list, max_length=8)


def _sse_event(event: str, data: dict) -> str:
    """Serialize a Server-Sent Event."""

    payload = json.dumps(
        data,
        ensure_ascii=False,
        default=str,
    )

    return f"event: {event}\ndata: {payload}\n\n"


@router.post("/{conversation_id}")
async def send_message(
    conversation_id: str,
    payload: ChatRequestPayload,
):
    """Generate a response and stream normalized chat chunks."""

    if not payload.content.strip():
        raise HTTPException(
            status_code=422,
            detail="Message content cannot be empty.",
        )

    conversation = get_conversation(conversation_id)

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    async def event_stream():
        chat_activity.begin()
        try:
            # Send generation settings before generation begins.
            yield _sse_event(
                "meta",
                {
                    "conversation_id": conversation_id,
                    "model": conversation["model"],
                    "assistant_profile_id": conversation[
                        "assistant_profile_id"
                    ],
                    "think": payload.think,
                    "stream": True,
                },
            )

            try:
                async for chunk in stream_chat(
                    conversation_id=conversation_id,
                    user_content=payload.content,
                    provider=provider,
                    options=payload.options,
                    think=payload.think,
                    keep_alive=payload.keep_alive,
                    web_search=payload.web_search,
                    persist_user_message=payload.persist_user_message,
                    attachment_ids=payload.attachment_ids,
                    attachment_selections=[item.model_dump() for item in payload.attachment_selections],
                ):
                    yield _sse_event(
                        "chunk",
                        {
                            "content": chunk.content,
                            "thinking": chunk.thinking,
                            "done": chunk.done,
                            "finish_reason": chunk.finish_reason,
                            "usage": chunk.usage,
                            "raw": chunk.raw,
                        },
                    )

                yield _sse_event(
                    "end",
                    {
                        "conversation_id": conversation_id,
                        "status": "completed",
                    },
                )

            except asyncio.CancelledError:
                raise

            except Exception as exc:
                logger.exception(
                    "Chat generation failed for conversation %s",
                    conversation_id,
                )

                yield _sse_event(
                    "error",
                    {
                        "message": str(exc),
                        "conversation_id": conversation_id,
                    },
                )
        finally:
            chat_activity.end()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )