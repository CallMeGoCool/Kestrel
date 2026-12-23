"""ComfyUI lifecycle, workflow and output endpoints."""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
import os
from fastapi.responses import Response
import httpx

from app.services.comfyui_manager import manager
from app.services.gpu_resource_manager import gpu_resources, GPUResourceError

router = APIRouter(prefix="/tools/comfyui", tags=["ComfyUI"])

class WorkflowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow: dict = Field(min_length=1)
    timeout: int = Field(default=600, ge=30, le=3600)

@router.get("/status")
async def comfyui_status():
    return await manager.status()

@router.get("/gpu-status")
async def gpu_status():
    return gpu_resources.status()

@router.get("/jobs")
async def comfyui_jobs():
    return manager.list_jobs()

@router.get("/models")
async def comfyui_models():
    """Return installed checkpoint names from ComfyUI's live node catalogue."""
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(f"{manager.base_url}/object_info/CheckpointLoaderSimple")
            response.raise_for_status()
        payload = response.json()
        node = payload.get("CheckpointLoaderSimple", {}) if isinstance(payload, dict) else {}
        required = node.get("input", {}).get("required", {}) if isinstance(node, dict) else {}
        choices = required.get("ckpt_name", [[]]) if isinstance(required, dict) else [[]]
        return {"checkpoints": choices[0] if choices and isinstance(choices[0], list) else []}
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=f"Could not read installed ComfyUI checkpoints: {exc}") from exc

class PromptPreparationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=256)
    prompt: str = Field(min_length=1, max_length=12000)

@router.post("/prepare-prompt")
async def prepare_prompt(payload: PromptPreparationRequest):
    """Use Ollama to turn a rough image idea into a descriptive generation prompt."""
    ollama_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    try:
        async with gpu_resources.ollama_slot():
            async with httpx.AsyncClient(timeout=120) as client:
                response = await client.post(f"{ollama_url}/api/chat", json={
                    "model": payload.model,
                    "stream": False,
                    "messages": [
                        {"role": "system", "content": "Rewrite the user's idea as one detailed, coherent image-generation prompt. Describe subject, composition, environment, lighting, materials, visual style and camera perspective where relevant. Preserve the user's intent. Return only the prompt, with no commentary or quotes."},
                        {"role": "user", "content": payload.prompt},
                    ],
                    "options": {"temperature": 0.6},
                })
                response.raise_for_status()
                prepared = response.json().get("message", {}).get("content", "").strip()
                if not prepared:
                    raise RuntimeError("Ollama returned an empty prepared prompt.")
                return {"prompt": prepared}
    except (GPUResourceError, httpx.HTTPError, RuntimeError) as exc:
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

@router.get("/image")
async def get_comfyui_image(
    filename: str = Query(min_length=1, max_length=255),
    subfolder: str = Query(default="", max_length=512),
    image_type: str = Query(default="output", alias="type", max_length=32),
):
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(
                f"{manager.base_url}/view",
                params={"filename": filename, "subfolder": subfolder, "type": image_type},
            )
            response.raise_for_status()
        return Response(
            content=response.content,
            media_type=response.headers.get("content-type", "application/octet-stream"),
            headers={"Cache-Control": "no-store"},
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Could not retrieve ComfyUI output: {exc}") from exc
