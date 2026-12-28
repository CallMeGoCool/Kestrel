import tempfile
import unittest
from pathlib import Path

from app.database import initialize_database
from app.chat.conversations import create_conversation, get_conversation
from app.projects import create_project, delete_project, get_project, list_projects, set_conversation_project, update_project


class ProjectLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "aeris.sqlite3"
        initialize_database(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_project_crud_and_conversation_membership(self):
        project = create_project("Research", "Shared research workspace", path=self.db)
        conversation = create_conversation(path=self.db)
        updated = set_conversation_project(conversation["id"], project["id"], path=self.db)
        self.assertEqual(updated["project_id"], project["id"])
        self.assertEqual(get_project(project["id"], path=self.db)["conversation_count"], 1)
        renamed = update_project(project["id"], name="Research 2", update_name=True, path=self.db)
        self.assertEqual(renamed["name"], "Research 2")
        self.assertEqual(list_projects(path=self.db)[0]["id"], project["id"])

    def test_project_delete_preserves_conversation_as_ungrouped(self):
        project = create_project("Temporary", path=self.db)
        conversation = create_conversation(project_id=project["id"], path=self.db)
        self.assertTrue(delete_project(project["id"], path=self.db))
        self.assertIsNone(get_project(project["id"], path=self.db))
        self.assertIsNone(get_conversation(conversation["id"], path=self.db)["project_id"])

    def test_empty_project_name_is_rejected(self):
        with self.assertRaises(ValueError):
            create_project("   ", path=self.db)


if __name__ == "__main__":
    unittest.main()
