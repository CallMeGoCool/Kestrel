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


router = APIRouter(
    prefix="/memory",
    tags=["Memory"],
)


class CandidateReviewPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=1000)


@router.get("/candidates")
async def get_candidates(
    status: str | None = "pending",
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
