
"""Conversation and message operations for AERIS."""

import json
import uuid
from pathlib import Path
from typing import Any

from app.database import (
    connect,
    delete_conversation as delete_conversation_record,
)


VALID_ROLES = {"system", "user", "assistant", "tool"}
VALID_TITLE_STATUSES = {"pending", "generated", "manual"}


def _new_id() -> str:
    return str(uuid.uuid4())


def _serialize(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _row_to_dict(row):
    return dict(row) if row is not None else None


def _conversation_to_dict(row):
    """Convert a conversation database row into an API-friendly dictionary."""
    result = _row_to_dict(row)

    if result is None:
        return None

    result["metadata"] = json.loads(result.pop("metadata_json", "{}"))

    return result


def create_conversation(
    title: str = "New conversation",
    model: str | None = None,
    assistant_profile_id: str | None = None,
    path: str | Path | None = None,
) -> dict:
    """Create a conversation with a pending or manual title."""

    conversation_id = _new_id()

    title_status = (
        "pending" if title == "New conversation" else "manual"
    )

    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO conversations (
                id, title, title_status, model, assistant_profile_id
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                conversation_id,
                title,
                title_status,
                model,
                assistant_profile_id,
            ),
        )

        row = conn.execute(
            "SELECT * FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()

    return _conversation_to_dict(row)


def get_conversation(
    conversation_id: str,
    path: str | Path | None = None,
) -> dict | None:
    with connect(path) as conn:
        row = conn.execute(
            "SELECT * FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()

    return _conversation_to_dict(row)


def update_conversation(
    conversation_id: str,
    model: str | None = None,
    assistant_profile_id: str | None = None,
    update_model: bool = False,
    update_assistant: bool = False,
    path: str | Path | None = None,
) -> dict | None:
    """
    Update conversation model and/or assistant independently.

    Explicit flags distinguish an omitted field from a request
    to set that field to None.
    """

    if not update_model and not update_assistant:
        raise ValueError("At least one setting must be selected.")

    updates = []
    values = []

    if update_model:
        updates.append("model = ?")
        values.append(model)

    if update_assistant:
        updates.append("assistant_profile_id = ?")
        values.append(assistant_profile_id)

    updates.append(
        "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')"
    )

    values.append(conversation_id)

    with connect(path) as conn:
        cursor = conn.execute(
            f"""
            UPDATE conversations
            SET {", ".join(updates)}
            WHERE id = ?
            """,
            values,
        )

        if cursor.rowcount == 0:
            return None

        row = conn.execute(
            "SELECT * FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()

    return _conversation_to_dict(row)

def list_conversations(
    limit: int = 50,
    offset: int = 0,
    path: str | Path | None = None,
) -> list[dict]:

    if limit < 1 or offset < 0:
        raise ValueError(
            "limit must be positive and offset cannot be negative"
        )

    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM conversations
            ORDER BY updated_at DESC, rowid DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()

    return [_conversation_to_dict(row) for row in rows]


def rename_conversation(
    conversation_id: str,
    title: str,
    path: str | Path | None = None,
) -> bool:
    """Manually rename a conversation and lock its title."""

    title = title.strip()

    if not title:
        raise ValueError("Conversation title cannot be empty.")

    with connect(path) as conn:
        cursor = conn.execute(
            """
            UPDATE conversations
            SET title = ?,
                title_status = 'manual',
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id = ?
            """,
            (title, conversation_id),
        )

    return cursor.rowcount > 0


def generate_conversation_title(
    conversation_id: str,
    title: str,
    path: str | Path | None = None,
) -> bool:
    """
    Save an automatically generated title.

    Only pending titles can be updated.
    Manual titles are never overwritten.
    """

    title = title.strip()

    if not title:
        raise ValueError("Generated title cannot be empty.")

    with connect(path) as conn:
        cursor = conn.execute(
            """
            UPDATE conversations
            SET title = ?,
                title_status = 'generated',
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id = ?
              AND title_status = 'pending'
            """,
            (title, conversation_id),
        )

    return cursor.rowcount > 0


def add_message(
    conversation_id: str,
    role: str,
    content: str = "",
    parts: list | None = None,
    metadata: dict | None = None,
    path: str | Path | None = None,
) -> dict:

    if role not in VALID_ROLES:
        raise ValueError(f"Invalid message role: {role}")

    if parts is not None and not isinstance(parts, list):
        raise ValueError("parts must be a list")

    if metadata is not None and not isinstance(metadata, dict):
        raise ValueError("metadata must be a dictionary")

    message_id = _new_id()

    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO messages (
                id, conversation_id, role, content,
                parts_json, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                message_id,
                conversation_id,
                role,
                content,
                _serialize(parts if parts is not None else []),
                _serialize(metadata if metadata is not None else {}),
            ),
        )

        conn.execute(
            """
            UPDATE conversations
            SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id = ?
            """,
            (conversation_id,),
        )

        row = conn.execute(
            "SELECT * FROM messages WHERE id = ?",
            (message_id,),
        ).fetchone()

    result = _row_to_dict(row)
    result["parts"] = json.loads(result.pop("parts_json"))
    result["metadata"] = json.loads(result.pop("metadata_json"))

    return result


def get_messages(
    conversation_id: str,
    path: str | Path | None = None,
) -> list[dict]:

    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM messages
            WHERE conversation_id = ?
            ORDER BY sequence_number ASC, rowid ASC
            """,
            (conversation_id,),
        ).fetchall()

    messages = []

    for row in rows:
        message = _row_to_dict(row)
        message["parts"] = json.loads(message.pop("parts_json"))
        message["metadata"] = json.loads(message.pop("metadata_json"))
        messages.append(message)

    return messages


def delete_conversation(
    conversation_id: str,
    path: str | Path | None = None,
    data_root: str | Path | None = None,
) -> bool:

    return delete_conversation_record(
        conversation_id,
        path=path,
        data_root=data_root,
    )
