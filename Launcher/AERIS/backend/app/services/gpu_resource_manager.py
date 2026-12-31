"""Exclusive GPU handoff between Ollama and ComfyUI.

All AERIS-managed Ollama requests enter the Ollama slot. Image workflows
enter the ComfyUI slot, unload Ollama models, and must release ComfyUI
models before Ollama is allowed to resume.
"""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Awaitable, Callable

import httpx

class GPUResourceError(RuntimeError):
    pass

class GPUResourceManager:
    def __init__(self):
        self.ollama_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
        self._lock = asyncio.Lock()
        self._owner = "idle"
        self._last_error: str | None = None
        self._owner_since: float | None = None
        self._waiting_ollama = 0
        self._waiting_comfyui = 0
        self._last_ollama_activity: float | None = None

    def _set_owner(self, owner: str, error: str | None = None) -> None:
        if owner != self._owner:
            self._owner_since = asyncio.get_running_loop().time()
        self._owner = owner
        self._last_error = error

    def status(self) -> dict[str, Any]:
        return {
            "owner": self._owner,
            "last_error": self._last_error,
            "owner_since": self._owner_since,
            "waiting_ollama": self._waiting_ollama,
            "waiting_comfyui": self._waiting_comfyui,
            "exclusive": self._owner in {"ollama", "comfyui", "comfyui_release_error"},
        }

    async def _unload_ollama(self, timeout: float = 30.0) -> None:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.ollama_url}/api/ps")
                response.raise_for_status()
                running = response.json().get("models", [])
                for item in running:
                    name = item.get("name") or item.get("model")
                    if not name:
                        continue
                    unload = await client.post(
                        f"{self.ollama_url}/api/generate",
                        json={"model": name, "prompt": "", "stream": False, "keep_alive": 0},
                    )
                    unload.raise_for_status()
                deadline = asyncio.get_running_loop().time() + timeout
                while True:
                    check = await client.get(f"{self.ollama_url}/api/ps")
                    check.raise_for_status()
                    remaining = check.json().get("models", [])
                    if not remaining:
                        return
                    if asyncio.get_running_loop().time() >= deadline:
                        raise GPUResourceError("Ollama models did not unload before the GPU handoff timeout.")
                    await asyncio.sleep(0.5)
        except GPUResourceError:
            raise
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            if os.getenv("AERIS_ALLOW_UNREACHABLE_OLLAMA_FOR_GPU_HANDOFF", "").lower() == "true":
                return
            raise GPUResourceError(
                "AERIS could not verify that Ollama released its GPU models; ComfyUI generation was blocked for safety."
            ) from exc

    @asynccontextmanager
    async def ollama_slot(self, timeout: float | None = None) -> AsyncIterator[None]:
        """Acquire the shared GPU slot, optionally failing instead of waiting forever."""
        self._waiting_ollama += 1
        try:
            if timeout is None:
                await self._lock.acquire()
            else:
                await asyncio.wait_for(self._lock.acquire(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            raise GPUResourceError(
                f"The GPU is currently occupied by {self._owner}; Ollama could not acquire it within {timeout:g} seconds."
            ) from exc
        finally:
            self._waiting_ollama = max(0, self._waiting_ollama - 1)

        try:
            if self._owner == "comfyui_release_error":
                raise GPUResourceError(
                    "ComfyUI model release could not be confirmed. Retry the ComfyUI release before using Ollama."
                )
            self._set_owner("ollama")
            try:
                yield
            finally:
                self._last_ollama_activity = asyncio.get_running_loop().time()
                self._set_owner("idle")
        finally:
            self._lock.release()

    async def release_ollama_models_if_idle(self, idle_seconds: float = 60.0) -> bool:
        """Hard-unload Ollama model runners after AERIS has been idle."""
        if idle_seconds < 0 or self._last_ollama_activity is None or self._lock.locked():
            return False

        await self._lock.acquire()
        try:
            now = asyncio.get_running_loop().time()
            if (
                self._owner != "idle"
                or self._last_ollama_activity is None
                or now - self._last_ollama_activity < idle_seconds
            ):
                return False

            self._set_owner("ollama")
            try:
                await self._unload_ollama()
            except GPUResourceError as exc:
                # Avoid hammering an unavailable Ollama server on every worker poll.
                self._last_ollama_activity = asyncio.get_running_loop().time()
                self._set_owner("idle", str(exc))
                return False

            self._last_ollama_activity = asyncio.get_running_loop().time()
            self._set_owner("idle")
            return True
        finally:
            self._lock.release()

    @asynccontextmanager
    async def comfyui_slot(
        self, release_models: Callable[[], Awaitable[None]], timeout: float | None = None
    ) -> AsyncIterator[None]:
        self._waiting_comfyui += 1
        try:
            if timeout is None:
                await self._lock.acquire()
            else:
                await asyncio.wait_for(self._lock.acquire(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            raise GPUResourceError(
                f"ComfyUI could not acquire the GPU within {timeout:g} seconds; current owner: {self._owner}."
            ) from exc
        finally:
            self._waiting_comfyui = max(0, self._waiting_comfyui - 1)
        try:
            if self._owner == "comfyui_release_error":
                raise GPUResourceError(
                    "ComfyUI model release could not be confirmed. Retry the GPU release before starting another image job."
                )
            self._set_owner("comfyui")
            try:
                await self._unload_ollama()
                yield
            finally:
                try:
                    await release_models()
                except Exception as exc:
                    self._set_owner("comfyui_release_error", str(exc))
                    raise GPUResourceError(
                        "ComfyUI finished, but its model/VRAM release could not be confirmed. Ollama remains blocked."
                    ) from exc
                else:
                    self._set_owner("idle")
        finally:
            self._lock.release()

    async def recover_startup(
        self,
        get_comfyui_status: Callable[[], Awaitable[dict[str, Any]]],
        release_models: Callable[[], Awaitable[None]],
    ) -> dict[str, Any]:
        """Reconcile persisted external GPU processes before serving Ollama."""
        async with self._lock:
            self._set_owner("comfyui")
            try:
                status = await get_comfyui_status()
                if status.get("status") not in {"ready", "busy"}:
                    self._set_owner("idle")
                    return self.status()
                if status.get("queue_running", 0) or status.get("queue_pending", 0):
                    self._set_owner("comfyui_release_error")
                    self._last_error = (
                        "ComfyUI had queued/running work when AERIS started. "
                        "Wait for its queue to drain, then retry GPU release."
                    )
                    return self.status()
                await release_models()
            except Exception as exc:
                self._set_owner("comfyui_release_error", f"Startup GPU reconciliation failed: {exc}")
                return self.status()
            self._set_owner("idle")
            return self.status()

    async def retry_comfyui_release(
        self, release_models: Callable[[], Awaitable[None]]
    ) -> dict[str, Any]:
        async with self._lock:
            if self._owner != "comfyui_release_error":
                return self.status()
            await release_models()
            self._set_owner("idle")
            return self.status()

gpu_resources = GPUResourceManager()
