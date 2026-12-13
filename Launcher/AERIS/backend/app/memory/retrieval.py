
"""Lightweight, scope-aware memory retrieval for AERIS."""

import math
import re
from datetime import datetime, timezone
from typing import Any


from app.memory.service import list_memories


# Common words that contribute little to memory relevance.
STOP_WORDS = {
    "a", "an", "the", "and", "or", "but",
    "is", "am", "are", "was", "were", "be",
    "been", "being", "to", "of", "in", "on",
    "at", "for", "from", "with", "by", "as",
    "it", "its", "this", "that", "these", "those",
    "i", "me", "my", "mine", "we", "our",
    "you", "your", "he", "she", "they", "them",
    "his", "her", "their", "what", "which",
    "who", "when", "where", "why", "how",
    "do", "does", "did", "have", "has", "had",
    "can", "could", "will", "would", "should",
    "may", "might", "must", "not", "no", "yes",
    "if", "then", "than", "so", "very",
    "about", "into", "also", "just", "like",
}


DEFAULT_TOKEN_BUDGET = 1200
DEFAULT_MAX_MEMORIES = 20

# A memory loses half its freshness score every 180 days.
FRESHNESS_HALF_LIFE_DAYS = 180


def _tokenize(text: str) -> set[str]:
    """Convert text into meaningful, unique search terms."""

    if not isinstance(text, str):
        return set()

    words = re.findall(r"\w+", text.casefold(), flags=re.UNICODE)

    return {
        word
        for word in words
        if len(word) > 1 and word not in STOP_WORDS
    }


def _parse_datetime(value: Any) -> datetime | None:
    """Parse ISO timestamps and normalize them to UTC."""

    if not isinstance(value, str) or not value.strip():
        return None

    try:
        parsed = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00")
        )

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)

        return parsed.astimezone(timezone.utc)

    except (ValueError, TypeError):
        return None


def _is_expired(
    memory: dict[str, Any],
    now: datetime,
) -> bool:
    """Determine whether a memory has passed its expiry time."""

    expires_at = _parse_datetime(memory.get("expires_at"))

    if expires_at is None:
        return False

    return expires_at <= now


def _estimate_tokens(text: str) -> int:
    """
    Estimate token usage using approximately four characters per token.

    This is a lightweight budget estimate, not an exact tokenizer.
    """

    if not text:
        return 0

    return max(1, math.ceil(len(text) / 4))


def _relevance_score(
    query_terms: set[str],
    memory: dict[str, Any],
) -> float:
    """
    Calculate keyword relevance between the query and a memory.

    Combines query-term coverage and Jaccard similarity.
    """

    if not query_terms:
        return 0.0

    content = memory.get("content", "")
    category = memory.get("category", "")

    memory_terms = _tokenize(
        f"{content} {category}"
    )

    if not memory_terms:
        return 0.0

    matched = query_terms & memory_terms

    if not matched:
        return 0.0

    coverage = len(matched) / len(query_terms)

    union = query_terms | memory_terms
    jaccard = len(matched) / len(union)

    # Query coverage matters more than total vocabulary similarity.
    return min(1.0, (coverage * 0.75) + (jaccard * 0.25))


def _freshness_score(
    memory: dict[str, Any],
    now: datetime,
) -> float:
    """Calculate freshness using the memory's last update time."""

    updated_at = _parse_datetime(memory.get("updated_at"))

    if updated_at is None:
        return 0.5

    age_days = max(
        0.0,
        (now - updated_at).total_seconds() / 86400,
    )

    return 0.5 ** (
        age_days / FRESHNESS_HALF_LIFE_DAYS
    )


def _score_memory(
    memory: dict[str, Any],
    relevance: float,
    now: datetime,
) -> float:
    """Combine relevance and memory quality into one ranking score."""

    importance = float(memory.get("importance", 0.5))
    confidence = float(memory.get("confidence", 0.5))
    freshness = _freshness_score(memory, now)

    score = (
        relevance * 0.55
        + importance * 0.20
        + confidence * 0.15
        + freshness * 0.10
    )

    return round(score, 6)


def _is_duplicate(
    candidate: dict[str, Any],
    selected: list[dict[str, Any]],
) -> bool:
    """Detect exact or extremely similar memory content."""

    candidate_content = candidate.get("content", "")
    candidate_normalized = " ".join(
        candidate_content.casefold().split()
    )

    candidate_terms = _tokenize(candidate_content)

    for existing in selected:
        existing_content = existing.get("content", "")
        existing_normalized = " ".join(
            existing_content.casefold().split()
        )

        # Exact match after whitespace/case normalization.
        if candidate_normalized == existing_normalized:
            return True

        existing_terms = _tokenize(existing_content)

        if not candidate_terms or not existing_terms:
            continue

        intersection = candidate_terms & existing_terms
        union = candidate_terms | existing_terms

        similarity = len(intersection) / len(union)

        # Avoid merging short memories with unrelated longer ones.
        length_ratio = (
            min(len(candidate_terms), len(existing_terms))
            / max(len(candidate_terms), len(existing_terms))
        )

        if similarity >= 0.92 and length_ratio >= 0.85:
            return True

    return False


def retrieve_memories(
    query: str,
    *,
    conversation_id: str | None = None,
    project_id: str | None = None,
    token_budget: int = DEFAULT_TOKEN_BUDGET,
    max_memories: int = DEFAULT_MAX_MEMORIES,
    min_relevance: float = 0.05,
    now: datetime | None = None,
    path: str | None = None,
) -> list[dict[str, Any]]:
    """
    Retrieve the most relevant accessible memories.

    Pipeline:
    1. Retrieve scope-accessible active memories.
    2. Remove expired memories.
    3. Calculate relevance.
    4. Rank by combined quality score.
    5. Remove near-duplicates.
    6. Select memories within the token budget.

    Returned memories include:
    - retrieval_score
    - relevance_score
    - token_estimate

    Original stored memory records are never modified.
    """

    if not isinstance(query, str):
        raise ValueError("Query must be a string.")

    if (
        isinstance(token_budget, bool)
        or not isinstance(token_budget, int)
        or token_budget < 1
    ):
        raise ValueError("Token budget must be a positive integer.")

    if (
        isinstance(max_memories, bool)
        or not isinstance(max_memories, int)
        or max_memories < 1
    ):
        raise ValueError("Maximum memories must be a positive integer.")

    if isinstance(min_relevance, bool):
        raise ValueError("Minimum relevance must be between 0 and 1.")

    try:
        min_relevance = float(min_relevance)
    except (TypeError, ValueError):
        raise ValueError("Minimum relevance must be between 0 and 1.")

    if not math.isfinite(min_relevance) or not 0 <= min_relevance <= 1:
        raise ValueError("Minimum relevance must be between 0 and 1.")

    query_terms = _tokenize(query)

    # No meaningful search terms means no memories are injected.
    if not query_terms:
        return []

    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)

    # Uses the existing scope-aware access-control layer.
    memories = list_memories(
        conversation_id=conversation_id,
        project_id=project_id,
        status="active",
        limit=500,
        path=path,
    )

    ranked: list[dict[str, Any]] = []

    for memory in memories:

        if _is_expired(memory, now):
            continue

        relevance = _relevance_score(
            query_terms,
            memory,
        )

        if relevance < min_relevance:
            continue

        result = dict(memory)

        result["relevance_score"] = round(relevance, 6)
        result["retrieval_score"] = _score_memory(
            memory,
            relevance,
            now,
        )

        result["token_estimate"] = _estimate_tokens(
            memory.get("content", "")
        )

        ranked.append(result)

    # Highest overall score first.
    ranked.sort(
        key=lambda item: (
            item["retrieval_score"],
            item["relevance_score"],
            item["importance"],
            item["confidence"],
        ),
        reverse=True,
    )

    selected: list[dict[str, Any]] = []
    used_tokens = 0

    for memory in ranked:

        if len(selected) >= max_memories:
            break

        if _is_duplicate(memory, selected):
            continue

        estimated_tokens = memory["token_estimate"]

        if used_tokens + estimated_tokens > token_budget:
            continue

        selected.append(memory)
        used_tokens += estimated_tokens

    return selected
