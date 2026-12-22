"""Route registration and safety tests for ComfyUI workflow and GPU APIs."""
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

class ComfyUIWorkflowRouteTests(unittest.TestCase):
    def test_workflow_and_gpu_routes_are_registered(self):
        from app.main import app
        paths = app.openapi()["paths"]
        self.assertIn("/api/tools/comfyui/generate", paths)
        self.assertIn("/api/tools/comfyui/gpu-status", paths)
        self.assertIn("/api/tools/comfyui/gpu/retry-release", paths)
        self.assertIn("/api/tools/comfyui/jobs", paths)
        self.assertIn("/api/tools/comfyui/image", paths)

    def test_stop_is_rejected_while_gpu_is_owned_by_comfyui(self):
        import asyncio
        from app.api import comfyui
        with patch.object(comfyui.gpu_resources, "status", return_value={"owner": "comfyui"}), \
             patch.object(comfyui.manager, "status", new=AsyncMock(return_value={"status": "busy", "queue_running": 1})):
            with self.assertRaises(HTTPException) as error:
                asyncio.run(comfyui.stop_comfyui())
        self.assertEqual(error.exception.status_code, 409)

if __name__ == "__main__":
    unittest.main()
