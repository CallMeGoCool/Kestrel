
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.models import router as models_router
from app.api.profiles import router as profiles_router
from app.api.conversations import router as conversations_router
from app.api.projects import router as projects_router
from app.api.chat import router as chat_router, provider as chat_provider
from app.api.inspection import router as inspection_router
from app.api.memory import router as memory_router
from app.api.search import router as search_router
from app.api.skills import router as skills_router
from app.api.tools import router as tools_router
from app.api.preferences import router as preferences_router
from app.api.capabilities import router as capabilities_router
from app.api.comfyui import router as comfyui_router
from app.api.files import router as files_router
from app.services.comfyui_manager import manager as comfyui_manager
from app.services.gpu_resource_manager import gpu_resources
from app.chat.seed_assistants import seed_starter_assistants
from app.database import initialize_database, get_setting
from app.memory.maintenance import maintenance_worker_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start and gracefully stop persistent background maintenance."""

    initialize_database()
    seed_starter_assistants()
    tool_settings = get_setting("aeris.tools.enabled", {"image_studio": False})
    image_studio_enabled = (
        bool(tool_settings.get("image_studio", tool_settings.get("comfyui", False)))
        if isinstance(tool_settings, dict) else False
    )
    if image_studio_enabled:
        comfyui_manager.recover_interrupted_jobs()
        await gpu_resources.recover_startup(comfyui_manager.status, comfyui_manager.release_models)
    # When Image Studio is disabled, do not probe, start, stop or otherwise
    # contact ComfyUI during AERIS startup.
    stop_event = asyncio.Event()
    worker = asyncio.create_task(
        maintenance_worker_loop(
            chat_provider,
            stop_event,
        ),
        name="aeris-memory-maintenance",
    )
    app.state.maintenance_stop_event = stop_event
    app.state.maintenance_worker = worker

    try:
        yield
    finally:
        stop_event.set()
        try:
            await asyncio.wait_for(worker, timeout=20)
        except asyncio.TimeoutError:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="AERIS API",
    description="Local AI workspace backend",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for api_router in (
    profiles_router,
    models_router,
    chat_router,
    conversations_router,
    projects_router,
    inspection_router,
    memory_router,
    search_router,
    skills_router,
    tools_router,
    preferences_router,
    capabilities_router,
    comfyui_router,
    files_router,
):
    app.include_router(api_router, prefix="/api")


@app.get("/")
async def root():
    return {"name": "AERIS", "status": "online", "version": "0.1.0"}


@app.get("/health")
async def health():
    return {"status": "healthy"}
