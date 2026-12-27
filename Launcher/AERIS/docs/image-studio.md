# Image Studio and ComfyUI

## 1. Scope

Image Studio is AERIS's local image-generation and image-editing workspace. It is separate from chat attachment understanding.

- **Chat image attachment:** a user uploads an image and asks the selected vision-capable chat model to understand it.
- **Image Studio generation:** a text prompt is turned into a ComfyUI workflow and submitted for image generation.
- **AI Edit:** Qwen3.5 inspects a reference image and prepares an edit prompt; ComfyUI/FLUX.2 Klein performs the image-to-image generation.
- **Manual Edit:** the browser-side manual image editor works on a local image copy.

Do not conflate these pipelines. They share model/runtime resources but have different endpoints and user experiences.

## 2. Main source files

| File | Responsibility |
|---|---|
| `frontend/src/ComfyUIPanel.tsx` | Image Studio panel, model selection, prompt, generation controls, job history and gallery |
| `frontend/src/AIImageEditDialog.tsx` | Reference-image upload to the Qwen3.5 vision edit endpoint |
| `frontend/src/ManualImageEditor.tsx` | Manual browser-based image editing |
| `backend/app/api/comfyui.py` | ComfyUI API routes, workflow validation, prompt refinement and image-edit orchestration |
| `backend/app/services/comfyui_manager.py` | ComfyUI status/lifecycle, queue/job handling and AERIS image archive |
| `backend/app/services/comfyui_workflows.py` | FLUX.2 Klein workflow graph construction |
| `backend/app/services/gpu_resource_manager.py` | Exclusive Ollama/ComfyUI GPU coordination |

## 3. ComfyUI connection and model discovery

AERIS connects to the ComfyUI HTTP API, normally at `http://127.0.0.1:8188` (configurable through environment settings).

The manager distinguishes an AERIS-launched instance from an externally started instance. An external instance is detected and used; AERIS must not assume it owns or may stop an externally managed process.

The model catalogue endpoint:

`GET /api/tools/comfyui/models`

reads the ComfyUI node definitions needed by supported workflows and returns:

- Available checkpoint names.
- FLUX.2 Klein GGUF architecture readiness.
- Diffusion model files.
- GGUF text encoder files.
- Compatible CLIP types.
- VAE files.
- LoRAs.
- Required node availability.
- Missing nodes/components and workflow defaults.

The catalogue is live service discovery, not a hardcoded list of model filenames.

### FLUX.2 Klein GGUF workflow

The current workflow builder is `services/comfyui_workflows.py`. The API validates selected model components against the live catalogue before building the graph.

Current default parameters exposed for the Klein workflow include:

- 1024 × 1024 output.
- 4 steps.
- CFG 1.0.
- Euler sampler.
- Simple scheduler.
- Denoise 1.0.
- No LoRA selected by default.

Dimensions are constrained to supported values. The standard checkpoint path remains available as a separate workflow path.

## 4. Prompt refinement with Ollama

The Image Studio's **Refine with Ollama** button calls:

`POST /api/tools/comfyui/prepare-prompt`

Payload fields:

- `model`: selected Ollama model.
- `prompt`: current rough image prompt.
- `think`: optional thinking mode, false by default in the UI.

The backend builds a non-streaming Ollama `/api/chat` request with a system instruction to return one detailed image-generation prompt and no commentary. It uses a bounded output budget and extracts only `message.content`, not the private reasoning field.

### GPU and timeout behaviour

Prompt refinement uses the shared `gpu_resources.ollama_slot(timeout=45)`. The HTTP request uses a 180-second total timeout and a 10-second connection timeout. The backend logs when refinement is requested, when the GPU slot is acquired, when it completes, and when it fails. GPU acquisition, HTTP and empty-response failures are returned as an HTTP 503 error.

The UI displays a phase such as checking GPU availability, waiting for GPU access or sending the prompt to Ollama. The original prompt is only replaced after a non-empty prepared prompt is returned.

**Known unresolved item:** a user reported that prompt refinement took a long time and returned no visible refined prompt during an initial laptop test. This documentation records the implementation path; it does not claim the issue is fixed. The next investigation should distinguish GPU-slot wait time, Ollama request time, model response content and frontend error visibility. Check backend logs and the endpoint response before changing the implementation.

## 5. AI image editing

The AI Edit dialog selects an installed Qwen3.5 model that advertises vision capability.

The frontend reads the chosen reference image, validates its MIME type and size, encodes it as base64 and sends it to:

`POST /api/tools/comfyui/ai-edit`

The backend validates the model identity/capability and the image payload. It builds an Ollama vision request containing:

- The reference image.
- The requested change.
- Original image prompt, if available.
- Recent conversation context, if supplied.

The vision instruction asks the model to describe what should remain unchanged and the specific requested modifications. The resulting prompt is then used to prepare an image-to-image ComfyUI job. The original reference image remains untouched.

The UI exposes edit strength (denoise), output size and step controls. The image workflow requires the appropriate ComfyUI nodes and model components; readiness is checked rather than assumed.

## 6. Chat image-generation routing

The main chat composer has a separate Image mode. In that mode, AERIS routes the message through the ComfyUI chat-generation endpoint. The backend uses Ollama/Qwen3.5 to determine whether the user is requesting an image or ordinary chat, then queues a ComfyUI generation job for image intent.

Generated job references are shown in the conversation, and the frontend refreshes recent chat image jobs.

This is different from uploading an image for visual question answering. The latter uses the chat attachment pipeline described in [Multimodal attachments](multimodal.md).

## 7. Jobs and image library

The Image Studio UI periodically refreshes:

- ComfyUI status.
- GPU ownership/waiters.
- Job history and queue status.
- AERIS-managed image library.
- Manual edits.

Jobs have states such as queued, running, completed, failed or interrupted, with phase/progress and error information where available.

Completed outputs are copied/archived into AERIS-managed storage, including generated images and AI edits. The original ComfyUI output is left untouched. AERIS's gallery can serve and delete its own managed copy. Recent completed jobs can be lazily backfilled when the source output remains available.

Image Studio session controls are currently held in a process-local backend dictionary. They survive panel unmounts and frontend reloads, but are not durable across backend process restarts.

## 8. GPU resource coordination

Ollama and ComfyUI share a constrained GPU. `services/gpu_resource_manager.py` provides exclusive access:

- Ollama chat and refinement acquire the Ollama slot.
- ComfyUI jobs acquire the ComfyUI slot.
- Handoff can unload Ollama models and release ComfyUI models as appropriate.
- Timeouts and release failures are surfaced instead of silently pretending the handoff succeeded.
- Startup recovery inspects the ComfyUI manager and attempts to reconcile ownership.

The UI exposes current GPU owner and waiting Ollama/ComfyUI requests, plus a recovery action for a ComfyUI release error.

A successful unit test does not prove the handoff works on a particular Windows/GPU/driver combination. Live testing is still required.

## 9. Current user-observed status

In the December 2026 laptop smoke test reported by the user:

- ComfyUI status endpoint returned ready.
- The instance was identified as externally managed.
- The live model catalogue detected the FLUX.2 Klein GGUF diffusion model, Qwen3 text encoder, FLUX2 VAE and relevant nodes.
- A simple image-generation request completed and produced an output.
- Job history showed a running state and provided useful progress visibility.
- Prompt refinement did not produce a visible refined prompt and remains an investigation item.

These observations are environment-specific and should not be generalized to every installation.
