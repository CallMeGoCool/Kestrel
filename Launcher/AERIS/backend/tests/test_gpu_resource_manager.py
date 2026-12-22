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

if __name__ == "__main__":
    unittest.main()
