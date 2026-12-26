"""Unit tests for safe ComfyUI lifecycle management."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app.services.comfyui_manager import ComfyUIManager

class ComfyUIManagerTests(unittest.IsolatedAsyncioTestCase):
    async def test_external_instance_is_detected_but_not_claimed(self):
        manager = ComfyUIManager(base_url="http://127.0.0.1:8188")
        with patch.object(manager, "_probe", new=AsyncMock(return_value={
            "ready": True, "queue_running": 0, "queue_pending": 0,
        })):
            result = await manager.status()
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["owner"], "external")

    async def test_stop_refuses_to_terminate_external_instance(self):
        manager = ComfyUIManager()
        with patch.object(manager, "_state", return_value={"owner": "external", "pid": 123}):
            result = await manager.stop()
        self.assertEqual(result["status"], "not_stopped")

    async def test_start_requires_configured_existing_script(self):
        manager = ComfyUIManager(base_url="http://127.0.0.1:8189", launch_script="missing-launch-script.bat")
        with patch.object(manager, "_probe", new=AsyncMock(return_value={"ready": False, "error": "offline"})):
            with self.assertRaises(FileNotFoundError):
                await manager.start()

    async def test_stop_only_targets_aeris_owned_process(self):
        manager = ComfyUIManager()
        with patch.object(manager, "_state", return_value={"owner": "aeris", "pid": 321}), \
             patch("app.services.comfyui_manager.os.name", "posix"), \
             patch("app.services.comfyui_manager.os.kill") as kill, \
             patch.object(manager, "_save", return_value={}):
            result = await manager.stop()
        kill.assert_called_once_with(321, 15)
        self.assertEqual(result["status"], "stopped")

    async def test_enqueue_returns_before_runner_finishes_and_persists_job(self):
        manager = ComfyUIManager()
        stored = []
        gate = __import__("asyncio").Event()
        async def runner(workflow, timeout, job_id):
            await gate.wait()
            stored.append(job_id)
        with patch.object(manager, "_save_job") as save:
            job = await manager.enqueue_workflow({"1": {}}, 90, runner, metadata={"kind": "chat_image"})
            self.assertEqual(job["status"], "queued")
            self.assertEqual(job["metadata"]["kind"], "chat_image")
            self.assertIn(job["id"], manager._tasks)
            gate.set()
            await manager._tasks[job["id"]]
        self.assertEqual(stored, [job["id"]])
        self.assertNotIn(job["id"], manager._tasks)
        self.assertGreaterEqual(save.call_count, 1)

    def test_recover_marks_inflight_jobs_interrupted(self):
        manager = ComfyUIManager()
        jobs = [
            {"id": "a", "status": "queued"},
            {"id": "b", "status": "running"},
            {"id": "c", "status": "completed"},
        ]
        with patch("app.services.comfyui_manager.get_setting", return_value=jobs), \
             patch("app.services.comfyui_manager.set_setting") as save:
            changed = manager.recover_interrupted_jobs()
        self.assertEqual(changed, 2)
        self.assertEqual(jobs[0]["status"], "interrupted")
        self.assertEqual(jobs[1]["status"], "interrupted")
        self.assertEqual(jobs[2]["status"], "completed")
        save.assert_called_once()

    def test_update_job_preserves_operation_metadata(self):
        manager = ComfyUIManager()
        job = {"id": "job-1", "metadata": {"kind": "ai_edit"}, "status": "queued"}
        with patch.object(manager, "list_jobs", return_value=[job]), patch.object(manager, "_save_job") as save:
            updated = manager.update_job("job-1", phase="waiting_gpu", progress=2)
        self.assertEqual(updated["metadata"]["kind"], "ai_edit")
        self.assertEqual(updated["phase"], "waiting_gpu")
        save.assert_called_once_with(updated)


if __name__ == "__main__":
    unittest.main()
