"""AERIS API — local web search service."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.services.web_search import SearchServiceError, provider_status, search
from app.services.web_reader import WebReaderError, read_webpage

router = APIRouter(prefix="/search", tags=["Search"])


class ReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=8, max_length=2048)
    char_limit: int = Field(default=12000, ge=500, le=30000)


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=2000)
    max_results: int = Field(default=8, ge=1, le=20)
    intent: Literal["web", "academic", "code"] = "web"
    provider: str | None = Field(default=None, max_length=40)


async def _run_search(query: str, max_results: int, intent: str, provider: str | None):
    try:
        return await search(
            query,
            max_results=max_results,
            intent=intent,
            provider=provider,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SearchServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/read")
async def read_page(payload: ReadRequest):
    """Retrieve bounded readable text from a public webpage."""
    try:
        # The reader performs blocking network I/O off the event loop.
        import asyncio
        return await asyncio.to_thread(
            read_webpage,
            payload.url,
            char_limit=payload.char_limit,
        )
    except WebReaderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/providers")
async def search_provider_status():
    """Return configured provider names and readiness, never credential values."""
    return provider_status()


@router.get("")
async def search_get(
    q: str = Query(min_length=1, max_length=2000),
    max_results: int = Query(default=8, ge=1, le=20),
    intent: Literal["web", "academic", "code"] = "web",
    provider: str | None = Query(default=None, max_length=40),
):
    """Search using query parameters; useful for simple local integrations."""
    return await _run_search(q, max_results, intent, provider)


@router.post("")
async def search_post(payload: SearchRequest):
    """Search using a validated JSON request."""
    return await _run_search(
        payload.query,
        payload.max_results,
        payload.intent,
        payload.provider,
    )
