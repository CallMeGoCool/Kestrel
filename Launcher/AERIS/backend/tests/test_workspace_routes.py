"""Route registration smoke tests for newly added workspace APIs."""
import unittest

class WorkspaceRouteTests(unittest.TestCase):
    def test_preferences_and_comfyui_routes_are_registered(self):
        from app.main import app
        paths = app.openapi()["paths"]
        self.assertIn("/api/conversations/{conversation_id}/pin", paths)
        self.assertIn("/api/projects", paths)
        self.assertIn("get", paths["/api/projects"])
        self.assertIn("post", paths["/api/projects"])
        self.assertIn("/api/projects/{project_id}", paths)
        self.assertIn("patch", paths["/api/projects/{project_id}"])
        self.assertIn("delete", paths["/api/projects/{project_id}"])
        self.assertIn("/api/projects/{project_id}/summary", paths)
        self.assertIn("get", paths["/api/projects/{project_id}/summary"])
        self.assertIn("patch", paths["/api/conversations/{conversation_id}/pin"])
        self.assertIn("/api/preferences", paths)
        self.assertIn("get", paths["/api/preferences"])
        self.assertIn("patch", paths["/api/preferences"])
        self.assertIn("/api/capabilities", paths)
        self.assertIn("get", paths["/api/capabilities"])
        self.assertIn("/api/capabilities/{capability_id}/activation", paths)
        self.assertIn("put", paths["/api/capabilities/{capability_id}/activation"])
        self.assertIn("/api/files/{conversation_id}/generated", paths)
        self.assertIn("get", paths["/api/files/{conversation_id}/generated"])
        self.assertIn("post", paths["/api/files/{conversation_id}/generated"])
        self.assertIn("/api/files/{conversation_id}/generated/blueprint", paths)
        self.assertIn("post", paths["/api/files/{conversation_id}/generated/blueprint"])
        self.assertIn("/api/files/{conversation_id}/generated/{file_id}/download", paths)
        self.assertIn("get", paths["/api/files/{conversation_id}/generated/{file_id}/download"])
        self.assertIn("/api/tools/comfyui/status", paths)
        self.assertIn("/api/tools/comfyui/start", paths)
        self.assertIn("/api/tools/comfyui/stop", paths)

if __name__ == "__main__":
    unittest.main()
