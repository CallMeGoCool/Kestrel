# AERIS product vision and development roadmap

> **Planning document — 28 December 2026**  
> This document records the agreed product direction and proposed next development phases. It describes goals and design intent, not existing functionality. Implementation details may be refined after source inspection and phase-by-phase design.

## 1. Product north star

AERIS should grow into a polished, local-first AI workspace that can ultimately operate as a self-contained Windows application with a simple installation and launch experience.

The goal is to compete with established local AI frontends, including Open WebUI, through a combination of:

- A more coherent, carefully designed interface.
- Useful functionality integrated into one workspace rather than scattered across unrelated panels and terminal windows.
- Simpler setup, startup, configuration and day-to-day operation.
- A modular architecture that can work with different models and optional local services.
- Strong conversation, project, memory, file and capability management.
- A restrained resource footprint and no unnecessary bundled model weights or duplicate runtimes.

The user's current comparison suggests that Open WebUI installations can feel comparatively large and operationally involved. The exact size varies by installation and is not treated here as a verified benchmark. AERIS should measure its own packaged size, dependencies, startup time and resource use as the standalone work matures.

**AERIS is the platform; models are engines; assistants are configurations; tools perform actions; skills coordinate workflows.**

## 2. Standalone application direction

The long-term aim is for users to launch AERIS without manually opening several PowerShell windows or keeping track of separate backend/frontend terminals.

### 2.1 Proposed Windows runtime

A future distribution may include:

- The AERIS frontend and Python backend.
- A managed or bundled portable/embedded Python runtime, subject to packaging and licensing review.
- A small set of Windows launchers, potentially VBScript (`.vbs`) entry points.
- Background startup of required AERIS processes with PowerShell windows hidden (for example, a hidden process window style).
- AERIS-managed startup/shutdown, health checks, logs and error reporting.
- A clean application-facing status surface so hidden processes do not also mean hidden failures.

The launchers should be thin entry points, not the application architecture. The Python backend remains responsible for service lifecycle, health checks and safe process ownership. Hiding a console must never suppress actionable errors: failures should be surfaced in the UI and written to logs.

### 2.2 Standalone does not mean bundling everything

AERIS should own its user experience and orchestration, but it need not initially bundle every inference runtime, model weight or specialist service.

A sensible progression is:

1. Package and manage AERIS itself.
2. Detect and integrate supported local providers such as Ollama.
3. Manage optional services such as ComfyUI when configured and enabled.
4. Keep provider integrations modular so users can replace or omit services.
5. Evaluate a more self-contained runtime only when it improves setup, reliability or resource use.

Bundling multi-gigabyte model weights or duplicating an already installed runtime would work against the goal of a lean installation. Optional external services should be clearly identified rather than disguised as built-in components.

### 2.3 Operational principles

- One obvious launch action and one obvious shutdown action.
- Detect already-running services and avoid duplicate processes.
- Stop only processes AERIS owns or can safely identify.
- Check service readiness through health endpoints, not merely process creation.
- Keep logs and diagnostics accessible even when consoles are hidden.
- Recover gracefully after crashes or Windows restarts.
- Make data locations, backups, exports and deletion behaviour explicit.
- Keep local services loopback-bound by default unless remote access is deliberately configured.

## 3. Near-term development programme

The following seven phases supersede the older preliminary build sequence in `README_MAIN.md` for the remaining AERIS workspace programme. The first four milestones are the existing foundation; these phases describe the next major body of work.

### Phase 1 — Workspace UI overhaul

Primary goal: make the everyday workspace feel cohesive, clean and intentional.

**Implementation snapshot — 29 December 2026:** the first pass and user-reviewed refinement pass are present in source on `feature/aeris-chat-ui-v1`. The Documents drawer, Uploaded/Generated grouping, four-plus-eight pagination, supported previews/actions, edge-mounted hover controls for independently collapsible sidebars, adaptive chat widths, compact single-row top bar, scroll-direction-aware top-bar collapse, persistent workspace layout preferences, themed dialogs and shared scrollbar styling are implemented. Uploaded files can be selected for a later message from inside Documents rather than appearing as a duplicate picker in the composer. The Generated section remains an empty placeholder until Phase 6. Consolidated tests and visual review remain pending.


Planned work:

- Add a conversation-specific **Documents** panel.
- Show two independent collapsible groups: **Uploaded** and **Generated**.
- Initially show four items per group; each expansion reveals up to eight more.
- Keep group counts visible when collapsed.
- Clicking a document opens an appropriate preview; provide supported actions such as download, rename and delete.
- Uploaded images may appear in Documents. Images generated through Image Studio remain in Image Studio rather than being duplicated into Documents.
- Add a Documents entry point in the workspace top bar.
- Make the left conversation sidebar and right Inspector independently collapsible.
- Reorganise the top bar so model, assistant, context, thinking, web search, Image Studio and Tools controls have a clearer hierarchy.
- Replace browser `prompt()` / `confirm()` interactions with themed AERIS dialogs and notifications.
- Establish consistent scrollbar styling across chat, composer, Image Studio and other scrollable surfaces.

The Documents panel is a file-management and preview surface. Its Generated group can remain empty until Phase 6 supplies the generation engine.

### Phase 2 — Conversation management and chat menus

Primary goal: make conversations easier to organise and control.

**Implementation snapshot — 29 December 2026:** persistent pinning and pinned-first ordering, persistent star visibility beside the conversation menu, a shared ellipsis/right-click context menu, and URL-backed conversation deep links for opening chats in separate windows are present in source. Pinned conversations remain above unpinned conversations, with recent activity ordering within each group. Move/remove-from-project menu actions are intentionally unavailable until Phase 3 supplies the Projects API and UI. Chat lock is deferred until a real access-control boundary and threat model are defined; a frontend-only lock would be misleading. This implementation is pending consolidated verification.

Planned work:

- Replace the current delete/rename-only affordances with a pin control and contextual ellipsis menu.
- Provide the agreed actions where appropriate: rename, open in a new window, move to project, remove from project, and lock chat.
- Support a right-click context menu as well as the menu control.
- Persist pin state and make new-window/deep-link behaviour reliable.
- Define chat-lock semantics before implementation. A convenience lock is not equivalent to cryptographic protection; never store plaintext passwords or imply security that is not actually provided.
- Keep destructive actions behind clear confirmation and preserve conversation data rules.

### Phase 3 — Projects

Primary goal: make a Project a useful group of related conversations, not merely a folder label.

**Implementation snapshot — 29 December 2026:** project CRUD and membership workflows, sidebar project navigation, project-scoped chat creation, project quick/deep summary aggregation, bounded project-context injection, and project-memory retrieval are implemented in source. Consolidated tests/build and manual verification remain pending.

Planned direction:

- Create, rename, browse and delete Projects with safe conversation reassignment rules.
- Allow conversations to be moved into and removed from Projects.
- Preserve each conversation's own quick and deep summary history.
- Aggregate participating conversations' quick summaries into a Project-level quick summary.
- Consolidate Project quick summaries into a Project-level deep summary.
- Supply each participating chat with bounded, relevant Project context rather than dumping every conversation transcript into every prompt.
- Integrate Project-scoped memories and keep provenance/scope clear.
- Preserve original conversations and source messages; project summaries are derived context, not replacements.

### Phase 4 — Memory 2.0

Primary goal: improve durable, useful memory while retaining the evidence and maintenance foundations already present in Memory V1.

**Implementation snapshot — 29 December 2026:** the existing evidence-backed pipeline now has user-facing management in the Inspector. Users can review active, archived and outdated memories; edit content/category/expiry; restore or archive/outdate entries; permanently delete memories; inspect source provenance; and approve/reject pending extraction candidates. Extraction runs with thinking disabled and startup maintenance backfills older and short chats independently of summary availability. The backend suite passes 398 tests with 3 skipped; frontend build and user manual verification remain pending.

Planned direction:

- Keep the thinking-disabled extraction path and continue tuning its latency/resource profile without removing evidence validation.
- Continue monitoring backfill coverage for older and recent conversations, including large histories and projects.
- Keep extraction separate from automatic promotion: a candidate should not become permanent merely because a model proposed it.
- Retain evidence/provenance, confidence, importance, freshness, duplicate and contradiction checks.
- Support universal, project and conversation scopes with clear retrieval boundaries.
- Detect stale or superseded information and avoid resurrecting deleted facts.
- Integrate the Inspector memory manager into the Phase 5 Settings centre while retaining the same scoped APIs and provenance rules.
- Ensure deletion handles related candidates/index entries and derived summaries where necessary, without silently deleting unrelated source conversations.

The existing memory subsystem is a foundation to extend, not something to discard and rebuild without evidence.

### Phase 5 — Settings centre and capability controls

Primary goal: give users a clear place to manage AERIS behaviour.

**Implementation snapshot — 29 December 2026:** the first Settings centre implementation is now present in source. The floating panel has four categories—General, Models & Assistants, Capabilities and Memory—and closes through its top-right X control. It reuses persisted workspace preferences, the Memory 2.0 manager and existing tool/skill activation APIs. File Creation has a dedicated persisted capability permission that defaults OFF. ComfyUI generation endpoints now check the backend's persisted activation state; web-search and skill availability continue to use their existing backend-side checks. The backend suite passes 404 tests with 3 skipped; the frontend build and consolidated user verification remain pending.

Implemented in source:

- Added a compact floating Settings panel with General, Models & Assistants, Capabilities and Memory categories.
- Added workspace layout controls for the conversation sidebar and Inspector, reusing the existing cross-window persisted layout preference.
- Exposed the persisted default model, assistant, per-model context window and thinking preference controls.
- Embedded the Memory 2.0 management surface in Settings while retaining the Inspector Memory tab.
- Added a backend-persisted File Creation permission with a default of OFF and a reusable backend guard for the Phase 6 renderer.
- Exposed existing Tools and Local Skills activation controls with explanations.
- Added backend ComfyUI capability checks to image-generation, prompt-refinement and managed-start endpoints; the Image Studio entry point is unavailable while ComfyUI is disabled.

### Phase 6 — File Creation and deterministic document rendering

Primary goal: let AERIS create downloadable documents without asking an AI model to create binary files.

#### 6.1 Core rule

**The model creates the content and document instructions; AERIS creates the file.**

The AI should generate a format-independent structured representation—provisionally called the **AERIS Document Blueprint**. AERIS then validates that blueprint and uses ordinary deterministic code and file libraries to render the requested output.

The model is not asked to generate a PDF, DOCX or XLSX binary. PDF/Word/spreadsheet conversion and saving must not require another AI call.

#### 6.2 Blueprint contents

The blueprint should be able to represent:

- Text blocks: title, headings, paragraphs, captions, footnotes and lists.
- Typography: font family, size, weight, alignment and spacing.
- Layout: page size, orientation, margins, columns, sections and page breaks.
- Tables: headers, rows, cell formatting, widths and supported merges.
- Charts: type, labels, datasets, axes, legends and styling.
- Visual styling: palette, colors, borders, fills, highlights, dividers and backgrounds.
- Metadata: document title, author and descriptive properties.
- Asset references: references to already-existing approved assets, not instructions to generate new images.

Markdown-like text is useful inside the blueprint, but plain Markdown alone is not expressive enough for every layout, chart and typography requirement. A structured schema (for example, versioned JSON with typed content blocks) should be the authoritative intermediate representation.

#### 6.3 Rendering and format selection

The intended workflow:

1. User requests an actual file and File Creation is enabled.
2. The selected model produces the content and a structured blueprint.
3. AERIS validates and normalises the blueprint, checks table/chart data and verifies asset references.
4. AERIS reports that the document content is ready.
5. The user chooses one or more output formats.
6. Deterministic renderers generate the requested files.
7. The generated artifacts and source blueprint are stored against the active conversation and listed under Documents → Generated.

Potential output formats:

| Format | Rendering behaviour |
|---|---|
| PDF | Apply page layout, typography, colors, tables, charts and supported visual elements. |
| DOCX | Create editable Word paragraphs, styles, tables and supported charts. |
| Markdown | Keep headings, lists, links and tables; omit unsupported page styling. |
| TXT | Keep readable text and simplify structures; discard visual styling. |
| HTML | Preserve supported semantic structure and rich styling. |
| CSV | Export a suitable single tabular dataset; do not pretend CSV can contain document layout or charts. |
| XLSX | Create worksheets from tables/data and optionally apply cell formatting and charts. |

The blueprint is preserved so a user can later render another format or revise the content without recreating the whole document from scratch. Multiple formats may be rendered from the same blueprint.

#### 6.4 Images and charts

- File creation must not trigger image generation.
- Charts, bars, tables, simple diagrams and shapes should be drawn algorithmically from structured data.
- Existing user-uploaded or separately generated Image Studio assets may be referenced when explicitly appropriate.
- Generated images remain managed by Image Studio; the document system should reference an existing asset rather than regenerate it.
- If an asset reference is missing or inaccessible, validation should report it and use a defined fallback rather than silently invoking image generation.

#### 6.5 Capability and permission model

- File Creation defaults to OFF.
- When OFF, AERIS may still receive, read, analyse and discuss uploaded files, but must not create downloadable file artifacts.
- When ON, AERIS can create a blueprint and render files only through available, supported handlers.
- Backend permission checks are authoritative.
- Capability awareness must distinguish model content/structured-output support from AERIS renderer support. A model does not need native PDF or DOCX generation if it can reliably produce the required content representation.
- The system must not claim a particular model (including Qwen 3.5) supports a capability until that model/provider combination has been checked.
- Rendering errors should be surfaced clearly; never report a file as created until the renderer has saved and verified it.

#### 6.6 First implementation milestone

The first source implementation now includes a versioned JSON blueprint with paragraphs, headings, quotes, code blocks, lists, tables, bar/line/pie charts, dividers and page breaks; validated system-font/size/colour metadata and initial page settings; deterministic Markdown, TXT, HTML, CSV, DOCX, XLSX and PDF renderers; conversation-scoped generated-file storage; and generated-file list/create/preview/download/rename/delete endpoints. The selected conversation model can prepare a validated blueprint using a bounded recent conversation snapshot. The Documents → Generated UI now provides a content-preparation and format-selection workflow. Generated DOCX/XLSX files can be previewed through the existing bounded Office text extractor.

The first renderers support initial typography, colour, A4/Letter page settings, margins and chart datasets. Charts are rendered algorithmically in HTML/DOCX/PDF, as native charts in XLSX, and as data tables in Markdown/TXT. Further work remains for richer page sections, headers/footers, table controls, chart axes/legends, and managed asset references. DOCX, XLSX, PDF and chart rasterisation use optional dependencies installed from `backend/requirements-file-creation.txt`. PDF embeds a compatible installed system font where available and falls back to Helvetica otherwise. CSV is intentionally restricted to a single table plus optional headings. The renderer does not silently pretend CSV can represent a full document.

The model-preparation and rendering endpoints both enforce the persisted File Creation capability, which remains OFF by default. GitHub Actions backend run #1050 passed 411 tests with 2 skipped, with optional document-rendering dependencies installed and chart/Office/PDF render checks exercised. Frontend production build/type-check and Windows end-user verification remain pending for this first implementation milestone.

#### 6.7 Image Studio and ComfyUI activation rule

Image Studio is the single user-facing switch for the image-generation subsystem. There must not be a second ComfyUI toggle. This rule is now implemented in source: the public tool registry exposes Image Studio rather than ComfyUI, the Settings panel owns the single toggle, the top-bar and composer image controls disappear when disabled, all ComfyUI routes are permission-gated, and AERIS skips ComfyUI startup probing/reconciliation while disabled. Existing installations with the legacy `comfyui` setting are read compatibly and migrate to the new `image_studio` key when saved. Enabling Image Studio permits AERIS to access ComfyUI; a later lifecycle integration will let AERIS launch and stop the service it owns. ComfyUI is an implementation dependency, not a separately managed user-facing feature. Backend CI run #1050 passed 411 tests with 2 skipped.

### Phase 7 — Standalone integration, packaging and consolidated verification

Primary goal: bring the workspace together as a polished Windows application and verify the complete system.

Planned work:

- Review the Python runtime strategy: portable/embedded Python versus another maintainable packaging approach.
- Package the frontend and backend for a clean user installation.
- Add simple VBS or equivalent launch/stop entry points where useful.
- Hide unnecessary PowerShell windows while retaining logs and visible error reporting.
- Integrate process ownership, health checks, startup recovery and shutdown.
- Measure installation size, cold-start time, idle RAM/CPU usage and operational reliability.
- Avoid bundling large model weights or duplicating services the user already has unless there is a clear benefit.
- Provide a simple first-run configuration and provider detection flow.
- Perform consolidated functional, regression, Windows and resource-usage testing across Phases 1–6 and the existing Milestones 1–4.
- Update user-facing documentation, troubleshooting and backup/restore guidance.

Phase 7 is a longer-term integration and release phase. It does not mean every optional inference provider or model must be bundled into the AERIS installer.

## 4. Cross-phase product principles

1. **Local-first and user-controlled:** keep data and capabilities under the user's control.
2. **Model independence:** use capability-aware provider interfaces; do not hardcode one model or assistant.
3. **Deterministic where possible:** use ordinary code for predictable operations such as file rendering, storage and lifecycle management.
4. **No hidden permissions:** frontend controls must correspond to backend-enforced permissions.
5. **Preserve originals:** summaries, blueprints, extracted text and indexes are derived data; define their lifecycle explicitly.
6. **Resource-aware:** avoid unnecessary model calls, duplicate runtimes, automatic model downloads and GPU contention.
7. **Honest status:** distinguish planned, implemented, automatically tested and manually verified work.
8. **Safe operations:** never kill processes AERIS does not own, execute arbitrary model-generated shell/code, or delete data outside managed storage.
9. **Incremental delivery:** create a checkpoint before edits, implement one phase at a time, and test at the agreed integration points.
10. **Keep the architecture understandable:** introduce a new service or dependency only when it solves a concrete problem.

## 5. Scope and source-of-truth notes

- This roadmap applies to AERIS under `Launcher/AERIS/`.
- The current development branch is `feature/aeris-chat-ui-v1`; `main` remains untouched until the user explicitly approves a merge.
- The existing draft pull request remains open; this roadmap does not authorise merging it.
- Phases 1–7 are proposed next steps. They are not claims of implementation.
- Detailed current behaviour and technical limitations remain documented in the subsystem documents under `docs/`.
- If a phase reveals a conflict with existing architecture or user data, pause and resolve the design before making broad changes.
