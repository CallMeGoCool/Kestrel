# AERIS technical documentation

These documents describe the **implemented system as it exists in the source tree**, distinguish it from planned capabilities, and provide a map for future development.

> **Documentation baseline:** `feature/aeris-chat-ui-v1`, reviewed 27 December 2026. This is a source-code review, not a claim that every feature has been manually verified on every local installation. In particular, chat attachments and optional document-processing dependencies still need a local end-to-end test.

## Start here

| Document | What it covers |
|---|---|
| [System architecture](architecture.md) | Product boundaries, frontend/backend structure, request flow and important source files |
| [Models, assistants, tools and skills](models-assistants-tools.md) | Ollama, model discovery, assistant profiles, tool registry, skills and web search |
| [Multimodal attachments](multimodal.md) | Uploads, document extraction, image-to-vision flow, current limits and Milestone 4 gaps |
| [Image Studio](image-studio.md) | ComfyUI, FLUX.2 Klein, prompt refinement, AI edits, jobs, image library and GPU coordination |
| [Conversation context lifecycle](context-lifecycle.md) | Quick/deep summary segments, context budgeting, historical retrieval and invalidation |\n| [Persistence and operations](persistence-and-operations.md) | SQLite, local data layout, API map, startup, dependencies, safety and test commands |

## Relationship to existing project documents

- [README.md](../README.md) is the quick-start and operational overview.
- [README_MAIN.md](../README_MAIN.md) is the product constitution and intended product specification. It includes both current direction and future goals; a statement there is not automatically proof that the feature is implemented.
- [MEMORY_V1.md](../MEMORY_V1.md) documents the memory subsystem.
- [context-lifecycle.md](context-lifecycle.md) explains rolling summaries, deep consolidation, token budgets and historical retrieval.

These technical documents complement rather than replace those files.

## Implementation status vocabulary

- **Implemented in source:** corresponding code exists in this branch.
- **Automated-test coverage:** a test exists; this does not prove local hardware/runtime behaviour.
- **Manually observed:** the user has reported a successful live test.
- **Partial:** a useful first implementation exists, but the full intended workflow is not present.
- **Planned / not implemented:** described as a future direction only.

## Key architectural rule

AERIS separates the platform from the inference engines and capabilities:

**AERIS is the platform. Models are engines. Assistants are configurations. Tools perform actions. Skills coordinate workflows.**

Keep this separation when adding features. In particular, multimodal processing belongs in reusable services and provider-aware orchestration, not in assistant-specific prompts or UI-only code.
