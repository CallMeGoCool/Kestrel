"""ComfyUI lifecycle, model discovery, workflow and output endpoints."""
import asyncio
import os
import logging
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from app.services.comfyui_manager import manager
from app.services.comfyui_workflows import build_flux2_klein_workflow
from app.services.gpu_resource_manager import gpu_resources, GPUResourceError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tools/comfyui", tags=["ComfyUI"])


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
    return manager.list_jobs()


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
        "SaveImage",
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
        "EmptyFlux2LatentImage", "KSampler", "VAEDecode", "SaveImage",
    )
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
    try:
        return await manager.start()
    except (FileNotFoundError, RuntimeError, TimeoutError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/stop")
async def stop_comfyui():
    gpu = gpu_resources.status()
    current = await manager.status()
    if gpu["owner"] == "comfyui" or current.get("queue_running", 0):
        raise HTTPException(status_code=409, detail="ComfyUI is processing a job and cannot be stopped yet.")
    return await manager.stop()


@router.post("/generate")
async def generate_with_comfyui(payload: WorkflowRequest):
    try:
        current = await manager.status()
        if current["status"] not in {"ready", "busy"}:
            await manager.start()

        async def run_job(workflow, timeout, job_id):
            async with gpu_resources.comfyui_slot(manager.release_models):
                await manager.run_workflow(workflow, timeout=timeout, job_id=job_id)

        return await manager.enqueue_workflow(payload.workflow, payload.timeout, run_job)
    except (GPUResourceError, RuntimeError, TimeoutError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/gpu/retry-release")
async def retry_gpu_release():
    try:
        current = await manager.status()
        if current.get("queue_running", 0) or current.get("queue_pending", 0):
            raise HTTPException(status_code=409, detail="ComfyUI still has queued or running jobs. Wait for its queue to drain before releasing GPU memory.")
        return await gpu_resources.retry_comfyui_release(manager.release_models)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"ComfyUI GPU release is still unconfirmed: {exc}") from exc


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
