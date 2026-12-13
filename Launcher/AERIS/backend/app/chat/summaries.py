
"""Conversation summary storage and checkpoint management for AERIS."""

import json
import uuid
from pathlib import Path
from typing import Any

from app.database import connect


def _new_id() -> str:
    return str(uuid.uuid4())


def _validate_content(content: str) -> str:
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Summary content cannot be empty.")

    return content.strip()


def _validate_metadata(
    metadata: dict[str, Any] | None,
) -> dict[str, Any]:
    if metadata is None:
        return {}

    if not isinstance(metadata, dict):
        raise ValueError("Summary metadata must be a dictionary.")

    return metadata


def _summary_to_dict(row) -> dict | None:
    if row is None:
        return None

    result = dict(row)
    result["metadata"] = json.loads(
        result.pop("metadata_json", "{}")
    )

    return result


def _get_checkpoint_position(
    conn,
    conversation_id: str,
    message_id: str,
) -> int:
    """Validate a checkpoint and return its chronological row position."""

    row = conn.execute(
        """
        SELECT rowid AS position
        FROM messages
        WHERE id = ?
          AND conversation_id = ?
        """,
        (message_id, conversation_id),
    ).fetchone()

    if row is None:
        raise ValueError(
            "Checkpoint message does not belong to this conversation."
        )

    return row["position"]


def _count_messages_through(
    conn,
    conversation_id: str,
    position: int,
) -> int:
    """Count original messages represented by a checkpoint."""

    return conn.execute(
        """
        SELECT COUNT(*)
        FROM messages
        WHERE conversation_id = ?
          AND rowid <= ?
        """,
        (conversation_id, position),
    ).fetchone()[0]


def _get_existing_summary(conn, conversation_id: str):
    """Retrieve the single active summary, detecting inconsistent data."""

    rows = conn.execute(
        """
        SELECT *
        FROM conversation_summaries
        WHERE conversation_id = ?
        ORDER BY updated_at DESC, rowid DESC
        """,
        (conversation_id,),
    ).fetchall()

    if len(rows) > 1:
        raise RuntimeError(
            "Multiple summaries exist for this conversation."
        )

    return rows[0] if rows else None


def create_summary(
    conversation_id: str,
    content: str,
    through_message_id: str,
    metadata: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> dict:
    """Create the initial working summary for a conversation."""

    content = _validate_content(content)
    metadata = _validate_metadata(metadata)

    if not isinstance(conversation_id, str) or not conversation_id.strip():
        raise ValueError("Conversation ID cannot be empty.")

    if not isinstance(through_message_id, str) or not through_message_id.strip():
        raise ValueError("Checkpoint message ID cannot be empty.")

    summary_id = _new_id()

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")

        conversation = conn.execute(
            "SELECT id FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()

        if conversation is None:
            raise LookupError("Conversation not found.")

        if _get_existing_summary(conn, conversation_id) is not None:
            raise ValueError(
                "A summary already exists for this conversation."
            )

        position = _get_checkpoint_position(
            conn,
            conversation_id,
            through_message_id,
        )

        message_count = _count_messages_through(
            conn,
            conversation_id,
            position,
        )

        conn.execute(
            """
            INSERT INTO conversation_summaries (
                id,
                conversation_id,
                content,
                through_message_id,
                message_count,
                metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                summary_id,
                conversation_id,
                content,
                through_message_id,
                message_count,
                json.dumps(metadata, ensure_ascii=False),
            ),
        )

        row = conn.execute(
            """
            SELECT *
            FROM conversation_summaries
            WHERE id = ?
            """,
            (summary_id,),
        ).fetchone()

    return _summary_to_dict(row)


def get_summary(
    conversation_id: str,
    path: str | Path | None = None,
) -> dict | None:
    """Retrieve the current working summary for a conversation."""

    with connect(path) as conn:
        row = _get_existing_summary(conn, conversation_id)

    return _summary_to_dict(row)


def update_summary(
    conversation_id: str,
    content: str,
    through_message_id: str,
    metadata: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> dict | None:
    """
    Replace the working summary and advance its checkpoint.

    Metadata is preserved when no replacement metadata is supplied.
    The checkpoint cannot move backwards.
    """

    content = _validate_content(content)

    if not isinstance(through_message_id, str) or not through_message_id.strip():
        raise ValueError("Checkpoint message ID cannot be empty.")

    if metadata is not None:
        metadata = _validate_metadata(metadata)

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")

        existing = _get_existing_summary(conn, conversation_id)

        if existing is None:
            return None

        new_position = _get_checkpoint_position(
            conn,
            conversation_id,
            through_message_id,
        )

        old_position = None

        if existing["through_message_id"]:
            old_position = _get_checkpoint_position(
                conn,
                conversation_id,
                existing["through_message_id"],
            )

        if (
            old_position is not None
            and new_position < old_position
        ):
            raise ValueError(
                "Summary checkpoint cannot move backwards."
            )

        message_count = _count_messages_through(
            conn,
            conversation_id,
            new_position,
        )

        if metadata is None:
            conn.execute(
                """
                UPDATE conversation_summaries
                SET content = ?,
                    through_message_id = ?,
                    message_count = ?,
                    updated_at = strftime(
                        '%Y-%m-%dT%H:%M:%fZ', 'now'
                    )
                WHERE id = ?
                """,
                (
                    content,
                    through_message_id,
                    message_count,
                    existing["id"],
                ),
            )
        else:
            conn.execute(
                """
                UPDATE conversation_summaries
                SET content = ?,
                    through_message_id = ?,
                    message_count = ?,
                    metadata_json = ?,
                    updated_at = strftime(
                        '%Y-%m-%dT%H:%M:%fZ', 'now'
                    )
                WHERE id = ?
                """,
                (
                    content,
                    through_message_id,
                    message_count,
                    json.dumps(metadata, ensure_ascii=False),
                    existing["id"],
                ),
            )

        row = conn.execute(
            """
            SELECT *
            FROM conversation_summaries
            WHERE id = ?
            """,
            (existing["id"],),
        ).fetchone()

    return _summary_to_dict(row)


def delete_summary(
    conversation_id: str,
    path: str | Path | None = None,
) -> bool:
    """Delete the working summary without deleting conversation messages."""

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")

        cursor = conn.execute(
            """
            DELETE FROM conversation_summaries
            WHERE conversation_id = ?
            """,
            (conversation_id,),
        )

    return cursor.rowcount > 0
