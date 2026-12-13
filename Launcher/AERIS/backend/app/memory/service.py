
"""Scope-aware memory storage and retrieval for AERIS."""

import json
import math
import sqlite3
from typing import Any
from uuid import uuid4

from app.database import connect


SCOPES = {"universal", "project", "conversation"}
STATUSES = {"active", "archived", "outdated"}

UPDATABLE_FIELDS = {
    "content",
    "category",
    "importance",
    "confidence",
    "status",
    "expires_at",
    "metadata",
}


def _memory_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None

    memory = dict(row)
    memory["metadata"] = json.loads(memory.pop("metadata_json"))
    return memory


def _validate_score(value: float, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number between 0 and 1.")

    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number between 0 and 1.")

    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError(f"{name} must be between 0 and 1.")

    return value


def _validate_metadata(metadata: dict[str, Any] | None) -> str:
    if metadata is None:
        metadata = {}

    if not isinstance(metadata, dict):
        raise ValueError("Metadata must be a dictionary.")

    try:
        return json.dumps(metadata, allow_nan=False)
    except (TypeError, ValueError):
        raise ValueError("Metadata must contain valid JSON values.")


def _get_access_context(
    conn: sqlite3.Connection,
    conversation_id: str | None,
    project_id: str | None,
) -> tuple[str | None, str | None]:
    """Resolve and validate the requesting conversation/project."""

    if conversation_id is not None:
        row = conn.execute(
            "SELECT project_id FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()

        if row is None:
            raise ValueError("Conversation does not exist.")

        actual_project_id = row["project_id"]

        if project_id is not None and project_id != actual_project_id:
            raise ValueError("Conversation does not belong to this project.")

        return conversation_id, actual_project_id

    if project_id is not None:
        row = conn.execute(
            "SELECT id FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()

        if row is None:
            raise ValueError("Project does not exist.")

    return None, project_id


def _access_clause(
    conversation_id: str | None,
    project_id: str | None,
) -> tuple[str, tuple[str, ...]]:
    """Build the SQL condition for memories visible to a caller."""

    conditions = ["scope = 'universal'"]
    params: list[str] = []

    if project_id is not None:
        conditions.append("(scope = 'project' AND project_id = ?)")
        params.append(project_id)

    if conversation_id is not None:
        conditions.append(
            "(scope = 'conversation' AND conversation_id = ?)"
        )
        params.append(conversation_id)

    return "(" + " OR ".join(conditions) + ")", tuple(params)


def create_memory(
    content: str,
    *,
    scope: str = "conversation",
    project_id: str | None = None,
    conversation_id: str | None = None,
    category: str = "general",
    importance: float = 0.5,
    confidence: float = 0.5,
    status: str = "active",
    expires_at: str | None = None,
    metadata: dict[str, Any] | None = None,
    path: str | None = None,
) -> dict[str, Any]:
    """Create a memory with validated ownership and scope."""

    if not isinstance(content, str) or not content.strip():
        raise ValueError("Memory content cannot be empty.")

    if scope not in SCOPES:
        raise ValueError(f"Invalid memory scope: {scope}")

    if status not in STATUSES:
        raise ValueError(f"Invalid memory status: {status}")

    if not isinstance(category, str) or not category.strip():
        raise ValueError("Memory category cannot be empty.")

    importance = _validate_score(importance, "Importance")
    confidence = _validate_score(confidence, "Confidence")
    metadata_json = _validate_metadata(metadata)

    if scope == "universal":
        if project_id is not None or conversation_id is not None:
            raise ValueError("Universal memories cannot have an owner.")

    elif scope == "project":
        if project_id is None or conversation_id is not None:
            raise ValueError("Project memories require only a project ID.")

    elif scope == "conversation":
        if conversation_id is None or project_id is not None:
            raise ValueError(
                "Conversation memories require only a conversation ID."
            )

    memory_id = str(uuid4())

    with connect(path) as conn:
        if scope == "project":
            _get_access_context(conn, None, project_id)

        elif scope == "conversation":
            _get_access_context(conn, conversation_id, None)

        conn.execute(
            """
            INSERT INTO memories (
                id, content, category, scope,
                project_id, conversation_id,
                importance, confidence, status,
                expires_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                memory_id,
                content.strip(),
                category.strip(),
                scope,
                project_id,
                conversation_id,
                importance,
                confidence,
                status,
                expires_at,
                metadata_json,
            ),
        )

        row = conn.execute(
            "SELECT * FROM memories WHERE id = ?",
            (memory_id,),
        ).fetchone()

    return _memory_dict(row)


def get_memory(
    memory_id: str,
    *,
    conversation_id: str | None = None,
    project_id: str | None = None,
    path: str | None = None,
) -> dict[str, Any] | None:
    """Retrieve a memory only if it is visible in the given context."""

    with connect(path) as conn:
        conversation_id, project_id = _get_access_context(
            conn, conversation_id, project_id
        )

        clause, params = _access_clause(conversation_id, project_id)

        row = conn.execute(
            f"SELECT * FROM memories WHERE id = ? AND {clause}",
            (memory_id, *params),
        ).fetchone()

    return _memory_dict(row)


def list_memories(
    *,
    conversation_id: str | None = None,
    project_id: str | None = None,
    status: str | None = "active",
    category: str | None = None,
    limit: int = 100,
    offset: int = 0,
    path: str | None = None,
) -> list[dict[str, Any]]:
    """List memories accessible to a conversation or project."""

    if status is not None and status not in STATUSES:
        raise ValueError("Invalid memory status.")

    if category is not None and not category.strip():
        raise ValueError("Category cannot be empty.")

    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise ValueError("Limit must be between 1 and 500.")

    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("Offset cannot be negative.")

    with connect(path) as conn:
        conversation_id, project_id = _get_access_context(
            conn, conversation_id, project_id
        )

        clause, params = _access_clause(conversation_id, project_id)

        query = f"SELECT * FROM memories WHERE {clause}"
        query_params: list[Any] = list(params)

        if status is not None:
            query += " AND status = ?"
            query_params.append(status)

        if category is not None:
            query += " AND category = ?"
            query_params.append(category.strip())

        query += """
            ORDER BY importance DESC, confidence DESC, updated_at DESC
            LIMIT ? OFFSET ?
        """
        query_params.extend((limit, offset))

        rows = conn.execute(query, query_params).fetchall()

    return [_memory_dict(row) for row in rows]


def update_memory(
    memory_id: str,
    updates: dict[str, Any],
    *,
    conversation_id: str | None = None,
    project_id: str | None = None,
    path: str | None = None,
) -> dict[str, Any] | None:
    """Update an accessible memory without changing its ownership scope."""

    if not isinstance(updates, dict) or not updates:
        raise ValueError("At least one update is required.")

    invalid_fields = set(updates) - UPDATABLE_FIELDS

    if invalid_fields:
        raise ValueError(
            f"Unsupported update fields: {', '.join(sorted(invalid_fields))}"
        )

    values = dict(updates)

    if "content" in values:
        if not isinstance(values["content"], str) or not values["content"].strip():
            raise ValueError("Memory content cannot be empty.")
        values["content"] = values["content"].strip()

    if "category" in values:
        if not isinstance(values["category"], str) or not values["category"].strip():
            raise ValueError("Memory category cannot be empty.")
        values["category"] = values["category"].strip()

    if "importance" in values:
        values["importance"] = _validate_score(
            values["importance"], "Importance"
        )

    if "confidence" in values:
        values["confidence"] = _validate_score(
            values["confidence"], "Confidence"
        )

    if "status" in values and values["status"] not in STATUSES:
        raise ValueError("Invalid memory status.")

    if "metadata" in values:
        values["metadata_json"] = _validate_metadata(values.pop("metadata"))

    with connect(path) as conn:
        conversation_id, project_id = _get_access_context(
            conn, conversation_id, project_id
        )

        clause, params = _access_clause(conversation_id, project_id)

        existing = conn.execute(
            f"SELECT id FROM memories WHERE id = ? AND {clause}",
            (memory_id, *params),
        ).fetchone()

        if existing is None:
            return None

        assignments = [f"{key} = ?" for key in values]
        assignments.append(
            "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')"
        )

        conn.execute(
            f"""
            UPDATE memories
            SET {", ".join(assignments)}
            WHERE id = ?
            """,
            (*values.values(), memory_id),
        )

        row = conn.execute(
            "SELECT * FROM memories WHERE id = ?",
            (memory_id,),
        ).fetchone()

    return _memory_dict(row)


def delete_memory(
    memory_id: str,
    *,
    conversation_id: str | None = None,
    project_id: str | None = None,
    path: str | None = None,
) -> bool:
    """Delete an accessible memory."""

    with connect(path) as conn:
        conversation_id, project_id = _get_access_context(
            conn, conversation_id, project_id
        )

        clause, params = _access_clause(conversation_id, project_id)

        cursor = conn.execute(
            f"DELETE FROM memories WHERE id = ? AND {clause}",
            (memory_id, *params),
        )

    return cursor.rowcount > 0



def add_memory_source(
    memory_id: str,
    *,
    conversation_id: str | None = None,
    message_id: str | None = None,
    project_id: str | None = None,
    note: str | None = None,
    path: str | None = None,
) -> str:
    """Attach provenance only when the caller can access the memory."""

    source_id = str(uuid4())

    with connect(path) as conn:
        if message_id is not None:
            message = conn.execute(
                "SELECT conversation_id FROM messages WHERE id = ?",
                (message_id,),
            ).fetchone()

            if message is None:
                raise ValueError("Source message does not exist.")

            message_conversation_id = message["conversation_id"]

            if (
                conversation_id is not None
                and conversation_id != message_conversation_id
            ):
                raise ValueError(
                    "Source message does not belong to this conversation."
                )

            conversation_id = message_conversation_id

        conversation_id, project_id = _get_access_context(
            conn, conversation_id, project_id
        )

        clause, params = _access_clause(conversation_id, project_id)

        memory = conn.execute(
            f"SELECT id FROM memories WHERE id = ? AND {clause}",
            (memory_id, *params),
        ).fetchone()

        if memory is None:
            raise ValueError("Memory does not exist or is not accessible.")

        conn.execute(
            """
            INSERT INTO memory_sources (
                id, memory_id, conversation_id, message_id, note
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (source_id, memory_id, conversation_id, message_id, note),
        )

    return source_id


def list_memory_sources(
    memory_id: str,
    *,
    conversation_id: str | None = None,
    project_id: str | None = None,
    path: str | None = None,
) -> list[dict[str, Any]]:
    """List provenance only when the caller can access its memory."""

    with connect(path) as conn:
        conversation_id, project_id = _get_access_context(
            conn, conversation_id, project_id
        )

        clause, params = _access_clause(conversation_id, project_id)

        memory = conn.execute(
            f"SELECT id FROM memories WHERE id = ? AND {clause}",
            (memory_id, *params),
        ).fetchone()

        if memory is None:
            return []

        rows = conn.execute(
            """
            SELECT *
            FROM memory_sources
            WHERE memory_id = ?
            ORDER BY created_at ASC
            """,
            (memory_id,),
        ).fetchall()

    return [dict(row) for row in rows]
