
"""AERIS API - Conversation endpoints."""

import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.chat.conversations import (
    create_conversation,
    delete_conversation,
    get_conversation,
    get_messages,
    edit_user_message,
    delete_user_turn,
    prepare_assistant_retry,
    list_conversations,
    search_conversations,
    rename_conversation,
    set_conversation_pinned,
    update_conversation,
)
from app.chat.profiles import get_profile
from app.memory.jobs import enqueue_conversation_maintenance
from app.project_summaries import clear_project_summaries
from app.projects import list_project_conversations


router = APIRouter(
    prefix="/conversations",
    tags=["Conversations"],
)


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=200)
    model: str | None = None
    assistant_profile_id: str | None = None
    project_id: str | None = None


class ConversationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str | None = None
    assistant_profile_id: str | None = None
    project_id: str | None = None


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ConversationPin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_pinned: bool


class MessageEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=30000)



class ConversationResponse(BaseModel):
    id: str
    title: str
    title_status: str
    assistant_profile_id: str | None
    project_id: str | None
    model: str | None
    is_pinned: bool
    metadata: dict[str, Any]
    created_at: str
    updated_at: str
    last_message_preview: str | None = None


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    parts: list[Any]
    metadata: dict[str, Any]
    created_at: str


@router.post("", response_model=ConversationResponse, status_code=201)
def create_new_conversation(payload: ConversationCreate):
    """Create a new conversation."""

    if payload.assistant_profile_id is not None:
        if get_profile(payload.assistant_profile_id) is None:
            raise HTTPException(
                status_code=404,
                detail="Assistant profile not found.",
            )

    try:
        return create_conversation(**payload.model_dump())

    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=400,
            detail="Could not create conversation with the supplied settings.",
        ) from exc


@router.get("", response_model=list[ConversationResponse])
def get_conversations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    """List recent conversations."""
    return list_conversations(limit=limit, offset=offset)

@router.get("/search")
def search_conversation_history(
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=30, ge=1, le=100),
):
    """Search local conversation titles and message contents."""
    return search_conversations(q, limit=limit)



@router.get("/{conversation_id}", response_model=ConversationResponse)
def get_one_conversation(conversation_id: str):
    """Retrieve one conversation."""

    conversation = get_conversation(conversation_id)

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    return conversation


@router.patch("/{conversation_id}", response_model=ConversationResponse)
def update_one_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
):
    """Update model and/or assistant independently."""

    previous = get_conversation(conversation_id)
    if previous is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    changes = payload.model_dump(exclude_unset=True)

    if not changes:
        raise HTTPException(
            status_code=422,
            detail="At least one field must be supplied.",
        )

    if (
        "assistant_profile_id" in changes
        and changes["assistant_profile_id"] is not None
        and get_profile(changes["assistant_profile_id"]) is None
    ):
        raise HTTPException(
            status_code=404,
            detail="Assistant profile not found.",
        )

    try:
        conversation = update_conversation(
            conversation_id,
            model=changes.get("model"),
            assistant_profile_id=changes.get("assistant_profile_id"),
            update_model="model" in changes,
            update_assistant="assistant_profile_id" in changes,
            project_id=changes.get("project_id"),
            update_project="project_id" in changes,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=404 if str(exc) == "Project not found." else 422,
            detail=str(exc),
        ) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=400,
            detail="Could not update conversation settings.",
        ) from exc

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    old_project_id = previous.get("project_id")
    new_project_id = conversation.get("project_id")
    if old_project_id != new_project_id:
        for project_id, preferred in (
            (old_project_id, None),
            (new_project_id, conversation),
        ):
            if not project_id:
                continue
            members = list_project_conversations(project_id)
            candidates = ([preferred] if preferred and preferred.get("project_id") == project_id else []) + members
            queued = False
            for member in candidates:
                member_model = member.get("model")
                if not member_model:
                    continue
                try:
                    enqueue_conversation_maintenance(member["id"], member_model, priority=5)
                    queued = True
                    break
                except Exception:
                    continue
            if not queued:
                clear_project_summaries(project_id)

    return conversation


@router.patch("/{conversation_id}/pin", response_model=ConversationResponse)
def pin_one_conversation(conversation_id: str, payload: ConversationPin):
    """Pin or unpin a conversation in the workspace list."""
    updated = set_conversation_pinned(conversation_id, payload.is_pinned)
    if updated is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return updated


@router.patch(
    "/{conversation_id}/title",
    response_model=ConversationResponse,
)
def rename_one_conversation(
    conversation_id: str,
    payload: ConversationRename,
):
    """Manually rename a conversation."""

    renamed = rename_conversation(
        conversation_id,
        payload.title,
    )

    if not renamed:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    return get_conversation(conversation_id)


@router.get(
    "/{conversation_id}/messages",
    response_model=list[MessageResponse],
)
def get_conversation_messages(conversation_id: str):
    """Retrieve messages belonging to a conversation."""

    if get_conversation(conversation_id) is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    return get_messages(conversation_id)


@router.patch("/{conversation_id}/messages/{message_id}", response_model=MessageResponse)
def edit_conversation_message(conversation_id: str, message_id: str, payload: MessageEdit):
    """Edit a user message and discard later turns as a new conversation branch."""
    if get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    try:
        return edit_user_message(conversation_id, message_id, payload.content)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/{conversation_id}/messages/{message_id}", status_code=204)
def delete_conversation_message(conversation_id: str, message_id: str):
    """Delete one user message and its assistant response."""
    if get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    try:
        deleted = delete_user_turn(conversation_id, message_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Message not found.")
    return None


@router.post("/{conversation_id}/messages/{message_id}/retry")
def prepare_conversation_message_retry(conversation_id: str, message_id: str):
    """Keep the original user prompt and remove its assistant response and later branch."""
    if get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    try:
        user_message = prepare_assistant_retry(conversation_id, message_id)
        return {"user_message": user_message}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/{conversation_id}", status_code=204)
def remove_conversation(conversation_id: str):
    """Permanently delete a conversation."""

    previous = get_conversation(conversation_id)
    deleted = delete_conversation(conversation_id)

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    project_id = previous.get("project_id") if previous else None
    if project_id:
        members = list_project_conversations(project_id)
        queued = False
        for member in members:
            if not member.get("model"):
                continue
            try:
                enqueue_conversation_maintenance(member["id"], member["model"], priority=5)
                queued = True
                break
            except Exception:
                continue
        if not queued:
            clear_project_summaries(project_id)

    return None
