"""Safe lifecycle and readiness management for a local ComfyUI instance.

AERIS never terminates a ComfyUI process it did not launch itself.
The manager deliberately separates process launch from API readiness.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

from app.database import get_setting, set_setting

STATE_KEY = "aeris.comfyui.lifecycle"
DEFAULT_URL = "http://127.0.0.1:8188"

class ComfyUIManager:
    def __init__(self, base_url: str | None = None, launch_script: str | None = None):
        self.base_url = (base_url or os.getenv("COMFYUI_BASE_URL", DEFAULT_URL)).rstrip("/")
        configured = launch_script or os.getenv("COMFYUI_LAUNCH_SCRIPT", "")
        self.launch_script = Path(configured).expanduser() if configured else None
        self._lock = asyncio.Lock()
        self._tasks: dict[str, asyncio.Task] = {}

    def _state(self) -> dict[str, Any]:
        value = get_setting(STATE_KEY, {})
        return value if isinstance(value, dict) else {}

    def _save(self, **changes: Any) -> dict[str, Any]:
        state = {**self._state(), **changes}
        set_setting(STATE_KEY, state)
        return state

    async def _probe(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                stats, queue = await asyncio.gather(
                    client.get(f"{self.base_url}/system_stats"),
                    client.get(f"{self.base_url}/queue"),
                )
            if stats.status_code != 200 or queue.status_code != 200:
                return {"ready": False, "error": f"ComfyUI returned HTTP {stats.status_code}/{queue.status_code}."}
            stats_data, queue_data = stats.json(), queue.json()
            if not isinstance(stats_data, dict) or not isinstance(queue_data, dict):
                return {"ready": False, "error": "ComfyUI returned an unexpected status payload."}
            running = queue_data.get("queue_running", [])
            pending = queue_data.get("queue_pending", [])
            return {
                "ready": True,
                "queue_running": len(running) if isinstance(running, list) else 0,
                "queue_pending": len(pending) if isinstance(pending, list) else 0,
                "system": stats_data,
            }
        except (httpx.HTTPError, ValueError) as exc:
            return {"ready": False, "error": str(exc)}

    @staticmethod
    def _pid_is_alive(pid: Any) -> bool:
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    async def status(self) -> dict[str, Any]:
        probe = await self._probe()
        state = self._state()
        if probe["ready"]:
            # A persisted owner flag alone is not enough: the launched process
            # may have exited while a user-started instance took its place.
            owner = "aeris" if state.get("owner") == "aeris" and self._pid_is_alive(state.get("pid")) else "external"
            status = "busy" if probe.get("queue_running", 0) else "ready"
            self._save(owner=owner, status=status, last_seen=time.time())
            return {"status": status, "owner": owner, "base_url": self.base_url,
                    "pid": state.get("pid") if owner == "aeris" else None, **probe}
        return {"status": "not_running", "owner": state.get("owner"),
                "base_url": self.base_url, "pid": state.get("pid"), **probe}

    async def start(self, readiness_timeout: float = 45.0) -> dict[str, Any]:
        async with self._lock:
            current = await self.status()
            if current["status"] in {"ready", "busy"}:
                return current
            previous = self._state()
            if previous.get("owner") == "aeris" and self._pid_is_alive(previous.get("pid")):
                deadline = time.monotonic() + readiness_timeout
                while time.monotonic() < deadline:
                    probe = await self._probe()
                    if probe["ready"]:
                        self._save(status="ready", owner="aeris", error=None)
                        return {"status": "ready", "owner": "aeris", "base_url": self.base_url,
                                "pid": previous.get("pid"), **probe}
                    await asyncio.sleep(1)
                raise TimeoutError("The previously launched ComfyUI process is still running, but its API is not ready.")
            if self.launch_script is None:
                raise RuntimeError("Set COMFYUI_LAUNCH_SCRIPT to the ComfyUI launch script before starting it from AERIS.")
            script = self.launch_script.resolve()
            if not script.is_file():
                raise FileNotFoundError(f"ComfyUI launch script not found: {script}")
            self._save(status="starting", owner="aeris", launch_started_at=time.time(), error=None)
            try:
                if os.name == "nt":
                    process = await asyncio.to_thread(
                        subprocess.Popen, ["cmd.exe", "/c", str(script)],
                        cwd=str(script.parent), stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS,
                    )
                else:
                    process = await asyncio.to_thread(
                        subprocess.Popen, [str(script)], cwd=str(script.parent),
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, start_new_session=True,
                    )
                self._save(pid=process.pid, owner="aeris", status="starting")
            except Exception as exc:
                self._save(status="error", error=str(exc))
                raise
            deadline = time.monotonic() + readiness_timeout
            while time.monotonic() < deadline:
                probe = await self._probe()
                if probe["ready"]:
                    self._save(status="ready", owner="aeris", pid=process.pid, error=None)
                    return {"status": "ready", "owner": "aeris", "base_url": self.base_url,
                            "pid": process.pid, **probe}
                await asyncio.sleep(1)
            self._save(status="error", error="ComfyUI process launched, but its API did not become ready before the timeout.")
            raise TimeoutError("ComfyUI process launched, but its API did not become ready before the timeout.")

    async def stop(self) -> dict[str, Any]:
        async with self._lock:
            state = self._state()
            if state.get("owner") != "aeris" or not isinstance(state.get("pid"), int):
                return {"status": "not_stopped", "reason": "AERIS does not own this ComfyUI process."}
            pid = state["pid"]
            try:
                if os.name == "nt":
                    result = await asyncio.to_thread(
                        subprocess.run, ["taskkill", "/PID", str(pid), "/T", "/F"],
                        capture_output=True, text=True, timeout=10,
                    )
                    if result.returncode not in (0, 128):
                        raise RuntimeError(result.stderr.strip() or "Could not stop AERIS-owned ComfyUI process.")
                else:
                    os.kill(pid, 15)
            except ProcessLookupError:
                pass
            self._save(status="not_running", owner=None, pid=None)
            return {"status": "stopped", "owner": "aeris", "pid": pid}

    async def _cancel_prompt(self, prompt_id: str) -> None:
        """Best-effort cancellation before GPU models are released."""
        async with httpx.AsyncClient(timeout=8.0) as client:
            try:
                await client.post(f"{self.base_url}/interrupt")
            except httpx.HTTPError:
                pass
            try:
                await client.post(f"{self.base_url}/queue", json={"delete": [prompt_id]})
            except httpx.HTTPError:
                pass

    def list_jobs(self) -> list[dict[str, Any]]:
        jobs = get_setting("aeris.comfyui.jobs", [])
        return jobs if isinstance(jobs, list) else []

    def _save_job(self, job: dict[str, Any]) -> None:
        jobs = self.list_jobs()
        jobs = [item for item in jobs if item.get("id") != job.get("id")]
        jobs.insert(0, job)
        set_setting("aeris.comfyui.jobs", jobs[:50])

    def update_job(self, job_id: str, **changes: Any) -> dict[str, Any] | None:
        """Update one persisted job record without losing its metadata."""
        job = next((item for item in self.list_jobs() if item.get("id") == job_id), None)
        if job is None:
            return None
        job.update(changes, updated_at=time.time())
        self._save_job(job)
        return job

    def remove_archived_image_reference(self, image_id: str) -> None:
        """Remove a deleted local asset from persisted job output metadata."""
        for job in self.list_jobs():
            outputs = job.get("outputs", [])
            if any(output.get("aeris_image_id") == image_id for output in outputs):
                self.update_job(
                    job["id"],
                    outputs=[output for output in outputs if output.get("aeris_image_id") != image_id],
                )

    async def enqueue_workflow(self, workflow: dict[str, Any], timeout: int, runner, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        """Persist a job immediately and execute it independently of the HTTP request."""
        job_id = str(uuid.uuid4())
        job = {"id": job_id, "status": "queued", "phase": "queued", "created_at": time.time(),
               "updated_at": time.time(), "prompt_id": None, "outputs": [], "error": None,
               "metadata": metadata or {}, "progress": 0}
        self._save_job(job)
        async def work():
            try:
                await runner(workflow, timeout, job_id)
            except asyncio.CancelledError:
                changes = {"status": "interrupted", "phase": "interrupted",
                           "error": "AERIS stopped while this job was active.", "finished_at": time.time()}
                if self.update_job(job_id, **changes) is None:
                    job.update(changes, updated_at=time.time())
                    self._save_job(job)
                raise
            except Exception as exc:
                changes = {"status": "failed", "phase": "failed", "error": str(exc), "finished_at": time.time()}
                if self.update_job(job_id, **changes) is None:
                    job.update(changes, updated_at=time.time())
                    self._save_job(job)
            finally:
                self._tasks.pop(job_id, None)
        task = asyncio.create_task(work(), name=f"aeris-comfyui-{job_id}")
        self._tasks[job_id] = task
        return job

    def recover_interrupted_jobs(self) -> int:
        """Mark in-flight records interrupted after a backend restart."""
        jobs = self.list_jobs()
        changed = 0
        for job in jobs:
            if job.get("status") in {"submitting", "queued", "running"}:
                job.update(status="interrupted", phase="interrupted", error="Backend restarted before this job completed. Submit it again if needed.", finished_at=time.time(), updated_at=time.time())
                changed += 1
        if changed:
            set_setting("aeris.comfyui.jobs", jobs[:50])
        return changed

    async def _archive_output(self, client: httpx.AsyncClient, output: dict[str, Any], category: str) -> dict[str, Any]:
        """Copy a ComfyUI image into AERIS-managed storage without breaking the source reference."""
        if output.get("aeris_image_id") or output.get("aeris_archive_attempted"):
            return output
        try:
            response = await client.get(
                f"{self.base_url}/view",
                params={
                    "filename": output.get("filename", ""),
                    "subfolder": output.get("subfolder", ""),
                    "type": output.get("type", "output"),
                },
            )
            response.raise_for_status()
            content_type = response.headers.get("content-type", "image/png").split(";", 1)[0].lower()
            extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(content_type)
            if not extension or not response.content or len(response.content) > 30 * 1024 * 1024:
                return {**output, "aeris_archive_attempted": True}
            image_id = str(uuid.uuid4())
            root = Path(__file__).resolve().parents[3] / "data" / "images" / category
            root.mkdir(parents=True, exist_ok=True)
            (root / f"{image_id}.{extension}").write_bytes(response.content)
            return {
                **output,
                "aeris_image_id": image_id,
                "aeris_filename": f"{image_id}.{extension}",
                "aeris_category": category,
                "aeris_url": f"/api/tools/comfyui/images/{image_id}",
            }
        except Exception:
            # A ComfyUI result must remain usable even if local archiving fails.
            return {**output, "aeris_archive_attempted": True}

    async def archive_recent_jobs(self, limit: int = 12) -> list[dict[str, Any]]:
        """Backfill local copies for recent completed jobs created before archiving was enabled."""
        jobs = self.list_jobs()
        candidates = [
            job for job in jobs[:max(1, min(limit, 30))]
            if job.get("status") == "completed" and job.get("outputs")
            and any(not output.get("aeris_image_id") and not output.get("aeris_archive_attempted") for output in job.get("outputs", []))
        ]
        if not candidates:
            return jobs
        current = await self.status()
        if current.get("status") not in {"ready", "busy"}:
            return jobs
        async with httpx.AsyncClient(timeout=8.0) as client:
            for job in candidates:
                category = "ai-edits" if (job.get("metadata") or {}).get("kind") == "ai_edit" else "generated"
                outputs = [
                    await self._archive_output(client, output, category)
                    for output in job.get("outputs", [])
                ]
                self.update_job(job["id"], outputs=outputs)
        return self.list_jobs()

    async def run_workflow(
        self, workflow: dict[str, Any], timeout: int = 600, job_id: str | None = None
    ) -> dict[str, Any]:
        """Submit a ComfyUI API-format workflow and persist its job state."""
        current = await self.status()
        if current["status"] not in {"ready", "busy"}:
            await self.start()

        job_id = job_id or str(uuid.uuid4())
        existing = next((item for item in self.list_jobs() if item.get("id") == job_id), {})
        job: dict[str, Any] = {
            **existing,
            "id": job_id, "status": "submitting", "phase": "submitting",
            "started_at": existing.get("started_at", time.time()),
            "created_at": existing.get("created_at", time.time()), "updated_at": time.time(),
            "prompt_id": None, "outputs": [], "error": None, "progress": 5,
        }
        self._save_job(job)
        prompt_id = None
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                submitted = await client.post(
                    f"{self.base_url}/prompt", json={"prompt": workflow}
                )
                submitted.raise_for_status()
                submission = submitted.json()
                prompt_id = submission.get("prompt_id")
                if not isinstance(prompt_id, str) or not prompt_id:
                    raise RuntimeError(
                        "ComfyUI did not return a prompt_id: "
                        + str(submission.get("error") or submission.get("node_errors") or "unknown error")
                    )
                job.update(status="queued", phase="comfyui_queue", prompt_id=prompt_id, progress=10, updated_at=time.time())
                self._save_job(job)
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    history_response = await client.get(f"{self.base_url}/history/{prompt_id}")
                    history_response.raise_for_status()
                    history = history_response.json()
                    record = history.get(prompt_id) if isinstance(history, dict) else None
                    if isinstance(record, dict) and "outputs" in record:
                        outputs = []
                        for node_id, node_output in record.get("outputs", {}).items():
                            images = node_output.get("images", []) if isinstance(node_output, dict) else []
                            for image in images:
                                if isinstance(image, dict) and image.get("filename"):
                                    outputs.append({
                                        "node_id": str(node_id),
                                        "filename": image.get("filename"),
                                        "subfolder": image.get("subfolder", ""),
                                        "type": image.get("type", "output"),
                                    })
                        # Preserve an AERIS-owned copy independently of ComfyUI's
                        # output/temp folders. PreviewImage outputs are supported too.
                        category = "ai-edits" if (job.get("metadata") or {}).get("kind") == "ai_edit" else "generated"
                        archived_outputs = []
                        for output in outputs:
                            archived_outputs.append(await self._archive_output(client, output, category))
                        job.update(status="completed", phase="completed", progress=100, outputs=archived_outputs, finished_at=time.time(), duration_seconds=round(time.time() - job.get("started_at", job.get("created_at", time.time())), 2), updated_at=time.time())
                        self._save_job(job)
                        return job
                    queue_response = await client.get(f"{self.base_url}/queue")
                    queue_response.raise_for_status()
                    queue = queue_response.json()
                    running = queue.get("queue_running", []) if isinstance(queue, dict) else []
                    is_running = any(
                        isinstance(item, (list, tuple)) and len(item) > 1 and item[1] == prompt_id
                        for item in running
                    )
                    job.update(status="running" if is_running else "queued", phase="sampling" if is_running else "comfyui_queue", progress=max(job.get("progress", 10), 20 if is_running else 10), updated_at=time.time())
                    self._save_job(job)
                    await asyncio.sleep(1)
            raise TimeoutError(f"ComfyUI job {prompt_id} did not finish within {timeout} seconds.")
        except Exception as exc:
            if prompt_id:
                await self._cancel_prompt(prompt_id)
            job.update(status="failed", phase="failed", error=str(exc), finished_at=time.time(), updated_at=time.time())
            self._save_job(job)
            raise

    async def release_models(self) -> None:
        """Ask ComfyUI to release loaded models/VRAM after its queue drains."""
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(f"{self.base_url}/free", json={"unload_models": True, "free_memory": True})
            response.raise_for_status()

manager = ComfyUIManager()
