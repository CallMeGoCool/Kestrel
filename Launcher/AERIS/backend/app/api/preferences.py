"""Workspace-level preferences persisted in AERIS SQLite settings."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.database import get_setting, set_setting\nfrom app.chat.profiles import get_default_profile, get_profile

router = APIRouter(prefix="/preferences", tags=["Workspace preferences"])

DEFAULTS: dict[str, Any] = {
    "model": None,
    "assistant_profile_id": None,
    "thinking": False,
    "context_by_model": {},
}

class PreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str | None = None
    assistant_profile_id: str | None = None
    thinking: bool | None = None
    context_by_model: dict[str, int] | None = None

@router.get("")
def read_preferences():
    stored = get_setting("aeris.workspace.preferences", {})
    result = {**DEFAULTS, **(stored if isinstance(stored, dict) else {})}

    # The workspace remembers the last assistant explicitly selected. If
    # that preference is absent or its profile was deleted, fall back to
    # the profile marked as the default assistant.
    preferred_profile_id = result.get("assistant_profile_id")
    if not preferred_profile_id or get_profile(preferred_profile_id) is None:
        default_profile = get_default_profile()
        result["assistant_profile_id"] = (
            default_profile["id"] if default_profile else None
        )

    contexts = result.get("context_by_model")
    if not isinstance(contexts, dict):
        result["context_by_model"] = {}
    else:
        result["context_by_model"] = {
            str(name): int(value)
            for name, value in contexts.items()
            if isinstance(name, str) and isinstance(value, int)
            and not isinstance(value, bool) and 512 <= value <= 1048576
        }
    return result

@router.patch("")
def update_preferences(payload: PreferencesUpdate):
    current = read_preferences()
    changes = payload.model_dump(exclude_unset=True)
    if "context_by_model" in changes:
        supplied = changes["context_by_model"] or {}
        if any(
            not name.strip() or isinstance(value, bool)
            or not isinstance(value, int) or not 512 <= value <= 1048576
            for name, value in supplied.items()
        ):
            from fastapi import HTTPException
            raise HTTPException(status_code=422, detail="Context lengths must be integers between 512 and 1048576.")
        current["context_by_model"] = {**current["context_by_model"], **supplied}
    for key, value in changes.items():
        if key != "context_by_model":
            current[key] = value
    set_setting("aeris.workspace.preferences", current)
    return current
