"""AERIS API — project management and conversation membership."""
import sqlite3
from typing import Any
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from app.projects import create_project, delete_project, get_project, list_projects, update_project
from app.project_summaries import clear_project_summaries, get_project_summaries
from app.memory.jobs import enqueue_conversation_maintenance
from app.projects import list_project_conversations

router = APIRouter(prefix="/projects", tags=["Projects"])


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class ProjectResponse(BaseModel):
    id: str
    name: str
    description: str
    metadata: dict[str, Any]
    conversation_count: int
    last_activity_at: str | None
    created_at: str
    updated_at: str


@router.get("", response_model=list[ProjectResponse])
def get_projects():
    return list_projects()


@router.post("", response_model=ProjectResponse, status_code=201)
def create_new_project(payload: ProjectCreate):
    try:
        return create_project(payload.name, payload.description)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Could not create project.") from exc


@router.get("/{project_id}", response_model=ProjectResponse)
def get_one_project(project_id: str):
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_one_project(project_id: str, payload: ProjectUpdate):
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="At least one field must be supplied.")
    try:
        project = update_project(
            project_id, name=changes.get("name"), description=changes.get("description"),
            update_name="name" in changes, update_description="description" in changes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    members = list_project_conversations(project_id)
    queued = False
    for member in members:
        if not member.get("model"):
            continue
        try:
            enqueue_conversation_maintenance(member["id"], member["model"], priority=10)
            queued = True
            break
        except Exception:
            continue
    if not queued:
        clear_project_summaries(project_id)
    return project


@router.get("/{project_id}/summary")
def inspect_project_summary(project_id: str):
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return {"project_id": project_id, "summaries": get_project_summaries(project_id)}


@router.delete("/{project_id}", status_code=204)
def remove_project(project_id: str):
    if not delete_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found.")
    return Response(status_code=204)
