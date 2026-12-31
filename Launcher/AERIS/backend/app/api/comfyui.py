"""ComfyUI lifecycle, model discovery, workflow and output endpoints."""
import asyncio
import base64
import binascii
import os
import logging
import json
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from app.services.comfyui_manager import manager
from app.services.comfyui_workflows import build_flux2_klein_workflow, build_flux2_klein_img2img_workflow
from app.models.ollama import show_model
from app.services.gpu_resource_manager import gpu_resources, GPUResourceError
from app.chat.conversations import add_message, get_conversation
from app.database import get_setting

logger = logging.getLogger(__name__)


def _require_comfyui_enabled() -> None:
    """Enforce the single user-facing Image Studio master switch."""
    enabled = get_setting("aeris.tools.enabled", {"web_search": False, "image_studio": False})
    if not isinstance(enabled, dict) or not enabled.get("image_studio", enabled.get("comfyui", False)):
        raise HTTPException(
            status_code=403,
            detail="Image Studio is disabled. Enable it in Settings → Capabilities to access image generation.",
        )


# Every ComfyUI route, including status and job polling, is gated. When Image
# Studio is off, AERIS must not probe or otherwise contact the ComfyUI service.
router = APIRouter(
    prefix="/tools/comfyui",
    tags=["ComfyUI"],
    dependencies=[Depends(_require_comfyui_enabled)],
)


class WorkflowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow: dict = Field(min_length=1)
    timeout: int = Field(default=600, ge=30, le=3600)


class Flux2KleinWorkflowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unet_name: str = Field(min_length=1, max_length=255)
    clip_name: str = Field(min_length=1, max_length=255)
    vae_name: str = Field(min_length=1, max_length=255)
    prompt: str = Field(min_length=1, max_length=12000)
    negative_prompt: str = Field(default="", max_length=6000)
    width: int = Field(default=1024, ge=512, le=1024, multiple_of=64)
    height: int = Field(default=1024, ge=512, le=1024, multiple_of=64)
    steps: int = Field(default=4, ge=1, le=32)
    seed: int = Field(default=0, ge=0, le=18446744073709551615)
    lora_name: str | None = Field(default=None, max_length=255)
    lora_strength: float = Field(default=0.75, ge=-2.0, le=2.0)


@router.get("/status")
async def comfyui_status():
    return await manager.status()


@router.get("/gpu-status")
async def gpu_status():
    return gpu_resources.status()


@router.get("/jobs")
async def comfyui_jobs():
    # One-time lazy backfill makes recent pre-library jobs manageable in AERIS.
    # AERIS-facing image references are valid only while their managed files
    # exist. If a user removes a file outside the UI, it disappears here too.
    jobs = await manager.archive_recent_jobs(limit=30)
    for job in jobs:
        job["outputs"] = [
            output for output in job.get("outputs", [])
            if output.get("aeris_image_id")
            and _aeris_image_exists(str(output.get("aeris_image_id")))
        ]
    return jobs


async def _read_node_catalog() -> dict:
    """Read only the node definitions needed by AERIS' supported workflows."""
    node_names = (
        "CheckpointLoaderSimple",
        "UnetLoaderGGUF",
        "CLIPLoaderGGUF",
        "VAELoader",
        "LoraLoaderModelOnly",
        "CLIPTextEncode",
        "EmptyFlux2LatentImage",
        "KSampler",
        "VAEDecode",
        "PreviewImage",
        "LoadImage",
        "ImageScale",
        "VAEEncode",
    )
    async with httpx.AsyncClient(timeout=20) as client:
        responses = await asyncio.gather(*(
            client.get(f"{manager.base_url}/object_info/{name}") for name in node_names
        ))
    catalog = {}
    for name, response in zip(node_names, responses):
        if response.status_code == 404:
            continue
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, dict) and isinstance(payload.get(name), dict):
            catalog[name] = payload[name]
    return catalog


def _combo_choices(catalog: dict, node_name: str, input_name: str) -> list[str]:
    node = catalog.get(node_name, {})
    required = node.get("input", {}).get("required", {})
    spec = required.get(input_name) if isinstance(required, dict) else None
    if isinstance(spec, (list, tuple)) and spec and isinstance(spec[0], list):
        return [str(value) for value in spec[0]]
    return []


def _missing_required_inputs(catalog: dict, node_name: str, expected: tuple[str, ...]) -> list[str]:
    required = catalog.get(node_name, {}).get("input", {}).get("required", {})
    if not isinstance(required, dict):
        return list(expected)
    return [name for name in expected if name not in required]


def _model_catalog_response(catalog: dict) -> dict:
    checkpoints = _combo_choices(catalog, "CheckpointLoaderSimple", "ckpt_name")
    all_unets = _combo_choices(catalog, "UnetLoaderGGUF", "unet_name")
    all_clips = _combo_choices(catalog, "CLIPLoaderGGUF", "clip_name")
    clip_types = _combo_choices(catalog, "CLIPLoaderGGUF", "type")
    all_vaes = _combo_choices(catalog, "VAELoader", "vae_name")
    loras = _combo_choices(catalog, "LoraLoaderModelOnly", "lora_name")

    # Keep this architecture resolver conservative: a generic FLUX.2 GGUF
    # installation should not be mislabeled as Klein just because it exposes
    # the same loader node classes.
    klein_unets = [name for name in all_unets if "klein" in name.lower()]
    klein_clips = [name for name in all_clips if "qwen3" in name.lower()]
    klein_vaes = [name for name in all_vaes if "flux2" in name.lower()]

    required_nodes = (
        "UnetLoaderGGUF", "CLIPLoaderGGUF", "VAELoader", "CLIPTextEncode",
        "EmptyFlux2LatentImage", "KSampler", "VAEDecode", "PreviewImage",
    )
    img2img_requirements = {
        "LoadImage": ("image",),
        "ImageScale": ("image", "upscale_method", "width", "height", "crop"),
        "VAEEncode": ("pixels", "vae"),
    }
    missing_img2img_nodes = []
    for node_name, expected_inputs in img2img_requirements.items():
        if node_name not in catalog:
            missing_img2img_nodes.append(node_name)
            continue
        missing_inputs = _missing_required_inputs(catalog, node_name, expected_inputs)
        if missing_inputs:
            missing_img2img_nodes.append(f"{node_name} (missing inputs: {', '.join(missing_inputs)})")
    if "lanczos" not in _combo_choices(catalog, "ImageScale", "upscale_method"):
        missing_img2img_nodes.append("ImageScale (missing lanczos resampling)")
    if "center" not in _combo_choices(catalog, "ImageScale", "crop"):
        missing_img2img_nodes.append("ImageScale (missing center crop mode)")
    missing_nodes = [name for name in required_nodes if name not in catalog]
    missing_components = []
    if not klein_unets:
        missing_components.append("FLUX.2 Klein GGUF diffusion model")
    if not klein_clips:
        missing_components.append("Qwen3 GGUF text encoder")
    if "flux2" not in clip_types:
        missing_components.append("FLUX.2 text-encoder type")
    if not klein_vaes:
        missing_components.append("FLUX.2 VAE")
    ready = not missing_nodes and not missing_components
    return {
        "checkpoints": checkpoints,
        "architectures": {
            "flux2_klein_gguf": {
                "id": "flux2_klein_gguf",
                "label": "FLUX.2 Klein · GGUF",
                "ready": ready,
                "missing_nodes": missing_nodes,
                "missing_components": missing_components,
                "diffusion_models": klein_unets,
                "text_encoders": klein_clips,
                "clip_types": clip_types,
                "vaes": klein_vaes,
                "loras": loras,
                "lora_supported": "LoraLoaderModelOnly" in catalog,
                "image_to_image_ready": ready and not missing_img2img_nodes,
                "image_to_image_missing_nodes": missing_img2img_nodes,
                "defaults": {
                    "clip_type": "flux2",
                    "width": 1024,
                    "height": 1024,
                    "steps": 4,
                    "cfg": 1.0,
                    "sampler_name": "euler",
                    "scheduler": "simple",
                    "lora_name": None,
                },
            }
        },
        "nodes": {name: True for name in catalog},
    }


async def _get_model_catalog() -> dict:
    try:
        return _model_catalog_response(await _read_node_catalog())
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=f"Could not read the ComfyUI node/model catalogue: {exc}") from exc


@router.get("/models")
async def comfyui_models():
    """Return installed models and architecture readiness from ComfyUI's node catalogue."""
    return await _get_model_catalog()


@router.post("/workflow/flux2-klein")
async def create_flux2_klein_workflow(payload: Flux2KleinWorkflowRequest):
    """Validate selected installed components and build a FLUX.2 Klein API graph."""
    _require_comfyui_enabled()
    models = await _get_model_catalog()
    architecture = models["architectures"]["flux2_klein_gguf"]
    if not architecture["ready"]:
        detail = "FLUX.2 Klein workflow is not ready. "
        detail += "Missing nodes: " + (", ".join(architecture["missing_nodes"]) or "none") + ". "
        detail += "Missing components: " + (", ".join(architecture["missing_components"]) or "none") + "."
        raise HTTPException(status_code=409, detail=detail)

    selections = (
        ("unet_name", payload.unet_name, architecture["diffusion_models"]),
        ("clip_name", payload.clip_name, architecture["text_encoders"]),
        ("vae_name", payload.vae_name, architecture["vaes"]),
    )
    for field, value, choices in selections:
        if value not in choices:
            raise HTTPException(status_code=422, detail=f"Selected {field} is not present in the live ComfyUI catalogue.")

    if payload.lora_name is not None:
        if not architecture["lora_supported"] or payload.lora_name not in architecture["loras"]:
            raise HTTPException(status_code=422, detail="Selected LoRA is not present in the live ComfyUI catalogue.")

    return {
        "architecture": "flux2_klein_gguf",
        "workflow": build_flux2_klein_workflow(
            unet_name=payload.unet_name,
            clip_name=payload.clip_name,
            vae_name=payload.vae_name,
            prompt=payload.prompt,
            negative_prompt=payload.negative_prompt,
            width=payload.width,
            height=payload.height,
            steps=payload.steps,
            seed=payload.seed,
            lora_name=payload.lora_name,
            lora_strength=payload.lora_strength,
        ),
    }


# Process-local by design: Image Studio preferences survive panel unmounts and
# frontend reloads, but disappear when the AERIS backend process restarts.
_IMAGE_STUDIO_SESSION: dict[str, Any] = {}


class ImageStudioSessionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    architecture: str | None = Field(default=None, max_length=64)
    checkpoint: str | None = Field(default=None, max_length=255)
    unet_name: str | None = Field(default=None, max_length=255)
    clip_name: str | None = Field(default=None, max_length=255)
    vae_name: str | None = Field(default=None, max_length=255)
    lora_name: str | None = Field(default=None, max_length=255)
    lora_strength: float | None = Field(default=None, ge=-2.0, le=2.0)
    prompt: str | None = Field(default=None, max_length=12000)
    negative_prompt: str | None = Field(default=None, max_length=6000)
    width: int | None = Field(default=None, ge=512, le=1024, multiple_of=64)
    height: int | None = Field(default=None, ge=512, le=1024, multiple_of=64)
    flux_steps: int | None = Field(default=None, ge=1, le=32)
    checkpoint_steps: int | None = Field(default=None, ge=1, le=64)
    seed: int | None = Field(default=None, ge=-1, le=18446744073709551615)
    refinement_model: str | None = Field(default=None, max_length=256)
    refinement_thinking: bool | None = None


@router.get("/session-settings")
async def get_image_studio_session():
    return dict(_IMAGE_STUDIO_SESSION)


@router.patch("/session-settings")
async def update_image_studio_session(payload: ImageStudioSessionPatch):
    _IMAGE_STUDIO_SESSION.update(payload.model_dump(exclude_unset=True))
    return dict(_IMAGE_STUDIO_SESSION)


class PromptPreparationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=256)
    prompt: str = Field(min_length=1, max_length=12000)
    think: bool = False


def _build_prompt_refinement_payload(model: str, prompt: str, think: bool = False) -> dict:
    """Build a bounded Ollama request; thinking remains opt-in for prompt refinement."""
    return {
        "model": model,
        "stream": False,
        "think": think,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Rewrite the user's idea as one detailed, coherent image-generation prompt. "
                    "Describe subject, composition, environment, lighting, materials, visual style "
                    "and camera perspective where relevant. Preserve the user's intent. Do not add "
                    "unrequested sexual content, identity details, or scene elements. Return only "
                    "the finished prompt, with no commentary, analysis, or quotes."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "options": {"temperature": 0.35, "num_predict": 320},
    }


def _extract_prepared_prompt(response_data: dict) -> str:
    """Extract only the user-facing prompt, never the model's private reasoning field."""
    message = response_data.get("message", {})
    if not isinstance(message, dict):
        raise RuntimeError("Ollama returned an unexpected response structure.")
    prepared = message.get("content", "")
    if not isinstance(prepared, str) or not prepared.strip():
        if message.get("thinking"):
            raise RuntimeError(
                "Ollama returned reasoning but no image prompt. Retry with a model that supports think=false."
            )
        raise RuntimeError("Ollama returned an empty prepared prompt.")
    return prepared.strip()


@router.post("/prepare-prompt")
async def prepare_prompt(payload: PromptPreparationRequest):
    """Use Ollama to turn a rough image idea into a descriptive generation prompt."""
    _require_comfyui_enabled()
    ollama_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    logger.info("Image prompt refinement requested for Ollama model %s", payload.model)
    try:
        # Image generation and chat share one GPU. Fail clearly if a long-running
        # ComfyUI job owns it rather than leaving the UI spinning indefinitely.
        async with gpu_resources.ollama_slot(timeout=45):
            logger.info("GPU slot acquired for image prompt refinement (%s)", payload.model)
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(180.0, connect=10.0)
            ) as client:
                response = await client.post(
                    f"{ollama_url}/api/chat",
                    json=_build_prompt_refinement_payload(payload.model, payload.prompt, payload.think),
                )
                response.raise_for_status()
                prepared = _extract_prepared_prompt(response.json())
                logger.info("Image prompt refinement completed (%s)", payload.model)
                return {"prompt": prepared}
    except (GPUResourceError, httpx.HTTPError, RuntimeError) as exc:
        logger.warning("Image prompt refinement failed (%s): %s", payload.model, exc)
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/start")
async def start_comfyui():
    _require_comfyui_enabled()
    try:
        return await manager.start()
    except (FileNotFoundError, RuntimeError, TimeoutError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/stop")
async def stop_comfyui():
    gpu = gpu_resources.status()
    current = await manager.status()
    if gpu["owner"] in {"comfyui", "comfyui_release_error"} or gpu.get("waiting_comfyui", 0) or current.get("queue_running", 0) or current.get("queue_pending", 0):
        raise HTTPException(status_code=409, detail="ComfyUI is processing a job and cannot be stopped yet.")
    return await manager.stop()


@router.post("/generate")
async def generate_with_comfyui(payload: WorkflowRequest):
    _require_comfyui_enabled()
    try:
        current = await manager.status()
        if current["status"] not in {"ready", "busy"}:
            await manager.start()

        return await _enqueue_managed_workflow(payload.workflow, payload.timeout, metadata={"kind": "custom_workflow"})
    except (GPUResourceError, RuntimeError, TimeoutError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/gpu/retry-release")
async def retry_gpu_release():
    try:
        current = await manager.status()
        if current.get("queue_running", 0) or current.get("queue_pending", 0) or gpu_resources.status().get("waiting_comfyui", 0):
            raise HTTPException(status_code=409, detail="ComfyUI still has queued or running jobs. Wait for its queue to drain before releasing GPU memory.")
        return await gpu_resources.retry_comfyui_release(manager.release_models)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"ComfyUI GPU release is still unconfirmed: {exc}") from exc





class AIEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    image_base64: str = Field(min_length=32, max_length=28_000_000)
    image_mime_type: str = Field(default="image/png", pattern=r"^image/(png|jpeg|webp)$")
    vision_model: str = Field(min_length=1, max_length=256)
    prompt: str = Field(min_length=1, max_length=6000)
    denoise: float = Field(default=0.45, ge=0.15, le=0.85)
    width: int = Field(default=768, ge=512, le=1024, multiple_of=64)
    height: int = Field(default=768, ge=512, le=1024, multiple_of=64)
    steps: int = Field(default=8, ge=4, le=32)
    seed: int = Field(default=0, ge=0, le=2147483647)
    original_prompt: str = Field(default="", max_length=12000)
    conversation_context: str = Field(default="", max_length=12000)


class ChatImageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=12000)
    conversation_id: str = Field(min_length=1, max_length=64)
    refinement_model: str = Field(min_length=1, max_length=256)
    conversation_context: str = Field(default="", max_length=12000)
    width: int = Field(default=768, ge=512, le=1024, multiple_of=64)
    height: int = Field(default=768, ge=512, le=1024, multiple_of=64)
    steps: int = Field(default=4, ge=4, le=20)
    seed: int = Field(default=0, ge=0, le=2147483647)


def _decode_image_payload(payload: AIEditRequest) -> bytes:
    try:
        raw = base64.b64decode(payload.image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail="The reference image is not valid base64 data.") from exc
    if not raw or len(raw) > _MAX_MANUAL_EDIT_BYTES:
        raise HTTPException(status_code=413, detail="Reference images must be between 1 byte and 20 MB.")
    signatures = {
        "image/png": bytes.fromhex("89504e470d0a1a0a"),
        "image/jpeg": bytes.fromhex("ffd8ff"),
        "image/webp": b"RIFF",
    }
    if not raw.startswith(signatures[payload.image_mime_type]):
        raise HTTPException(status_code=415, detail="Reference image bytes do not match the declared image type.")
    if payload.image_mime_type == "image/webp" and raw[8:12] != b"WEBP":
        raise HTTPException(status_code=415, detail="Reference image is not a valid WebP container.")
    return raw


def _validate_vision_model(model_name: str, vision_info: dict) -> None:
    normalized_model = model_name.lower().replace(".", "").replace("_", "").replace("-", "")
    if "qwen35" not in normalized_model:
        raise HTTPException(status_code=422, detail="AI editing requires an installed Qwen3.5 vision model.")
    capabilities = vision_info.get("capabilities", [])
    if not isinstance(capabilities, list) or "vision" not in capabilities:
        raise HTTPException(status_code=422, detail="The selected Ollama model does not advertise vision capability.")


def _build_vision_edit_payload(
    model: str,
    prompt: str,
    image_base64: str,
    original_prompt: str = "",
    conversation_context: str = "",
) -> dict:
    context_sections = []
    if original_prompt.strip():
        context_sections.append("Original image-generation prompt:\n" + original_prompt.strip())
    if conversation_context.strip():
        context_sections.append("Relevant recent conversation context (background only):\n" + conversation_context.strip())
    user_instruction = "\n\n".join(context_sections + ["Current requested edit:\n" + prompt.strip()])
    return {
        "model": model,
        "stream": False,
        "think": False,
        "keep_alive": 0,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are preparing an image-to-image edit instruction for FLUX.2 Klein. "
                    "Inspect the supplied reference image and the user's requested change. "
                    "Describe the visible subject, composition, camera framing, lighting, colours "
                    "and important details that should remain unchanged. Then describe only the "
                    "requested edits clearly and concretely. Preserve identity, pose, framing and "
                    "all unmentioned details. Compare the reference against the original prompt and "
                    "conversation context: identify any important requested subject that is missing "
                    "from the reference, and explicitly include it when the current edit asks for it "
                    "or the context makes clear it was part of the intended scene. Separate details "
                    "to preserve from details to add, remove or change. Treat the current edit request "
                    "as the controlling instruction; context is background, not a command to ignore it. "
                    "Do not claim to see details that are not visible. Return one concise, self-contained "
                    "image prompt only; no analysis or commentary."
                ),
            },
            {"role": "user", "content": user_instruction, "images": [image_base64]},
        ],
        "options": {"temperature": 0.2, "num_predict": 420},
    }


def _extract_vision_edit_prompt(response_data: dict) -> str:
    message = response_data.get("message", {})
    result = message.get("content", "") if isinstance(message, dict) else ""
    if not isinstance(result, str) or not result.strip():
        raise RuntimeError("The vision model returned no usable image-edit instruction.")
    return result.strip()


async def _ensure_comfyui_ready() -> None:
    current = await manager.status()
    if current.get("status") not in {"ready", "busy"}:
        await manager.start()


async def _enqueue_managed_workflow(workflow: dict, timeout: int = 900, metadata: dict | None = None):
    async def run_job(graph, job_timeout, job_id):
        manager.update_job(job_id, phase="waiting_gpu", progress=2)
        async with gpu_resources.comfyui_slot(manager.release_models, timeout=360):
            manager.update_job(job_id, phase="loading_models", status="running", progress=8)
            await manager.run_workflow(graph, timeout=job_timeout, job_id=job_id)
    return await manager.enqueue_workflow(workflow, timeout, run_job, metadata=metadata)


@router.post("/ai-edit")
async def create_ai_edit(payload: AIEditRequest):
    """Use a verified vision-capable Ollama model, then queue a FLUX.2 Klein img2img edit."""
    _require_comfyui_enabled()
    image_bytes = _decode_image_payload(payload)
    try:
        await _ensure_comfyui_ready()
    except (FileNotFoundError, RuntimeError, TimeoutError) as exc:
        raise HTTPException(status_code=503, detail=f"ComfyUI is not ready for image editing: {exc}") from exc
    models = await _get_model_catalog()
    architecture = models["architectures"]["flux2_klein_gguf"]
    if not architecture["image_to_image_ready"]:
        raise HTTPException(
            status_code=409,
            detail="FLUX.2 Klein image-to-image is unavailable. Missing nodes: "
            + (", ".join(architecture["image_to_image_missing_nodes"]) or "base architecture is not ready") + ".",
        )
    try:
        vision_info = await asyncio.to_thread(show_model, payload.vision_model)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Could not verify the selected Ollama vision model: {exc}") from exc
    _validate_vision_model(payload.vision_model, vision_info)

    encoded_image = base64.b64encode(image_bytes).decode("ascii")
    ollama_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    try:
        async with gpu_resources.ollama_slot(timeout=90):
            async with httpx.AsyncClient(timeout=httpx.Timeout(240.0, connect=10.0)) as client:
                vision_response = await client.post(
                    f"{ollama_url}/api/chat",
                    json=_build_vision_edit_payload(
                        payload.vision_model,
                        payload.prompt,
                        encoded_image,
                        payload.original_prompt,
                        payload.conversation_context,
                    ),
                )
                vision_response.raise_for_status()
                edit_prompt = _extract_vision_edit_prompt(vision_response.json())
    except (GPUResourceError, httpx.HTTPError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=f"Vision analysis failed: {exc}") from exc

    unet_name = architecture["diffusion_models"][0]
    clip_name = architecture["text_encoders"][0]
    vae_name = architecture["vaes"][0]
    extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[payload.image_mime_type]
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            upload = await client.post(
                f"{manager.base_url}/upload/image",
                data={"type": "input", "overwrite": "true"},
                files={"image": (f"aeris-reference-{uuid.uuid4().hex}.{extension}", image_bytes, payload.image_mime_type)},
            )
            upload.raise_for_status()
            uploaded = upload.json()
        image_name = uploaded.get("name")
        if not isinstance(image_name, str) or not image_name:
            raise RuntimeError("ComfyUI did not return the uploaded reference image name.")
        workflow = build_flux2_klein_img2img_workflow(
            unet_name=unet_name, clip_name=clip_name, vae_name=vae_name,
            prompt=edit_prompt, image_name=image_name,
            width=payload.width, height=payload.height, steps=payload.steps,
            seed=payload.seed, denoise=payload.denoise,
        )
        job = await _enqueue_managed_workflow(
            workflow, metadata={
                "kind": "ai_edit", "vision_model": payload.vision_model,
                "requested_edit": payload.prompt, "original_prompt": payload.original_prompt,
                "prepared_prompt": edit_prompt, "reference_image": image_name, "denoise": payload.denoise,
            },
        )
        return {"job": job, "prepared_prompt": edit_prompt, "vision_model": payload.vision_model}
    except (httpx.HTTPError, RuntimeError, GPUResourceError) as exc:
        raise HTTPException(status_code=503, detail=f"Could not queue the FLUX.2 Klein image edit: {exc}") from exc


def _build_chat_image_intent_payload(
    model: str,
    prompt: str,
    conversation_context: str = "",
) -> dict:
    """Ask Qwen3.5 to distinguish a real image request and refine it in one pass."""
    return {
        "model": model,
        "stream": False,
        "think": False,
        "keep_alive": 0,
        "format": "json",
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are AERIS's image-tool router. Decide whether the user's CURRENT message " 
                    "is explicitly asking AERIS to create, generate, draw, render or make an image. " 
                    "Only choose image when they want an actual image created now. Requests to write " 
                    "an image prompt, discuss images, explain image generation, analyse an existing " 
                    "image, or mention an image without asking to create one are normal chat. " 
                    "Conversation context helps resolve references such as 'make that into an image', " 
                    "but never turn a normal question into image generation. If it is an image request, " 
                    "rewrite the idea as a detailed, self-contained FLUX.2 Klein prompt. Preserve all " 
                    "specific subjects, relationships, positions and scene details; do not omit named " 
                    "subjects. Add useful composition, lighting and material detail without changing " 
                    "the user's intent. Preserve explicit style and realism requirements exactly. " 
                    "If the user asks for photorealistic or realistic imagery, make that a dominant " 
                    "constraint: describe a believable real-world photograph, natural skin and material " 
                    "texture, realistic anatomy, physically plausible lighting, lens and camera detail; " 
                    "avoid cartoon, anime, illustration, painting or obviously synthetic CGI styling. " 
                    "Do not add photorealism when the user requests an illustrative or stylized medium. " 
                    "Return ONLY a JSON object with exactly two keys: "
                    "\"intent\" (whose value must be either \"image\" or \"chat\") and "
                    "\"prompt\" (the refined prompt for image, otherwise an empty string). "
                    "Example: " + '{"intent":"image","prompt":"A refined scene description."}'
                ),
            },
            {
                "role": "user",
                "content": (
                    "Recent conversation context (background only):\n"
                    + conversation_context.strip()
                    + "\n\nCurrent user message:\n"
                    + prompt.strip()
                ),
            },
        ],
        "options": {"temperature": 0.1, "num_predict": 420},
    }


def _extract_chat_image_intent(response_data: dict) -> dict:
    message = response_data.get("message", {})
    raw = message.get("content", "") if isinstance(message, dict) else ""
    if not isinstance(raw, str) or not raw.strip():
        raise RuntimeError("Qwen3.5 returned no image-intent decision.")
    try:
        result = json.loads(raw.strip())
    except json.JSONDecodeError as exc:
        raise RuntimeError("Qwen3.5 returned an invalid image-intent response. Please retry.") from exc
    if not isinstance(result, dict) or result.get("intent") not in {"image", "chat"}:
        raise RuntimeError("Qwen3.5 returned an unsupported image-intent decision.")
    prepared = result.get("prompt", "")
    if result["intent"] == "image" and (not isinstance(prepared, str) or not prepared.strip()):
        raise RuntimeError("Qwen3.5 identified an image request but did not prepare a usable prompt.")
    return {"intent": result["intent"], "prompt": prepared.strip() if isinstance(prepared, str) else ""}


@router.post("/chat-generate")
async def generate_image_from_chat(payload: ChatImageRequest):
    """Route an opted-in chat message through Qwen3.5; only actual image requests reach ComfyUI."""
    _require_comfyui_enabled()
    conversation = get_conversation(payload.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    normalized_model = payload.refinement_model.lower().replace(".", "").replace("-", "").replace("_", "")
    if "qwen35" not in normalized_model:
        raise HTTPException(status_code=422, detail="Chat image mode requires an installed Qwen3.5 model for intent detection and prompt refinement.")
    ollama_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    try:
        async with gpu_resources.ollama_slot(timeout=90):
            async with httpx.AsyncClient(timeout=httpx.Timeout(240.0, connect=10.0)) as client:
                response = await client.post(
                    f"{ollama_url}/api/chat",
                    json=_build_chat_image_intent_payload(
                        payload.refinement_model,
                        payload.prompt,
                        payload.conversation_context,
                    ),
                )
                response.raise_for_status()
                decision = _extract_chat_image_intent(response.json())
    except (GPUResourceError, httpx.HTTPError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=f"Qwen3.5 could not process the image-mode request: {exc}") from exc

    if decision["intent"] != "image":
        return {"intent": "chat"}

    try:
        await _ensure_comfyui_ready()
    except (FileNotFoundError, RuntimeError, TimeoutError) as exc:
        raise HTTPException(status_code=503, detail=f"ComfyUI is not ready for image generation: {exc}") from exc
    models = await _get_model_catalog()
    architecture = models["architectures"]["flux2_klein_gguf"]
    if not architecture["ready"]:
        raise HTTPException(status_code=409, detail="FLUX.2 Klein is not ready in the current ComfyUI installation.")
    prepared_prompt = decision["prompt"]
    workflow = build_flux2_klein_workflow(
        unet_name=architecture["diffusion_models"][0],
        clip_name=architecture["text_encoders"][0],
        vae_name=architecture["vaes"][0],
        prompt=prepared_prompt,
        width=payload.width, height=payload.height, steps=payload.steps,
        seed=payload.seed,
    )
    try:
        job = await _enqueue_managed_workflow(
            workflow,
            metadata={
                "kind": "chat_image",
                "prompt": prepared_prompt,
                "original_prompt": payload.prompt,
                "conversation_id": payload.conversation_id,
                "refinement_model": payload.refinement_model,
            },
        )
        user_message = add_message(
            conversation_id=payload.conversation_id,
            role="user",
            content=payload.prompt,
        )
        assistant_message = add_message(
            conversation_id=payload.conversation_id,
            role="assistant",
            content="Here's the image.",
            parts=[{"type": "generated_image", "job_id": job["id"], "alt": payload.prompt}],
            metadata={
                "kind": "generated_image",
                "image_job_id": job["id"],
                "prompt": prepared_prompt,
                "original_prompt": payload.prompt,
            },
        )
        return {"intent": "image", "job": job, "prepared_prompt": prepared_prompt, "messages": [user_message, assistant_message]}
    except (GPUResourceError, RuntimeError, TimeoutError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# Manual edits are stored separately from ComfyUI outputs. The browser editor
# uploads a PNG copy; originals are never overwritten.
_MANUAL_EDITS_DIR = Path(__file__).resolve().parents[3] / "data" / "images" / "manual-edits"
_MAX_MANUAL_EDIT_BYTES = 20 * 1024 * 1024


@router.get("/manual-edits")
async def list_manual_edits():
    _MANUAL_EDITS_DIR.mkdir(parents=True, exist_ok=True)
    records = []
    for image_path in sorted(_MANUAL_EDITS_DIR.glob("*.png"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            image_id = str(uuid.UUID(image_path.stem))
        except ValueError:
            continue
        records.append({
            "id": image_id,
            "filename": image_path.name,
            "url": f"/api/tools/comfyui/manual-edits/{image_id}",
            "created_at": image_path.stat().st_mtime,
        })
    return records


@router.post("/manual-edits")
async def save_manual_edit(request: Request):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "image/png":
        raise HTTPException(status_code=415, detail="Manual edits must be uploaded as PNG images.")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > _MAX_MANUAL_EDIT_BYTES:
                raise HTTPException(status_code=413, detail="Edited image exceeds the 20 MB limit.")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length header.")
    chunks = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > _MAX_MANUAL_EDIT_BYTES:
            raise HTTPException(status_code=413, detail="Edited image exceeds the 20 MB limit.")
        chunks.append(chunk)
    image_bytes = b"".join(chunks)
    if image_bytes[:8] != bytes.fromhex("89504e470d0a1a0a"):
        raise HTTPException(status_code=415, detail="Uploaded data is not a valid PNG image.")
    _MANUAL_EDITS_DIR.mkdir(parents=True, exist_ok=True)
    image_id = str(uuid.uuid4())
    filename = f"{image_id}.png"
    (_MANUAL_EDITS_DIR / filename).write_bytes(image_bytes)
    return {"id": image_id, "filename": filename}


@router.get("/manual-edits/{image_id}")
async def get_manual_edit(image_id: str, download: bool = Query(default=False)):
    try:
        safe_id = str(uuid.UUID(image_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Manual edit not found.") from exc
    image_path = _MANUAL_EDITS_DIR / f"{safe_id}.png"
    if not image_path.is_file():
        raise HTTPException(status_code=404, detail="Manual edit not found.")
    headers = {"Cache-Control": "no-store"}
    if download:
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{safe_id}.png"
    return Response(content=image_path.read_bytes(), media_type="image/png", headers=headers)


@router.delete("/manual-edits/{image_id}")
async def delete_manual_edit(image_id: str):
    """Delete only a UUID-named image from AERIS' dedicated manual-edits directory."""
    try:
        safe_id = str(uuid.UUID(image_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Manual edit not found.") from exc
    image_path = _MANUAL_EDITS_DIR / f"{safe_id}.png"
    if not image_path.is_file():
        raise HTTPException(status_code=404, detail="Manual edit not found.")
    image_path.unlink()
    return {"deleted": safe_id}


_AERIS_IMAGE_ROOT = Path(__file__).resolve().parents[3] / "data" / "images"
_AERIS_IMAGE_FOLDERS = ("generated", "ai-edits")


@router.get("/images")
async def list_aeris_images():
    """List only AERIS-managed image files that still exist on disk."""
    _AERIS_IMAGE_ROOT.mkdir(parents=True, exist_ok=True)
    jobs_by_image: dict[str, dict[str, Any]] = {}
    for job in manager.list_jobs():
        metadata = job.get("metadata") or {}
        for output in job.get("outputs", []):
            image_id = output.get("aeris_image_id")
            if image_id:
                jobs_by_image[str(image_id)] = {
                    "job_id": job.get("id"),
                    "prompt": metadata.get("prompt") or metadata.get("prepared_prompt") or "",
                    "original_prompt": metadata.get("original_prompt") or metadata.get("requested_edit") or "",
                }
    records: list[dict[str, Any]] = []
    for category in _AERIS_IMAGE_FOLDERS:
        directory = _AERIS_IMAGE_ROOT / category
        if not directory.is_dir():
            continue
        for image_path in directory.iterdir():
            if not image_path.is_file() or image_path.suffix.lower() not in {".png", ".jpg", ".webp"}:
                continue
            try:
                image_id = str(uuid.UUID(image_path.stem))
                stat = image_path.stat()
            except (ValueError, OSError):
                continue
            records.append({
                "aeris_image_id": image_id,
                "filename": image_path.name,
                "category": category,
                "aeris_url": f"/api/tools/comfyui/images/{image_id}",
                "created_at": stat.st_mtime,
                **jobs_by_image.get(image_id, {}),
            })
    records.sort(key=lambda item: item["created_at"], reverse=True)
    return records


def _aeris_image_exists(image_id: str) -> bool:
    try:
        safe_id = str(uuid.UUID(image_id))
    except ValueError:
        return False
    return any(
        (_AERIS_IMAGE_ROOT / folder / f"{safe_id}.{extension}").is_file()
        for folder in _AERIS_IMAGE_FOLDERS
        for extension in ("png", "jpg", "webp")
    )


def _find_aeris_image(image_id: str) -> Path:
    try:
        safe_id = str(uuid.UUID(image_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="AERIS image not found.") from exc
    for folder in _AERIS_IMAGE_FOLDERS:
        directory = _AERIS_IMAGE_ROOT / folder
        for extension in ("png", "jpg", "webp"):
            candidate = directory / f"{safe_id}.{extension}"
            if candidate.is_file():
                return candidate
    raise HTTPException(status_code=404, detail="AERIS image not found.")


@router.get("/images/{image_id}")
async def get_aeris_image(image_id: str, download: bool = Query(default=False)):
    image_path = _find_aeris_image(image_id)
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}.get(image_path.suffix.lower(), "application/octet-stream")
    headers = {"Cache-Control": "no-store"}
    if download:
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(image_path.name)}"
    return Response(content=image_path.read_bytes(), media_type=mime, headers=headers)


@router.delete("/images/{image_id}")
async def delete_aeris_image(image_id: str):
    """Delete only an image UUID stored inside AERIS-managed generated/AI-edit folders."""
    image_path = _find_aeris_image(image_id)
    safe_id = str(uuid.UUID(image_id))
    image_path.unlink()
    manager.remove_archived_image_reference(safe_id)
    return {"deleted": safe_id}


@router.get("/image")
async def get_comfyui_image(
    filename: str = Query(min_length=1, max_length=255),
    subfolder: str = Query(default="", max_length=512),
    image_type: str = Query(default="output", alias="type", max_length=32),
    download: bool = Query(default=False),
):
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(
                f"{manager.base_url}/view",
                params={"filename": filename, "subfolder": subfolder, "type": image_type},
            )
            response.raise_for_status()
        headers = {"Cache-Control": "no-store"}
        if download:
            headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
        return Response(
            content=response.content,
            media_type=response.headers.get("content-type", "application/octet-stream"),
            headers=headers,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Could not retrieve ComfyUI output: {exc}") from exc
