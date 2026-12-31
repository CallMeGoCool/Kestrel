"""Background conversation summarisation and memory maintenance worker."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

from app.chat.conversations import get_conversation, get_messages
from app.chat.summarization import summarize_conversation_hierarchical
from app.project_summaries import summarize_project
from app.projects import list_projects, list_project_conversations
from app.chat.context_manager import estimate_tokens
from app.memory.extraction import (
    MEMORY_EXTRACTION_SYSTEM_PROMPT,
    extract_memory_candidates,
)
from app.memory.jobs import (
    advance_memory_extraction_cursor,
    claim_next_maintenance_job,
    complete_maintenance_job,
    enqueue_existing_conversations,
    enqueue_conversation_maintenance,
    fail_maintenance_job,
    get_maintenance_state,
    has_unfinished_maintenance_jobs,
    prune_completed_maintenance_jobs,
    recover_interrupted_jobs,
)
from app.models.base import ModelProvider
from app.services.chat_activity import chat_activity


MAINTENANCE_CHAT_IDLE_SECONDS = 120
OLLAMA_UNLOAD_IDLE_SECONDS = 60


logger = logging.getLogger(__name__)

DEFAULT_MAINTENANCE_CONTEXT = 4096
MAX_MAINTENANCE_CONTEXT = 8192
EXTRACTION_BATCH_MESSAGES = 24
EXTRACTION_BATCH_CHARS = 12_000


def _extraction_batch_char_budget(context_length: int) -> int:
    """Reserve room for the extraction prompt, model output and safety margin."""

    if (
        isinstance(context_length, bool)
        or not isinstance(context_length, int)
        or context_length < 1
    ):
        raise ValueError("Context length must be a positive integer.")

    output_reserve = min(1024, max(256, context_length // 4))
    system_tokens = estimate_tokens([{
        "role": "system",
        "content": MEMORY_EXTRACTION_SYSTEM_PROMPT,
    }])
    available_tokens = (
        context_length - output_reserve - 256 - system_tokens - 512
    )

    # Keep a small minimum chunk for low-context models. If even this
    # minimum cannot fit, the provider will report the generation error and
    # the persistent job will retry rather than advancing its cursor.
    return max(512, min(EXTRACTION_BATCH_CHARS, available_tokens * 4))


def _build_extraction_batches(
    messages: list[dict[str, Any]],
    *,
    max_chars: int = EXTRACTION_BATCH_CHARS,
) -> list[list[dict[str, Any]]]:
    """Split source messages into bounded batches without changing IDs."""

    if (
        isinstance(max_chars, bool)
        or not isinstance(max_chars, int)
        or max_chars < 1
    ):
        raise ValueError("Maximum batch characters must be positive.")

    batches = []
    current = []
    current_chars = 0

    for message in messages:
        content = message.get("content", "")
        if not isinstance(content, str) or not content.strip():
            continue

        # Split very long messages into contiguous chunks. Each chunk keeps
        # the original message ID, and every quote remains a substring of
        # the persisted source message. Never silently discard the tail.
        chunks = [
            content[index:index + max_chars]
            for index in range(0, len(content), max_chars)
        ]
        for chunk in chunks:
            item = {
                "id": message["id"],
                "role": message["role"],
                "content": chunk,
                "sequence_number": message.get("sequence_number"),
            }

            if current and (
                len(current) >= EXTRACTION_BATCH_MESSAGES
                or current_chars + len(chunk) > max_chars
            ):
                batches.append(current)
                current = []
                current_chars = 0

            current.append(item)
            current_chars += len(chunk)

    if current:
        batches.append(current)

    return batches


@asynccontextmanager
async def _maintenance_generation_slot(coordinator):
    if coordinator is None:
        yield
        return
    # Background summarisation/extraction starts only after two quiet minutes.
    # Re-check before each model stage so a returning user takes priority.
    await chat_activity.wait_until_idle(
        idle_seconds=MAINTENANCE_CHAT_IDLE_SECONDS,
    )
    async with coordinator.maintenance_slot():
        yield


async def process_conversation_maintenance_job(
    job: dict[str, Any],
    provider: ModelProvider,
    *,
    path=None,
    generation_coordinator=None,
) -> dict[str, Any]:
    """
    Summarise a conversation and extract memories through the newest active segment checkpoint.

    The caller must hold the shared model-generation slot. This function is
    intentionally separate so it can be tested without starting the worker.
    """

    conversation_id = job.get("conversation_id")
    model = job.get("model")

    if not isinstance(conversation_id, str) or not conversation_id:
        raise ValueError("Maintenance job has no conversation ID.")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Maintenance job has no model.")

    conversation = get_conversation(conversation_id, path=path)
    if conversation is None:
        return {
            "conversation_id": conversation_id,
            "status": "conversation_missing",
            "memory_candidates": 0,
        }

    # A conversation's selected model is the source of truth if it changed
    # after the maintenance job was queued.
    selected_model = conversation.get("model") or model

    try:
        discovered_context = await provider.get_context_length(selected_model)
    except Exception:
        logger.exception(
            "Could not discover maintenance context length for %s",
            conversation_id,
        )
        discovered_context = None

    if (
        isinstance(discovered_context, int)
        and not isinstance(discovered_context, bool)
        and discovered_context > 0
    ):
        context_length = min(
            discovered_context,
            MAX_MAINTENANCE_CONTEXT,
        )
    else:
        context_length = DEFAULT_MAINTENANCE_CONTEXT

    history = get_messages(conversation_id, path=path)

    if history:
        # Release the model slot after summarisation so waiting chats run.
        async with _maintenance_generation_slot(generation_coordinator):
            await summarize_conversation_hierarchical(
                conversation_id=conversation_id,
                history=history,
                provider=provider,
                model=selected_model,
                context_length=context_length,
                keep_alive="5m",
                path=path,
            )

    # Memory extraction follows the newest persisted source message, not the
    # summary checkpoint. This lets startup backfill cover older/short chats
    # that predate summary segments or never reached the summarisation threshold.
    project_summary_updated = False
    project_id = conversation.get("project_id")
    if project_id:
        async with _maintenance_generation_slot(generation_coordinator):
            project_summary_updated = await summarize_project(
                project_id,
                provider,
                selected_model,
                context_length,
                keep_alive="5m",
                path=path,
            ) is not None

    target_sequence = max(
        (
            message["sequence_number"]
            for message in history
            if (
                isinstance(message.get("sequence_number"), int)
                and not isinstance(message.get("sequence_number"), bool)
                and message.get("role") in {"user", "assistant"}
            )
        ),
        default=0,
    )

    stats = {
        "conversation_id": conversation_id,
        "status": "completed",
        "summary_checkpoint": target_sequence or None,
        "project_summary_updated": project_summary_updated,
        "memory_candidates": 0,
        "validated_memories": 0,
        "pending_candidates": 0,
        "duplicate_candidates": 0,
        "invalid_candidates": 0,
    }

    if target_sequence < 1:
        return stats

    state = get_maintenance_state(conversation_id, path=path) or {}
    cursor = state.get("last_memory_sequence", 0)
    if (
        not isinstance(cursor, int)
        or isinstance(cursor, bool)
        or cursor < 0
    ):
        cursor = 0

    if target_sequence <= cursor:
        return stats

    source_messages = [
        message
        for message in history
        if (
            isinstance(message.get("sequence_number"), int)
            and not isinstance(message.get("sequence_number"), bool)
            and cursor < message["sequence_number"] <= target_sequence
            and message.get("role") in {"user", "assistant"}
        )
    ]

    batches = _build_extraction_batches(
        source_messages,
        max_chars=_extraction_batch_char_budget(context_length),
    )

    for batch in batches:
        async with _maintenance_generation_slot(generation_coordinator):
            batch_stats = await extract_memory_candidates(
                provider,
                selected_model,
                batch,
                project_id=conversation.get("project_id"),
                context_length=context_length,
                path=path,
            )

        stats["memory_candidates"] += batch_stats["extracted"]
        stats["validated_memories"] += batch_stats["validated"]
        stats["pending_candidates"] += batch_stats["pending"]
        stats["duplicate_candidates"] += batch_stats["duplicate"]
        stats["invalid_candidates"] += batch_stats["invalid"]

    # Advance only after every batch succeeds. This is important when one
    # oversized source message spans multiple batches: sequence numbers do
    # not distinguish its chunks. Replayed earlier batches are idempotent.
    advance_memory_extraction_cursor(
        conversation_id,
        target_sequence,
        path=path,
    )

    return stats


def enqueue_project_summary_refreshes(*, path=None) -> int:
    """Queue one existing member conversation per project for aggregate refresh."""
    queued = 0
    for project in list_projects(path=path):
        for conversation in list_project_conversations(project["id"], path=path):
            model = conversation.get("model")
            if not model:
                continue
            try:
                enqueue_conversation_maintenance(
                    conversation["id"], model, priority=20, path=path
                )
                queued += 1
                break
            except Exception:
                logger.exception(
                    "Could not queue project summary refresh for %s",
                    project["id"],
                )
    return queued


async def maintenance_worker_loop(
    provider: ModelProvider,
    stop_event: asyncio.Event,
    *,
    poll_interval: float = 1.0,
    path=None,
) -> None:
    """
    Process persisted maintenance jobs until shutdown.

    The worker shares the chat engine's generation semaphore. It never
    interrupts a running chat response; it waits for the next safe point.
    """

    if poll_interval <= 0:
        raise ValueError("poll_interval must be positive.")

    await asyncio.to_thread(recover_interrupted_jobs, path=path)
    await asyncio.to_thread(prune_completed_maintenance_jobs, path=path)
    await asyncio.to_thread(enqueue_existing_conversations, path=path)
    await asyncio.to_thread(enqueue_project_summary_refreshes, path=path)

    while not stop_event.is_set():
        job = await asyncio.to_thread(
            claim_next_maintenance_job,
            path=path,
        )

        if job is None:
            # Only release runners after all queued maintenance is finished
            # and no interactive chat stream is active.
            if (
                not chat_activity.active_count
                and not await asyncio.to_thread(
                    has_unfinished_maintenance_jobs,
                    path=path,
                )
            ):
                from app.services.gpu_resource_manager import gpu_resources

                await gpu_resources.release_ollama_models_if_idle(
                    idle_seconds=OLLAMA_UNLOAD_IDLE_SECONDS,
                )

            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=poll_interval,
                )
            except asyncio.TimeoutError:
                continue
            break

        try:
            from app.chat.engine import _GENERATION_SLOT

            await process_conversation_maintenance_job(
                job,
                provider,
                path=path,
                generation_coordinator=_GENERATION_SLOT,
            )

            await asyncio.to_thread(
                complete_maintenance_job,
                job["id"],
                path=path,
            )

        except asyncio.CancelledError:
            # A process shutdown will recover this running job on next start.
            raise

        except Exception as exc:
            logger.exception(
                "Background maintenance failed for conversation %s",
                job.get("conversation_id"),
            )
            await asyncio.to_thread(
                fail_maintenance_job,
                job["id"],
                str(exc),
                path=path,
            )
