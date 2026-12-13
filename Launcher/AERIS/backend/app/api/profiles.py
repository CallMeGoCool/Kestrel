
"""AERIS API — Assistant profile endpoints."""

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.chat.profiles import (
    create_profile,
    delete_profile,
    get_profile,
    list_profiles,
    set_default_profile,
    update_profile,
)


router = APIRouter(
    prefix="/profiles",
    tags=["Assistant Profiles"],
)


class ProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    system_prompt: str = ""
    settings: dict[str, Any] = Field(default_factory=dict)
    is_default: bool = False


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    system_prompt: str | None = None
    settings: dict[str, Any] | None = None


class ProfileResponse(BaseModel):
    id: str
    name: str
    description: str
    system_prompt: str
    settings: dict[str, Any]
    is_default: bool
    created_at: str
    updated_at: str


@router.get("", response_model=list[ProfileResponse])
def get_profiles():
    """List all assistant profiles."""
    return list_profiles()


@router.post("", response_model=ProfileResponse, status_code=201)
def create_assistant_profile(payload: ProfileCreate):
    """Create a new assistant profile."""
    try:
        return create_profile(**payload.model_dump())

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc


@router.get("/{profile_id}", response_model=ProfileResponse)
def get_assistant_profile(profile_id: str):
    """Retrieve one assistant profile."""
    profile = get_profile(profile_id)

    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="Assistant profile not found.",
        )

    return profile


@router.patch("/{profile_id}", response_model=ProfileResponse)
def update_assistant_profile(
    profile_id: str,
    payload: ProfileUpdate,
):
    """Update selected fields of an assistant profile."""
    changes = payload.model_dump(exclude_unset=True)

    if any(value is None for value in changes.values()):
        raise HTTPException(
            status_code=422,
            detail="Profile fields cannot be null.",
        )

    try:
        profile = update_profile(profile_id, changes)

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="Assistant profile not found.",
        )

    return profile


@router.post(
    "/{profile_id}/default",
    response_model=ProfileResponse,
)
def make_default_profile(profile_id: str):
    """Set an assistant profile as the default."""
    profile = set_default_profile(profile_id)

    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="Assistant profile not found.",
        )

    return profile


@router.delete("/{profile_id}", status_code=204)
def remove_assistant_profile(profile_id: str):
    """Delete an assistant profile."""
    deleted = delete_profile(profile_id)

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Assistant profile not found.",
        )

    return None
