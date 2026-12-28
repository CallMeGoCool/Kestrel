"""Route registration smoke tests for newly added workspace APIs."""
import unittest

class WorkspaceRouteTests(unittest.TestCase):
    def test_preferences_and_comfyui_routes_are_registered(self):
        from app.main import app
        paths = app.openapi()["paths"]
        self.assertIn("/api/conversations/{conversation_id}/pin", paths)
        self.assertIn("patch", paths["/api/conversations/{conversation_id}/pin"])
        self.assertIn("/api/preferences", paths)
        self.assertIn("get", paths["/api/preferences"])
        self.assertIn("patch", paths["/api/preferences"])
        self.assertIn("/api/tools/comfyui/status", paths)
        self.assertIn("/api/tools/comfyui/start", paths)
        self.assertIn("/api/tools/comfyui/stop", paths)

if __name__ == "__main__":
    unittest.main()
