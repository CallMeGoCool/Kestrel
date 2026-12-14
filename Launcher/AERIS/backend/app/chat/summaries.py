"""Conversation summary storage and checkpoint management for AERIS."""

import json
import uuid
from pathlib import Path
from typing import Any

from app.database import connect


SUMMARY_LAYERS = {
    "lightweight",
    "deep",
    "legacy",
}


def _new_id() -> str:
    return str(uuid.uuid4())


def _validate_layer(layer: str) -> str:
    if layer not in SUMMARY_LAYERS:
        raise ValueError(
            f"Invalid summary layer: {layer!r}"
        )

    return layer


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


def _validate_sequence(
    sequence: int | None,
    field_name: str,
) -> int | None:
    if sequence is None:
        return None

    if (
        not isinstance(sequence, int)
        or isinstance(sequence, bool)
        or sequence < 1
    ):
        raise ValueError(
            f"{field_name} must be a positive integer or None."
        )

    return sequence


def _summary_to_dict(row) -> dict | None:
    if row is None:
        return None

    result = dict(row)

    result["metadata"] = json.loads(
        result.pop("metadata_json", "{}")
    )

    return result


# ============================================================
# CHECKPOINT MANAGEMENT
# ============================================================

def _get_checkpoint_position(
    conn,
    conversation_id: str,
    message_id: str,
) -> int:
    """
    Validate a checkpoint and return its sequence number.

    Sequence numbers provide stable chronological ordering
    independently of SQLite row positions.
    """

    row = conn.execute(
        """
        SELECT sequence_number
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

    sequence = row["sequence_number"]

    if sequence is None:
        raise RuntimeError(
            "Checkpoint message has no sequence number."
        )

    return sequence


def _count_messages_through(
    conn,
    conversation_id: str,
    sequence: int,
) -> int:
    """Count original messages represented by a checkpoint."""

    return conn.execute(
        """
        SELECT COUNT(*)
        FROM messages
        WHERE conversation_id = ?
          AND sequence_number <= ?
        """,
        (conversation_id, sequence),
    ).fetchone()[0]


# ============================================================
# SUMMARY RETRIEVAL
# ============================================================

def _get_existing_summary(
    conn,
    conversation_id: str,
    layer: str | None = None,
):
    """
    Retrieve one summary.

    When no layer is specified, use this compatibility priority:

        lightweight -> legacy -> deep

    This preserves the previous single-summary API while
    allowing the new layered system to coexist.
    """

    if layer is not None:
        _validate_layer(layer)

        rows = conn.execute(
            """
            SELECT *
            FROM conversation_summaries
            WHERE conversation_id = ?
              AND layer = ?
            ORDER BY updated_at DESC, rowid DESC
            """,
            (conversation_id, layer),
        ).fetchall()

    else:
        rows = conn.execute(
            """
            SELECT *
            FROM conversation_summaries
            WHERE conversation_id = ?
            ORDER BY
                CASE layer
                    WHEN 'lightweight' THEN 1
                    WHEN 'legacy' THEN 2
                    WHEN 'deep' THEN 3
                    ELSE 4
                END,
                updated_at DESC,
                rowid DESC
            """,
            (conversation_id,),
        ).fetchall()

        if rows:
            selected_layer = rows[0]["layer"]

            rows = [
                row for row in rows
                if row["layer"] == selected_layer
            ]

    if len(rows) > 1:
        raise RuntimeError(
            "Multiple summaries exist for the same conversation and layer."
        )

    return rows[0] if rows else None


def get_summary(
    conversation_id: str,
    path: str | Path | None = None,
    layer: str | None = None,
) -> dict | None:
    """Retrieve a particular summary layer or the default working summary."""

    with connect(path) as conn:
        row = _get_existing_summary(
            conn,
            conversation_id,
            layer,
        )

    return _summary_to_dict(row)


def get_summaries(
    conversation_id: str,
    path: str | Path | None = None,
) -> list[dict]:
    """Retrieve every summary layer belonging to a conversation."""

    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM conversation_summaries
            WHERE conversation_id = ?
            ORDER BY
                CASE layer
                    WHEN 'deep' THEN 1
                    WHEN 'lightweight' THEN 2
                    WHEN 'legacy' THEN 3
                    ELSE 4
                END,
                created_at ASC,
                rowid ASC
            """,
            (conversation_id,),
        ).fetchall()

    return [
        _summary_to_dict(row)
        for row in rows
    ]


# ============================================================
# SUMMARY CREATION
# ============================================================

def create_summary(
    conversation_id: str,
    content: str,
    through_message_id: str,
    metadata: dict[str, Any] | None = None,
    path: str | Path | None = None,
    layer: str = "lightweight",
    first_sequence: int | None = None,
) -> dict:
    """Create a summary in the specified layer."""

    content = _validate_content(content)
    metadata = _validate_metadata(metadata)
    layer = _validate_layer(layer)

    first_sequence = _validate_sequence(
        first_sequence,
        "first_sequence",
    )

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

        if _get_existing_summary(
            conn,
            conversation_id,
            layer,
        ) is not None:
            raise ValueError(
                f"A {layer} summary already exists for this conversation."
            )

        through_sequence = _get_checkpoint_position(
            conn,
            conversation_id,
            through_message_id,
        )

        if (
            first_sequence is not None
            and first_sequence > through_sequence
        ):
            raise ValueError(
                "first_sequence cannot exceed through_sequence."
            )

        message_count = _count_messages_through(
            conn,
            conversation_id,
            through_sequence,
        )

        conn.execute(
            """
            INSERT INTO conversation_summaries (
                id,
                conversation_id,
                layer,
                content,
                through_message_id,
                first_sequence,
                through_sequence,
                message_count,
                metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                summary_id,
                conversation_id,
                layer,
                content,
                through_message_id,
                first_sequence,
                through_sequence,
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


# ============================================================
# SUMMARY UPDATES
# ============================================================

def update_summary(
    conversation_id: str,
    content: str,
    through_message_id: str,
    metadata: dict[str, Any] | None = None,
    path: str | Path | None = None,
    layer: str | None = None,
    first_sequence: int | None = None,
) -> dict | None:
    """
    Replace a summary and advance its checkpoint.

    Only the selected layer is modified.

    Metadata and known starting boundaries are preserved
    when replacement values are not supplied.

    Checkpoints cannot move backwards.
    """

    content = _validate_content(content)

    if not isinstance(through_message_id, str) or not through_message_id.strip():
        raise ValueError("Checkpoint message ID cannot be empty.")

    if layer is not None:
        _validate_layer(layer)

    if metadata is not None:
        metadata = _validate_metadata(metadata)

    first_sequence = _validate_sequence(
        first_sequence,
        "first_sequence",
    )

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")

        existing = _get_existing_summary(
            conn,
            conversation_id,
            layer,
        )

        if existing is None:
            return None

        new_position = _get_checkpoint_position(
            conn,
            conversation_id,
            through_message_id,
        )

        old_position = existing["through_sequence"]

        # Support legacy rows whose sequence checkpoint was not
        # populated during migration.
        if old_position is None and existing["through_message_id"]:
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

        preserved_first_sequence = existing["first_sequence"]

        if (
            first_sequence is not None
            and preserved_first_sequence is not None
            and first_sequence != preserved_first_sequence
        ):
            raise ValueError(
                "A known summary starting boundary cannot be changed."
            )

        if preserved_first_sequence is None:
            preserved_first_sequence = first_sequence

        if (
            preserved_first_sequence is not None
            and preserved_first_sequence > new_position
        ):
            raise ValueError(
                "first_sequence cannot exceed through_sequence."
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
                    first_sequence = ?,
                    through_sequence = ?,
                    message_count = ?,
                    updated_at = strftime(
                        '%Y-%m-%dT%H:%M:%fZ', 'now'
                    )
                WHERE id = ?
                """,
                (
                    content,
                    through_message_id,
                    preserved_first_sequence,
                    new_position,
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
                    first_sequence = ?,
                    through_sequence = ?,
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
                    preserved_first_sequence,
                    new_position,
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


# ============================================================
# SUMMARY DELETION
# ============================================================

def delete_summary(
    conversation_id: str,
    path: str | Path | None = None,
    layer: str | None = None,
) -> bool:
    """
    Delete a summary without deleting original conversation messages.

    When layer is specified, only that layer is deleted.

    When layer is omitted, all summaries for the conversation
    are deleted, preserving the previous API behaviour.
    """

    if layer is not None:
        _validate_layer(layer)

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")

        if layer is None:
            cursor = conn.execute(
                """
                DELETE FROM conversation_summaries
                WHERE conversation_id = ?
                """,
                (conversation_id,),
            )

        else:
            cursor = conn.execute(
                """
                DELETE FROM conversation_summaries
                WHERE conversation_id = ?
                  AND layer = ?
                """,
                (conversation_id, layer),
            )

    return cursor.rowcount > 0