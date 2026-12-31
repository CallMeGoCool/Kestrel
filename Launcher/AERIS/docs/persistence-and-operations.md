# Persistence, API map and local operations


## Hierarchical conversation context

AERIS now stores summaries as chronological ranges rather than continually
rewriting one rolling summary:

- Quick segments summarize independent batches with thinking disabled and a
  512-token output allowance.
- Four outstanding quick segments, or a combined quick-summary size threshold,
  trigger a deep batch consolidation. The deep pass currently also uses
  thinking disabled, with a 1,024-token output allowance; this is deliberately
  configurable and should be quality-checked against representative long
  conversations.
- A deep segment supersedes only the quick segments it actually incorporates.
  Older deep segments remain available as separate historical ranges.
- The context manager normally includes the four most recent active segments.
  Older segments are added only when their terms overlap the current request.
  This first retrieval pass is lexical, not embedding-based semantic search.
- Under context pressure, AERIS preserves the latest exchange and compresses
  older completed turns. Compaction starts around 42% of the calculated input
  budget, with a ten-message fallback for many very short turns.
- A conservative three-characters-per-token estimate is used for local
  budgeting; Ollama's reported prompt token count remains the authoritative
  post-generation measurement.
- Editing/deleting source messages invalidates summary segments whose ranges
  include the affected messages. Superseded source segments can become active
  again when their replacement is invalidated.

Old single-layer summaries are copied into segment records on the next
background maintenance pass. Original message rows are never deleted by
summarization.

## 1. Local-first data model

AERIS uses SQLite through Python's built-in `sqlite3`; no ORM or separate database server is required.

Default database:

`Launcher/AERIS/data/database/aeris.sqlite3`

Override with `AERIS_DB_PATH`.

The schema includes:

- `assistant_profiles`: reusable assistant configurations.
- `projects`: workspace project records.
- `conversations`: title, selected assistant, selected model and metadata.
- `messages`: ordered conversation messages, content, structured parts and metadata.
- `conversation_summaries`: compatibility view of the newest quick/deep summary.
- `conversation_summary_segments`: immutable quick/deep summary ranges, source checkpoints and supersession lineage.
- Memory tables: validated memories, sources, candidates, candidate sources, maintenance state and jobs.
- `media`: uploaded files and generated/managed media references.
- `settings`: JSON-compatible workspace settings and activation state.

Original messages remain the canonical conversation archive. Summary segments and memories are derived context and must not silently replace source messages. Deep consolidation supersedes quick segments for active-context selection but retains both the superseded segment records and every original message.

## 2. Local data layout

Important AERIS-managed directories:

```text
Launcher/AERIS/
  backend/
    app/
    tests/
    requirements-attachments.txt
  frontend/
    src/
  data/
    database/
      aeris.sqlite3
    files/
      uploads/
    images/
      generated/
      ai-edits/
      manual-edits/
  skills/
    image-generation/
      skill.json
      SKILL.md
    web-research/
      skill.json
      SKILL.md
  docs/
```

The database and generated/user content are local runtime data, not source code. Do not commit the live SQLite database, local `.env` files, API keys, uploaded documents, chat history or generated image outputs.

Uploads are stored with generated filenames under AERIS's data root. Metadata records the original filename and relationship to a conversation/message. The original upload is retained separately from extracted request context.

Conversation deletion is a permanent user action. The database layer uses foreign keys and media-reference checks; files outside the configured AERIS data root must never be unlinked.

## 3. API surface overview

The following routes are registered by `backend/app/main.py` (all under `/api` unless noted):

| Route family | Purpose |
|---|---|
| `/models` | Discover Ollama models and inspect model details |
| `/profiles` | List/create/update/delete assistant profiles and set default |
| `/conversations` | Create and manage conversations and messages |
| `/chat/{conversation_id}` | Stream a chat response using SSE |
| `/files/{conversation_id}` | Upload, list, download and delete chat attachments |
| `/inspect/{conversation_id}` | Inspect summaries and accessible memories |
| `/memory` | Memory operations and status |
| `/search` | Search providers, web search and public webpage reading |
| `/tools` | Tool catalogue and persisted activation |
| `/skills` | Discover local skills and enable/disable them |
| `/preferences` | Workspace preferences |
| `/tools/comfyui` | ComfyUI status, models, workflows, prompt preparation, image edits, jobs and gallery |

The root endpoint `/` and `/health` provide basic service status.

## 4. Environment and secrets

The backend can be configured with environment variables. See `backend/.env.example` for the current template.

Important examples include:

- `OLLAMA_BASE_URL`: local Ollama endpoint.
- ComfyUI base URL and optional launch script settings.
- `AERIS_DB_PATH`: optional SQLite path override.
- `AERIS_SKILLS_DIR`: optional skills directory override.

The web-search implementation reads provider keys from the shared file:

`Projects/ResearchAssistant/.env`

Supported variables include `TAVILY_API_KEY`, `EXA_API_KEY`, `LANGSEARCH_API_KEY`, `FIRECRAWL_API_KEY`, `SERPAPI_KEY` and optional `GITHUB_PAT`. ArXiv is public and does not require a key.

The search service loads keys into the process environment only when a key is not already present. The provider-status endpoint returns configured/not-configured status, never the secret value. Do not print, paste or commit secrets.

## 5. Install optional attachment dependencies

The attachment libraries are deliberately listed separately:

```powershell
Set-Location C:\AI_Studio\Launcher\AERIS\backend
& C:\AI_Studio\Projects\Tools\venv\Scripts\Activate.ps1
pip install -r requirements-attachments.txt
```

This installs pypdf for PDF text extraction and Pillow for image preprocessing. If these packages are not installed, upload storage may still work but the relevant processing operation will return a dependency error.

## 6. Start AERIS locally

Backend:

```powershell
Set-Location C:\AI_Studio\Launcher\AERIS\backend
& C:\AI_Studio\Projects\Tools\venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

Frontend in a separate terminal:

```powershell
Set-Location C:\AI_Studio\Launcher\AERIS\frontend
npm run dev
```

The Vite development server normally runs at `http://localhost:5173`. The backend CORS configuration currently permits that origin.

Ollama normally listens at `http://127.0.0.1:11434`. ComfyUI normally listens at `http://127.0.0.1:8188`; it can be started independently and AERIS can detect an externally managed instance.

## 7. Tests and build

Backend tests:

```powershell
Set-Location C:\AI_Studio\Launcher\AERIS\backend
& C:\AI_Studio\Projects\Tools\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -v
```

Targeted attachment tests:

```powershell
python -m unittest discover -s tests -p "test_file_storage.py" -v
python -m unittest discover -s tests -p "test_document_processing.py" -v
```

Frontend production build:

```powershell
Set-Location C:\AI_Studio\Launcher\AERIS\frontend
npm run build
```

Automated tests establish behaviour under the test conditions. They do not replace live checks of Ollama model capabilities, PDF extraction quality, vision understanding, ComfyUI queue behaviour or Windows GPU handoff.

## 8. Operational and safety notes

- Keep the active database and local environment files out of Git.
- Preserve database backups; do not reset or overwrite user chat history during source updates.
- Do not stop an externally launched ComfyUI instance as if AERIS owned it.
- Do not assume Ollama and ComfyUI can use the GPU simultaneously; use the resource manager.
- Keep uploaded content and web results untrusted.
- Validate file types and signatures on the backend; frontend extension filters are not a security boundary.
- Do not expose API keys or include them in logs.
- Make destructive deletion explicit and scoped to AERIS-managed data.
- Keep source/documentation modifications inside `Launcher/AERIS/`.
