# AERIS technical documentation

These documents describe the implemented system as it exists in the source tree, distinguish it from planned capabilities, and provide a map for future development.

> **Documentation baseline:** `feature/aeris-chat-ui-v1`, reviewed 28 December 2026 at `9665bc82a22398a81c1d173e62ebb7289eb96d17`. This is a source review, not a claim that every feature has been manually verified on every local installation. The latest Milestone 4 attachment changes still need a consolidated build/test run and local Windows verification.

## Start here

| Document | What it covers |
|---|---|
| [Development status — Milestones 1–4](development-status.md) | Current implementation progress, Milestone 4 scope and verification gaps |
| [Product vision and roadmap](product-vision-and-roadmap.md) | Standalone AERIS goal and the proposed remaining Phases 1–7 |
| [System architecture](architecture.md) | Product boundaries, frontend/backend structure, request flow and important source files |
| [Models, assistants, tools and skills](models-assistants-tools.md) | Ollama, model discovery, assistant profiles, tool registry, skills and web search |
| [Multimodal attachments](multimodal.md) | Uploads, document extraction, image-to-vision flow, current limits and Milestone 4 status |
| [Image Studio](image-studio.md) | ComfyUI, FLUX.2 Klein, prompt refinement, AI edits, jobs, image library and GPU coordination |
| [Conversation context lifecycle](context-lifecycle.md) | Quick/deep summary segments, context budgeting, historical retrieval and invalidation |
| [Persistence and operations](persistence-and-operations.md) | SQLite, local data layout, API map, startup, dependencies, safety and test commands |

## Relationship to existing project documents

- [README.md](../README.md) is the quick-start and operational overview.
- [README_MAIN.md](../README_MAIN.md) is the product constitution and broader intended specification. Its earlier preliminary build sequence is historical; the newer remaining-work programme is in [product-vision-and-roadmap.md](product-vision-and-roadmap.md).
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
