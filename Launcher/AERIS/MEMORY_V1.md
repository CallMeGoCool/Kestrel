# AERIS Memory V1

Memory V1 is implemented in the backend. It combines layered conversation
summaries, evidence-backed memory extraction, scoped memory storage and
restart-safe background maintenance.

## Information layers

AERIS keeps three different kinds of information separate:

1. **Original messages** are the source of truth. They remain in the
   conversation database and are not deleted by summarisation.
2. **Conversation summaries** are compact working context:
   - Lightweight summaries are updated incrementally with thinking disabled.
   - Deep summaries consolidate the deep historical summary, the latest
     lightweight summary and newly eligible messages with thinking enabled.
   - A deep consolidation absorbs and then removes the lightweight and legacy
     summary rows. If cleanup fails, the persisted deep summary remains valid.
3. **Persistent memories** are individually retrievable facts, preferences,
   requirements and decisions. They are not a replacement for the original
   transcript or the conversation summary.

The chat context builder gives the current user message and assistant
instructions priority, then includes deep and lightweight summaries, relevant
validated memories and as much recent original history as fits the token
budget.

## Candidate extraction and validation

Memory extraction runs against original persisted messages up to the latest
deep-summary checkpoint. It does not extract from an assistant-written summary
alone.

The extraction model must return a concise candidate and exact evidence
references. Each evidence quote is checked against the original message ID,
role and stored content before it can be used.

Evidence kinds:

- `user_statement`: a direct statement from a user message.
- `assistant_proposal`: a proposal from an assistant message.
- `user_confirmation`: an explicit confirmation in a user message.

Assistant-only proposals stay pending. A user statement can be promoted after
its exact quote is verified. An assistant proposal requires a user
confirmation as well. A manually reviewed candidate can be approved or
rejected through the memory API.

The extraction model's scope is advisory. Only preference and personal-context
categories may be promoted to universal scope automatically. Other candidates
are kept project-scoped when a project is attached, otherwise conversation-
scoped. A project-scoped request without a project is narrowed to the current
conversation.

Candidates that exactly duplicate an existing memory are linked to that
memory and their new evidence is added to its provenance. Near-duplicates are
not merged automatically. Obvious polarity conflicts, such as a positive and
negative version of the same preference, remain pending for explicit review.
This conservative rule avoids silently overwriting a user's earlier statement.

Each promoted memory retains source references in `memory_sources`. Candidate
evidence is retained separately in `memory_candidate_sources`. If a source
conversation is deleted, universal/project memories can survive while their
message references are nulled by the database's foreign-key policy.

## Background maintenance

A persistent SQLite queue stores one active maintenance job per conversation.
The worker starts with a recovery pass for interrupted jobs, prunes old
completed job records and performs a bounded startup sweep for existing
conversations that have enough unprocessed messages or a deep summary whose
memory extraction cursor has not caught up.

New completed chat responses enqueue maintenance automatically. Jobs are
coalesced per conversation and ordered by priority. Failures use bounded retry
backoff; after the retry limit they become inspectable terminal failures.

The worker shares the chat engine's generation coordinator. Active chats have
priority over waiting maintenance work. Maintenance yields the model slot
between summarisation and extraction batches, so it does not hold the model
while doing SQLite bookkeeping and it does not interrupt an active response.

Long messages are split into contiguous extraction chunks without dropping
their tails. Batch sizes are adjusted to the selected model's available
context, reserving room for the extraction instructions, source metadata,
model output and a safety margin. The extraction cursor advances only after
every batch succeeds. If a later batch fails, already completed batches can
safely be replayed because candidate extraction is idempotent.

## Model and thinking policy

The conversation's selected model is used for chat, summarisation and memory
extraction. No separate memory model is configured.

| Workload | Thinking |
| --- | --- |
| Chat response | Follows the chat request setting |
| Lightweight summary | Off |
| Deep consolidation | On |
| Memory extraction | On |

The worker uses the provider-reported context length when available, capped at
8192 tokens, and falls back to 4096 when model metadata is unavailable.

## Inspection and review API

All routes are mounted under `/api`:

- `GET /memory/candidates?status=pending&limit=100` lists candidate records.
- `POST /memory/candidates/{candidate_id}/review` accepts
  `{"action":"approve"}` or `{"action":"reject","note":"..."}`.
- `GET /memory/jobs?status=pending` inspects maintenance jobs.
- `POST /memory/jobs/{job_id}/retry` retries a terminally failed job.
- `GET /memory/conversations/{conversation_id}/maintenance` returns the
  extraction cursor, last maintenance timestamp/error and recent jobs.

These endpoints are local-backend inspection and review surfaces. The frontend
for candidate review is intentionally outside this backend memory milestone.

## Verification

The backend unit/integration suite is run by
`.github/workflows/aeris-backend-tests.yml` on relevant pushes and pull
requests. GitHub Actions run #48 passed all 242 tests on 2026-12-21
(commit `d410aea`). The suite uses fake model providers; GitHub Actions
cannot access a developer's local Ollama daemon. A local Ollama smoke test is
still needed to verify model-specific response quality and real generation
latency.
