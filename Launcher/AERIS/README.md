# AERIS

AERIS is a local AI workspace with a Vite frontend and FastAPI backend. This project uses Python's built-in `sqlite3` for persistence; no database package is needed.

## SQLite foundation

The database initializes lazily at `data/database/aeris.sqlite3` the first time the initializer runs. Set `AERIS_DB_PATH` to use another location. Schema creation is repeatable and enables SQLite foreign keys on every connection.

The schema separates original messages, hierarchical quick/deep conversation summary segments, a compatibility summary view, and persistent memories. Conversation-scoped rows cascade when their conversation is deleted; independent memories and shared media (rows without a conversation owner) remain. `delete_conversation` permanently deletes the conversation and its dependent rows, then removes in-root files when no remaining media row references them. File paths outside the configured AERIS data root are never unlinked.

### Initialize and verify

From PowerShell:

```powershell
& "C:\AI_Studio\Projects\Tools\venv\Scripts\Activate.ps1"
Set-Location C:\AI_Studio\Launcher\AERIS\backend
python -c "from app.database import initialize_database; print(initialize_database())"
python -m unittest discover -s tests -v
```

To use the database from backend code:

```python
from app.database import connect, initialize_database

initialize_database()
with connect() as db:
    conversations = db.execute(
        "SELECT id, title, updated_at FROM conversations ORDER BY updated_at DESC"
    ).fetchall()
```

Store JSON-compatible settings with `set_setting` / `get_setting`; JSON columns are validated by SQLite. Keep original messages as the archive when creating summaries. Summary segments may be superseded for active-context selection, but neither the segments nor original messages are deleted by compaction. Conversation deletion should be presented as a confirmed, permanent user action in the application layer.

## Shared web-provider credentials

AERIS reads web-search provider credentials from the shared ResearchAssistant
environment file:

`C:\\AI_Studio\\Projects\\ResearchAssistant\\.env`

Supported variables include `TAVILY_API_KEY`, `EXA_API_KEY`,
`LANGSEARCH_API_KEY`, `FIRECRAWL_API_KEY`, `SERPAPI_KEY`, and
`GITHUB_PAT`. ArXiv search is public and does not require a key.

Environment precedence is:
1. Variables already present in the backend process environment.
2. The shared ResearchAssistant `.env` file.

AERIS does not read provider credentials from an AERIS-local `.env`, keeping
one shared source of truth. The shared file is read-only from AERIS: do not
copy credentials into the repository, commit any `.env` file, or print
secret values in logs. The `GET /api/search/providers` endpoint reports
provider readiness without returning credentials.

## Web search and webpage reading

The local web capability is exposed through:
- `GET /api/search?q=...` and `POST /api/search` for web, academic, and code searches.
- `GET /api/search/providers` for credential-safe provider readiness.
- `POST /api/search/read` for bounded text extraction from a public webpage.

The webpage reader accepts only HTTP(S) URLs resolving to public IP addresses,
validates redirect destinations, rejects private/local network targets and
unsupported content types, and limits responses to 2 MB and extracted text
to 30,000 characters. Search results used by chat are treated as untrusted
evidence; source links are persisted with the assistant response for display
in the conversation.

## Local image library

AERIS archives completed ComfyUI results into its own data directory:
- `data/images/generated/` for generated images.
- `data/images/ai-edits/` for Qwen/FLUX image edits.
- `data/images/manual-edits/` for manually edited copies.

The gallery serves and deletes AERIS-managed copies from these folders. The
original ComfyUI output or temporary file is left untouched. Recent completed
jobs are lazily backfilled when they are still available from ComfyUI.

## Chat file attachments

AERIS supports an attachment-to-model pipeline for documents, images, video
and audio, not only upload storage:

- `POST /api/files/{conversation_id}` uploads one raw file body with an
  `X-File-Name` header.
- `GET /api/files/{conversation_id}` lists files attached to a conversation.
- `GET /api/files/{conversation_id}/{file_id}/download` retrieves an attachment.
- `DELETE /api/files/{conversation_id}/{file_id}` removes an AERIS-managed attachment.

Uploads are limited to 25 MB each and stored under `data/files/uploads/`, with
metadata recorded in the SQLite media table. Supported extensions are:

- Documents: PDF, DOCX, PPTX, XLSX, TXT, Markdown, CSV, JSON, XML and HTML.
- Images: PNG, JPG, JPEG and WEBP.
- Video: MP4, MOV, MKV and WEBM.
- Audio: WAV, MP3, M4A, FLAC, OGG, OPUS and AAC.

The frontend supports the file picker and drag-and-drop, up to 8 files per
message and up to 4 image files. The backend independently validates uploads,
uses generated storage names and never accepts a client-supplied storage path.
The chat engine verifies that attachment IDs belong to the active conversation.

The processor extracts text from supported documents, preprocesses images,
and passes visual payloads to Ollama when the selected model advertises vision
capability. Scanned PDF pages without a text layer can be rendered with
optional pypdfium2/PDFium and passed through the same vision path. This is
vision-based page interpretation, not standalone OCR.

Videos are sampled into up to four representative frames with timestamps.
When a video has an audio track, AERIS attempts local transcription if the
optional faster-whisper dependency and a pre-existing local model directory
are configured. Audio-only files are transcribed through the same local
Whisper setup. AERIS does not automatically download Whisper model weights.
Video/audio decoding uses the FFmpeg binary supplied through the optional
attachment dependencies.

The current implementation is deliberately bounded: up to 8 attachments per
message, up to 4 visual images/pages/frames per message, a 500-page PDF limit,
a 10-minute video limit, a 30-minute audio/transcription limit and a limited
lexical selection of document text for model context. Document/image/media
processing dependencies are listed in
`backend/requirements-attachments.txt`.

See [Multimodal attachments](docs/multimodal.md) for the detailed processing
pipeline, limits, dependencies and remaining Milestone 4 work.

## Rich chat content and structured input

The chat renderer supports local, lightweight rich content without routing
ordinary diagrams or charts through Image Studio:

- KaTeX renders inline and display equations.
- Mermaid renders flowcharts, sequence diagrams and process maps with strict
  rendering security and HTML labels disabled.
- Recharts renders bar, line, area, pie, donut, scatter and radar charts.
- Additional chart blocks provide Venn diagrams, timelines, interactive
  function plots, parameterized calculators and unit converters.
- Geometry blocks render simple labelled points, lines, circles, rectangles
  and polygons as native SVG shapes.
- Markdown tables are interactive: select individual cells, drag ranges,
  extend selections, add multiple ranges, or select complete rows and columns.
  Selected data can be copied as tab-separated values.
- JSON/YAML data blocks and unified diff/patch blocks receive dedicated
  readable previews.

The chat composer includes small formatting helpers for code, equations,
Markdown tables and Mermaid diagrams. Pasting a spreadsheet table converts
its clipboard data into a fenced TSV block; pasted PNG/JPEG/WEBP screenshots
are added as image attachments. Original text and LaTeX syntax remain in the
message sent to the model.

CSV/TSV attachment previews support independent cell, row and column
selection, including multiple ranges. The selected ranges are passed to the
document processor as structured table data, so the model receives the
selected cells (with their column headings) rather than the entire table.
Other document attachments continue through their normal document extraction
path.

These renderers use local frontend libraries and validated data formats.
They do not require ComfyUI, accept raw model-supplied HTML/JavaScript, or
execute mathematical expressions as JavaScript.

## Chat web-tool routing

When Web Search is enabled, the selected local chat model first decides whether
a message needs a web search or a supplied URL should be read. Greetings,
personal/opinion questions, stable general knowledge and explicit no-web
requests stay local. Explicit public URLs are read directly; YouTube URLs are
identified as video pages but are not treated as watched or transcribed videos.
The backend host's local date, time, timezone and UTC offset are included in
the assistant context for relative-date and time questions.

## Existing services

Frontend and backend scaffolds remain independently runnable. Backend command:

```powershell
& "C:\AI_Studio\Projects\Tools\venv\Scripts\Activate.ps1"
Set-Location C:\AI_Studio\Launcher\AERIS\backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

Frontend setup/use instructions remain in `frontend/README.md`.

## Technical documentation

The [AERIS documentation index](docs/README.md) links to detailed system
architecture, model/assistant/tool design, multimodal processing, Image Studio,
and persistence/operations documentation. `README_MAIN.md` remains the
product constitution and intended product specification; the technical docs
distinguish implemented source behaviour from future plans.
