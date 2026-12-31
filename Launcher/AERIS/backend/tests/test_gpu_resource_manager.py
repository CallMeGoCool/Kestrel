"""Tests for exclusive GPU ownership and safe handoff."""
import unittest
from unittest.mock import AsyncMock, patch

from app.services.gpu_resource_manager import GPUResourceManager, GPUResourceError

class GPUResourceManagerTests(unittest.IsolatedAsyncioTestCase):
    async def test_ollama_slot_sets_and_releases_ownership(self):
        manager = GPUResourceManager()
        async with manager.ollama_slot():
            self.assertEqual(manager.status()["owner"], "ollama")
        self.assertEqual(manager.status()["owner"], "idle")

    async def test_ollama_slot_times_out_when_another_gpu_owner_holds_the_lock(self):
        manager = GPUResourceManager()
        await manager._lock.acquire()
        manager._owner = "comfyui"
        try:
            with self.assertRaisesRegex(GPUResourceError, "could not acquire it"):
                async with manager.ollama_slot(timeout=0.01):
                    pass
        finally:
            manager._owner = "idle"
            manager._lock.release()
        self.assertEqual(manager.status()["waiting_ollama"], 0)

    async def test_idle_release_hard_unloads_models_after_idle_threshold(self):
        manager = GPUResourceManager()
        manager._last_ollama_activity = (
            __import__("asyncio").get_running_loop().time() - 120
        )
        unload = AsyncMock()
        with patch.object(manager, "_unload_ollama", new=unload):
            released = await manager.release_ollama_models_if_idle(60)

        self.assertTrue(released)
        unload.assert_awaited_once()
        self.assertEqual(manager.status()["owner"], "idle")

    async def test_idle_release_does_not_unload_a_recently_used_model(self):
        manager = GPUResourceManager()
        manager._last_ollama_activity = __import__("asyncio").get_running_loop().time()
        unload = AsyncMock()
        with patch.object(manager, "_unload_ollama", new=unload):
            released = await manager.release_ollama_models_if_idle(60)

        self.assertFalse(released)
        unload.assert_not_awaited()

    async def test_idle_release_does_not_interrupt_an_active_gpu_owner(self):
        manager = GPUResourceManager()
        manager._last_ollama_activity = (
            __import__("asyncio").get_running_loop().time() - 120
        )
        await manager._lock.acquire()
        try:
            released = await manager.release_ollama_models_if_idle(60)
            self.assertFalse(released)
        finally:
            manager._lock.release()

    async def test_comfyui_slot_unloads_ollama_and_releases_comfyui_models(self):
        manager = GPUResourceManager()
        release = AsyncMock()
        with patch.object(manager, "_unload_ollama", new=AsyncMock()):
            async with manager.comfyui_slot(release):
                self.assertEqual(manager.status()["owner"], "comfyui")
        release.assert_awaited_once()
        self.assertEqual(manager.status()["owner"], "idle")

    async def test_failed_comfyui_release_blocks_future_ollama_work(self):
        manager = GPUResourceManager()
        release = AsyncMock(side_effect=RuntimeError("release failed"))
        with patch.object(manager, "_unload_ollama", new=AsyncMock()):
            with self.assertRaises(GPUResourceError):
                async with manager.comfyui_slot(release):
                    pass
        self.assertEqual(manager.status()["owner"], "comfyui_release_error")
        self.assertFalse(manager._lock.locked())
        with self.assertRaises(GPUResourceError):
            async with manager.ollama_slot():
                pass

    async def test_release_retry_clears_blocked_gpu_state(self):
        manager = GPUResourceManager()
        manager._owner = "comfyui_release_error"
        release = AsyncMock()
        result = await manager.retry_comfyui_release(release)
        release.assert_awaited_once()
        self.assertEqual(result["owner"], "idle")

    async def test_startup_releases_idle_comfyui_models_before_allowing_ollama(self):
        manager = GPUResourceManager()
        release = AsyncMock()
        status = AsyncMock(return_value={"status": "ready", "queue_running": 0, "queue_pending": 0})
        result = await manager.recover_startup(status, release)
        release.assert_awaited_once()
        self.assertEqual(result["owner"], "idle")

    async def test_startup_blocks_ollama_when_comfyui_queue_is_active(self):
        manager = GPUResourceManager()
        release = AsyncMock()
        status = AsyncMock(return_value={"status": "busy", "queue_running": 1, "queue_pending": 0})
        result = await manager.recover_startup(status, release)
        release.assert_not_awaited()
        self.assertEqual(result["owner"], "comfyui_release_error")
        with self.assertRaises(GPUResourceError):
            async with manager.ollama_slot():
                pass

    async def test_comfyui_slot_times_out_and_clears_waiter_count(self):
        manager = GPUResourceManager()
        await manager._lock.acquire()
        manager._owner = "ollama"
        release = AsyncMock()
        try:
            with self.assertRaisesRegex(GPUResourceError, "could not acquire the GPU"):
                async with manager.comfyui_slot(release, timeout=0.01):
                    pass
            self.assertEqual(manager.status()["waiting_comfyui"], 0)
            release.assert_not_awaited()
        finally:
            manager._lock.release()


    async def test_comfyui_slot_refuses_new_work_after_unconfirmed_release(self):
        manager = GPUResourceManager()
        manager._owner = "comfyui_release_error"
        release = AsyncMock()
        with self.assertRaisesRegex(GPUResourceError, "Retry the GPU release"):
            async with manager.comfyui_slot(release, timeout=0.1):
                pass
        release.assert_not_awaited()
        self.assertFalse(manager._lock.locked())


if __name__ == "__main__":
    unittest.main()
