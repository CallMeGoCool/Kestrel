
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.models import router as models_router
from app.api.profiles import router as profiles_router
from app.api.conversations import router as conversations_router
from app.api.chat import router as chat_router, provider as chat_provider
from app.api.inspection import router as inspection_router
from app.api.memory import router as memory_router
from app.api.search import router as search_router
from app.api.skills import router as skills_router
from app.api.tools import router as tools_router
from app.chat.seed_assistants import seed_starter_assistants
from app.database import initialize_database
from app.memory.maintenance import maintenance_worker_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start and gracefully stop persistent background maintenance."""

    initialize_database()
    seed_starter_assistants()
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
            # Leave any in-flight job marked running; startup recovery will
            # safely return it to the pending queue on the next process start.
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

app.include_router(
    profiles_router,
    prefix="/api"
)

# API routers
app.include_router(
    models_router,
    prefix="/api"
)

app.include_router(
    chat_router,
    prefix="/api"
)

app.include_router(
    conversations_router,
    prefix="/api"
)

app.include_router(
    inspection_router,
    prefix="/api"
)

app.include_router(
    memory_router,
    prefix="/api"
)

app.include_router(
    search_router,
    prefix="/api"
)
app.include_router(skills_router, prefix="/api")
app.include_router(tools_router, prefix="/api")


@app.get("/")
async def root():
    return {
        "name": "AERIS",
        "status": "online",
        "version": "0.1.0"
    }


@app.get("/health")
async def health():
    return {"status": "healthy"}
