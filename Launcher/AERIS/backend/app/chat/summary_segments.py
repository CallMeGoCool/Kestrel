"""Immutable, range-based conversation summary segments.

Original messages are retained permanently. A deep segment can supersede a
set of quick segments for active-context purposes without deleting their
records or the source messages they represent.
"""

import json
import uuid
from pathlib import Path
from typing import Any

from app.database import connect


SEGMENT_TIERS = {"quick", "deep"}


def _validate_sequence(value: int, name: str) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value < 1
    ):
        raise ValueError(f"{name} must be a positive integer.")
    return value


def _row_to_dict(row) -> dict[str, Any] | None:
    if row is None:
        return None
    result = dict(row)
    result["metadata"] = json.loads(result.pop("metadata_json", "{}"))
    result["superseded"] = result.get("superseded_by_id") is not None
    return result


def create_summary_segment(
    conversation_id: str,
    content: str,
    first_sequence: int,
    through_message_id: str,
    *,
    tier: str = "quick",
    metadata: dict[str, Any] | None = None,
    supersedes: list[str] | None = None,
    path: str | Path | None = None,
) -> dict[str, Any]:
    """Persist one immutable summary range and optionally supersede its inputs."""
    if not isinstance(conversation_id, str) or not conversation_id.strip():
        raise ValueError("Conversation ID cannot be empty.")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Summary content cannot be empty.")
    if tier not in SEGMENT_TIERS:
        raise ValueError("Summary tier must be 'quick' or 'deep'.")
    if metadata is not None and not isinstance(metadata, dict):
        raise ValueError("Summary metadata must be a dictionary.")

    first_sequence = _validate_sequence(first_sequence, "first_sequence")
    supersedes = list(supersedes or [])
    if any(not isinstance(item, str) or not item.strip() for item in supersedes):
        raise ValueError("Superseded segment IDs must be non-empty strings.")
    if len(set(supersedes)) != len(supersedes):
        raise ValueError("Superseded segment IDs must be unique.")

    segment_id = str(uuid.uuid4())
    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conversation = conn.execute(
            "SELECT id FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        if conversation is None:
            raise LookupError("Conversation not found.")

        checkpoint = conn.execute(
            """
            SELECT sequence_number FROM messages
            WHERE id = ? AND conversation_id = ?
            """,
            (through_message_id, conversation_id),
        ).fetchone()
        if checkpoint is None or checkpoint["sequence_number"] is None:
            raise ValueError("Checkpoint message does not belong to this conversation.")
        through_sequence = int(checkpoint["sequence_number"])
        if first_sequence > through_sequence:
            raise ValueError("first_sequence cannot exceed through_sequence.")

        sources = []
        if supersedes:
            placeholders = ",".join("?" for _ in supersedes)
            sources = conn.execute(
                f"""
                SELECT id, first_sequence, through_sequence, superseded_by_id
                FROM conversation_summary_segments
                WHERE conversation_id = ? AND id IN ({placeholders})
                """,
                [conversation_id, *supersedes],
            ).fetchall()
            if len(sources) != len(supersedes):
                raise ValueError("A superseded segment is missing or belongs to another conversation.")
            for source in sources:
                if source["superseded_by_id"] is not None:
                    raise ValueError("A summary segment has already been superseded.")
                if (
                    source["first_sequence"] < first_sequence
                    or source["through_sequence"] > through_sequence
                ):
                    raise ValueError("Replacement segment must cover every superseded segment.")

        message_count = conn.execute(
            """
            SELECT COUNT(*) FROM messages
            WHERE conversation_id = ?
              AND sequence_number BETWEEN ? AND ?
            """,
            (conversation_id, first_sequence, through_sequence),
        ).fetchone()[0]

        conn.execute(
            """
            INSERT INTO conversation_summary_segments (
                id, conversation_id, tier, content, first_sequence,
                through_message_id, through_sequence, message_count,
                metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                segment_id,
                conversation_id,
                tier,
                content.strip(),
                first_sequence,
                through_message_id,
                through_sequence,
                int(message_count),
                json.dumps(metadata or {}, ensure_ascii=False),
            ),
        )

        if supersedes:
            placeholders = ",".join("?" for _ in supersedes)
            conn.execute(
                f"""
                UPDATE conversation_summary_segments
                SET superseded_by_id = ?
                WHERE conversation_id = ?
                  AND id IN ({placeholders})
                  AND superseded_by_id IS NULL
                """,
                [segment_id, conversation_id, *supersedes],
            )

        row = conn.execute(
            "SELECT * FROM conversation_summary_segments WHERE id = ?",
            (segment_id,),
        ).fetchone()

    return _row_to_dict(row)


def list_summary_segments(
    conversation_id: str,
    *,
    include_superseded: bool = False,
    path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """List summary segments chronologically without deleting source history."""
    query = """
        SELECT * FROM conversation_summary_segments
        WHERE conversation_id = ?
    """
    if not include_superseded:
        query += " AND superseded_by_id IS NULL"
    query += " ORDER BY first_sequence ASC, through_sequence ASC, created_at ASC"

    with connect(path) as conn:
        rows = conn.execute(query, (conversation_id,)).fetchall()
    return [_row_to_dict(row) for row in rows]


def get_latest_summary_segment(
    conversation_id: str,
    *,
    include_superseded: bool = False,
    path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return the segment with the newest source checkpoint."""
    query = """
        SELECT * FROM conversation_summary_segments
        WHERE conversation_id = ?
    """
    if not include_superseded:
        query += " AND superseded_by_id IS NULL"
    query += " ORDER BY through_sequence DESC, created_at DESC LIMIT 1"

    with connect(path) as conn:
        row = conn.execute(query, (conversation_id,)).fetchone()
    return _row_to_dict(row)
