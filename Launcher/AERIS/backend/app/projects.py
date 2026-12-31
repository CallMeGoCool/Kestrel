"""Project lifecycle and conversation membership operations for AERIS."""
from __future__ import annotations
import json
import uuid
from pathlib import Path
from typing import Any
from app.database import connect


def _project_dict(row) -> dict[str, Any] | None:
    if row is None:
        return None
    result = dict(row)
    result["metadata"] = json.loads(result.pop("metadata_json", "{}"))
    return result


def create_project(name: str, description: str = "", *, path: str | Path | None = None) -> dict[str, Any]:
    name = name.strip() if isinstance(name, str) else ""
    description = description.strip() if isinstance(description, str) else ""
    if not name:
        raise ValueError("Project name cannot be empty.")
    if len(name) > 120:
        raise ValueError("Project name cannot exceed 120 characters.")
    if len(description) > 2000:
        raise ValueError("Project description cannot exceed 2000 characters.")
    project_id = str(uuid.uuid4())
    with connect(path) as conn:
        conn.execute("INSERT INTO projects (id, name, description) VALUES (?, ?, ?)", (project_id, name, description))
        row = conn.execute(
            "SELECT p.*, 0 AS conversation_count, NULL AS last_activity_at FROM projects p WHERE p.id = ?",
            (project_id,),
        ).fetchone()
    return _project_dict(row)


def get_project(project_id: str, *, path: str | Path | None = None) -> dict[str, Any] | None:
    with connect(path) as conn:
        row = conn.execute(
            """SELECT p.*, COUNT(c.id) AS conversation_count, MAX(c.updated_at) AS last_activity_at
               FROM projects p LEFT JOIN conversations c ON c.project_id = p.id
               WHERE p.id = ? GROUP BY p.id""",
            (project_id,),
        ).fetchone()
    return _project_dict(row)


def list_projects(*, path: str | Path | None = None) -> list[dict[str, Any]]:
    with connect(path) as conn:
        rows = conn.execute(
            """SELECT p.*, COUNT(c.id) AS conversation_count, MAX(c.updated_at) AS last_activity_at
               FROM projects p LEFT JOIN conversations c ON c.project_id = p.id
               GROUP BY p.id
               ORDER BY COALESCE(MAX(c.updated_at), p.updated_at) DESC, p.created_at DESC"""
        ).fetchall()
    return [_project_dict(row) for row in rows]


def update_project(
    project_id: str, *, name: str | None = None, description: str | None = None,
    update_name: bool = False, update_description: bool = False,
    path: str | Path | None = None,
) -> dict[str, Any] | None:
    if not update_name and not update_description:
        raise ValueError("At least one project field must be supplied.")
    updates: list[str] = []
    values: list[Any] = []
    if update_name:
        cleaned = name.strip() if isinstance(name, str) else ""
        if not cleaned:
            raise ValueError("Project name cannot be empty.")
        if len(cleaned) > 120:
            raise ValueError("Project name cannot exceed 120 characters.")
        updates.append("name = ?")
        values.append(cleaned)
    if update_description:
        cleaned_description = description.strip() if isinstance(description, str) else ""
        if len(cleaned_description) > 2000:
            raise ValueError("Project description cannot exceed 2000 characters.")
        updates.append("description = ?")
        values.append(cleaned_description)
    updates.append("updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')")
    values.append(project_id)
    with connect(path) as conn:
        cursor = conn.execute(f"UPDATE projects SET {', '.join(updates)} WHERE id = ?", values)
        if cursor.rowcount == 0:
            return None
    return get_project(project_id, path=path)


def delete_project(project_id: str, *, path: str | Path | None = None) -> bool:
    """Delete a project but preserve its conversations as ungrouped chats."""
    with connect(path) as conn:
        cursor = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    return cursor.rowcount > 0


def set_conversation_project(
    conversation_id: str, project_id: str | None, *, path: str | Path | None = None,
) -> dict[str, Any] | None:
    with connect(path) as conn:
        if project_id is not None:
            exists = conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone()
            if exists is None:
                raise ValueError("Project not found.")
        cursor = conn.execute(
            """UPDATE conversations SET project_id = ?,
               updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?""",
            (project_id, conversation_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
    result = dict(row)
    result["metadata"] = json.loads(result.pop("metadata_json", "{}"))
    return result



def list_project_conversations(
    project_id: str,
    *,
    path: str | Path | None = None,
) -> list[dict[str, Any]]:
    with connect(path) as conn:
        rows = conn.execute(
            """SELECT id, title, model, updated_at FROM conversations
               WHERE project_id = ? ORDER BY updated_at DESC, rowid DESC""",
            (project_id,),
        ).fetchall()
    return [dict(row) for row in rows]
