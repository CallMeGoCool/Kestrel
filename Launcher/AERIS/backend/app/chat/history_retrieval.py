"""Keyword-based retrieval of original messages from older conversation history."""

import re
from typing import Any


STOP_WORDS = {
    "a", "an", "the", "and", "or", "but", "is", "am", "are", "was",
    "were", "be", "been", "being", "to", "of", "in", "on", "at", "for",
    "from", "with", "by", "as", "it", "its", "this", "that", "these",
    "those", "i", "me", "my", "we", "our", "you", "your", "what",
    "which", "who", "when", "where", "why", "how", "do", "does", "did",
    "have", "has", "had", "can", "could", "will", "would", "should",
    "about", "into", "also", "just", "like", "remember", "recall",
}

DEFAULT_MAX_RESULTS = 4
DEFAULT_TOKEN_BUDGET = 500
DEFAULT_RECENT_MESSAGES_TO_SKIP = 8
DEFAULT_MIN_RELEVANCE = 0.16
MAX_EXCERPT_CHARS = 1800


def _terms(text: str) -> set[str]:
    if not isinstance(text, str):
        return set()
    return {
        word
        for word in re.findall(r"\w+", text.casefold())
        if len(word) > 1 and word not in STOP_WORDS
    }


def _score(query_terms: set[str], content: str) -> float:
    message_terms = _terms(content)
    if not query_terms or not message_terms:
        return 0.0
    matched = query_terms & message_terms
    if not matched:
        return 0.0
    coverage = len(matched) / len(query_terms)
    jaccard = len(matched) / len(query_terms | message_terms)
    return coverage * 0.8 + jaccard * 0.2


def _excerpt(content: str, query_terms: set[str]) -> str:
    if len(content) <= MAX_EXCERPT_CHARS:
        return content
    folded = content.casefold()
    positions = [
        folded.find(term)
        for term in query_terms
        if folded.find(term) >= 0
    ]
    center = min(positions) if positions else 0
    start = max(0, center - MAX_EXCERPT_CHARS // 3)
    end = min(len(content), start + MAX_EXCERPT_CHARS)
    start = max(0, end - MAX_EXCERPT_CHARS)
    prefix = "…" if start else ""
    suffix = "…" if end < len(content) else ""
    return prefix + content[start:end] + suffix


def _estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 2) // 3)


def retrieve_historical_messages(
    history: list[dict[str, Any]],
    query: str,
    *,
    max_results: int = DEFAULT_MAX_RESULTS,
    token_budget: int = DEFAULT_TOKEN_BUDGET,
    recent_messages_to_skip: int = DEFAULT_RECENT_MESSAGES_TO_SKIP,
    min_relevance: float = DEFAULT_MIN_RELEVANCE,
) -> list[dict[str, Any]]:
    """Find older source messages relevant to the current user request.

    The search is deliberately local and lexical. It returns bounded excerpts
    with stable source IDs and sequence numbers; it never edits source records.
    """
    if not isinstance(history, list):
        raise ValueError("history must be a list.")
    if not isinstance(query, str):
        raise ValueError("query must be a string.")
    for name, value in (
        ("max_results", max_results),
        ("token_budget", token_budget),
        ("recent_messages_to_skip", recent_messages_to_skip),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} must be a non-negative integer.")
    if max_results < 1 or token_budget < 1:
        raise ValueError("max_results and token_budget must be positive.")

    query_terms = _terms(query)
    if not query_terms:
        return []

    latest_sequence = max(
        (
            int(item.get("sequence_number") or 0)
            for item in history
            if isinstance(item, dict)
        ),
        default=0,
    )
    cutoff = latest_sequence - recent_messages_to_skip

    ranked = []
    for message in history:
        if not isinstance(message, dict):
            continue
        if message.get("role") not in {"user", "assistant"}:
            continue
        sequence = message.get("sequence_number")
        if (
            not isinstance(sequence, int)
            or isinstance(sequence, bool)
            or sequence > cutoff
        ):
            continue
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        relevance = _score(query_terms, content)
        if relevance >= min_relevance:
            ranked.append((relevance, sequence, message))

    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)

    selected = []
    used_tokens = 0
    for relevance, sequence, message in ranked:
        excerpt = _excerpt(message["content"], query_terms)
        cost = _estimate_tokens(excerpt) + 16
        if used_tokens + cost > token_budget:
            continue
        selected.append({
            "id": message.get("id"),
            "sequence_number": sequence,
            "role": message["role"],
            "content": excerpt,
            "relevance_score": round(relevance, 4),
        })
        used_tokens += cost
        if len(selected) >= max_results:
            break

    selected.sort(key=lambda item: item["sequence_number"])
    return selected
