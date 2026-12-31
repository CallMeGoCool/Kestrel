"""AERIS capability registry and persisted workspace toggles."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.database import get_setting, set_setting

router = APIRouter(prefix="/tools", tags=["Tools"])

CATALOG = {
    "web_search": {
        "name": "Web Search",
        "description": "Search the public web from the chat composer.",
        "mode": "quick_toggle",
        "implemented": True,
    },
    "image_studio": {
        "name": "Image Studio",
        "description": "Allow AERIS to access the ComfyUI-backed image-generation subsystem.",
        "mode": "managed_tool",
        "implemented": True,
    },
}


class ToolActivation(BaseModel):
    enabled: bool


def _read_enabled() -> dict:
    stored = get_setting("aeris.tools.enabled", {"web_search": False, "comfyui": False})
    if not isinstance(stored, dict):
        stored = {}
    image_studio = stored.get("image_studio", stored.get("comfyui", False))
    return {
        "web_search": bool(stored.get("web_search", False)),
        "image_studio": bool(image_studio),
    }


@router.get("")
def list_tools():
    enabled = _read_enabled()
    return [
        { "id": key, **value, "enabled": enabled[key] }
        for key, value in CATALOG.items()
    ]


@router.put("/{tool_id}/activation")
def update_tool_activation(tool_id: str, payload: ToolActivation):
    if tool_id not in CATALOG:
        raise HTTPException(status_code=404, detail="Tool not found.")
    if payload.enabled and not CATALOG[tool_id]["implemented"]:
        raise HTTPException(status_code=409, detail="This integration is not available yet.")
    enabled = _read_enabled()
    enabled[tool_id] = payload.enabled
    # Persist only the public, user-facing keys. The legacy ComfyUI key is
    # intentionally retired so there is only one Image Studio master switch.
    set_setting("aeris.tools.enabled", enabled)
    return { "id": tool_id, **CATALOG[tool_id], "enabled": payload.enabled }
