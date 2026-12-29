"""Workspace capability permissions persisted in the local settings store."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.database import get_setting, set_setting

router = APIRouter(prefix="/capabilities", tags=["Capabilities"])

CATALOG = {
    "file_creation": {
        "name": "File Creation",
        "description": (
            "Allow AERIS to create downloadable documents using its deterministic "
            "document renderer. Rendering support is delivered in Phase 6."
        ),
        "default_enabled": False,
    },
}


class CapabilityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


def is_capability_enabled(capability_id: str) -> bool:
    if capability_id not in CATALOG:
        return False
    return _read_enabled()[capability_id]


def require_capability(capability_id: str) -> None:
    """Raise at the backend boundary when a requested capability is not enabled."""
    if capability_id not in CATALOG:
        raise HTTPException(status_code=404, detail="Capability not found.")
    if not is_capability_enabled(capability_id):
        raise HTTPException(
            status_code=403,
            detail=f"{CATALOG[capability_id]['name']} is disabled. Enable it in Settings → Capabilities.",
        )


def _read_enabled() -> dict[str, bool]:
    stored = get_setting("aeris.capabilities.enabled", {})
    stored = stored if isinstance(stored, dict) else {}
    return {
        key: bool(stored.get(key, item["default_enabled"]))
        for key, item in CATALOG.items()
    }


@router.get("")
def list_capabilities():
    enabled = _read_enabled()
    return [
        {"id": key, **item, "enabled": enabled[key]}
        for key, item in CATALOG.items()
    ]


@router.put("/{capability_id}/activation")
def update_capability(capability_id: str, payload: CapabilityUpdate):
    if capability_id not in CATALOG:
        raise HTTPException(status_code=404, detail="Capability not found.")
    enabled = _read_enabled()
    enabled[capability_id] = payload.enabled
    set_setting("aeris.capabilities.enabled", enabled)
    return {"id": capability_id, **CATALOG[capability_id], "enabled": payload.enabled}
