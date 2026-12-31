"""Local skills discovery and activation API."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.skills.manager import discover_skills, set_skill_enabled
router = APIRouter(prefix="/skills", tags=["Skills"])
class SkillActivation(BaseModel):
    enabled: bool
@router.get("")
def list_local_skills(): return discover_skills()
@router.put("/{skill_id}/activation")
def update_skill_activation(skill_id: str, payload: SkillActivation):
    result = set_skill_enabled(skill_id, payload.enabled)
    if result is None: raise HTTPException(status_code=404, detail="Skill not found.")
    return result
