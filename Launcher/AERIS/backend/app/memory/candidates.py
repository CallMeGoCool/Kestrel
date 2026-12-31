"""Evidence-backed memory candidate lifecycle for AERIS.

Candidates are extracted from conversation messages, checked against exact
source quotes, and only then promoted to the existing scoped memories table.
A validated candidate means its provenance and user acceptance evidence were
verified; it does not mean the user's statement is independently true.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from typing import Any
from uuid import uuid4

from app.database import connect


SCOPES = {"universal", "project", "conversation"}
STATUSES = {"pending", "validated", "rejected", "duplicate"}
EVIDENCE_KINDS = {
    "user_statement",
    "assistant_proposal",
    "user_confirmation",
}


def _normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def _tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"\w+", text.casefold())
        if len(token) > 1
    }


def _score(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be between 0 and 1.")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be between 0 and 1.")
    if not math.isfinite(result) or not 0 <= result <= 1:
        raise ValueError(f"{name} must be between 0 and 1.")
    return result


def _json_object(value: Any, name: str) -> str:
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a dictionary.")
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must contain JSON-compatible values.")


def _row_to_candidate(row, sources=None) -> dict[str, Any] | None:
    if row is None:
        return None
    result = dict(row)
    result["metadata"] = json.loads(result.pop("metadata_json", "{}"))
    if sources is not None:
        result["sources"] = [dict(source) for source in sources]
    return result


def _get_sources(conn: sqlite3.Connection, candidate_id: str):
    return conn.execute(
        """
        SELECT id, conversation_id, message_id, source_role,
               evidence_kind, quote, created_at
        FROM memory_candidate_sources
        WHERE candidate_id = ?
        ORDER BY created_at ASC, rowid ASC
        """,
        (candidate_id,),
    ).fetchall()


def _validate_evidence(
    conn: sqlite3.Connection,
    evidence: list[dict[str, Any]],
) -> tuple[str, list[dict[str, str]]]:
    if not isinstance(evidence, list) or not evidence:
        raise ValueError("At least one evidence quote is required.")

    validated = []
    source_conversation_id = None

    for item in evidence:
        if not isinstance(item, dict):
            raise ValueError("Each evidence item must be an object.")

        message_id = item.get("message_id")
        quote = item.get("quote")
        kind = item.get("kind")

        if not isinstance(message_id, str) or not message_id.strip():
            raise ValueError("Evidence message_id is required.")
        if not isinstance(quote, str) or not quote.strip():
            raise ValueError("Evidence quote cannot be empty.")
        if kind not in EVIDENCE_KINDS:
            raise ValueError("Invalid evidence kind.")

        row = conn.execute(
            """
            SELECT id, conversation_id, role, content, sequence_number
            FROM messages
            WHERE id = ?
            """,
            (message_id,),
        ).fetchone()

        if row is None:
            raise ValueError(f"Evidence message {message_id!r} does not exist.")

        role = row["role"]
        if role not in {"user", "assistant"}:
            raise ValueError("Evidence must come from a user or assistant message.")

        expected_role = (
            "assistant" if kind == "assistant_proposal" else "user"
        )
        if role != expected_role:
            raise ValueError(
                f"{kind} evidence must quote a {expected_role} message."
            )

        if quote.strip() not in row["content"]:
            raise ValueError(
                f"Evidence quote is not an exact substring of message {message_id!r}."
            )

        if source_conversation_id is None:
            source_conversation_id = row["conversation_id"]
        elif source_conversation_id != row["conversation_id"]:
            raise ValueError("All evidence must belong to one conversation.")

        validated.append({
            "message_id": message_id,
            "conversation_id": row["conversation_id"],
            "source_role": role,
            "evidence_kind": kind,
            "quote": quote.strip(),
            "source_content": row["content"],
            "sequence_number": row["sequence_number"],
        })

    return source_conversation_id, validated


def _confirmation_matches_proposal(
    proposal: dict[str, Any],
    confirmation: dict[str, Any],
) -> bool:
    """Require a temporally adjacent, relevant user acceptance."""
    proposal_sequence = proposal.get("sequence_number")
    confirmation_sequence = confirmation.get("sequence_number")
    if (
        isinstance(proposal_sequence, int)
        and not isinstance(proposal_sequence, bool)
        and isinstance(confirmation_sequence, int)
        and not isinstance(confirmation_sequence, bool)
        and (
            confirmation_sequence <= proposal_sequence
            or confirmation_sequence - proposal_sequence > 2
        )
    ):
        return False

    proposal_text = str(proposal.get("source_content") or proposal["quote"])
    confirmation_text = str(
        confirmation.get("source_content") or confirmation["quote"]
    ).casefold()

    affirmative = re.search(
        r"\b(?:yes|yeah|yep|sure|agreed|agree|approved|accept|accepted|"
        r"confirmed|correct|exactly|sounds good|works for me|i agree|"
        r"i approve|let's use|lets use|we'll use|we will use|go with|"
        r"go ahead)\b",
        confirmation_text,
    )
    if not affirmative:
        return False

    # A bare "yes" directly after the proposal is a normal conversational
    # confirmation. Longer replies must refer to the proposed subject.
    if confirmation_sequence == proposal_sequence + 1 and re.fullmatch(
        r"\s*(?:yes|yeah|yep|sure|agreed|correct|exactly)[.! ]*\s*",
        confirmation_text,
    ):
        return True

    ignored = {
        "the", "and", "for", "with", "that", "this", "will", "would",
        "could", "should", "use", "using", "yes", "yeah", "yep", "sure",
        "agree", "agreed", "approved", "accept", "accepted", "confirmed",
        "correct", "exactly", "let", "lets", "we", "i", "it", "a", "an",
    }
    proposal_terms = _tokens(proposal_text) - ignored
    confirmation_terms = _tokens(confirmation_text) - ignored
    return bool(proposal_terms & confirmation_terms)


def _has_automatic_validation(evidence: list[dict[str, Any]]) -> bool:
    if any(
        item["evidence_kind"] == "user_statement"
        for item in evidence
    ):
        return True

    proposals = [
        item for item in evidence
        if item["evidence_kind"] == "assistant_proposal"
    ]
    confirmations = [
        item for item in evidence
        if item["evidence_kind"] == "user_confirmation"
    ]
    return any(
        _confirmation_matches_proposal(proposal, confirmation)
        for proposal in proposals
        for confirmation in confirmations
    )


def _resolve_scope(
    conn: sqlite3.Connection,
    scope: str,
    source_conversation_id: str,
    project_id: str | None,
) -> tuple[str, str | None, str | None]:
    if scope not in SCOPES:
        raise ValueError("Invalid candidate scope.")

    conversation = conn.execute(
        "SELECT project_id FROM conversations WHERE id = ?",
        (source_conversation_id,),
    ).fetchone()
    if conversation is None:
        raise ValueError("Source conversation no longer exists.")

    actual_project_id = conversation["project_id"]
    if project_id is not None and project_id != actual_project_id:
        raise ValueError("Candidate project does not match its conversation.")

    if scope == "universal":
        return scope, None, None

    if scope == "project":
        if actual_project_id is None:
            # A project-scoped candidate cannot outlive a missing project.
            return "conversation", None, source_conversation_id
        return scope, actual_project_id, None

    return scope, None, source_conversation_id


def _candidate_fingerprint(
    content: str,
    evidence: list[dict[str, str]],
) -> str:
    payload = {
        "content": _normalize(content),
        "evidence": sorted(
            (
                item["message_id"],
                item["evidence_kind"],
                _normalize(item["quote"]),
            )
            for item in evidence
        ),
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _is_negated(text: str) -> bool:
    """Conservative polarity marker for obvious direct contradictions."""
    return bool(re.search(
        r"\b(?:not|never|no|without|avoid|avoids|dislike|dislikes|hate|hates|cannot|can't|won't|don't|doesn't|isn't)\b",
        text.casefold(),
    ))


def _find_duplicate_memory(
    conn: sqlite3.Connection,
    content: str,
    category: str,
    scope: str,
    project_id: str | None,
    conversation_id: str | None,
) -> tuple[sqlite3.Row | None, str | None]:
    """Return an exact/near duplicate and whether it is exact."""

    conditions = ["status = 'active'"]
    params: list[Any] = []

    if scope == "universal":
        conditions.append("scope = 'universal'")
    elif scope == "project":
        conditions.append(
            "(scope = 'universal' OR (scope = 'project' AND project_id = ?))"
        )
        params.append(project_id)
    else:
        conditions.append(
            """
            (scope = 'universal'
             OR (scope = 'project' AND project_id = (
                 SELECT project_id FROM conversations WHERE id = ?
             ))
             OR (scope = 'conversation' AND conversation_id = ?))
            """
        )
        params.extend((conversation_id, conversation_id))

    rows = conn.execute(
        "SELECT * FROM memories WHERE " + " AND ".join(conditions),
        params,
    ).fetchall()

    normalized = _normalize(content)
    candidate_terms = _tokens(content)
    related = None

    for row in rows:
        existing = _normalize(row["content"])
        if existing == normalized:
            return row, "exact"

        if row["category"] != category:
            continue

        existing_terms = _tokens(row["content"])
        if not candidate_terms or not existing_terms:
            continue

        candidate_negated = _is_negated(content)
        existing_negated = _is_negated(row["content"])
        negation_terms = {
            "not", "never", "no", "without", "avoid", "avoids",
            "dislike", "dislikes", "hate", "hates", "cannot",
            "can", "t", "won", "don", "does", "doesn", "isn",
        }
        candidate_base = candidate_terms - negation_terms
        existing_base = existing_terms - negation_terms
        if not candidate_base or not existing_base:
            continue

        union = candidate_base | existing_base
        similarity = len(candidate_base & existing_base) / len(union)
        length_ratio = (
            min(len(candidate_base), len(existing_base))
            / max(len(candidate_base), len(existing_base))
        )
        if similarity >= 0.65 and candidate_negated != existing_negated:
            return row, "conflict"
        if similarity >= 0.92 and length_ratio >= 0.85:
            return row, "near"
        if similarity >= 0.65:
            related = row

    return related, "related" if related is not None else None


def _insert_sources(
    conn: sqlite3.Connection,
    candidate_id: str,
    evidence: list[dict[str, str]],
) -> None:
    for item in evidence:
        conn.execute(
            """
            INSERT INTO memory_candidate_sources (
                id, candidate_id, conversation_id, message_id,
                source_role, evidence_kind, quote
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid4()),
                candidate_id,
                item["conversation_id"],
                item["message_id"],
                item["source_role"],
                item["evidence_kind"],
                item["quote"],
            ),
        )


def _promote_candidate(
    conn: sqlite3.Connection,
    candidate: sqlite3.Row,
    evidence: list[dict[str, str]],
    *,
    manually_approved: bool = False,
) -> str:
    duplicate, duplicate_kind = _find_duplicate_memory(
        conn,
        candidate["content"],
        candidate["category"],
        candidate["scope"],
        candidate["project_id"],
        candidate["conversation_id"],
    )

    if duplicate is not None and duplicate_kind == "exact":
        # Exact duplicates share one canonical memory while preserving
        # every independently verified source as provenance.
        for item in evidence:
            conn.execute(
                """
                INSERT INTO memory_sources (
                    id, memory_id, conversation_id, message_id, note
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    str(uuid4()),
                    duplicate["id"],
                    item["conversation_id"],
                    item["message_id"],
                    f'{item["evidence_kind"]}: {item["quote"]}',
                ),
            )

        conn.execute(
            """
            UPDATE memory_candidates
            SET status = 'duplicate',
                validation_note = ?,
                promoted_memory_id = ?,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id = ?
            """,
            (
                "Exact duplicate of an existing active memory.",
                duplicate["id"],
                candidate["id"],
            ),
        )
        return duplicate["id"]

    if (
        duplicate is not None
        and duplicate_kind in {"near", "related", "conflict"}
        and not manually_approved
    ):
        # Similarity and polarity checks are advisory safeguards. They must
        # never merge or overwrite distinct memories automatically. A human
        # reviewer may explicitly approve the candidate as a separate memory.
        if duplicate_kind == "conflict":
            note = (
                "A conflicting memory exists. Kept pending for explicit review."
            )
        elif duplicate_kind == "near":
            note = (
                "A near-duplicate memory exists. Kept pending for explicit review."
            )
        else:
            note = (
                "A related memory already exists. Kept pending to avoid an unsafe automatic merge."
            )
        conn.execute(
            """
            UPDATE memory_candidates
            SET validation_note = ?,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id = ?
            """,
            (note, candidate["id"]),
        )
        return None

    metadata = {
        "origin": "memory_candidate",
        "candidate_id": candidate["id"],
        "source_conversation_id": candidate["source_conversation_id"],
        "evidence_validation": (
            "manually_approved" if manually_approved else "source_verified"
        ),
    }
    memory_id = str(uuid4())

    conn.execute(
        """
        INSERT INTO memories (
            id, content, category, scope, project_id, conversation_id,
            importance, confidence, status, metadata_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
        """,
        (
            memory_id,
            candidate["content"],
            candidate["category"],
            candidate["scope"],
            candidate["project_id"],
            candidate["conversation_id"],
            candidate["importance"],
            candidate["confidence"],
            json.dumps(metadata, ensure_ascii=False),
        ),
    )

    for item in evidence:
        conn.execute(
            """
            INSERT INTO memory_sources (
                id, memory_id, conversation_id, message_id, note
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                str(uuid4()),
                memory_id,
                item["conversation_id"],
                item["message_id"],
                f'{item["evidence_kind"]}: {item["quote"]}',
            ),
        )

    note = (
        "Manually approved after review."
        if manually_approved
        else "Exact source quotes verified; user evidence present."
    )
    conn.execute(
        """
        UPDATE memory_candidates
        SET status = 'validated',
            validation_note = ?,
            promoted_memory_id = ?,
            updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
        WHERE id = ?
        """,
        (note, memory_id, candidate["id"]),
    )
    return memory_id


def create_memory_candidate(
    content: str,
    evidence: list[dict[str, Any]],
    *,
    category: str = "general",
    scope: str = "conversation",
    importance: float = 0.5,
    confidence: float = 0.5,
    metadata: dict[str, Any] | None = None,
    path=None,
) -> dict[str, Any]:
    """Store a candidate and promote it only when evidence is verified."""

    if not isinstance(content, str) or not content.strip():
        raise ValueError("Candidate content cannot be empty.")
    content = content.strip()
    if len(content) > 1000:
        raise ValueError("Candidate content cannot exceed 1000 characters.")
    if not isinstance(category, str) or not category.strip():
        raise ValueError("Candidate category cannot be empty.")
    category = category.strip().lower()[:80]
    importance = _score(importance, "Importance")
    confidence = _score(confidence, "Confidence")
    metadata_json = _json_object(metadata, "Metadata")

    candidate_id = str(uuid4())

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        source_conversation_id, validated_evidence = _validate_evidence(
            conn,
            evidence,
        )
        resolved_scope, project_id, owner_conversation_id = _resolve_scope(
            conn,
            scope,
            source_conversation_id,
            None,
        )
        extraction_key = _candidate_fingerprint(
            content,
            validated_evidence,
        )

        existing = conn.execute(
            "SELECT * FROM memory_candidates WHERE extraction_key = ?",
            (extraction_key,),
        ).fetchone()
        if existing is not None:
            return _row_to_candidate(
                existing,
                _get_sources(conn, existing["id"]),
            )

        conn.execute(
            """
            INSERT INTO memory_candidates (
                id, content, category, scope, project_id, conversation_id,
                source_conversation_id, importance, confidence,
                status, validation_note, extraction_key, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)
            """,
            (
                candidate_id,
                content,
                category,
                resolved_scope,
                project_id,
                owner_conversation_id,
                source_conversation_id,
                importance,
                confidence,
                "Awaiting evidence validation.",
                extraction_key,
                metadata_json,
            ),
        )
        _insert_sources(conn, candidate_id, validated_evidence)

        candidate = conn.execute(
            "SELECT * FROM memory_candidates WHERE id = ?",
            (candidate_id,),
        ).fetchone()

        if _has_automatic_validation(validated_evidence):
            _promote_candidate(
                conn,
                candidate,
                validated_evidence,
            )
        else:
            conn.execute(
                """
                UPDATE memory_candidates
                SET validation_note = ?
                WHERE id = ?
                """,
                (
                    "Assistant-only evidence is not sufficient for automatic promotion.",
                    candidate_id,
                ),
            )

        result = conn.execute(
            "SELECT * FROM memory_candidates WHERE id = ?",
            (candidate_id,),
        ).fetchone()
        return _row_to_candidate(
            result,
            _get_sources(conn, candidate_id),
        )


def get_memory_candidate(candidate_id: str, path=None):
    with connect(path) as conn:
        row = conn.execute(
            "SELECT * FROM memory_candidates WHERE id = ?",
            (candidate_id,),
        ).fetchone()
        if row is None:
            return None
        return _row_to_candidate(row, _get_sources(conn, candidate_id))


def list_memory_candidates(
    *,
    status: str | None = "pending",
    conversation_id: str | None = None,
    limit: int = 100,
    path=None,
) -> list[dict[str, Any]]:
    if status is not None and status not in STATUSES:
        raise ValueError("Invalid candidate status.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise ValueError("Limit must be between 1 and 500.")
    if conversation_id is not None and (
        not isinstance(conversation_id, str) or not conversation_id.strip()
    ):
        raise ValueError("Conversation ID cannot be empty.")

    conditions = []
    params: list[Any] = []
    if status is not None:
        conditions.append("status = ?")
        params.append(status)
    if conversation_id is not None:
        conditions.append("source_conversation_id = ?")
        params.append(conversation_id)

    query = "SELECT * FROM memory_candidates"
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
    params.append(limit)

    with connect(path) as conn:
        rows = conn.execute(query, params).fetchall()
        return [
            _row_to_candidate(row, _get_sources(conn, row["id"]))
            for row in rows
        ]


def review_memory_candidate(
    candidate_id: str,
    action: str,
    *,
    note: str | None = None,
    path=None,
) -> dict[str, Any] | None:
    """Manually approve or reject a pending candidate."""

    if action not in {"approve", "reject"}:
        raise ValueError("Action must be 'approve' or 'reject'.")

    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        candidate = conn.execute(
            "SELECT * FROM memory_candidates WHERE id = ?",
            (candidate_id,),
        ).fetchone()
        if candidate is None:
            return None
        if candidate["status"] != "pending":
            raise ValueError("Only pending candidates can be reviewed.")

        sources = _get_sources(conn, candidate_id)
        evidence = [
            {
                "message_id": source["message_id"],
                "conversation_id": source["conversation_id"],
                "source_role": source["source_role"],
                "evidence_kind": source["evidence_kind"],
                "quote": source["quote"],
            }
            for source in sources
        ]

        # Recheck source rows; deleted messages leave NULL references and
        # cannot be used to promote an automatically extracted candidate.
        if action == "approve":
            if any(not item["message_id"] for item in evidence):
                raise ValueError("Candidate evidence is no longer fully available.")
            source_conversation_id, checked = _validate_evidence(
                conn,
                [
                    {
                        "message_id": item["message_id"],
                        "quote": item["quote"],
                        "kind": item["evidence_kind"],
                    }
                    for item in evidence
                ],
            )
            _promote_candidate(
                conn,
                candidate,
                checked,
                manually_approved=True,
            )
        else:
            conn.execute(
                """
                UPDATE memory_candidates
                SET status = 'rejected',
                    validation_note = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE id = ?
                """,
                ((note or "Rejected during review.")[:1000], candidate_id),
            )

        row = conn.execute(
            "SELECT * FROM memory_candidates WHERE id = ?",
            (candidate_id,),
        ).fetchone()
        return _row_to_candidate(row, _get_sources(conn, candidate_id))
