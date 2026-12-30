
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
    project_id: str | None = None,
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
                id, title, title_status, model, assistant_profile_id, project_id
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                conversation_id,
                title,
                title_status,
                model,
                assistant_profile_id,
                project_id,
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
    project_id: str | None = None,
    update_project: bool = False,
) -> dict | None:
    """
    Update conversation model and/or assistant independently.

    Explicit flags distinguish an omitted field from a request
    to set that field to None.
    """

    if not update_model and not update_assistant and not update_project:
        raise ValueError("At least one setting must be selected.")

    updates = []
    values = []

    if update_model:
        updates.append("model = ?")
        values.append(model)

    if update_assistant:
        updates.append("assistant_profile_id = ?")
        values.append(assistant_profile_id)

    if update_project:
        if project_id is not None:
            with connect(path) as validation_conn:
                exists = validation_conn.execute(
                    "SELECT 1 FROM projects WHERE id = ?", (project_id,)
                ).fetchone()
            if exists is None:
                raise ValueError("Project not found.")
        updates.append("project_id = ?")
        values.append(project_id)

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
            SELECT c.*,
                   (SELECT substr(m.content, 1, 220)
                    FROM messages m
                    WHERE m.conversation_id = c.id
                    ORDER BY m.sequence_number DESC, m.rowid DESC
                    LIMIT 1) AS last_message_preview
            FROM conversations c
            ORDER BY c.is_pinned DESC, c.updated_at DESC, c.rowid DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()

    return [_conversation_to_dict(row) for row in rows]


def search_conversations(
    query: str,
    limit: int = 30,
    path: str | Path | None = None,
) -> list[dict]:
    """Search conversation titles and message text, returning compact previews."""
    value = query.strip()
    if not value:
        return []
    if len(value) > 200:
        value = value[:200]
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT c.*,
                   (SELECT substr(m.content, 1, 220)
                    FROM messages m
                    WHERE m.conversation_id = c.id
                    ORDER BY m.sequence_number DESC, m.rowid DESC
                    LIMIT 1) AS last_message_preview,
                   (SELECT substr(m.content, 1, 260)
                    FROM messages m
                    WHERE m.conversation_id = c.id
                      AND m.content LIKE ? ESCAPE '\\'
                    ORDER BY m.sequence_number DESC, m.rowid DESC
                    LIMIT 1) AS matched_message_preview
            FROM conversations c
            WHERE c.title LIKE ? ESCAPE '\\'
               OR EXISTS (
                   SELECT 1 FROM messages m
                   WHERE m.conversation_id = c.id
                     AND m.content LIKE ? ESCAPE '\\'
               )
            ORDER BY c.is_pinned DESC, c.updated_at DESC, c.rowid DESC
            LIMIT ?
            """,
            (pattern, pattern, pattern, max(1, min(limit, 100))),
        ).fetchall()
    return [_conversation_to_dict(row) for row in rows]


def set_conversation_pinned(
    conversation_id: str,
    is_pinned: bool,
    path: str | Path | None = None,
) -> dict | None:
    """Persist a conversation's pinned state and return the updated record."""
    with connect(path) as conn:
        cursor = conn.execute(
            """
            UPDATE conversations
            SET is_pinned = ?,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id = ?
            """,
            (1 if is_pinned else 0, conversation_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT * FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
    return _conversation_to_dict(row)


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



def _invalidate_derived_state(conn, conversation_id: str, from_sequence: int, removed_ids: list[str]) -> None:
    """Invalidate summaries and provenance that include removed conversation turns."""
    # A summary segment that includes an edited/deleted message is no
    # longer trustworthy. Removing a replacement segment automatically
    # reactivates any earlier source segments it had superseded.
    conn.execute(
        """
        DELETE FROM conversation_summary_segments
        WHERE conversation_id = ?
          AND through_sequence >= ?
        """,
        (conversation_id, from_sequence),
    )
    conn.execute(
        """
        DELETE FROM conversation_summaries
        WHERE conversation_id = ?
          AND (
              (through_sequence IS NOT NULL AND through_sequence >= ?)
              OR (through_sequence IS NULL AND layer = 'legacy')
              OR through_message_id IN (
                  SELECT id FROM messages
                  WHERE conversation_id = ? AND sequence_number >= ?
              )
          )
        """,
        (conversation_id, from_sequence, conversation_id, from_sequence),
    )
    if not removed_ids:
        return
    placeholders = ",".join("?" for _ in removed_ids)
    candidate_rows = conn.execute(
        f"SELECT DISTINCT candidate_id FROM memory_candidate_sources WHERE message_id IN ({placeholders})",
        removed_ids,
    ).fetchall()
    memory_rows = conn.execute(
        f"SELECT DISTINCT memory_id FROM memory_sources WHERE message_id IN ({placeholders})",
        removed_ids,
    ).fetchall()
    candidate_ids = [row["candidate_id"] for row in candidate_rows]
    memory_ids = [row["memory_id"] for row in memory_rows]
    conn.execute(
        f"DELETE FROM memory_candidate_sources WHERE message_id IN ({placeholders})",
        removed_ids,
    )
    conn.execute(
        f"DELETE FROM memory_sources WHERE message_id IN ({placeholders})",
        removed_ids,
    )
    for candidate_id in candidate_ids:
        remaining = conn.execute(
            "SELECT COUNT(*) FROM memory_candidate_sources WHERE candidate_id = ? AND message_id IS NOT NULL",
            (candidate_id,),
        ).fetchone()[0]
        if not remaining:
            conn.execute(
                """
                UPDATE memory_candidates
                SET status = 'rejected',
                    validation_note = 'Source message was removed during conversation editing.',
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE id = ? AND status IN ('pending', 'validated', 'duplicate')
                """,
                (candidate_id,),
            )
    for memory_id in memory_ids:
        remaining = conn.execute(
            "SELECT COUNT(*) FROM memory_sources WHERE memory_id = ? AND message_id IS NOT NULL",
            (memory_id,),
        ).fetchone()[0]
        if not remaining:
            conn.execute(
                """
                UPDATE memories
                SET status = 'outdated',
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE id = ? AND status = 'active'
                """,
                (memory_id,),
            )


def _message_row_to_dict(row):
    result = _row_to_dict(row)
    if result is None:
        return None
    result["parts"] = json.loads(result.pop("parts_json", "[]"))
    result["metadata"] = json.loads(result.pop("metadata_json", "{}"))
    return result


def edit_user_message(
    conversation_id: str,
    message_id: str,
    content: str,
    path: str | Path | None = None,
) -> dict:
    """Replace a user message and truncate every later turn as a new branch."""
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Message content cannot be empty.")
    content = content.strip()
    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM messages WHERE id = ? AND conversation_id = ?",
            (message_id, conversation_id),
        ).fetchone()
        if row is None:
            raise LookupError("Message not found.")
        if row["role"] != "user":
            raise ValueError("Only user messages can be edited.")
        sequence = int(row["sequence_number"])
        removed = conn.execute(
            "SELECT id FROM messages WHERE conversation_id = ? AND sequence_number >= ?",
            (conversation_id, sequence),
        ).fetchall()
        removed_ids = [item["id"] for item in removed]
        _invalidate_derived_state(conn, conversation_id, sequence, removed_ids)
        conn.execute(
            "DELETE FROM messages WHERE conversation_id = ? AND sequence_number >= ?",
            (conversation_id, sequence),
        )
        new_id = _new_id()
        conn.execute(
            """
            INSERT INTO messages (
                id, conversation_id, role, content, parts_json, metadata_json
            ) VALUES (?, ?, 'user', ?, ?, ?)
            """,
            (new_id, conversation_id, content, row["parts_json"], row["metadata_json"]),
        )
        if sequence == 1:
            conn.execute(
                "UPDATE conversations SET title = CASE WHEN title_status = 'manual' THEN title ELSE 'New conversation' END, title_status = CASE WHEN title_status = 'manual' THEN title_status ELSE 'pending' END WHERE id = ?",
                (conversation_id,),
            )
        conn.execute(
            "UPDATE conversations SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?",
            (conversation_id,),
        )
        created = conn.execute("SELECT * FROM messages WHERE id = ?", (new_id,)).fetchone()
    return _message_row_to_dict(created)


def delete_user_turn(
    conversation_id: str,
    message_id: str,
    path: str | Path | None = None,
) -> bool:
    """Delete one user message and its following assistant/tool response, preserving later turns."""
    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT role, sequence_number FROM messages WHERE id = ? AND conversation_id = ?",
            (message_id, conversation_id),
        ).fetchone()
        if row is None:
            return False
        if row["role"] != "user":
            raise ValueError("Only user messages can be deleted as a conversation turn.")
        sequence = int(row["sequence_number"])
        next_user = conn.execute(
            """
            SELECT MIN(sequence_number) AS next_sequence
            FROM messages
            WHERE conversation_id = ? AND role = 'user' AND sequence_number > ?
            """,
            (conversation_id, sequence),
        ).fetchone()["next_sequence"]
        if next_user is None:
            removed = conn.execute(
                "SELECT id FROM messages WHERE conversation_id = ? AND sequence_number >= ?",
                (conversation_id, sequence),
            ).fetchall()
        else:
            removed = conn.execute(
                """
                SELECT id FROM messages
                WHERE conversation_id = ? AND sequence_number >= ? AND sequence_number < ?
                """,
                (conversation_id, sequence, next_user),
            ).fetchall()
        removed_ids = [item["id"] for item in removed]
        # Clean provenance before deleting messages because their foreign keys
        # intentionally use SET NULL to preserve unrelated historical records.
        _invalidate_derived_state(conn, conversation_id, sequence, removed_ids)
        if next_user is None:
            conn.execute(
                "DELETE FROM messages WHERE conversation_id = ? AND sequence_number >= ?",
                (conversation_id, sequence),
            )
        else:
            conn.execute(
                """
                DELETE FROM messages
                WHERE conversation_id = ? AND sequence_number >= ? AND sequence_number < ?
                """,
                (conversation_id, sequence, next_user),
            )
        if sequence == 1:
            conn.execute(
                "UPDATE conversations SET title = CASE WHEN title_status = 'manual' THEN title ELSE 'New conversation' END, title_status = CASE WHEN title_status = 'manual' THEN title_status ELSE 'pending' END WHERE id = ?",
                (conversation_id,),
            )
        conn.execute(
            "UPDATE conversations SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?",
            (conversation_id,),
        )
    return True


def prepare_assistant_retry(
    conversation_id: str,
    assistant_message_id: str,
    path: str | Path | None = None,
) -> dict:
    """Remove an assistant response and later turns, returning its existing user prompt."""
    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        assistant = conn.execute(
            "SELECT role, sequence_number FROM messages WHERE id = ? AND conversation_id = ?",
            (assistant_message_id, conversation_id),
        ).fetchone()
        if assistant is None:
            raise LookupError("Assistant message not found.")
        if assistant["role"] != "assistant":
            raise ValueError("Only assistant messages can be retried.")
        user = conn.execute(
            """
            SELECT * FROM messages
            WHERE conversation_id = ? AND role = 'user' AND sequence_number < ?
            ORDER BY sequence_number DESC LIMIT 1
            """,
            (conversation_id, int(assistant["sequence_number"])),
        ).fetchone()
        if user is None:
            raise ValueError("No user message was found for this assistant response.")
        user_sequence = int(user["sequence_number"])
        removed = conn.execute(
            "SELECT id FROM messages WHERE conversation_id = ? AND sequence_number > ?",
            (conversation_id, user_sequence),
        ).fetchall()
        removed_ids = [item["id"] for item in removed]
        _invalidate_derived_state(conn, conversation_id, user_sequence, removed_ids)
        conn.execute(
            "DELETE FROM messages WHERE conversation_id = ? AND sequence_number > ?",
            (conversation_id, user_sequence),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?",
            (conversation_id,),
        )
    return _message_row_to_dict(user)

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
