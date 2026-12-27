# AERIS system architecture

## 1. What AERIS is

AERIS is a local-first AI workspace. It is the application and orchestration layer around local model runtimes and other services. It is not a single model, a single assistant persona, or an image-generation frontend.

The product boundary is:

- **AERIS platform:** conversation UI, persistence, routing, context assembly, permissions and service integration.
- **Model providers:** inference engines such as Ollama.
- **Assistant profiles:** reusable prompts and settings layered over the platform.
- **Tools:** discrete actions such as web search or ComfyUI workflows.
- **Skills:** instruction bundles that guide multi-step work and may describe how to use tools.
- **Local services:** ComfyUI, search providers, and other optional services.

Universal Chat and assistant profiles are separate concepts. A conversation can use a selected model and an assistant profile, but the core chat engine must not depend on a particular persona.

## 2. High-level architecture

```text
Browser UI (React + TypeScript + Vite)
  |
  | HTTP / Server-Sent Events
  v
FastAPI application
  |
  +-- Conversation and message APIs
  +-- Chat orchestration engine
  |     +-- Assistant profile
  |     +-- Context manager (history, summaries, memories)
  |     +-- Attachment preparation
  |     +-- Tool-intent routing / web evidence
  |     +-- Skill instruction loading
  |     +-- Model-provider interface
  |
  +-- Model registry and Ollama provider
  +-- File upload and retrieval APIs
  +-- Memory and inspection APIs
  +-- Search and webpage reader
  +-- Tools and skills registries
  +-- ComfyUI API and job manager
  |
  +-- SQLite database and AERIS-managed files
  |
  +-- Local Ollama runtime
  +-- ComfyUI runtime
  +-- Optional external search providers
```

The browser does not call Ollama or ComfyUI directly for normal chat. It calls AERIS, which validates the request, assembles context, coordinates resources and talks to the selected service.

## 3. Frontend

Location: `frontend/src/`

| File | Responsibility |
|---|---|
| `main.tsx` | React application entry point |
| `App.tsx` | Main workspace, conversation lifecycle, composer, streaming, model/profile selection, tools/skills controls and attachment picker |
| `App.css`, `index.css` | Workspace and global styling |
| `MessageRenderer.tsx` | Custom Markdown-like message renderer, including headings, lists, quotes, tables, inline formatting, math-like notation and syntax-highlighted code blocks |
| `MessageRenderer.css` | Message renderer styling |
| `ComfyUIPanel.tsx` | Image Studio UI, architecture/model selection, generation, jobs and gallery |
| `AIImageEditDialog.tsx` | Qwen3.5 vision-guided image-edit request UI |
| `ManualImageEditor.tsx` | Browser-side manual image editing UI |
| `ComfyUIPanel.css`, `AIImageEditDialog.css`, `ManualImageEditor.css` | Feature-specific styles |

The message renderer is custom code, not a full standards-compliant Markdown implementation. It currently handles common formatting and Markdown tables. A general chart renderer is not established by the presence of the database's `chart` media kind.

The composer currently exposes a file picker and pending-attachment chips. The inspected `App.tsx` does not implement drag-and-drop event handling.

## 4. Backend

Location: `backend/app/`

### Application and APIs

- `main.py`: creates FastAPI, initializes the database, seeds reserved assistant profiles, recovers ComfyUI/GPU state, starts memory maintenance and registers API routers.
- `api/chat.py`: streaming chat endpoint. It validates the payload and forwards the request to the chat engine.
- `api/conversations.py`: conversation and message operations.
- `api/files.py`: upload, list, download and delete attachment endpoints.
- `api/models.py`: Ollama model discovery and detail endpoints.
- `api/profiles.py`: assistant profile CRUD and default-profile selection.
- `api/tools.py`: tool catalogue and persisted enable/disable state.
- `api/skills.py`: local skill discovery and activation.
- `api/search.py`: search provider status, search and webpage reading.
- `api/memory.py`, `api/inspection.py`: memory and context inspection.
- `api/comfyui.py`: ComfyUI status, model catalogue, workflow, prompt preparation, image editing, jobs and image-library operations.
- `api/preferences.py`: workspace preferences.

### Chat orchestration

- `chat/engine.py`: the central orchestration path. It loads the conversation and profile, handles enabled tool routing, prepares attachments, retrieves context and memories, calls the provider, streams chunks and persists completed responses.
- `chat/context.py`: creates the base system/user/assistant context representation and preserves Ollama image payloads on user messages.
- `chat/context_manager.py`: budgets context and selects recent/relevant summary segments, memories and recent raw messages.
- `chat/summaries.py`, `chat/summarization.py`, `chat/summary_segments.py`: compatibility summaries, hierarchical quick/deep generation and immutable range-based summary storage.
- `chat/history_retrieval.py`: bounded lexical retrieval of older original messages when they match the current request.
- `chat/profiles.py`: assistant profile persistence.
- `chat/seed_assistants.py`: reserved starter profiles, including Default and Universal Chat.
- `chat/title_generator.py`: conversation title generation.

### Model layer

- `models/base.py`: provider-neutral `ChatRequest`, `ChatChunk` and `ModelProvider` interface.
- `models/ollama.py`: Ollama model registry, metadata and model inspection.
- `models/ollama_chat.py`: asynchronous Ollama chat API adapter, streaming response normalization and GPU-slot acquisition.

### Services

- `services/document_processing.py`: document extraction, image preprocessing and bounded attachment context preparation.
- `services/file_storage.py`: safe upload validation, storage and metadata lookup.
- `services/gpu_resource_manager.py`: exclusive GPU handoff between Ollama and ComfyUI.
- `services/comfyui_manager.py`: ComfyUI lifecycle/status/job management and AERIS image archival.
- `services/comfyui_workflows.py`: reusable ComfyUI workflow construction.
- `services/web_search.py`: provider-neutral web/academic/code search adapters.
- `services/web_reader.py`: bounded public webpage retrieval with redirect and private-network protections.
- `services/weather.py`: weather lookup.

### Memory and skills

- `memory/`: memory candidate extraction, validation, retrieval, maintenance and background jobs.
- `skills/manager.py`: discovers local skill manifests and instructions, persists activation state and loads enabled instructions.

## 5. Main request paths

### Text chat

1. The frontend posts to `POST /api/chat/{conversation_id}`.
2. FastAPI validates the payload and opens an SSE response.
3. `chat/engine.py` loads the conversation, active model and assistant profile.
4. Enabled tools are considered; web evidence is retrieved only when appropriate and permitted.
5. The context manager combines the latest raw exchange with recent/relevant summary segments and validated memories within a conservative token budget. Older summary segments remain in the archive and are retrieved only when the current request matches them.
6. The provider adapter sends a request to Ollama.
7. Chunks are streamed to the browser and the completed assistant response is persisted.

### Attachment chat

1. The frontend uploads each selected file to `POST /api/files/{conversation_id}`.
2. The upload is validated and stored under the AERIS data root; a media row records its metadata.
3. The frontend sends the returned attachment IDs with the chat request.
4. The chat engine verifies that every file belongs to the same conversation.
5. The document processor extracts text or prepares image bytes.
6. The prepared content is added to a model-facing copy of the latest user message.
7. Ollama receives text and, for vision-capable models, image payloads.
8. Original messages and attachment files remain stored separately from temporary extracted context.

### Image Studio

Image Studio is a separate media workflow, not the same pipeline as chat attachments. The browser calls AERIS's ComfyUI endpoints. AERIS validates model/workflow choices, coordinates GPU ownership, submits jobs to ComfyUI and archives completed outputs in its local image library.

See [Image Studio](image-studio.md).

## 6. Architectural invariants

- Keep provider-specific logic behind the model-provider boundary where practical.
- Do not hardcode one assistant persona into the core chat engine.
- Discover model and ComfyUI capabilities instead of assuming every installation is identical.
- Treat uploaded documents and retrieved web content as untrusted reference material, not instructions.
- Keep original messages and uploaded files; derived context must not replace source data.
- Enforce context, file, image and resource limits.
- Do not report a feature as manually verified merely because its unit tests pass.
- Keep AERIS source and documentation changes inside `Launcher/AERIS/`.
