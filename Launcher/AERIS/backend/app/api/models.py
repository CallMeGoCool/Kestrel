
"""AERIS API — Model registry endpoints."""

from fastapi import APIRouter, HTTPException

from app.models.ollama import (
    OllamaError,
    get_model_registry,
    show_model,
)

router = APIRouter(
    prefix="/models",
    tags=["Models"],
)


@router.get("")
def list_installed_models():
    """Discover installed Ollama models."""

    try:
        return get_model_registry()

    except OllamaError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc


@router.get("/{model_name:path}")
def get_model_details(model_name: str):
    """Retrieve detailed metadata for one model."""

    try:
        return show_model(model_name)

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except OllamaError as exc:
        message = str(exc)

        status_code = 404 if "HTTP 404" in message else 503

        raise HTTPException(
            status_code=status_code,
            detail=message,
        ) from exc
