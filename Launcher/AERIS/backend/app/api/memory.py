"""AERIS API — memory candidate review and maintenance inspection."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.chat.conversations import get_conversation
from app.memory.candidates import (
    list_memory_candidates,
    review_memory_candidate,
)
from app.memory.jobs import (
    get_maintenance_state,
    list_maintenance_jobs,
    retry_failed_maintenance_job,
)
from app.memory.service import delete_memory, list_memory_sources, update_memory


router = APIRouter(
    prefix="/memory",
    tags=["Memory"],
)


class CandidateReviewPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=1000)


class MemoryUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str | None = Field(default=None, max_length=1000)
    category: str | None = Field(default=None, max_length=80)
    importance: float | None = Field(default=None, ge=0, le=1)
    confidence: float | None = Field(default=None, ge=0, le=1)
    status: Literal["active", "archived", "outdated"] | None = None
    expires_at: str | None = Field(default=None, max_length=40)
    metadata: dict | None = None


@router.get("/candidates")
async def get_candidates(
    status: str | None = "pending",
    conversation_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    """List extracted candidates awaiting review or already processed."""

    try:
        candidates = list_memory_candidates(
            status=status,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if conversation_id is not None:
        if get_conversation(conversation_id) is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        candidates = [
            candidate for candidate in candidates
            if candidate.get("source_conversation_id") == conversation_id
        ]

    return {
        "count": len(candidates),
        "candidates": candidates,
    }


@router.post("/candidates/{candidate_id}/review")
async def review_candidate(
    candidate_id: str,
    payload: CandidateReviewPayload,
):
    """Approve or reject a pending memory candidate."""

    try:
        candidate = review_memory_candidate(
            candidate_id,
            payload.action,
            note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if candidate is None:
        raise HTTPException(
            status_code=404,
            detail="Memory candidate not found.",
        )

    return {"candidate": candidate}


@router.get("/jobs")
async def get_jobs(
    conversation_id: str | None = None,
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    """Inspect pending, running and completed maintenance jobs."""

    try:
        jobs = list_maintenance_jobs(
            conversation_id=conversation_id,
            status=status,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {"count": len(jobs), "jobs": jobs}


@router.post("/jobs/{job_id}/retry")
async def retry_job(job_id: str):
    """Requeue a terminally failed maintenance job."""

    job = retry_failed_maintenance_job(job_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Failed maintenance job not found.",
        )
    return {"job": job}


@router.get("/conversations/{conversation_id}/maintenance")
async def inspect_conversation_maintenance(conversation_id: str):
    """Inspect maintenance cursor, last error and recent jobs."""

    conversation = get_conversation(conversation_id)
    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    state = get_maintenance_state(conversation_id)
    jobs = list_maintenance_jobs(
        conversation_id=conversation_id,
        limit=20,
    )
    return {
        "conversation_id": conversation_id,
        "state": state,
        "jobs": jobs,
    }



@router.patch("/{memory_id}")
async def update_memory_record(
    memory_id: str,
    payload: MemoryUpdatePayload,
    conversation_id: str = Query(min_length=1),
):
    """Edit an accessible memory while preserving its scope and provenance."""

    conversation = get_conversation(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="At least one memory field must be updated.")

    try:
        memory = update_memory(
            memory_id,
            updates,
            conversation_id=conversation_id,
            project_id=conversation.get("project_id"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if memory is None:
        raise HTTPException(status_code=404, detail="Memory not found or not accessible.")

    sources = list_memory_sources(
        memory_id,
        conversation_id=conversation_id,
        project_id=conversation.get("project_id"),
    )
    return {"memory": {**memory, "sources": sources}}


@router.delete("/{memory_id}")
async def delete_memory_record(
    memory_id: str,
    conversation_id: str = Query(min_length=1),
):
    """Permanently delete an accessible memory and its provenance records."""

    conversation = get_conversation(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    deleted = delete_memory(
        memory_id,
        conversation_id=conversation_id,
        project_id=conversation.get("project_id"),
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory not found or not accessible.")

    return {"deleted": True, "memory_id": memory_id}
