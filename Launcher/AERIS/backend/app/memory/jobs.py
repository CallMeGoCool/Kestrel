"""Persistent, restart-safe conversation maintenance queue for AERIS."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from app.database import connect


JOB_TYPE = "conversation_maintenance"
ACTIVE_STATUSES = {"pending", "running"}


def _job_dict(row) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def enqueue_conversation_maintenance(
    conversation_id: str,
    model: str,
    *,
    priority: int = 10,
    path=None,
) -> dict[str, Any]:
    """Queue one maintenance job per conversation, coalescing active work."""

    if not isinstance(conversation_id, str) or not conversation_id.strip():
        raise ValueError("Conversation ID cannot be empty.")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Maintenance model cannot be empty.")
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise ValueError("Priority must be an integer.")

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        exists = conn.execute(
            "SELECT id FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        if exists is None:
            raise LookupError("Conversation not found.")

        conn.execute(
            """
            INSERT INTO conversation_maintenance_state (conversation_id)
            VALUES (?)
            ON CONFLICT(conversation_id) DO NOTHING
            """,
            (conversation_id,),
        )

        active = conn.execute(
            """
            SELECT * FROM maintenance_jobs
            WHERE conversation_id = ?
              AND status IN ('pending', 'running')
            ORDER BY created_at ASC
            LIMIT 1
            """,
            (conversation_id,),
        ).fetchone()

        if active is not None:
            if active["status"] == "pending":
                conn.execute(
                    """
                    UPDATE maintenance_jobs
                    SET model = ?,
                        priority = MIN(priority, ?),
                        updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
                    WHERE id = ?
                    """,
                    (model.strip(), priority, active["id"]),
                )
                active = conn.execute(
                    "SELECT * FROM maintenance_jobs WHERE id = ?",
                    (active["id"],),
                ).fetchone()
            return _job_dict(active)

        job_id = str(uuid4())
        conn.execute(
            """
            INSERT INTO maintenance_jobs (
                id, conversation_id, job_type, model, priority
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (job_id, conversation_id, JOB_TYPE, model.strip(), priority),
        )
        row = conn.execute(
            "SELECT * FROM maintenance_jobs WHERE id = ?",
            (job_id,),
        ).fetchone()
        return _job_dict(row)


def enqueue_existing_conversations(
    *,
    limit: int = 1000,
    min_unprocessed_messages: int = 10,
    path=None,
) -> list[dict[str, Any]]:
    """Queue existing conversations that have real maintenance work.

    This startup sweep catches dormant conversations created before the
    background worker existed. It is deliberately bounded and does not
    enqueue short conversations that cannot yet produce a summary.
    """

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer.")
    if (
        isinstance(min_unprocessed_messages, bool)
        or not isinstance(min_unprocessed_messages, int)
        or min_unprocessed_messages < 1
    ):
        raise ValueError("min_unprocessed_messages must be positive.")

    with connect(path) as conn:
        conversations = conn.execute(
            """
            SELECT id, model, updated_at
            FROM conversations
            WHERE model IS NOT NULL AND TRIM(model) <> ''
            ORDER BY updated_at DESC, rowid DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        due = []
        for conversation in conversations:
            conversation_id = conversation["id"]
            summary = conn.execute(
                """
                SELECT COALESCE(
                    MAX(COALESCE(
                        summaries.through_sequence,
                        checkpoint.sequence_number,
                        0
                    )),
                    0
                ) AS through_sequence
                FROM conversation_summaries AS summaries
                LEFT JOIN messages AS checkpoint
                  ON checkpoint.id = summaries.through_message_id
                WHERE summaries.conversation_id = ?
                  AND summaries.layer IN ('lightweight', 'deep', 'legacy')
                """,
                (conversation_id,),
            ).fetchone()
            summary_sequence = int(summary["through_sequence"] or 0)

            pending_messages = conn.execute(
                """
                SELECT COUNT(*) AS message_count
                FROM messages
                WHERE conversation_id = ?
                  AND sequence_number > ?
                  AND role IN ('user', 'assistant')
                """,
                (conversation_id, summary_sequence),
            ).fetchone()["message_count"]

            state = conn.execute(
                """
                SELECT last_memory_sequence
                FROM conversation_maintenance_state
                WHERE conversation_id = ?
                """,
                (conversation_id,),
            ).fetchone()
            memory_sequence = (
                int(state["last_memory_sequence"] or 0)
                if state is not None
                else 0
            )

            latest_message_sequence = conn.execute(
                """
                SELECT COALESCE(MAX(sequence_number), 0) AS latest_sequence
                FROM messages
                WHERE conversation_id = ?
                  AND role IN ('user', 'assistant')
                """,
                (conversation_id,),
            ).fetchone()["latest_sequence"]
            latest_message_sequence = int(latest_message_sequence or 0)

            summary_due = pending_messages >= min_unprocessed_messages
            # Memory backfill is independent of summary availability. This
            # includes short and older conversations that have never generated
            # a summary segment.
            extraction_due = latest_message_sequence > memory_sequence
            if not summary_due and not extraction_due:
                continue

            # Lower values run first. Newer conversations and larger
            # unsummarised backlogs receive a modest priority advantage.
            age_hours = conn.execute(
                """
                SELECT MAX(
                    0,
                    (julianday('now') - julianday(?)) * 24
                ) AS age_hours
                """,
                (conversation["updated_at"],),
            ).fetchone()["age_hours"]
            age_hours = float(age_hours or 0)
            base_priority = 1 if age_hours < 1 else 5 if age_hours < 24 else 10
            backlog_bonus = min(3, int(pending_messages) // 50)
            priority = max(1, base_priority - backlog_bonus)
            due.append((conversation_id, conversation["model"], priority))

    queued = []
    for conversation_id, model, priority in due:
        queued.append(
            enqueue_conversation_maintenance(
                conversation_id,
                model,
                priority=priority,
                path=path,
            )
        )
    return queued


def recover_interrupted_jobs(path=None) -> int:
    """Return jobs left running by a crashed backend to the pending queue."""

    with connect(path) as conn:
        cursor = conn.execute(
            """
            UPDATE maintenance_jobs
            SET status = 'pending',
                started_at = NULL,
                next_attempt_at = strftime('%Y-%m-%dT%H:%M:%fZ','now'),
                error_text = COALESCE(
                    error_text,
                    'Recovered after an interrupted backend process.'
                ),
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE status = 'running'
            """
        )
    return cursor.rowcount


def has_unfinished_maintenance_jobs(path=None) -> bool:
    """Return whether any queued or running maintenance work remains."""
    with connect(path) as conn:
        row = conn.execute(
            """
            SELECT 1 FROM maintenance_jobs
            WHERE status IN ('pending', 'running')
            LIMIT 1
            """
        ).fetchone()
    return row is not None


def claim_next_maintenance_job(path=None) -> dict[str, Any] | None:
    """Atomically claim the highest-priority job that is ready to run."""

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT *
            FROM maintenance_jobs
            WHERE status = 'pending'
              AND next_attempt_at <= strftime('%Y-%m-%dT%H:%M:%fZ','now')
            ORDER BY priority ASC, created_at ASC, rowid ASC
            LIMIT 1
            """
        ).fetchone()

        if row is None:
            return None

        conn.execute(
            """
            UPDATE maintenance_jobs
            SET status = 'running',
                attempts = attempts + 1,
                started_at = strftime('%Y-%m-%dT%H:%M:%fZ','now'),
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id = ? AND status = 'pending'
            """,
            (row["id"],),
        )

        claimed = conn.execute(
            "SELECT * FROM maintenance_jobs WHERE id = ?",
            (row["id"],),
        ).fetchone()
        return _job_dict(claimed)


def complete_maintenance_job(
    job_id: str,
    *,
    path=None,
) -> bool:
    """Mark a running job complete and clear the conversation error."""

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT conversation_id, started_at
            FROM maintenance_jobs
            WHERE id = ? AND status = 'running'
            """,
            (job_id,),
        ).fetchone()
        if row is None:
            return False

        # A chat can finish while this maintenance job is running. Its
        # enqueue request coalesces with the active job, so detect messages
        # written after this job began and schedule one follow-up pass.
        new_messages = conn.execute(
            """
            SELECT COUNT(*) AS message_count
            FROM messages
            WHERE conversation_id = ?
              AND role IN ('user', 'assistant')
              AND created_at > ?
            """,
            (row["conversation_id"], row["started_at"] or ""),
        ).fetchone()["message_count"]
        next_status = "pending" if new_messages else "completed"

        conn.execute(
            """
            UPDATE maintenance_jobs
            SET status = ?,
                error_text = NULL,
                completed_at = CASE
                    WHEN ? = 'completed'
                    THEN strftime('%Y-%m-%dT%H:%M:%fZ','now')
                    ELSE NULL
                END,
                started_at = NULL,
                next_attempt_at = strftime('%Y-%m-%dT%H:%M:%fZ','now'),
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id = ?
            """,
            (next_status, next_status, job_id),
        )
        conn.execute(
            """
            UPDATE conversation_maintenance_state
            SET last_maintenance_at = strftime('%Y-%m-%dT%H:%M:%fZ','now'),
                last_error = NULL,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE conversation_id = ?
            """,
            (row["conversation_id"],),
        )
    return True


def fail_maintenance_job(
    job_id: str,
    error: str,
    *,
    retry_delay_seconds: int | None = None,
    path=None,
) -> bool:
    """Retry a failed job with bounded backoff, or mark it terminally failed."""

    if not isinstance(error, str):
        error = str(error)
    error = error.strip()[:2000] or "Unknown maintenance error."

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT conversation_id, attempts, max_attempts
            FROM maintenance_jobs
            WHERE id = ? AND status = 'running'
            """,
            (job_id,),
        ).fetchone()
        if row is None:
            return False

        attempts = int(row["attempts"])
        max_attempts = int(row["max_attempts"])
        retry = attempts < max_attempts

        if retry:
            delay = (
                max(1, min(int(retry_delay_seconds), 3600))
                if retry_delay_seconds is not None
                else min(2 ** max(0, attempts - 1), 300)
            )
            next_attempt = (
                datetime.now(timezone.utc) + timedelta(seconds=delay)
            ).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            status = "pending"
        else:
            next_attempt = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            status = "failed"

        conn.execute(
            """
            UPDATE maintenance_jobs
            SET status = ?,
                error_text = ?,
                next_attempt_at = ?,
                started_at = NULL,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id = ?
            """,
            (status, error, next_attempt, job_id),
        )
        conn.execute(
            """
            UPDATE conversation_maintenance_state
            SET last_error = ?,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE conversation_id = ?
            """,
            (error, row["conversation_id"]),
        )
    return True


def get_maintenance_state(
    conversation_id: str,
    *,
    path=None,
) -> dict[str, Any] | None:
    with connect(path) as conn:
        row = conn.execute(
            """
            SELECT * FROM conversation_maintenance_state
            WHERE conversation_id = ?
            """,
            (conversation_id,),
        ).fetchone()
    return _job_dict(row)


def advance_memory_extraction_cursor(
    conversation_id: str,
    sequence_number: int,
    *,
    path=None,
) -> None:
    if (
        isinstance(sequence_number, bool)
        or not isinstance(sequence_number, int)
        or sequence_number < 0
    ):
        raise ValueError("Sequence number must be a non-negative integer.")

    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO conversation_maintenance_state (
                conversation_id, last_memory_sequence
            )
            VALUES (?, ?)
            ON CONFLICT(conversation_id) DO UPDATE SET
                last_memory_sequence = MAX(
                    conversation_maintenance_state.last_memory_sequence,
                    excluded.last_memory_sequence
                ),
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            """,
            (conversation_id, sequence_number),
        )


def retry_failed_maintenance_job(
    job_id: str,
    *,
    path=None,
) -> dict[str, Any] | None:
    """Manually requeue a terminally failed job."""

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT * FROM maintenance_jobs
            WHERE id = ? AND status = 'failed'
            """,
            (job_id,),
        ).fetchone()
        if row is None:
            return None

        active = conn.execute(
            """
            SELECT * FROM maintenance_jobs
            WHERE conversation_id = ?
              AND status IN ('pending', 'running')
            LIMIT 1
            """,
            (row["conversation_id"],),
        ).fetchone()
        if active is not None:
            return _job_dict(active)

        conn.execute(
            """
            UPDATE maintenance_jobs
            SET status = 'pending',
                attempts = 0,
                error_text = NULL,
                next_attempt_at = strftime('%Y-%m-%dT%H:%M:%fZ','now'),
                started_at = NULL,
                completed_at = NULL,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id = ?
            """,
            (job_id,),
        )
        updated = conn.execute(
            "SELECT * FROM maintenance_jobs WHERE id = ?",
            (job_id,),
        ).fetchone()
        conn.execute(
            """
            UPDATE conversation_maintenance_state
            SET last_error = NULL,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE conversation_id = ?
            """,
            (row["conversation_id"],),
        )
        return _job_dict(updated)


def list_maintenance_jobs(
    *,
    conversation_id: str | None = None,
    status: str | None = None,
    limit: int = 100,
    path=None,
) -> list[dict[str, Any]]:
    if status is not None and status not in {
        "pending", "running", "completed", "failed"
    }:
        raise ValueError("Invalid maintenance job status.")
    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= 500
    ):
        raise ValueError("Limit must be between 1 and 500.")

    conditions = []
    params: list[Any] = []
    if conversation_id is not None:
        conditions.append("conversation_id = ?")
        params.append(conversation_id)
    if status is not None:
        conditions.append("status = ?")
        params.append(status)

    query = "SELECT * FROM maintenance_jobs"
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
    params.append(limit)

    with connect(path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [_job_dict(row) for row in rows]


def prune_completed_maintenance_jobs(
    *,
    older_than_days: int = 30,
    path=None,
) -> int:
    if (
        isinstance(older_than_days, bool)
        or not isinstance(older_than_days, int)
        or older_than_days < 1
    ):
        raise ValueError("older_than_days must be a positive integer.")

    with connect(path) as conn:
        cursor = conn.execute(
            """
            DELETE FROM maintenance_jobs
            WHERE status = 'completed'
              AND completed_at < strftime('%Y-%m-%dT%H:%M:%fZ','now', ?)
            """,
            (f"-{older_than_days} days",),
        )
    return cursor.rowcount
