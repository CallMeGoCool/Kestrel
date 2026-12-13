"""AERIS API — Developer inspection endpoints."""

from fastapi import APIRouter, HTTPException, Query

from app.chat.conversations import get_conversation
from app.chat.summaries import get_summary
from app.memory.service import list_memories, list_memory_sources
from app.memory.retrieval import retrieve_memories


router = APIRouter(
    prefix="/inspect",
    tags=["Inspection"],
)


def _get_existing_conversation(conversation_id: str) -> dict:
    conversation = get_conversation(conversation_id)

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    return conversation


@router.get("/{conversation_id}/summary")
async def inspect_summary(conversation_id: str):
    """Return the active summary and its metadata."""

    _get_existing_conversation(conversation_id)

    summary = get_summary(conversation_id)

    return {
        "conversation_id": conversation_id,
        "summary": summary,
    }


@router.get("/{conversation_id}/memories")
async def inspect_memories(
    conversation_id: str,
    status: str = "active",
):
    """Return memories accessible to this conversation."""

    conversation = _get_existing_conversation(conversation_id)

    memories = list_memories(
        conversation_id=conversation_id,
        project_id=conversation.get("project_id"),
        status=status,
        limit=500,
    )

    results = []

    for memory in memories:
        sources = list_memory_sources(
            memory["id"],
            conversation_id=conversation_id,
            project_id=conversation.get("project_id"),
        )

        results.append({
            **memory,
            "sources": sources,
        })

    return {
        "conversation_id": conversation_id,
        "count": len(results),
        "memories": results,
    }


@router.get("/{conversation_id}/retrieved-memories")
async def inspect_retrieved_memories(
    conversation_id: str,
    query: str = Query(min_length=1),
    token_budget: int = Query(default=1200, ge=1),
    max_memories: int = Query(default=20, ge=1, le=100),
    min_relevance: float = Query(default=0.05, ge=0, le=1),
):
    """Run memory retrieval and expose its scoring information."""

    conversation = _get_existing_conversation(conversation_id)

    memories = retrieve_memories(
        query=query,
        conversation_id=conversation_id,
        project_id=conversation.get("project_id"),
        token_budget=token_budget,
        max_memories=max_memories,
        min_relevance=min_relevance,
    )

    return {
        "conversation_id": conversation_id,
        "query": query,
        "count": len(memories),
        "memories": memories,
    }