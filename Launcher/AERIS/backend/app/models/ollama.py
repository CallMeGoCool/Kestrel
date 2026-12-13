
"""
AERIS — Ollama integration
Discovers installed Ollama models and retrieves model metadata.

This module is intentionally model-agnostic.
It does not contain assistant-specific prompts or generation settings.
"""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import threading
import time

OLLAMA_BASE_URL = os.getenv(
    "OLLAMA_BASE_URL",
    "http://127.0.0.1:11434"
).rstrip("/")

REQUEST_TIMEOUT = 15


class OllamaError(Exception):
    """Raised when communication with Ollama fails."""


def _request(
    method: str,
    endpoint: str,
    payload: dict | None = None,
    base_url: str | None = None,
):
    """Send an HTTP request to the Ollama API and return decoded JSON."""

    url = f"{(base_url or OLLAMA_BASE_URL).rstrip('/')}{endpoint}"

    headers = {
        "Content-Type": "application/json"
    }

    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")

    request = Request(
        url=url,
        data=data,
        headers=headers,
        method=method
    )

    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8"))

    except HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8")
        except Exception:
            detail = str(exc)

        raise OllamaError(
            f"Ollama returned HTTP {exc.code}: {detail}"
        ) from exc

    except URLError as exc:
        raise OllamaError(
            f"Cannot connect to Ollama at {base_url or OLLAMA_BASE_URL}: {exc.reason}"
        ) from exc

    except (TimeoutError, json.JSONDecodeError) as exc:
        raise OllamaError(
            f"Ollama request failed: {exc}"
        ) from exc


def list_models() -> list[dict]:
    """
    Return all models currently installed in Ollama.

    This is a discovery operation. It does not load models into memory.
    """

    result = _request("GET", "/api/tags")

    models = []

    for item in result.get("models", []):
        models.append({
            "name": item.get("name"),
            "model": item.get("model"),
            "size": item.get("size"),
            "digest": item.get("digest"),
            "modified_at": item.get("modified_at"),
            "details": item.get("details", {})
        })

    return models


def show_model(
    model_name: str,
    base_url: str | None = None,
) -> dict:
    """
    Retrieve detailed information about one installed model.

    Includes provider-reported capabilities and selected architecture
    information. Does not assume that every model supports every feature.
    """

    if not model_name or not model_name.strip():
        raise ValueError("Model name cannot be empty.")

    result = _request(
        "POST",
        "/api/show",
        {"model": model_name.strip()},
        base_url=base_url,
    )

    model_info = result.get("model_info", {})

    # Extract useful architecture metadata without returning the
    # potentially enormous tensor/token metadata dictionary.
    architecture_keys = (
        "general.architecture",
        "general.parameter_count",
        "general.size_label",
    )

    architecture = {}

    for key in architecture_keys:
        if key in model_info:
            architecture[key] = model_info[key]

    architecture_name = model_info.get("general.architecture")

    if architecture_name:
        useful_architecture_fields = (
            "context_length",
            "block_count",
            "embedding_length",
        )

        for field in useful_architecture_fields:
            key = f"{architecture_name}.{field}"
            if key in model_info:
                architecture[key] = model_info[key]

    return {
        "name": model_name,
        "capabilities": result.get("capabilities", []),
        "details": result.get("details", {}),
        "architecture": architecture,
        "template": result.get("template"),
        "parameters": result.get("parameters"),
        "modified_at": result.get("modified_at"),
    }
    
# Model context metadata cache.
_MODEL_CONTEXT_CACHE = {}
_MODEL_CONTEXT_CACHE_LOCK = threading.Lock()

_MODEL_CONTEXT_CACHE_TTL = 3600
_MODEL_CONTEXT_FAILURE_TTL = 60


def get_model_context_length(
    model_name: str,
    base_url: str | None = None,
) -> int | None:
    """
    Return the model's architecture context length.

    Metadata is cached to avoid repeatedly calling Ollama's /api/show.
    Returns None when the context length cannot be determined.
    """

    if not isinstance(model_name, str) or not model_name.strip():
        raise ValueError("Model name cannot be empty.")

    model_name = model_name.strip()

    # Use both server URL and model name as the cache key.
    cache_key = (
        (base_url or OLLAMA_BASE_URL).rstrip("/"),
        model_name,
    )

    # 1. Check cache.
    with _MODEL_CONTEXT_CACHE_LOCK:
        cached = _MODEL_CONTEXT_CACHE.get(cache_key)

        if cached is not None:
            expires_at, context_length = cached

            if time.monotonic() < expires_at:
                return context_length

    # 2. Retrieve metadata.
    try:
        metadata = show_model(
            model_name,
            base_url=base_url,
        )

        architecture = metadata.get("architecture", {})
        context_length = None

        for key, value in architecture.items():
            if key.endswith(".context_length"):
                try:
                    candidate = int(value)
                except (TypeError, ValueError):
                    continue

                if candidate > 0:
                    context_length = candidate
                    break

        ttl = _MODEL_CONTEXT_CACHE_TTL

    except OllamaError:
        context_length = None
        ttl = _MODEL_CONTEXT_FAILURE_TTL

    # 3. Store result.
    with _MODEL_CONTEXT_CACHE_LOCK:
        _MODEL_CONTEXT_CACHE[cache_key] = (
            time.monotonic() + ttl,
            context_length,
        )

    return context_length

def get_model_registry() -> dict:
    """
    Return the complete installed-model registry.

    Each model is discovered first, then enriched with detailed metadata.
    If one model fails, the other models can still be returned.
    """

    models = list_models()
    registry = []

    for model in models:
        name = model.get("name")

        entry = {
            **model,
            "metadata": None,
            "metadata_error": None
        }

        if name:
            try:
                entry["metadata"] = show_model(name)
            except (OllamaError, ValueError) as exc:
                entry["metadata_error"] = str(exc)

        registry.append(entry)

    return {
        "provider": "ollama",
        "base_url": OLLAMA_BASE_URL,
        "model_count": len(registry),
        "models": registry
    }
