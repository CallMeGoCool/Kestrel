# Multimodal attachments and Milestone 4

## 1. Current status at a glance

AERIS already contains the first end-to-end chat attachment pipeline in source. This is more than upload storage: the chat engine prepares extracted document text and image payloads and sends them to the selected Ollama model.

However, the implementation is a **first multimodal layer**, not full document intelligence. The distinctions below are important.

| Capability | Source status | Notes |
|---|---|---|
| File picker and multiple attachments | Implemented | Up to 8 pending files in the composer |
| Drag and drop | Implemented in frontend source | Chat-workspace drop target with visible overlay; local verification pending |
| Conversation-linked upload storage | Implemented | SQLite media row plus local file |
| PDF text extraction | Implemented, dependency-gated | Uses pypdf; scanned pages can be rendered for Ollama vision; no standalone OCR |
| DOCX/PPTX/XLSX text extraction | Implemented | Basic XML-based extraction |
| TXT/MD/CSV/JSON/XML/HTML extraction | Implemented | Text-oriented extraction |
| Chat image preprocessing | Implemented, dependency-gated | Pillow; up to 4 images per message |
| Native Ollama vision input | Implemented | Requires model metadata to advertise `vision` |
| Follow-up use of latest attachment batch | Implemented | Chat engine reuses the most recently attached batch |
| Scanned-PDF page rendering | Implemented, dependency-gated | pypdfium2 renders pages without a text layer for Ollama vision; standalone OCR is not implemented |
| Semantic document index / embeddings / full RAG | Not implemented in this attachment path | Current selection is lexical chunk overlap |
| Video and audio upload/understanding | Not implemented | Not in upload allowlist |
| Rich spreadsheet analysis | Partial | Basic cell-value extraction, not formula execution or full workbook semantics |
| Source-linked answers with page/row citations | Partial | PDF extraction labels pages, but a full citation/grounding UI is not implemented |

This table describes source inspection, not a successful local test of every optional dependency and model combination.

## 2. Upload and persistence

### Frontend

The composer in `frontend/src/App.tsx` provides a multiple-file picker and drag-and-drop anywhere within the chat workspace. Dragging files into the workspace displays a drop overlay; dropped files enter the same pending queue as picker-selected files.

The frontend validates before upload:

- Maximum 8 pending files.
- Maximum 25 MB per file.
- Maximum 4 images per message.
- Non-empty files only.
- The accepted extensions: PDF, DOCX, PPTX, XLSX, TXT, MD, CSV, JSON, XML, HTML, PNG, JPG/JPEG and WEBP.
- Duplicate selections are ignored.
- Unsupported extensions and limit violations are shown in the chat error banner.
- Each pending item displays its file type, filename and size and can be removed before sending.
- Image attachments show local thumbnail previews using temporary browser object URLs, which are revoked when the preview component is removed.
- Attachments cannot be combined with the separate Image mode action in the same send operation.

These browser checks improve feedback but are not a security boundary. The backend remains authoritative for file type, signature, size, ownership and storage validation. Drag-and-drop and picker behaviour still require a manual browser test on the target laptop.

### Upload API and storage

Each file is uploaded as a raw request body:

`POST /api/files/{conversation_id}`

The original filename is supplied through `X-File-Name`. The server validates the conversation, extension, size and basic file signature, generates its own storage filename and saves the original under:

`data/files/uploads/`

A media row records the conversation ID, optional message ID, media kind, storage path, MIME type, original name, byte size and metadata.

Other endpoints:

- `GET /api/files/{conversation_id}` — list uploads.
- `GET /api/files/{conversation_id}/{file_id}/download` — download one attachment.
- `DELETE /api/files/{conversation_id}/{file_id}` — delete an AERIS-managed attachment.

The server does not accept a client-provided storage path. Download and delete operations verify conversation ownership.

## 3. Chat attachment orchestration

The frontend uploads selected files first, collects their returned IDs and then sends those IDs in `POST /api/chat/{conversation_id}` as `attachment_ids`.

The chat request supports up to 8 attachment IDs. In `chat/engine.py`, AERIS:

1. Rejects duplicate IDs and batches larger than 8.
2. Verifies every ID exists and belongs to the active conversation.
3. Prepares the files in a worker thread so CPU-bound extraction does not block the event loop.
4. Checks selected-model vision capability when images are present.
5. Stores attachment metadata with the user message and links the media rows to that message.
6. Creates a model-facing copy of the conversation history and adds extracted document text or image payloads to the latest user message.
7. Sends that model-facing history through the provider.

The original uploaded files are not rewritten. Extracted text and base64 image data are request-scoped context; they are not inserted into the durable transcript as giant message bodies.

### Follow-up behaviour

When a later chat request does not provide new attachment IDs, the engine can reuse the attachment batch linked to the latest user message in that conversation. This supports natural follow-ups such as “Now explain the second section” without re-uploading the file.

This is intentionally a simple latest-batch rule, not a full attachment selector or multi-document knowledge base. A future UI should make the active referenced files visible and allow explicit selection/removal from context.

## 4. Document extraction

Implementation: `backend/app/services/document_processing.py`.

### PDF

- Uses `pypdf.PdfReader`.
- Extracts text page by page.
- Prefixes extracted text with labels such as `[Page 12]`.
- Rejects PDFs above 500 pages.
- Stops extraction at the configured maximum of 2,000,000 extracted characters.

**Scanned-page support:** when a page has no extractable text layer, AERIS can use optional pypdfium2 / PDFium to render that page to a bounded JPEG and pass it through the same Ollama vision input path as an uploaded image. At most 4 visual attachments are sent per message across uploaded images and rendered PDF pages. The model must advertise the `vision` capability.

This is vision-based page interpretation, not a standalone OCR engine. It can interpret visible text, diagrams and layout to the extent supported by the selected vision model. It does not yet perform OCR with deterministic text boxes, preserve document layout as structured data, or render every page of a long scanned PDF. Pages beyond the visual limit are explicitly reported as omitted.

### DOCX and PPTX

These are ZIP-based Office Open XML files. AERIS reads relevant XML parts and extracts text runs:

- DOCX: document body, headers and footers.
- PPTX: slide text, ordered by slide number.

This is basic text extraction, not a full-fidelity Word/PowerPoint renderer. Formatting, embedded media, complex tables, speaker notes and layout semantics are not comprehensively preserved.

### XLSX

The current parser reads worksheet XML and shared strings and emits cell references with values, for example `A1=Revenue`. It does not execute formulas, recalculate workbooks, or preserve all workbook formatting, named ranges, charts and pivot-table semantics.

### Text and structured formats

- TXT and Markdown: UTF-8 text.
- CSV: rows rendered as pipe-separated text.
- JSON: pretty-printed when valid JSON.
- XML: text nodes extracted.
- HTML: visible text extracted while script/style/noscript content is ignored.

The current upload allowlist and processor do not include arbitrary source-code extensions. Code can still be pasted into chat; attaching source files requires an explicit future allowlist/processing decision.

## 5. Document context selection

The processor uses bounded extraction and a lightweight relevance selector:

- Text is split into chunks, with an overlap for long paragraphs.
- Chunks are scored by overlap with words in the current user query.
- Selected chunks are restored to source order.
- The combined document context is capped at 8,000 characters.

This is a lexical heuristic, not semantic search. It can miss relevant passages that use different terminology, and it is not sufficient for reliable question answering across very large documents.

A future document-retrieval layer should consider page-aware chunks, semantic embeddings or another retrieval strategy, source metadata, and explicit citations back to pages/sections.

## 6. Image understanding

The chat image path is separate from Image Studio's AI-edit path.

For uploaded chat images:

1. The processor opens the uploaded image using Pillow.
2. It applies EXIF orientation correction.
3. It limits images to 50 megapixels.
4. It resizes while preserving aspect ratio to a maximum edge of 1,600 pixels.
5. It converts the image to RGB, composites transparency onto white, and encodes JPEG.
6. It limits the encoded image payload to 3 MB.
7. It returns base64 image data for Ollama.

For scanned PDF pages, pypdfium2 / PDFium renders only pages with no extractable text layer, at a bounded scale and JPEG size. The request context includes a visual-attachment manifest in the same order as the Ollama image array, with filenames and PDF page numbers.

A maximum of 4 images can be prepared per message. The chat engine checks the selected Ollama model's advertised capabilities and requires `vision`. The model-facing user message receives an `images` array, which the context formatter preserves for Ollama.

This means AERIS can ask a vision-capable chat model to interpret a user-uploaded photo, screenshot or diagram. The exact quality depends on the selected model, image resolution, model template and available VRAM.

## 7. Dependencies

Attachment-specific libraries are listed separately in `backend/requirements-attachments.txt`:

- `pypdf` for PDF text extraction.
- `Pillow` for image preprocessing.
- `pypdfium2 / PDFium` for rendering scanned PDF pages as vision inputs.

These are optional dependencies, so a local installation that has not installed this requirements file may support upload storage but fail when it attempts PDF or image processing. The backend returns a targeted error explaining the missing dependency.

Install from the backend directory using:

```powershell
pip install -r requirements-attachments.txt
```

The actual local environment should be checked before assuming either package is installed.

## 8. Milestone 4 development map

Milestone 4 should extend the existing pipeline rather than replace it.

### 4A — Input and attachment experience

**Implemented in source:**
- Drag-and-drop anywhere in the chat workspace with a visible drop-zone overlay.
- File picker and drag-and-drop share one validation and pending-queue path.
- Client-side checks for supported extensions, empty files, 25 MB per-file size, 8 total files and 4 images.
- Duplicate selections are ignored.
- Pending chips show file type, name and size and can be removed before sending.
- Existing backend validation and conversation ownership checks remain authoritative.

**Still pending:**
- Manual browser verification of picker, drag/drop, rejection states and send behaviour.
- Document/PDF previews and clearer per-file upload/processing progress.
- Explicit selection of previously uploaded files rather than relying only on the latest attachment batch.
- Decide whether and how to support source-code files.

Do not mark 4A fully verified until the user has exercised these flows on the local installation.

### 4B — Deeper content processing

- Scanned-page detection and bounded page rendering for Ollama vision are now implemented.
- Standalone OCR and explicit page rendering for diagrams on pages that already contain text remain future work.
- Improve PDF layout/table extraction and page-level source references.
- Improve DOCX tables and XLSX semantics.
- Add retrieval for large documents rather than a single lexical 8,000-character excerpt.
- Add robust processing limits, cancellation and clear error reporting.

### 4C — Multimodal routing and conversation integration

- Make model capabilities explicit and provider-aware.
- Route native image inputs and rendered PDF pages only to models that advertise vision capability. The frontend now warns and blocks sending newly attached images to models without that capability.
- Keep document-derived context separate from original messages and preserve provenance.
- Support multiple documents and cross-document questions.
- Add video processing (frame sampling, timestamps and optional audio transcription) only after a deliberate dependency/runtime design.
- Treat audio input/output as a later extension unless a compatible local model/tool is selected.
- Ensure follow-up context, model switching and context budgeting behave predictably.

## 9. Current implementation checkpoint

Milestone 4A's first frontend increment adds drag-and-drop, shared file validation, file-count/image-count limits and a more informative pending queue. It does not change the backend attachment contract.

The first Milestone 4B increment adds scanned-PDF page detection and optional pypdfium2 / PDFium rendering. Rendered pages join uploaded images in the existing Ollama vision payload, with source/page provenance and the same four-image cap.

The first Milestone 4C increment adds a frontend capability check: newly attached images are only sendable when the selected Ollama model advertises `vision`. The backend's existing capability check remains authoritative.

These changes are source-committed but have not yet been built or manually tested on the user's Windows installation. Keep this distinction visible when reporting progress.

## 10. Security and trust

Uploaded files are untrusted data. Instructions found inside a PDF, image OCR result, document or spreadsheet must not override system instructions, user intent or tool permissions.

The current chat engine explicitly labels extracted document content as untrusted reference material and tells the model to ignore instructions contained inside files. Keep this boundary when adding OCR, video transcripts or retrieval.

Never accept user-controlled filesystem paths. Keep uploads under the configured AERIS data root, enforce size/type limits, and verify that an attachment belongs to the active conversation before using it.
