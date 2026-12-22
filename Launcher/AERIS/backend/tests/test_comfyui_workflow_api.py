"""Route registration tests for ComfyUI workflow and GPU handoff APIs."""
import unittest

class ComfyUIWorkflowRouteTests(unittest.TestCase):
    def test_workflow_and_gpu_routes_are_registered(self):
        from app.main import app
        paths = app.openapi()["paths"]
        self.assertIn("/api/tools/comfyui/generate", paths)
        self.assertIn("/api/tools/comfyui/gpu-status", paths)
        self.assertIn("/api/tools/comfyui/gpu/retry-release", paths)
        self.assertIn("/api/tools/comfyui/jobs", paths)
        self.assertIn("/api/tools/comfyui/image", paths)

if __name__ == "__main__":
    unittest.main()
