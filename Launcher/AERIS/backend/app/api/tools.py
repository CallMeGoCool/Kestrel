"""AERIS capability registry and persisted workspace toggles."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.database import get_setting, set_setting
router = APIRouter(prefix="/tools", tags=["Tools"])
CATALOG = {
 "web_search": {"name":"Web Search","description":"Search the public web from the chat composer.","mode":"quick_toggle","implemented":True},
 "comfyui": {"name":"ComfyUI","description":"Generate images through a local ComfyUI server.","mode":"managed_tool","implemented":False},
}
class ToolActivation(BaseModel):
    enabled: bool
@router.get("")
def list_tools():
    enabled = get_setting("aeris.tools.enabled", {"web_search":False,"comfyui":False})
    return [{"id":key,**value,"enabled":bool(enabled.get(key,False))} for key,value in CATALOG.items()]
@router.put("/{tool_id}/activation")
def update_tool_activation(tool_id: str, payload: ToolActivation):
    if tool_id not in CATALOG: raise HTTPException(status_code=404, detail="Tool not found.")
    if payload.enabled and not CATALOG[tool_id]["implemented"]: raise HTTPException(status_code=409, detail="This integration is not available yet.")
    enabled = get_setting("aeris.tools.enabled", {"web_search":False,"comfyui":False})
    enabled[tool_id] = payload.enabled; set_setting("aeris.tools.enabled", enabled)
    return {"id":tool_id,**CATALOG[tool_id],"enabled":payload.enabled}
