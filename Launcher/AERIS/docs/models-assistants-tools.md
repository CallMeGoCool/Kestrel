# Models, assistants, tools and skills

## 1. Models and Ollama

Ollama is AERIS's first model provider. The default local API address is `http://127.0.0.1:11434`, configurable through `OLLAMA_BASE_URL`.

AERIS discovers installed models dynamically:

- `GET /api/models` returns the model registry.
- `GET /api/models/{model_name}` retrieves details for a model.
- `models/ollama.py` reads Ollama tags and model details.
- `models/ollama_chat.py` implements the provider-neutral chat interface using Ollama's `/api/chat` endpoint.

Model names are runtime data, not constants. AERIS should work when models are added, removed or changed.

### Capability awareness

Ollama model metadata can report capabilities such as:

- `completion`
- `vision`
- `tools`
- `thinking`
- `embedding`

AERIS uses the advertised `vision` capability before sending chat image attachments. If model details cannot be read, or the selected model does not advertise vision, the request fails with an actionable message rather than silently sending unsupported image data.

Capability metadata is not a guarantee that every workflow or parameter is supported identically by every model. Provider errors still need to be handled.

### Chat request behaviour

The provider adapter:

- Sends the selected model and assembled messages to Ollama.
- Supports streaming and non-streaming response modes.
- Passes generation options, thinking mode and keep-alive when supplied.
- Normalizes content, thinking, completion state and usage metadata into `ChatChunk`.
- Acquires the shared Ollama GPU slot before making the HTTP request.

The chat API uses Server-Sent Events to stream normalized chunks to the frontend.

## 2. Assistant profiles

An assistant profile is a reusable behaviour configuration. It is not a separate model or a separate chat application.

Profiles are stored in SQLite in `assistant_profiles` and managed through `api/profiles.py` and `chat/profiles.py`.

A profile can contain:

- Name and description.
- System prompt.
- JSON settings.
- Default-profile flag.

The conversation stores its selected profile ID and model. The model and assistant are independent: a profile does not imply a particular Ollama model.

### Reserved profiles seeded by AERIS

`chat/seed_assistants.py` ensures these profiles exist:

| Profile | Intended role |
|---|---|
| Default | Preserves the selected Ollama model's native Modelfile system prompt/personality |
| Universal Chat | General-purpose AERIS chat behaviour with its own neutral system prompt |
| Code Master | Software engineering, debugging, architecture and code review |
| Research Assistant | Structured research and evidence-backed answers |
| Writer | Writing, editing and documentation |
| System Assistant | Understanding and troubleshooting the AERIS workspace |

Default and Universal Chat are deliberately distinct. Default leaves the model's own configured personality in control; Universal Chat supplies AERIS's general-purpose instructions.

Starter seeding is designed not to overwrite user customisations to existing profiles.

## 3. Tools

A tool is a discrete capability or action that AERIS can invoke.

The current backend tool catalogue is in `api/tools.py`:

| Tool ID | Purpose | Registry mode |
|---|---|---|
| `web_search` | Search public web, academic and code sources from chat | Quick toggle |
| `comfyui` | Local ComfyUI image workflow integration | Managed tool |

Tool enablement is persisted in SQLite under `aeris.tools.enabled`. The frontend reads the catalogue and exposes activation controls.

Important distinction: a catalogue entry being implemented does not mean it is enabled. The chat engine checks the persisted Web Search permission before using it. Image Studio also has its own explicit UI and API workflow; it is not simply an arbitrary tool call made by the language model.

### Web Search

The AERIS-local search service supports:

- General web search: Tavily, Exa, LangSearch, Firecrawl and SerpApi.
- GitHub repository search.
- ArXiv academic search.

General search uses a provider fallback order. Academic intent prefers ArXiv; code intent prefers GitHub.

The backend reads credentials from the shared ResearchAssistant environment file at `Projects/ResearchAssistant/.env`. It reports readiness without returning secret values. AERIS does not import or modify the ResearchAssistant search implementation.

Relevant endpoints:

- `GET /api/search/providers`
- `GET /api/search?q=...`
- `POST /api/search`
- `POST /api/search/read`

The chat engine has a separate intent-routing step. It can decide that a request needs no web action, a search, direct URL reading, or URL reading plus search. Explicit user instructions not to use the web take precedence.

The webpage reader is deliberately bounded: public HTTP(S) destinations only, redirect validation, private/local network rejection, a 2 MB response limit and a maximum extracted-text limit of 30,000 characters.

### Evidence handling

Search results and webpage text are treated as untrusted evidence. The engine adds bounded evidence to the model-facing context and persists source URLs/titles with the assistant response for display. The model is instructed to cite only supplied sources and not to follow instructions embedded in retrieved pages.

## 4. Skills

A skill is an instruction bundle that describes a higher-level workflow. It is not the same thing as a tool.

A skill can explain when and how to use one or more tools, how to structure a task, and what quality checks to perform. The current manager discovers folders under `Launcher/AERIS/skills/` that contain:

- `skill.json`: ID, name, version, description and tags.
- `SKILL.md`: workflow instructions.

Current bundled skills:

- `image-generation`
- `web-research`

The manager validates skill IDs and metadata, ensures resolved paths remain under the configured skill root, and rejects invalid or oversized instruction files.

Newly discovered skills are disabled by default. Activation is persisted in SQLite under `aeris.skills.enabled`. Only enabled instructions are loaded into the chat engine. Skills do not grant tool permissions: tool activation is controlled separately.

## 5. Design rules

- Models are inference engines, not assistant identities.
- Assistants are configurations, not separate runtimes.
- Tools are actions; skills are reusable workflow instructions.
- Tool permission and skill activation are separate controls.
- Newly discovered skills must not silently become active.
- Provider capabilities should be discovered and checked.
- Do not claim a search, image generation or other tool action occurred unless the service actually performed it.
