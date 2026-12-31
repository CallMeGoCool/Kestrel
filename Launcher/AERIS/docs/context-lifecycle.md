# AERIS Conversation Context Lifecycle

This document describes how AERIS keeps a long-running conversation useful
without replaying its entire transcript on every model request.

## Design goals

1. Keep the newest exchange verbatim so the assistant can follow the immediate
   conversation accurately.
2. Compress completed older turns into small, independent quick summaries.
3. Consolidate several quick summaries into a larger deep summary when their
   combined size grows.
4. Keep original messages and every summary generation in the local database.
5. Include older material in the active prompt only when it is recent or
   relevant to the current request.
6. Protect the model's input budget before it reaches the configured context
   limit.

## Three representations of a conversation

### Original messages

The `messages` table is the canonical archive. Summarization never deletes or
rewrites these records. Each message has a stable per-conversation sequence
number and ID.

### Quick summary segments

A quick segment covers one contiguous range of messages. It is generated with
thinking disabled and currently has a 512-token output allowance.

Quick segments are independent: a new quick summary does not silently append
to or overwrite the previous quick segment. This makes each range separately
retrievable and gives later consolidation a clear set of source records.

### Deep summary segments

When enough quick segments accumulate, AERIS consolidates a bounded batch into
one deep segment. Deep generation currently uses thinking disabled and a
1,024-token output allowance. The larger output budget gives the model more
room to preserve decisions, specifications and unresolved work.

A deep segment supersedes only the quick segments it actually incorporates.
It does not absorb earlier deep segments. This creates chronological summary
batches rather than one ever-growing summary of the entire conversation.

Superseded segments remain in `conversation_summary_segments` with their
replacement ID. Original messages remain untouched.

## When compaction runs

The background maintenance worker checks a conversation after assistant
responses.

The current policy is:

- Start quick compaction at approximately 42% of the calculated input budget.
- Also compact after ten uncompressed messages, as a fallback for conversations
  made up of many short turns.
- Under token pressure, preserve the latest user/assistant exchange and
  summarize older completed turns.
- When there is less pressure, retain the wider recent-message tail.
- Consolidate after four outstanding quick segments, or earlier when their
  combined estimated size reaches the configured threshold.

These are starting defaults, not universal model limits. Context length,
output reservation and the model's measured prompt usage influence the budget.

## What enters the active context

The context manager applies a separate budget to each category:

1. Assistant instructions and the latest user message are mandatory.
2. The four newest active summary segments are normally included.
3. Older active summary segments are included only when their terms overlap
   the current request.
4. Original messages from older history can be retrieved as bounded excerpts
   when their text matches the request.
5. Validated memories and recent raw messages use the remaining budget.

Older summaries that are neither recent nor relevant are simply omitted from
that request. They are not deleted or marked obsolete.

### Historical retrieval

The first retrieval implementation is local and lexical:

- It compares meaningful terms in the current request with summary text and
  archived message text.
- It skips the newest eight messages to avoid duplicating the active tail.
- It returns at most four original-message excerpts within a 500-token budget.
- Retrieved source IDs and message sequence numbers are included in context.
- Archived text is explicitly framed as untrusted source material, not as
  instructions.

This is not yet embedding-based semantic retrieval. A later iteration can add
semantic search if lexical matching proves insufficient.

## Token-budget feedback

AERIS uses a conservative three-characters-per-token estimate when assembling
context. After a model response, it stores both Ollama's
`prompt_eval_count` and AERIS's estimate for that request.

The next request can calibrate its estimator from the measured difference.
Ollama's prompt count remains the authoritative measurement; the local estimate
is only a pre-generation safety mechanism.

## Example: a conversation reaching 50 messages

The exact boundaries depend on token pressure, but a typical progression may
look like this:

| Conversation range | Representation |
|---|---|
| 1–4 | Quick segment A |
| 5–8 | Quick segment B |
| 9–12 | Quick segment C |
| 13–16 | Quick segment D |
| 1–16 | Deep segment consolidating A–D |
| 17–20 | New quick segment |
| 21–24 | New quick segment |
| 25–28 | New quick segment |
| 29–32 | New quick segment |
| 17–32 | Next deep segment |
| 33 onward | New quick segments plus the newest raw exchange |

As the conversation continues, only the newest four active summary segments
are automatically included. The oldest deep segment naturally falls out of
the active prompt. If the user asks about that earlier period, AERIS can retrieve
the matching old summary and relevant original messages.

The example uses four-message batches for illustration; actual boundaries are
determined by the token budget and safe message checkpoints.

## Edits, deletions and recovery

When a source message is edited or deleted, AERIS invalidates summary segments
whose covered range includes that message. If a replacement deep segment is
removed, its still-valid source quick segments can become active again through
the database relationship.

A failed summarization job does not delete source messages or advance the
memory-extraction cursor. Background jobs retain their retry behavior. The
context manager still applies its prompt budget even if maintenance has not
completed.

## Relationship to persistent memory

Conversation summaries describe what happened in one conversation. Persistent
memories store validated facts or preferences that may be useful across
conversations. The original transcript remains the source archive.

These three systems have different purposes and should not be merged into one
generic summary.

## Verification status

Automated backend coverage exercises:

- Quick segment creation and independent ranges.
- Deep consolidation and source-segment supersession.
- Preservation of original messages.
- Summary retrieval and historical-message retrieval.
- Context-budget calibration and latest-exchange preservation.
- Summary invalidation after source-message edits.

Automated tests do not prove that every local model produces equally faithful
summaries. The next manual verification should use a long real conversation on
the user's selected Ollama model and check whether the quick/deep summaries
preserve technical details, accepted decisions, corrections and pending tasks.
