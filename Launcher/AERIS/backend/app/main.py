
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.models import router as models_router
from app.api.profiles import router as profiles_router
from app.api.conversations import router as conversations_router
from app.api.chat import router as chat_router
from app.api.inspection import router as inspection_router


app = FastAPI(
    title="AERIS API",
    description="Local AI workspace backend",
    version="0.1.0"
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
