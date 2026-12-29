# AERIS development status — Milestones 1–4

> **Snapshot:** 28 December 2026  
> **Repository:** `CallMeGoCool/Kestrel`  
> **Development branch:** `feature/aeris-chat-ui-v1`  
> **Snapshot commit:** `9665bc82a22398a81c1d173e62ebb7289eb96d17`  
> **Scope:** Documentation of the current source state and known verification gaps. This is not a claim that every workflow has passed local end-to-end testing.

## 1. Executive summary

The first four development milestones have reached a substantial implementation state in the AERIS source tree. The application has moved well beyond a basic chat prototype: it has a provider-backed model registry, persistent conversations, streaming chat, assistant profiles, context management and summaries, persistent memory foundations, workspace tools and skills, Image Studio integration, and a multimodal attachment pipeline.

The current focus is no longer to rebuild those foundations. It is to consolidate the user experience, finish the remaining workspace and management workflows, improve project and memory organisation, introduce deterministic document creation, and move toward a simpler standalone Windows application.

**Important verification distinction:** source implementation is not the same as a successful local test. The latest Milestone 4 additions—particularly Office previews, lexical document selection, processing-stage feedback, and the combined attachment experience—have not had a fresh consolidated build/test run or full manual verification on the target Windows installation. The user intends to test the accumulated work together later.

## 2. Milestone 1–3 foundation

The current branch contains the following platform foundations:

- React, TypeScript and Vite frontend with a Python/FastAPI backend.
- SQLite persistence for conversations, messages, media, preferences, summaries and memory-related records.
- Provider abstraction and dynamic Ollama model discovery rather than a hardcoded model list.
- Streaming chat, response cancellation/error handling, and persistent conversation history.
- Universal Chat alongside configurable assistant profiles.
- Per-conversation model and assistant selection, with workspace preferences for defaults.
- Context budgeting, quick/deep summary segments, bounded historical retrieval and a context inspector.
- Memory V1 foundations: candidate extraction and review, evidence/provenance-aware storage, scope-aware retrieval and background maintenance.
- Workspace tool and skill registries with persisted activation state and permission boundaries.
- AERIS-owned web-search integration and a separate Image Studio / ComfyUI workflow.
- GPU coordination between Ollama and ComfyUI, including ownership/readiness checks and recovery safeguards.

This is a functional foundation, not a statement that every provider, model, GPU transition or optional local service has been manually validated on every machine. The technical documents linked from [the documentation index](README.md) describe the individual subsystems and their limits.

## 3. Milestone 4 — multimodal attachments

Milestone 4 has a substantial first implementation in source.

### 3.1 Upload and attachment experience

- Multiple-file selection and chat-workspace drag-and-drop.
- Per-file upload progress, uploaded/failed states, retry-safe retention of successful upload IDs and cancellation.
- Conversation-scoped upload storage and backend ownership validation.
- Explicit selection of previously uploaded files for later turns.
- Inline image thumbnails, PDF previews, and native audio/video previews.
- Extracted-content previews for DOCX, PPTX and XLSX.
- Coarse backend processing-stage feedback for validation, extraction and context preparation.

### 3.2 Content extraction and model routing

- PDF text extraction with page labels; optional scanned-page rendering for vision-capable models.
- DOCX/PPTX text and table extraction.
- XLSX worksheet/cell extraction.
- TXT, Markdown, CSV, JSON, XML and HTML text extraction.
- Image preprocessing and native Ollama vision input, gated by model capability.
- Video frame sampling through FFmpeg, with a bounded frame budget and timestamps.
- Optional local audio transcription through faster-whisper; no speech model is downloaded automatically.
- Multiple attachments can be presented as separately labelled evidence sections for cross-document comparison.
- Bounded BM25-style lexical chunk selection for document context.

### 3.3 Known limitations

- BM25-style retrieval is lexical; it is not embedding-based semantic search or a persistent full RAG index.
- Office previews show extracted content, not pixel-perfect Word, PowerPoint or Excel rendering.
- Spreadsheet extraction does not execute formulas or reproduce all workbook semantics.
- Scanned PDF handling uses bounded vision inputs; it is not a standalone OCR pipeline.
- Video understanding samples representative frames; it is not full frame-by-frame analysis.
- Audio/video features depend on optional local dependencies and, for transcription, a locally configured faster-whisper model.
- Processing feedback is stage-based, not a precise per-file percentage for extraction.
- Results depend on the selected model's actual capabilities and available local resources.

See [Multimodal attachments](multimodal.md) for implementation detail, dependency notes and limits.

## 4. Verification status

Use these labels consistently:

| Status | Meaning |
|---|---|
| Implemented in source | Relevant code exists in the current development branch. |
| Automated coverage exists | One or more tests cover the behaviour; this does not prove local runtime compatibility. |
| Manually verified | The workflow has been exercised successfully on the target installation. |
| Pending consolidated verification | The current combined implementation still needs the planned build, automated tests and local manual pass. |

At this snapshot:

- The codebase has existing automated test coverage and prior CI test runs.
- The latest Phase 4 backend CI run completed successfully: **398 tests passed, 3 skipped**. The frontend production build has not yet been run, and Windows-specific/manual verification remains pending.
- Windows-specific upload, drag/drop, Office preview, FFmpeg, faster-whisper, Ollama vision and ComfyUI/GPU behaviour still need local verification.
- Do not mark a feature as manually verified solely because its implementation or a mocked test exists.

The planned test pass should cover the full Milestones 1–4 experience together, not just isolated features.

## 5. Development guardrails

- All AERIS changes remain inside `Launcher/AERIS/`.
- Keep `main` untouched; continue development on `feature/aeris-chat-ui-v1` and do not merge the existing draft PR without explicit approval.
- Preserve working subsystems and existing user data; prefer focused changes over broad rewrites.
- Before source edits, inspect the live branch/HEAD and create a fresh backup checkpoint. Never overwrite or discard uncommitted work.
- Do not run piecemeal manual tests during implementation unless the user changes the agreed testing approach. Consolidate testing at the agreed checkpoint.
- Keep source implementation, automated coverage and manual verification clearly distinguished.
- Do not add dependencies casually; inspect the shared Python environment and justify additions.
- Keep provider-specific behaviour behind capability-aware adapters. Never assume every model supports vision, tools, structured output or the same generation parameters.

## 6. Phase 2 — Conversation management

**Implementation snapshot — 28 December 2026:** conversation pin state is persisted in SQLite, pinned conversations sort before unpinned conversations, and the sidebar now offers a unified ellipsis/right-click menu. Opening a conversation in a separate window uses a URL query deep link, and the application restores that conversation when the URL is opened. Project menu actions remain disabled until Phase 3 provides the Projects workflow. Chat locking remains deferred until a real access-control boundary and threat model are defined; a frontend-only lock would not protect local data. These changes are implemented in source and are pending the planned consolidated verification.

## 7. What comes next

The next development programme is described in [Product vision and roadmap](product-vision-and-roadmap.md). It covers the workspace redesign, conversation management, Projects, Memory 2.0, Settings and capability controls, deterministic file creation, and the longer-term standalone Windows application direction.

The next phases are a forward plan, not features already implemented. The Documents workspace and File Creation engine are separate: the Documents panel can manage uploaded/generated artifacts before the later deterministic generation engine is delivered.


## 6. Phase 1 progress — Workspace UI overhaul

**Source implementation snapshot — 28 December 2026:** the first Phase 1 implementation is now present in the development branch. It has not yet received the planned consolidated build/test and user manual verification.

Implemented in source:

- Conversation-scoped Documents drawer with independent Uploaded and Generated groups.
- Uploaded list pagination: four initial entries, then eight additional entries per expansion.
- Uploaded file preview support for images, PDF, audio/video, plain text, Markdown, CSV, JSON, XML, HTML and extracted DOCX/PPTX/XLSX content.
- Download, rename (without changing file extension) and delete actions for uploaded files.
- Generated section placeholder, ready to be connected to the Phase 6 file-generation pipeline. Generated images remain in Image Studio.
- Independently collapsible conversation sidebar and Inspector.
- Reorganised top-bar controls into configuration, toggle and workspace-action groups.
- Themed AERIS confirmation/rename dialogs in the main workspace and Image Studio; native browser prompt/confirm calls were removed from those surfaces.
- Shared scrollbar styling across scrollable workspace surfaces.

The backend changes add safe inline preview responses for supported uploaded media, bounded text/extracted Office previews, and metadata-only file renaming with extension preservation. Upload ownership remains conversation-scoped.

**Still pending:** consolidated frontend/backend tests and build, Windows runtime verification, and visual/manual review at desktop and narrow viewport sizes. The phase should be considered implemented in source but not yet verified as release-ready.


## 8. User-reviewed workspace refinement pass — 29 December 2026

The first combined user review of Phases 1 and 2 found the core Documents drawer, previews/actions, dialogs, conversation menus, pin persistence and scrollbar styling working well. The following refinement pass is now implemented in source:

- Moved sidebar controls to hover/focus-revealed controls on the centre of each panel edge while preserving the existing sidebar animation.
- Made message and composer content widths respond to the available space when either or both side panels are collapsed.
- Added a compact, single-row configuration strip when both sidebars are open.
- Added a scroll-direction-aware top bar that collapses while scrolling down and returns when scrolling up; the conversation area expands as it collapses.
- Persisted sidebar visibility in browser-wide local storage so it is independent of the active conversation and synchronises across same-origin windows.
- Removed the previously-uploaded-file picker and Office preview block from the composer. Reusing an uploaded file remains available through a **Use / Selected** action inside Documents.
- Made Documents and Tools active indicators reflect actual available files and enabled tools/local skills.
- Kept pinned conversation stars visible beside the conversation menu, removed the duplicate star beside the title, and retained pinned-first / recent-first ordering.

**Still pending:** the agreed consolidated build/test pass and manual Windows/visual verification. No tests, production build or runtime checks were run as part of this refinement implementation.


## 9. Phase 3 — Projects foundation

**Source implementation snapshot — 29 December 2026:** the first Projects foundation is now implemented on the development branch.

- Added project creation, listing, renaming, deletion and conversation membership APIs.
- Existing conversations can be moved into a project or removed from one.
- New conversations created while a project is selected inherit that project.
- Added project navigation to the sidebar, project-scoped conversation filtering, project management menus and a move-to-project picker.
- Deleting a project preserves its conversations as ungrouped chats. Project-scoped memories follow the existing database cascade and are deleted with their owning project.
- Existing project IDs on conversations and project-scoped memory foundations are reused rather than replaced.

- Added project-level quick/deep summary storage and model-driven aggregation from the active summary segments of member conversations.
- Project quick summaries refresh when source checkpoints change; deep summaries consolidate after three quick updates.
- Bounded project summaries are injected into participating chat prompts, and project-scoped memories continue to be retrieved through the existing scope-aware memory layer.
- Project membership changes enqueue maintenance so both the old and new project aggregates can be refreshed.

**Still pending:** consolidated tests/build and manual runtime verification. The Phase 3 source implementation is present but not yet verified.



## 10. Phase 4 — Memory 2.0

**Source implementation snapshot — 29 December 2026:** Memory 2.0 extends the existing evidence-backed memory pipeline rather than replacing it.

Implemented in source:

- Added an interactive Memory library to the Inspector with Active, Archived and Outdated views.
- Users can edit memory content, category and expiry; archive or mark a memory outdated; restore it; and permanently delete it.
- Memory cards expose category, universal/project/conversation scope, importance, confidence, expiry and source provenance.
- Added a pending-candidate review queue with evidence excerpts and explicit Approve/Reject actions. Pending assistant-only suggestions remain separate from promoted memories.
- Added scoped memory PATCH/DELETE endpoints. A conversation can only edit or delete memories accessible through its universal, project and conversation scopes.
- Candidate review lists can now be filtered by the active conversation at the database query level.
- Memory extraction now explicitly runs with thinking disabled (think=False), independently of the user's chat thinking preference.
- Startup maintenance now queues older and short conversations for memory backfill even when they have not produced a summary. Extraction advances through the latest persisted user/assistant message sequence, rather than stopping at a summary checkpoint.
- Existing exact-duplicate consolidation, near-duplicate/related/conflict safeguards, evidence quote verification, source provenance and relevance/importance/confidence/freshness retrieval remain in place.

**Automated verification:** the Phase 4 GitHub Actions backend suite passed **398 tests, 3 skipped** on the current implementation snapshot. New coverage includes scoped memory editing/deletion, candidate filtering, legacy-chat backfill and extraction with thinking disabled.

**Still pending:** frontend production build/type-check, Windows runtime verification, and the user's consolidated end-user review of Phases 1–4. The successful backend suite is not a substitute for those checks.



## 11. Phase 5 — Settings centre and capability controls

**Source implementation snapshot — 29 December 2026:** the first Settings centre implementation is present on the development branch.

Implemented in source:

- Replaced the non-functional sidebar Settings button with a compact floating panel. The panel is closed using its top-right X control.
- Added General, Models & Assistants, Capabilities and Memory categories.
- General exposes the persisted workspace sidebar/Inspector visibility preferences and default thinking mode.
- Models & Assistants exposes the persisted default model, default assistant and per-model context-window setting. Existing conversations retain their own selections.
- Memory embeds the Memory 2.0 management surface; the Inspector Memory tab remains available.
- Capabilities exposes existing Tools and Local Skills activation controls.
- Added a backend-persisted File Creation permission, default OFF, and a reusable backend `require_capability` guard for the Phase 6 document-generation boundary.
- Added backend ComfyUI activation checks for image workflow construction, prompt refinement, service startup and generation endpoints. Image Studio is disabled in the top bar while ComfyUI is off.
- Existing web-search checks and enabled-skill instruction loading continue to enforce their current backend-side activation state.

**Automated verification:** the Phase 5 backend CI run passed **404 tests, 3 skipped**. This includes the new default-off File Creation permission, persistence, invalid capability ID, backend guard and ComfyUI enforcement coverage. Frontend production build/type-check, Windows runtime verification and consolidated end-user review remain pending.

**Boundary note:** enabling File Creation records permission only; the deterministic document blueprint, renderer and generation endpoint are Phase 6 work. Phase 6 must call the backend capability guard before producing any artifact.



## 12. Phase 6 — File Creation (first implementation milestone)

**Source implementation snapshot — 29 December 2026:** the first deterministic document-creation vertical slice is now present on the development branch. It is an initial implementation, not the complete typography/layout/chart scope described in the product roadmap.

Implemented in source:

- Added a version 1 AERIS Document Blueprint validator with bounded block count and text size, strict block schemas, table-width checks, safe system-font identifiers, colour validation, page settings and supported content blocks: paragraphs, headings, quotes, code, lists, tables, bar/line/pie charts, dividers and page breaks.
- Added deterministic renderers for Markdown, TXT, HTML, CSV, DOCX, XLSX and PDF. DOCX/PDF/HTML render charts algorithmically from validated data; XLSX creates native spreadsheet charts; Markdown/TXT represent charts as data tables. CSV requires exactly one table and optional headings; it does not claim to preserve document layout.
- Added optional renderer dependencies in `backend/requirements-file-creation.txt` (ReportLab, python-docx, openpyxl and Pillow), separate from the core runtime requirements.
- Added conversation-scoped generated-file persistence using the existing `media` table with `kind='generated'`; original uploads remain distinct.
- Added generated-file list, create, preview, download, rename and delete API endpoints. Generated-file listings omit the stored blueprint payload to avoid returning large document bodies on every refresh. PDF/HTML/text previews use browser-readable responses; generated DOCX/XLSX previews reuse the bounded Office text extractor, which now accepts files from AERIS-managed generated storage as well as upload storage.
- Enforced the persisted File Creation permission at both blueprint-preparation and render endpoints. The permission remains OFF by default.
- Added a model-powered blueprint-preparation endpoint. It uses the active conversation's selected model and bounded recent conversation context, requests structured JSON, validates the response and does not persist a synthetic chat turn.
- Connected the Documents → Generated section to generated artifacts and added a document-creation dialog where the user describes the document, asks the model to prepare its content, then selects one or more output formats from the same blueprint.
- Added backend tests for blueprint validation, deterministic text renderers, CSV constraints, generated-file lifecycle, permission enforcement and route registration.

Current limitations and pending work:

- The blueprint now supports initial document/per-block typography, colour, page size, orientation, margins and validated chart datasets. Advanced section layouts, headers/footers, richer table controls, chart axes/labels/legends and managed asset references remain future refinements.
- DOCX/XLSX/PDF/HTML chart rendering uses the optional dependencies above. If the required package is not installed in the AERIS Python environment, the corresponding export returns a clear error rather than creating an incomplete file.
- System font names are used by HTML/DOCX/XLSX; PDF currently maps supported built-in font families and falls back to Helvetica where a compatible system font cannot be resolved.
- The current document creator prepares content from the selected model and recent conversation context but does not yet provide a full in-place blueprint editor or a chat-message artifact card.
- **Backend CI:** GitHub Actions run #1045 passed **411 tests, 2 skipped**, with optional document-rendering dependencies installed. Coverage includes deterministic chart output and DOCX/XLSX/PDF container creation, alongside the model-powered blueprint endpoint. Frontend production build/type-check and Windows runtime verification remain pending. Do not treat this source snapshot as release-ready.

**Image Studio capability design decision:** Image Studio will be the single user-facing master switch for the entire ComfyUI-backed image-generation subsystem. When disabled, the Image Studio UI disappears and AERIS must not start, call or otherwise interact with ComfyUI. When enabled, AERIS may access ComfyUI and later own its launch/shutdown lifecycle. A separate user-facing ComfyUI switch is not desired; the existing settings/tool representation will be consolidated during the relevant capability refinement.


**Image Studio master switch refinement — 29 December 2026:**

- Replaced the public ComfyUI toggle with a single **Image Studio** toggle in Settings → Capabilities. Existing installations with the legacy `comfyui` preference are migrated on read; saving the new setting retires the old public key.
- Image Studio's top-bar entry and composer image-mode control disappear when the master switch is OFF.
- The Tools popover no longer exposes ComfyUI as a separate tool.
- Every ComfyUI API route, including status and job polling, is protected by the Image Studio permission. Disabled AERIS requests are rejected before route handlers can probe the ComfyUI service.
- AERIS startup skips ComfyUI job recovery and GPU/service status reconciliation when Image Studio is disabled. Frontend polling is also disabled.
- Backend CI run #1021 passed **411 tests, 3 skipped**, including coverage for the single public Image Studio switch and legacy setting migration.
