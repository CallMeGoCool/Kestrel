# AERIS — Project Constitution & Product Specification

> **Purpose of this document:** This is the living source of truth for AERIS. Use it to keep product decisions, architecture, implementation and future discussions aligned. When in doubt, consult this document before proposing a new direction.
>
> **Status:** Living specification — December 2026  
> **Project type:** Local-first, extensible AI workspace  
> **Primary deployment target:** Windows desktop environment, accessed through a browser at localhost initially

---

## 1. Product vision

AERIS is a **universal, local-first AI chat and productivity workspace**, inspired by the flexibility and usability of applications such as Open WebUI, but designed to become a broader personal AI environment.

AERIS is not a wrapper dedicated to one model or one personality. It is the application and orchestration layer that lets the user work with different local models, assistants, tools, skills, files and media workflows from one coherent interface.

The central principle is:

**AERIS is the platform. Models are engines. Assistants are configurations. Tools perform actions. Skills coordinate workflows.**

Ananya is one assistant that can live inside AERIS. She is not the foundation of the platform, and no core component should be hardcoded around her identity, prompt, model or settings.

### 1.1 Primary goals

1. Provide a polished, reliable, ChatGPT/Open-WebUI-like universal chat experience.
2. Work with any compatible model installed in Ollama, discovering models dynamically rather than hardcoding names.
3. Support multiple assistant profiles with independent personalities, prompts, preferred models and generation settings.
4. Preserve conversations and their complete message history.
5. Handle text, images, documents, tables, code, audio and video through appropriate extraction and model workflows.
6. Provide an extensible tool and skill system.
7. Integrate existing local services, especially Ollama, the existing search service and ComfyUI.
8. Coordinate limited GPU resources intelligently.
9. Remain modular so new models, tools, skills, media processors and services can be added without redesigning the core.
10. Keep user data local by default and make data lifecycle behaviour understandable and controllable.

### 1.2 Product principles

- **Universal first:** no model, assistant or provider should be privileged in the core architecture.
- **Local-first:** local services and local data are the default.
- **Modular:** features should be separable and replaceable.
- **Capability-aware:** the application must discover what a model or service can actually do.
- **Explicit control:** destructive actions and consequential external actions require appropriate user confirmation.
- **Honest status:** distinguish implemented, planned, experimental and unavailable features.
- **Resource-aware:** do not assume unlimited VRAM, RAM or compute.
- **Progressive complexity:** get the core chat experience working before adding advanced orchestration.
- **Preserve source data:** summaries and derived information must not silently replace original messages or files.

---

## 2. Product scope and operating model

### 2.1 Universal chat

Universal Chat is the default general-purpose workspace. The user can select any discovered model and start a conversation without having to create an assistant profile.

It should support:
- Model selection per conversation.
- Switching models during an existing conversation.
- Per-conversation generation settings where supported.
- Streaming responses.
- Conversation history and management.
- Attachments and multimodal input where supported.
- Tool and skill use when enabled and applicable.

A conversation should not be permanently tied to one model merely because that model started it. The user should be able to continue with another model. The UI and stored message metadata should make model changes traceable.

### 2.2 Assistant profiles

An assistant is a reusable configuration layered over the platform. It is not a separate application and should not require a separate conversation database.

A simple assistant profile initially contains:
- Name.
- Description (optional).
- System prompt.
- Preferred/default model.
- Generation settings or a reference to a model configuration profile.
- Avatar/icon (optional).
- Enabled/disabled status.

Examples:
- Ananya — conversational companion.
- Research Assistant — research-oriented behaviour.
- Coding Assistant — software-development workflow.
- Writing Assistant — drafting and editing.

The initial profile system should remain deliberately simple. Do not prematurely add complex per-assistant memory stores, knowledge bases, skill bundles or nested agent configuration. Those can be introduced later if real usage justifies them.

Universal Chat remains available independently of assistant profiles.

### 2.3 Model, assistant and conversation separation

These are distinct entities:

| Entity | Meaning | Example |
|---|---|---|
| Model | Inference engine exposed by a provider/runtime | `qwen3.5:4b-q8_0` |
| Assistant profile | Reusable behaviour/configuration | Ananya |
| Conversation | A persistent discussion with ordered messages | “AERIS architecture” |
| Message | One user, assistant, system or tool entry | User prompt or model response |
| Tool | A discrete callable action | Search the web |
| Skill | A workflow combining instructions and tools | Web research |
| Provider/service | Runtime or external/local system | Ollama, ComfyUI, search service |

The core chat engine must not contain Ananya-specific instructions or assumptions.

---

## 3. User experience and interface

### 3.1 Overall interface

The initial interface is a modern, responsive, dark-first web application served locally. The design should feel familiar to users of ChatGPT/Open WebUI without copying their branding.

The initial delivery is browser-based at localhost. A packaged desktop application may be considered later, but it is not a prerequisite for the first usable version.

### 3.2 Main layout

The intended main workspace includes:

- **Sidebar:** new chat, conversation history, search/filter, assistant selection and navigation to settings or management areas.
- **Chat header:** conversation title, active assistant/model, model selector and relevant conversation actions.
- **Message area:** user and assistant messages, tool activity, citations, attachments and generated media.
- **Composer:** text input, attachment controls, tool/skill controls where relevant, send and stop controls.
- **Settings/management views:** model management, assistant profiles, skills, tools, resource status and application settings.

The interface should be responsive and usable on smaller screens, while desktop is the primary development target.

### 3.3 Core chat interactions

Expected chat functionality:

- Create a new conversation.
- Rename a conversation.
- Delete a conversation after explicit confirmation.
- Browse previous conversations.
- Search conversations and messages.
- Stream model responses.
- Stop an in-progress generation.
- Regenerate an assistant response.
- Edit a previous user message and resend it.
- Preserve message ordering and timestamps.
- Render Markdown, headings, lists, tables, links and code blocks.
- Copy code and message content.
- Display syntax highlighting for code.
- Export conversations (format and implementation to be decided).
- Display attachments and generated media inline.
- Show tool/skill activity and results clearly.
- Show errors and recovery options without silently losing user input.
- Support model switching within a conversation.

Conversation branching/forking is a desirable advanced feature. It should preserve the original path rather than destructively rewriting it.

### 3.4 Context and generation visibility

The user should eventually be able to inspect:
- Active model and model configuration.
- Effective context limit for the current run.
- Approximate context usage.
- Recent messages included in context.
- Whether older messages were summarized or retrieved.
- Active attachments and extracted content.
- Tool/skill activity.
- Resource state when it affects generation.

A context inspector is planned because the local GPU has limited VRAM and context length directly affects memory use and performance.

---

## 4. Model/provider layer

### 4.1 Initial provider: Ollama

Ollama is the first inference provider. AERIS should communicate with its local HTTP API and discover installed models dynamically.

Known local endpoint:
- Ollama API: `http://127.0.0.1:11434`

The application must not assume that only two currently installed models will ever exist. It must query Ollama and build its model list from the returned data.

### 4.2 Model discovery and registry

For every discovered model, AERIS should retrieve and store/cache useful metadata such as:
- Model name/tag.
- Model digest.
- Size.
- Modified timestamp.
- Family/architecture.
- Parameter size.
- Quantization.
- Model format.
- Advertised capabilities.
- Relevant model metadata such as architecture context length.
- Provider/runtime identity.

The registry should distinguish provider-reported metadata from user preferences and runtime-effective settings.

### 4.3 Capability-aware model handling

Models may differ in support for:
- Text completion/chat.
- Vision/image input.
- Tool/function calling.
- Thinking/reasoning modes.
- Embeddings.
- Audio input/output.
- Structured output or JSON modes.
- Other provider-specific capabilities.

AERIS must not assume that all models support all features. It should:
1. Discover capabilities where the provider exposes them.
2. Represent unknown capability status as unknown, not false or true.
3. Enable only workflows that are supported or have a valid fallback.
4. Avoid sending unsupported parameters.
5. Handle provider errors gracefully and explain the limitation.

### 4.4 Model configuration profiles

Model settings should be separated into three layers:

1. **Provider metadata:** what Ollama/model metadata reports.
2. **User/model profile:** the user's preferred defaults and overrides.
3. **Runtime settings:** the effective settings sent for a specific generation.

Possible settings include:
- Context length.
- Temperature.
- Top-p.
- Top-k.
- Repeat/presence/frequency penalties where supported.
- Seed.
- Stop sequences.
- Thinking mode where supported.
- Keep-alive/unload preferences.
- Other model-specific options.

Do not expose every possible setting to every model indiscriminately. Use model/provider capability and compatibility information.

A context limit advertised by model metadata is not necessarily the context value currently configured for a particular Ollama model or the amount that can be used comfortably on the user's hardware. AERIS must keep those concepts separate.

### 4.5 Model management

Planned model-management capabilities:
- List installed models.
- Inspect model details.
- Pull/download a model.
- Show download progress.
- Cancel a download where supported.
- Remove a model, with confirmation.
- Load/unload or otherwise manage runtime residency where supported.
- Inspect model configuration and Modelfile.
- Create custom models from a Modelfile.
- Edit/rebuild custom models.
- Display model size and relevant hardware implications.

Destructive operations such as deleting a model or rebuilding a custom model must be confirmed. The UI should explain when an operation may replace or affect an existing model.

### 4.6 Current model observations (not hardcoded assumptions)

At the time of this specification, the local Ollama installation reported:
- `ananya:latest`
- `qwen3.5:4b-q8_0`

Ananya is based on Qwen 3.5 4B, Q8_0, with a configured `num_ctx` of 8192 in its current Modelfile. Its reported capabilities include completion, vision, tools and thinking. Its model metadata advertises a larger architecture context length, but that must not be mistaken for the configured runtime context or a practical hardware target.

These are environment observations, not fixed AERIS defaults. Future installations may have completely different models.

---

## 5. Conversation storage, history and data lifecycle

### 5.1 Persistence

SQLite is the initial database. Original conversation messages must be preserved as the canonical record.

Current database foundation includes tables for:
- `assistant_profiles`
- `conversations`
- `messages`
- `conversation_summaries`
- `memories`
- `memory_sources`
- `media`
- `settings`

Foreign keys, indexes, JSON validation and connection handling are part of the existing foundation.

### 5.2 Message model

Messages should support:
- Role (`system`, `user`, `assistant`, `tool`).
- Text content.
- Structured parts for multimodal content.
- Metadata.
- Timestamps.
- Model/provider attribution where relevant.
- Tool-call/result linkage where relevant.
- Attachment/media references.

Keep original message content separate from derived summaries, extracted document text and memory records.

### 5.3 Context engine

The selected direction is a **Balanced Context Engine**.

It should:
1. Keep recent messages available for normal conversational continuity.
2. Periodically summarize older portions when the conversation grows.
3. Store summaries separately from original messages.
4. Retrieve relevant older details when needed.
5. Include retrieved information with clear internal provenance.
6. Avoid sending the entire conversation history to the model on every request.
7. Respect the effective context budget of the selected model and hardware.

The system should preserve all original messages even after summarization. Summaries are aids for context construction, not replacements for the source conversation.

### 5.4 Memory

The database foundation anticipates two broad categories:
- Conversation-specific information.
- Persistent information that may be useful across conversations.

Memory must be handled conservatively:
- Store useful, relevant information rather than every trivial detail.
- Track sources for memory items.
- Extract memories through the latest successfully persisted summary checkpoint, including lightweight summaries; do not wait for a deep consolidation cycle.
- Preserve follow-up maintenance work when new messages arrive while a maintenance job is running.
- Distinguish user-provided facts from model inferences.
- Allow review and correction.
- Do not allow deleting one conversation to accidentally delete independent persistent memories.
- Avoid presenting uncertain inferred details as facts.

A sophisticated autonomous memory system is a future capability, not a prerequisite for basic chat.

### 5.5 Deletion policy

The agreed deletion behaviour:
- Inactive conversations remain stored until the user explicitly deletes them.
- Deleting a conversation requires explicit confirmation in the UI.
- Once confirmed, deletion is immediate and permanent from AERIS's managed storage.
- Associated messages, conversation summaries, conversation-specific memories and conversation-owned files should be removed.
- Independent persistent memories must be preserved.
- Shared media/resources must not be removed while still referenced elsewhere.
- Files outside AERIS's managed data root must not be deleted by conversation cleanup.

The existing SQLite deletion foundation includes safeguards for shared resources and files outside the AERIS data root. Continue testing this behaviour as the media system grows.

---

## 6. Attachments and multimodal processing

Attachments are a core part of the intended application, but processing must be appropriate to file type, model capability and context budget. Do not simply dump arbitrary file contents into the prompt.

### 6.1 General attachment UX

Planned user experience:
- Drag and drop.
- File picker.
- Multiple attachments.
- Attachment previews.
- Remove an attachment before sending.
- Show upload/processing state.
- Show extraction failures clearly.
- Retain file references in conversation history.
- Display images, document previews and generated media inline where practical.

Validate file types and sizes. Treat uploaded files and their contents as untrusted input.

### 6.2 Images

Initial image pipeline:
- Accept common formats such as PNG, JPG/JPEG and WEBP.
- Validate actual file type rather than trusting extension alone.
- Resize large images to a configurable maximum dimension (initial target around 1024 px).
- Preserve aspect ratio.
- Re-encode/compress where appropriate (for example JPEG around quality 85 when suitable).
- Send image content to Ollama using the supported image-input format when the selected model supports vision.
- Preserve the original upload separately when needed for display or future processing.

Do not send image data to text-only models. Provide a useful explanation or alternate extraction path.

### 6.3 PDFs

Two main paths:

**Text-based PDFs**
- Extract text using PyMuPDF.
- Clean and structure extracted content.
- Convert useful content into readable Markdown.
- Use direct context for short documents.
- Use chunking and retrieval for large documents.

**Scanned/image-heavy PDFs**
- Render relevant pages to images.
- Resize/compress pages.
- Send pages to a vision-capable model.
- Support questions about charts, diagrams, figures and page layout when the selected model can interpret images.

Do not assume every PDF has an extractable text layer.

### 6.4 Office and structured files

Planned support:
- DOCX.
- TXT.
- Markdown.
- CSV.
- XLSX.
- JSON.
- Common code and configuration files.

Processing should preserve structure:
- DOCX headings, paragraphs and tables.
- CSV/XLSX column names, types and relevant rows.
- JSON hierarchy.
- Code formatting and file identity.

For large files, use previews, sampling, summaries and retrieval rather than inserting the entire file into a prompt.

### 6.5 Video

Planned video workflow:
1. Inspect the file and metadata.
2. Use FFmpeg to extract representative frames at configurable intervals or scene changes.
3. Extract audio.
4. Transcribe speech using a local speech-to-text system such as Whisper when available.
5. Preserve timestamps.
6. Send selected frames to a vision model and transcript to a suitable text model.
7. Combine the results for questions about the video.

The application should make it clear that extracted frames are samples and may not represent every moment.

### 6.6 Audio

Audio processing is a planned extension:
- Local speech-to-text.
- Transcription with timestamps where available.
- Audio summarisation and question answering.
- Optional text-to-speech.
- Audio generation or processing through compatible local tools.

Exact models and implementation choices remain to be decided.

### 6.7 Context and resource safeguards

All extracted content should be subject to:
- File-size limits.
- Page/row/frame limits where appropriate.
- Token/context budgeting.
- User-visible processing status.
- Retrieval for large sources.
- Source references so answers can be traced back to files/pages/rows/timestamps.

---

## 7. Tools and skills framework

This distinction is fundamental to AERIS.

### 7.1 Tools

A **tool** is a discrete action or capability that the platform can invoke.

Examples:
- Search the web/local search service.
- Fetch and extract a webpage.
- Read or inspect a file.
- Run a ComfyUI workflow.
- Extract video frames.
- Transcribe audio.
- Search a knowledge base.
- Perform a permitted local operation.

A tool should have:
- A stable identifier and name.
- Description of what it does.
- Input schema.
- Output schema.
- Permission requirements.
- Availability/dependency checks.
- Error handling.
- Execution and timeout policy.
- Clear result reporting.

Tools should be modular and independently testable.

### 7.2 Skills

A **skill** is a higher-level workflow that combines instructions, decision logic and one or more tools to accomplish a broader task.

Examples:
- Web Research skill: search, select sources, fetch pages, extract relevant content, synthesise findings and cite sources.
- ComfyUI Generation skill: understand the user's request, prepare prompts/settings, review the workflow, submit generation and return the output.
- Video Analysis skill: inspect video, extract frames/audio, transcribe and analyse.
- Coding Assistant skill: inspect relevant project context, plan changes, edit code through permitted tools, run tests and explain results.
- Knowledge Base skill: ingest documents, index chunks, retrieve relevant passages and answer with source references.
- Audio Processing skill: transcribe, summarise, transform or generate audio using configured local tools.

A skill may call multiple tools in sequence, conditionally or iteratively.

### 7.3 Skill discovery and activation

The desired system should support:
- A registry of available skills.
- Skill metadata and descriptions.
- Dependency and tool availability checks.
- Discovery of new skills.
- Persistent enabled/disabled state.
- User review before activating newly discovered skills.

**Newly discovered skills must remain disabled until the user explicitly enables them.** Discovery must not silently grant new capabilities or permissions.

The user should be able to:
- Browse available skills.
- Read what each skill does.
- See required tools/dependencies.
- Enable or disable a skill.
- Inspect relevant permissions.
- See when a skill is being used.

### 7.4 Automatic skill selection

AERIS may automatically identify a relevant enabled skill from the user's request. Automatic selection must respect:
- Whether the skill is enabled.
- Whether required tools are available.
- Whether the action requires user approval.
- Whether the current model supports the required interaction.
- Resource availability.

For consequential actions, present a review/confirmation step. Do not claim an action succeeded until the underlying tool reports success.

### 7.5 Initial planned skills

| Skill | Purpose | Dependencies |
|---|---|---|
| Web Research | Search, fetch, analyse and cite web sources | AERIS search tool and page-fetch adapter |
| ComfyUI Generation | Generate images/video through workflows | ComfyUI |
| Coding Assistant | Help inspect, create, modify and test code | File/project tools; execution sandbox |
| Knowledge Base / RAG | Ingest and retrieve information from documents | Extraction pipeline, index/vector store |
| Audio Processing | Transcription and audio workflows | FFmpeg and local audio models/tools |
| Video Analysis | Frame extraction, transcription and analysis | FFmpeg, vision model, STT |
| Automation | Multi-step local workflows and scheduled tasks | Permissioned automation tools |

This is an intended initial catalogue, not a claim that these skills are already implemented.


### 7.6 Local-first skills and MCP compatibility

AERIS should support both native capabilities and MCP interoperability:
- Native tools and locally stored skills are the primary path.
- Skills should be readable, versioned local instruction bundles with optional supporting resources.
- Multiple assistants may reuse shared skills without duplicating their contents.
- MCP client/server compatibility is an optional integration layer for external tools and resources, not a requirement for core AERIS operation.
- Installing or updating a skill/server is a user-initiated action. Newly discovered capabilities remain disabled until explicitly enabled.
- Skill instructions cannot grant themselves permissions. Tool permissions, allowlists and confirmation rules are enforced independently by AERIS.
- Core chat, local skills and native local tools must continue working without internet access. Remote MCP servers and web search are optional external capabilities.
---

## 8. Web research integration

AERIS has its own isolated local search service. The existing ResearchAssistant service remains untouched and is not a runtime dependency.

AERIS endpoint:
- `http://127.0.0.1:8001/api/search`

Provider credentials are stored locally in `Launcher/AERIS/backend/.env` (see `.env.example`). Supported providers are optional; unconfigured providers are skipped.

The Web Research skill should eventually:
1. Interpret the research question.
2. Search using the AERIS search adapter.
3. Select relevant results.
4. Fetch pages when supported.
5. Extract useful content.
6. Distinguish source facts, inference and uncertainty.
7. Produce a coherent synthesis.
8. Attach citations/source links to claims.
9. Report retrieval failures or missing evidence honestly.

The search adapter is a discrete AERIS tool; research planning and synthesis belong to the Web Research skill.

## 9. ComfyUI integration and media generation

ComfyUI is the planned local image/video generation backend.

Known endpoint:
- `http://127.0.0.1:8188`

Installation:
- `D:\AI Tools\ComfyUI_windows_portable`

Start script:
- `D:\AI Tools\ComfyUI_windows_portable\run_nvidia_gpu.bat`

AERIS can connect to an already-running ComfyUI instance or launch and manage its own instance. When the ComfyUI tool is enabled, its server may remain running in the background; generation checkpoints/LoRAs should be unloaded when idle where the workflow supports it. Disabling the tool may stop only an AERIS-owned process, never a process launched independently by the user.

### 9.1 Intended workflow

1. Understand the user's requested output.
2. Prepare a positive prompt and, where applicable, a negative prompt.
3. Select a suitable workflow and settings.
4. Present a preview/review of the proposed generation when appropriate.
5. Obtain user approval before submitting when the workflow or cost/impact warrants it.
6. Submit the workflow through the ComfyUI API.
7. Track progress and errors.
8. Retrieve generated outputs.
9. Display images/videos inline in the conversation.
10. Store output files and metadata in AERIS-managed storage.

The first implementation should use known, tested workflows. AERIS should not assume every installed ComfyUI workflow has the same inputs or outputs.

### 9.2 Separation of responsibilities

- The skill interprets the request and orchestrates the workflow.
- The ComfyUI adapter handles API communication.
- The resource manager coordinates GPU availability.
- The conversation/media layer stores and displays outputs.

---

## 10. GPU and system resource manager

This is a high-priority architectural concern because the target machine has limited GPU memory.

### 10.1 Known development hardware

- NVIDIA RTX 3050 Laptop GPU.
- 6 GB VRAM.
- 24 GB system RAM.
- Windows.
- Python 3.11.9.
- Node.js 26.13.0.
- Shared Python virtual environment.

These are the current development constraints, not permanent application requirements. AERIS should be configurable for other hardware in the future.

### 10.2 Resource coordination

The development GPU is an RTX 3050 Laptop GPU with 6 GB VRAM. Use exclusive GPU ownership between Ollama inference and ComfyUI generation initially; do not attempt concurrent GPU-heavy workloads. AERIS should provide a central resource coordinator that:
- Tracks active GPU workloads.
- Knows which services/models are active where possible.
- Serialises conflicting GPU-heavy operations.
- Queues tasks when resources are unavailable.
- Coordinates model unloading before launching another heavy workload.
- Verifies that a model/service has actually released resources rather than assuming a command succeeded.
- Handles timeouts and failed unloads.
- Provides clear status to the user.
- Allows safe cancellation.

### 10.3 Intended scheduling behaviour

Example:
- A chat generation is using Ollama.
- The user requests image generation through ComfyUI.
- AERIS finishes all LLM prompt preparation and tool planning.
- AERIS unloads the Ollama model through its supported API (`keep_alive: 0`) and verifies that GPU memory has been released.
- AERIS connects to an existing ComfyUI instance or launches its managed instance if the tool is enabled.
- ComfyUI loads the required generation models, runs the workflow and returns the output.
- AERIS unloads ComfyUI generation models where supported and verifies resource release.
- Ollama becomes available again for subsequent chat/inference.

Exact policy must be tested against actual Ollama/ComfyUI behaviour. Never blindly kill processes or claim VRAM is free without checking.

### 10.4 Services that can coexist

The AERIS backend and lightweight search service can generally coexist with the inference services. GPU-heavy work should be coordinated separately.

---

## 11. Launcher and service lifecycle

A general AI Studio launcher is planned outside the AERIS application.

Target location:
- `C:\AI_Studio\Launcher\`

AERIS application location:
- `C:\AI_Studio\Launcher\AERIS`

The launcher should eventually coordinate multiple projects/services, not just AERIS.

Planned launcher responsibilities:
- Start required services.
- Detect services that are already running.
- Avoid duplicate processes.
- Start ComfyUI when the tool is enabled and no compatible instance is already running; it may remain running in the background while enabled.
- Start/stop AERIS backend and frontend.
- Provide health/status checks.
- Stop only processes it owns or can safely identify.
- Log startup and shutdown errors.
- Keep service configuration in a readable configuration file.

Existing launcher scripts should be reviewed and corrected before being treated as reliable. In particular, use the shared virtual environment rather than stale project-specific paths.

---

## 12. Technical architecture

### 12.1 Initial stack

**Frontend**
- React.
- TypeScript.
- Vite.
- Browser-based local UI.

**Backend**
- Python 3.11.
- FastAPI.
- Uvicorn.

**Persistence**
- SQLite using Python's built-in `sqlite3` initially.

**Inference**
- Ollama local HTTP API.

**Search**
- AERIS-owned local FastAPI search service with optional external provider adapters; provider credentials remain in AERIS-local environment files.

**Image/video generation**
- ComfyUI API.

**Media processing**
- PyMuPDF for PDFs.
- FFmpeg for audio/video.
- Additional local extraction/transcription libraries as required and after dependency review.

Avoid adding dependencies without a concrete need. Reuse the shared Python environment.

### 12.2 Current development paths

```text
C:\AI_Studio\
├── Launcher\
│   ├── LAUNCH_AI.bat
│   ├── STOP_AI.bat
│   ├── launcher_config.json
│   └── AERIS\
│       ├── frontend\
│       │   ├── src\
│       │   └── public\
│       ├── backend\
│       │   └── app\
│       │       ├── api\
│       │       ├── core\
│       │       ├── chat\
│       │       ├── models\
│       │       ├── skills\
│       │       ├── attachments\
│       │       └── services\
│       ├── data\
│       │   ├── database\
│       │   ├── conversations\
│       │   ├── uploads\
│       │   ├── generated\
│       │   └── thumbnails\
│       ├── config\
│       ├── logs\
│       ├── scripts\
│       └── README.md
```

This is the intended organisation. It may evolve as implementation reveals better boundaries, but changes should be deliberate and documented.

### 12.3 Backend module responsibilities

- `api/`: HTTP routes and request/response contracts.
- `core/`: configuration, application lifecycle, shared infrastructure and resource coordination.
- `chat/`: conversations, messages, context construction and chat orchestration.
- `models/`: provider adapters, Ollama integration, model registry and model profiles.
- `skills/`: skill registry, discovery, activation and orchestration.
- `attachments/`: upload validation, extraction, transformation and media handling.
- `services/`: integrations with search, ComfyUI and other local services.

Do not put all business logic in FastAPI route handlers. Routes should delegate to service/module functions.

### 12.4 Frontend responsibilities

The frontend should focus on:
- User interaction and presentation.
- Conversation navigation.
- Message rendering.
- Composer and attachment UX.
- Model/assistant selection.
- Settings and management views.
- Streaming display and cancellation.
- Tool/skill activity visibility.

Do not embed provider-specific inference logic in the frontend. The backend owns provider communication and orchestration.

### 12.5 API design

Use versionable, predictable API contracts. Keep model/provider-specific response formats behind adapters and return a stable AERIS-facing shape to the frontend.

Streaming chat should support:
- Incremental text events.
- Completion events.
- Error events.
- Tool/skill activity events.
- Cancellation.
- Appropriate handling of disconnected clients.

The exact event protocol remains an implementation decision.

---

## 13. Security, privacy and reliability

Even a local-only application needs careful boundaries.

Requirements:
- Bind local services to loopback by default unless remote access is deliberately configured.
- Validate uploaded files and enforce size/type limits.
- Treat file contents, webpages and tool output as untrusted data.
- Keep secrets out of source code and logs.
- Do not execute arbitrary code or shell commands from model output without a controlled permission boundary.
- Use allowlists and explicit permissions for tools that affect the filesystem or external systems.
- Require confirmation for destructive or consequential actions.
- Avoid deleting files outside AERIS-managed storage.
- Keep clear error logs without unnecessarily logging sensitive content.
- Recover gracefully from unavailable Ollama, ComfyUI or search services.
- Never claim a tool action succeeded until the service confirms it.
- Make data export and deletion behaviour explicit.

Remote access, authentication and multi-user support are future decisions. Localhost-first does not mean the application should be designed carelessly.

---

## 14. Implementation status and roadmap

This section is deliberately explicit so that plans are not mistaken for completed functionality.

### 14.1 Completed foundation

- [x] AERIS project directory structure created.
- [x] React + TypeScript + Vite frontend scaffold created.
- [x] FastAPI backend scaffold created.
- [x] SQLite database foundation created.
- [x] Database schema for profiles, conversations, messages, summaries, memories, media and settings.
- [x] Conversation creation, retrieval, listing and renaming.
- [x] Message creation and chronological retrieval.
- [x] Conversation deletion with associated data/file cleanup safeguards.
- [x] Database and chat tests passing: 11 tests at the last recorded test run.
- [x] Ollama API connectivity verified.
- [x] Installed model discovery manually verified.
- [x] Ananya model metadata and capabilities inspected.

### 14.2 Current implementation state

The current AERIS branch contains a substantially integrated local-first chat workspace. The backend includes the provider-facing Ollama model registry, persistent conversations and messages, assistant profiles, streaming chat, context budgeting, quick/deep summary segments, bounded historical retrieval, Memory V1 maintenance/retrieval, workspace preferences, tool and skill activation, AERIS-owned web search, file upload/processing APIs, and ComfyUI/Image Studio integration with GPU coordination.

The frontend includes the integrated chat workspace, conversation navigation, dynamic model and assistant selection, per-conversation configuration, streaming responses, context/summary/memory inspection, tools and skills controls, attachment selection and previews, and the Image Studio panel. The attachment pipeline now includes document extraction, image/vision routing, scanned-PDF visual handling, video frame sampling, optional local audio transcription, cross-attachment context, extracted Office previews and lexical document-chunk selection.

These statements describe source implementation, not universal runtime verification. The latest combined Milestone 4 attachment changes have not had a fresh consolidated build/test run or full manual verification on the target Windows installation. Optional FFmpeg, faster-whisper, PDFium and vision-model paths require local dependency/model checks. See `docs/development-status.md` and `docs/multimodal.md` for the current status and limitations.

The earlier preliminary milestone sequence below is retained as historical project context. The remaining-work programme is now documented in `docs/product-vision-and-roadmap.md` and consists of:
1. Workspace UI overhaul and conversation-scoped Documents panel.
2. Conversation management and contextual chat menus.
3. Projects with two-tier project summaries and scoped context.
4. Memory 2.0 with evidence-aware user management.
5. Settings centre and backend-enforced capability controls.
6. File Creation using a structured AERIS Document Blueprint and deterministic renderers.
7. Standalone Windows integration, packaging and consolidated verification.

### 14.3 Historical build sequence (superseded for remaining work)

The sequence below records the earlier foundational build plan. It is retained for historical context and must not be mistaken for the current remaining-work roadmap.

### 14.3 Historical build sequence (superseded for remaining work)

**Milestone 1 — Universal model registry**
- Implement generic Ollama adapter.
- Discover installed models dynamically.
- Retrieve concise model details and capabilities.
- Expose stable AERIS API endpoints.
- Display model list in frontend.
- Test with all currently installed models.

**Milestone 2 — First usable universal chat**
- Build main chat layout.
- Model selector.
- Conversation list and new chat.
- Message composer.
- Streaming chat endpoint.
- Persist user and assistant messages.
- Stop generation and handle errors.
- Render Markdown and code.

**Milestone 3 — Conversation UX**
- Rename/delete/search conversations.
- Edit/resend and regenerate.
- Export.
- Model switching within conversations.
- Better loading and error states.

**Milestone 4 — Assistant profiles**
- Create/edit/delete profiles.
- System prompt and preferred model.
- Profile-specific settings.
- Universal Chat remains independent.

**Milestone 5 — Model configuration and management**
- Model-specific defaults.
- Context settings.
- Capability-aware parameter handling.
- Pull/delete/inspect models.
- Modelfile management with confirmation.

**Milestone 6 — Attachments**
- Images.
- PDF text extraction and scanned PDF path.
- DOCX/TXT/MD.
- CSV/XLSX/JSON/code.
- Context budgeting and previews.

**Milestone 7 — Context engine**
- Recent-message window.
- Summary generation and storage.
- Retrieval of older details.
- Context inspector.
- Memory review and provenance.

**Milestone 8 — Tools and skills**
- Tool registry and schemas.
- Permission system.
- Skill registry.
- Enable/disable and discovery.
- Web Research skill using the AERIS-owned search service.
- MCP client/server compatibility, starting with local-first tool integrations.

**Milestone 9 — ComfyUI and resource manager**
- ComfyUI adapter.
- Tested generation workflow.
- Inline generated media.
- GPU task coordination and queueing.
- Service lifecycle management.

**Milestone 10 — Advanced media and automation**
- Video analysis.
- Audio transcription and processing.
- Knowledge base/RAG.
- More skills and automation.
- Desktop packaging if still desired.

This sequence is a recommended order, not a promise that every future feature must be completed before the app is useful. The priority is to get a reliable universal chat working early.

---

## 15. Development environment

Current known environment:

| Component | Current setup |
|---|---|
| Operating system | Windows |
| Python | 3.11.9 |
| Node.js | v26.13.0 |
| npm | 11.20.0 |
| GPU | NVIDIA RTX 3050 Laptop, 6 GB VRAM |
| System RAM | 24 GB |
| Backend | FastAPI + Uvicorn |
| Frontend | React + TypeScript + Vite |
| Database | SQLite |
| Inference runtime | Ollama |
| Search service | Existing local FastAPI/search service |
| Image/video generation | ComfyUI |

Shared Python virtual environment:

```powershell
& "C:\AI_Studio\Projects\Tools\venv\Scripts\Activate.ps1"
```

Do not create a separate AERIS virtual environment without a specific reason. Do not casually upgrade the shared environment or install duplicate packages. Check what is already installed first.

Known local service endpoints:
- Ollama: `http://127.0.0.1:11434`
- AERIS backend (development): `http://127.0.0.1:8001`
- AERIS frontend (development): `http://localhost:5173/`
- Search service: `http://127.0.0.1:8000/search`
- ComfyUI: `http://127.0.0.1:8188`

Ports and service processes should be checked before starting duplicates.

---

## 16. Working agreement and project guardrails

These are important collaboration rules for future development.

1. **Use this document as the project reference.** If a suggestion conflicts with it, identify the conflict before proceeding.
2. **Do not turn AERIS into an Ananya-only application.** Ananya is one assistant profile.
3. **Do not hardcode currently installed models.** Discover them through the provider.
4. **Do not assume universal model capabilities.** Use capability-aware adapters and safe fallbacks.
5. **Do not overengineer before the core chat works.** Build in small, testable milestones.
6. **Do not rewrite working components unnecessarily.** Preserve tested code and make focused changes.
7. **Do not add dependencies casually.** Inspect the shared environment and justify new packages.
8. **Explain the purpose of each new file/module.** Keep architecture understandable.
9. **Give complete file contents or precise patches.** Avoid ambiguous instructions about where code belongs.
10. **Use the user's Windows paths and PowerShell commands.** Do not assume a Linux environment.
11. **Work interactively.** Explain a step, provide the code/commands, let the user run them, inspect results, then continue.
12. **Test each milestone.** Do not build several layers on top of an unverified change.
13. **Preserve original data.** Summaries, extracted text and memories are derived records.
14. **Confirm destructive operations.** Model deletion, conversation deletion and rebuilds must not happen silently.
15. **Distinguish facts from assumptions.** Mark undecided design details rather than presenting guesses as agreed decisions.
16. **Keep the project roadmap updated.** Mark features as completed only after they are implemented and tested.

---

## 17. Decision register

| Topic | Current decision |
|---|---|
| Product identity | Universal local AI workspace |
| Inspiration | Open WebUI / ChatGPT-style experience |
| Initial interface | Browser-based localhost app |
| Frontend | React + TypeScript + Vite |
| Backend | Python + FastAPI |
| Initial inference provider | Ollama |
| Database | SQLite |
| Assistant architecture | Universal Chat plus optional custom assistant profiles |
| Assistant profile complexity | Simple initially: name, prompt, model, settings |
| Conversation history | Persistent; originals preserved |
| Context strategy | Balanced: recent messages + summaries + retrieval |
| Conversation deletion | Immediate permanent deletion after explicit confirmation |
| Independent persistent memory | Must survive deletion of an individual conversation |
| Attachments | Multimodal, processed by file type |
| Skills | Native local skills plus MCP compatibility; local-first |
| Newly discovered skills | Disabled until user enables them |
| Web research | AERIS-owned isolated search service; existing ResearchAssistant service untouched |
| Media generation | ComfyUI integration |
| GPU coordination | Exclusive Ollama/ComfyUI ownership on 6 GB VRAM |
| ComfyUI lifecycle | Connect to existing or launch/manage; keep server running while tool enabled |
| Desktop packaging | Possible later; not first milestone |

### Decisions still open

These should be decided when implementation reaches them:
- Exact streaming event protocol.
- Frontend component/design system choices.
- Whether and when to add a vector database.
- Exact embedding model and retrieval strategy.
- Audio/STT/TTS model choices.
- Video frame sampling and scene-detection policy.
- Tool permission granularity.
- Skill manifest format and versioning.
- Authentication/remote access.
- Desktop packaging approach.
- Backup, import and export formats.
- Exact resource scheduling and VRAM verification strategy.

---

## 18. Definition of a successful first release

The first genuinely useful AERIS release should allow the user to:

1. Open AERIS in a browser.
2. See all installed Ollama models without hardcoded names.
3. Select a model and start a conversation.
4. Receive a streamed response.
5. Stop a response.
6. Continue a conversation after restarting the app.
7. Browse, rename and delete conversations safely.
8. Switch models in a conversation.
9. Render Markdown and code cleanly.
10. Use the application without any Ananya-specific dependency.

Assistant profiles, attachments, skills, ComfyUI and advanced memory can follow. They are part of the larger vision, but they should not block the first useful release.

---

## 19. Final north star

AERIS should become a **single, coherent control and interaction layer for a personal local AI ecosystem**.

The user should not need a different chat application for every model, a separate interface for every assistant, or an unrelated workflow for every capability. AERIS should bring those pieces together while keeping them modular, inspectable and under the user's control.

The platform must remain useful even if:
- Ananya is removed.
- The user installs a completely different model.
- Ollama is replaced or another provider is added.
- A skill is disabled.
- ComfyUI is not running.
- A particular model lacks vision or tool support.

That is the test of whether we have built a universal platform rather than a collection of hardcoded demos.

**Build AERIS as the ecosystem. Let every model, assistant, tool and skill plug into it.**


## Skills, assistants and capability registry (initial implementation)

- Local skills live in `Launcher/AERIS/skills/` as a `skill.json` manifest plus `SKILL.md` instructions. Discovery validates IDs and paths, rejects symlink/path escapes, and never executes skill contents.
- Newly discovered skills are disabled by default. Activation is persisted in SQLite settings and exposed through `GET /api/skills` and `PUT /api/skills/{id}/activation`. Explicitly enabled skill instructions are loaded into chat context with a bounded instruction budget; they cannot grant permissions.
- Starter instruction bundles: Web Research and Image Generation. These provide guidance only; they do not grant network, filesystem, process, or GPU permissions.
- Starter assistant profiles (Code Master, Research Assistant, Writer, System Assistant) are seeded once on startup. Existing user profiles are preserved, and deliberately deleted starter profiles are not recreated on every restart.
- `GET /api/tools` and `PUT /api/tools/{id}/activation` expose persisted capability activation. Web Search is a quick-toggle capability. ComfyUI is available through the Image Studio panel and its activation toggle.
- Chat requests accept `web_search: true`. The backend requires the workspace Web Search capability to be enabled, searches before generation, and appends returned snippets/URLs to the model-only copy of the current user turn as untrusted evidence. The original message remains unchanged in conversation storage.
- Web Search is off by default. Enable it via the tools API before sending a chat request with `web_search: true`.

The ComfyUI integration now includes an Image Studio panel, installed-checkpoint discovery from the live ComfyUI node catalogue, a standard checkpoint/CLIP/KSampler/VAE/SaveImage workflow, Ollama-assisted prompt refinement before GPU handoff, persistent asynchronous job records, restart recovery that marks in-flight jobs interrupted, and a generated-image gallery. Image dimensions are deliberately capped at 768px in the initial UI to keep the default workflow conservative for the target 6 GB GPU. The standard workflow assumes a checkpoint compatible with ComfyUI's `CheckpointLoaderSimple` + `KSampler` node path; specialized architectures (for example Flux workflows) need dedicated templates. Real Windows process lifecycle, checkpoint compatibility, and Ollama/ComfyUI VRAM handoff still require local smoke testing.


## Workspace preferences and ComfyUI lifecycle foundation

- Workspace defaults are stored in SQLite (not browser-only storage) through `GET /api/preferences` and `PATCH /api/preferences`. The initial preference set remembers the last model, assistant profile, Thinking Mode state, and context-window size per model.
- Conversation-specific model and assistant selections remain stored on their conversation. Opening a conversation restores those values without overwriting its history.
- The frontend restores the saved workspace defaults on startup and persists model, assistant, Thinking Mode and per-model context-window changes.
- ComfyUI lifecycle endpoints are available at `GET /api/tools/comfyui/status`, `POST /api/tools/comfyui/start`, and `POST /api/tools/comfyui/stop`.
- Readiness is determined by successful ComfyUI `/system_stats` and `/queue` API responses; launching a process is not treated as proof that the API is ready.
- AERIS detects an already-running ComfyUI instance and treats it as externally owned. Stop requests only target a process recorded as AERIS-launched; externally launched processes are never terminated by AERIS.
- To let AERIS launch ComfyUI, set `COMFYUI_LAUNCH_SCRIPT` to the full path of the launch script and optionally set `COMFYUI_BASE_URL` (default `http://127.0.0.1:8188`). The existing instance can be detected without configuring a launch script.
- ComfyUI API endpoints include `GET /api/tools/comfyui/status`, `POST /api/tools/comfyui/start`, `POST /api/tools/comfyui/stop`, `POST /api/tools/comfyui/generate`, `GET /api/tools/comfyui/jobs`, `GET /api/tools/comfyui/gpu-status`, and `GET /api/tools/comfyui/image`. Generation accepts a ComfyUI API-format workflow object and persists the latest 50 job records in SQLite settings.
- All AERIS Ollama chat calls enter the shared GPU lock. ComfyUI workflow calls acquire exclusive ownership, request Ollama to unload active models with `keep_alive: 0`, and verify the Ollama process list is empty before submission. After the job, AERIS calls ComfyUI's model-release endpoint. If release cannot be confirmed, Ollama requests remain blocked until the release retry endpoint succeeds. On AERIS startup, an already-running ComfyUI instance is reconciled before chat maintenance starts: idle ComfyUI models are released, while an active queue or an unconfirmed release blocks Ollama until the queue drains and release is retried.
- The ComfyUI capability is now marked implemented and can be activated in Tools. Image Studio can also be opened directly from the workspace. Backend job execution is independent of the browser request and survives browser refresh; a backend restart marks in-flight jobs interrupted rather than attempting unsafe automatic replay. The job worker remains process-local, so it is not a durable external queue.
- Backend unit/integration tests passed in GitHub Actions run #153 for commit `0080eaaf`; the subsequent README-only commit does not change executable code. The frontend build has not yet been run against this latest Image Studio integration, and ComfyUI/Ollama process lifecycle and VRAM handoff still require smoke testing on the target Windows machine.
