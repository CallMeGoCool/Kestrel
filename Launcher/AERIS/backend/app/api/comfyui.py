"""ComfyUI lifecycle endpoints."""
from fastapi import APIRouter, HTTPException

from app.services.comfyui_manager import manager

router = APIRouter(prefix="/tools/comfyui", tags=["ComfyUI"])

@router.get("/status")
async def comfyui_status():
    return await manager.status()

@router.post("/start")
async def start_comfyui():
    try:
        return await manager.start()
    except (FileNotFoundError, RuntimeError, TimeoutError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

@router.post("/stop")
async def stop_comfyui():
    return await manager.stop()
