# AERIS Memory V1

Memory V1 is implemented in the backend. It keeps conversation summaries,
persistent memories and original messages as separate information layers.
This document describes the memory subsystem; the companion
[conversation context lifecycle](docs/context-lifecycle.md) explains the
quick/deep summary-segment algorithm and context-budget policy in more detail.

## 1. Information layers

AERIS maintains three distinct representations:

1. **Original messages** are the canonical conversation archive. Summarisation
   and memory extraction do not delete or rewrite them.
2. **Conversation summary segments** are compressed, chronological ranges used
   to keep long conversations within a model's context budget. Quick segments
   summarise independent batches. Deep segments consolidate selected quick
   segments and supersede those source segments for active-context selection.
   Superseded segment records remain stored, as do all original messages.
3. **Persistent memories** are evidence-linked facts, preferences, requirements,
   goals and accepted decisions that may be useful beyond one conversation.
   They are stored separately from summaries and are retrieved according to
   scope and relevance.

The newest summary segment is also mirrored into the legacy summary table/API
for compatibility with existing inspection surfaces. That compatibility view
does not replace the immutable segment records.

## 2. Candidate extraction and evidence validation

Background maintenance extracts candidate memories from original persisted
user and assistant messages up to the latest active summary-segment checkpoint.
It does not rely on an assistant-written summary as the sole evidence source.

Each extracted candidate includes one or more source references with:
- Original message ID.
- Source role.
- Evidence kind.
- An exact quote copied from the source message.

The backend checks that each message exists, belongs to the same conversation,
has the expected role and contains the quoted text as a contiguous substring.
A candidate's wording or confidence score does not bypass these checks.

Evidence kinds are:

- `user_statement`: a direct statement in a user message.
- `assistant_proposal`: a proposal in an assistant message.
- `user_confirmation`: an explicit user confirmation of a proposal.

A candidate with verified user-statement evidence can be promoted
automatically. Assistant-only evidence remains pending. An assistant proposal
requires a relevant, affirmative user confirmation close to the proposal
before it qualifies for automatic promotion. A pending candidate can also be
approved or rejected through the review API.

A validated memory means that its source evidence and required user acceptance
were checked. It does not mean the system independently proved the statement
to be objectively true.

## 3. Scope, duplication and conflicts

Memories use three scopes:

- **Universal:** information intended to be useful across projects and
  conversations. Automatic universal promotion is restricted to the
  `preference` and `personal_context` categories.
- **Project:** information tied to the project attached to the source
  conversation.
- **Conversation:** information limited to the source conversation.

The extraction model may suggest a scope, but the backend resolves and
constrains it. A project-scoped candidate without an attached project is
narrowed to conversation scope. A candidate cannot assign itself to a
different project from its source conversation.

Duplicate handling is deliberately conservative:

- An exact match to an existing active memory reuses that memory and adds the
  newly verified evidence to its provenance.
- Near-duplicates, related candidates and likely polarity conflicts are not
  automatically merged or used to overwrite an existing memory. They remain
  pending for explicit review.
- A reviewer can approve a pending candidate as a separate memory or reject
  it. Approval rechecks that its original evidence is still available.

Each promoted memory retains source links in `memory_sources`; extracted
candidate evidence is retained in `memory_candidate_sources`. Deleting a
source message can make its evidence unavailable for later review. Database
foreign-key behaviour preserves the memory record while nullable source
references are cleared where configured.

## 4. Retrieval

Memory retrieval is local and lexical rather than embedding-based. It compares
meaningful terms in the current request with memory content and category,
then ranks eligible memories using relevance, importance, confidence and
freshness. Scope controls which memories are visible to a conversation:
universal memories, memories for its attached project and memories belonging
to that conversation may be considered.

Retrieval is bounded by a token budget and maximum result count. Expired
memories are excluded. This is a lightweight keyword-based retrieval system,
not semantic vector search or a persistent document RAG index.

The chat context builder gives the current request and assistant instructions
priority, then includes selected summary segments, relevant validated
memories and recent original messages within the calculated input budget.
See [context-lifecycle.md](docs/context-lifecycle.md) for summary selection,
historical-message retrieval and token-budget details.

## 5. Background maintenance and model coordination

A persistent SQLite queue stores conversation-maintenance jobs. Completed
chat responses enqueue maintenance; repeated requests for the same conversation
are coalesced while a job is pending or running.

At backend startup, the worker:
- Recovers jobs left running by an interrupted process.
- Prunes old completed job records.
- Performs a bounded sweep for existing conversations with outstanding
  summarisation or memory-extraction work.

Jobs are claimed in priority order. Failures use bounded retry/backoff and
can become inspectable terminal failures. The extraction cursor advances only
after every batch in the target range succeeds, allowing already completed
batches to be replayed safely after a later failure.

Maintenance uses the conversation's currently selected model. Its context
length is discovered from the provider when possible, capped at 8,192 tokens,
and otherwise defaults to 4,096 tokens. Memory extraction is split into
bounded batches; long source messages are divided into contiguous chunks
without discarding their tails.

The worker shares the chat engine's generation coordinator. Active chat
responses take priority; maintenance waits for a safe generation slot and
yields between summarisation and extraction work rather than interrupting an
active response.

Thinking policy:

| Workload | Thinking |
|---|---|
| Normal chat | Follows the chat request setting |
| Quick summary segment | Off |
| Deep summary consolidation | Off |
| Memory candidate extraction | On |

Quick summaries currently have a 512-token output allowance. Deep
consolidations have a 1,024-token allowance. The summary lifecycle document
records the current consolidation triggers and context-compaction behaviour.

## 6. Inspection and review API

All routes are mounted under `/api`:

- `GET /memory/candidates?status=pending&limit=100` lists extracted
  candidates. Supported candidate statuses include pending, validated,
  rejected and duplicate.
- `POST /memory/candidates/{candidate_id}/review` accepts
  `{"action":"approve"}` or
  `{"action":"reject","note":"..."}`.
- `GET /memory/jobs?status=pending` inspects maintenance jobs. Optional
  filters include conversation and status.
- `POST /memory/jobs/{job_id}/retry` retries a terminally failed job.
- `GET /memory/conversations/{conversation_id}/maintenance` returns the
  maintenance state and recent jobs.
- `GET /inspect/{conversation_id}/memories` lists memories accessible to a
  conversation with their available source references.
- `GET /inspect/{conversation_id}/retrieved-memories?query=...` runs a
  bounded retrieval and exposes its scoring information.
- `GET /inspect/{conversation_id}/summary` returns the compatibility summary
  view of the newest summary segment.

These are backend inspection/review APIs. The current frontend displays
accessible memories and the latest summary in its inspector, but does not
provide a dedicated candidate-review interface.

## 7. Verification and limitations

The backend unit/integration suite includes coverage for candidate extraction,
evidence validation, scope resolution, duplicate/conflict handling, memory
retrieval, maintenance jobs, restart recovery, summary segments and context
assembly. GitHub Actions runs the backend test suite on relevant AERIS backend
changes.

Automated tests use controlled test providers and do not establish local
Ollama response quality, model-specific extraction accuracy, real generation
latency or Windows GPU behaviour. A local smoke test with the user's selected
Ollama model is still required.

Current limitations include:
- Keyword-based rather than embedding-based memory retrieval.
- No dedicated frontend for candidate approval/rejection.
- Candidate extraction quality depends on the selected local model.
- Memory quality and summary fidelity require representative long-conversation
  testing on the target installation.
