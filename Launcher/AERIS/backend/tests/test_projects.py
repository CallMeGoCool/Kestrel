import tempfile
import unittest
from pathlib import Path

from app.database import initialize_database
from app.chat.conversations import create_conversation, get_conversation
from app.projects import create_project, delete_project, get_project, list_projects, set_conversation_project, update_project
from app.project_summaries import clear_project_summaries, get_project_summaries, save_project_summary
from app.chat.context_manager import build_context_messages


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

    def test_project_summary_layers_persist_and_clear(self):
        project = create_project("Summary test", path=self.db)
        save_project_summary(project["id"], "quick", "Current project notes", {"source_fingerprint": "abc"}, path=self.db)
        save_project_summary(project["id"], "deep", "Long-term project context", path=self.db)
        summaries = {item["layer"]: item for item in get_project_summaries(project["id"], path=self.db)}
        self.assertEqual(summaries["quick"]["content"], "Current project notes")
        self.assertEqual(summaries["deep"]["content"], "Long-term project context")
        clear_project_summaries(project["id"], path=self.db)
        self.assertEqual(get_project_summaries(project["id"], path=self.db), [])

    def test_project_summaries_are_injected_as_bounded_context(self):
        messages = build_context_messages(
            history=[{"role": "user", "content": "What should we do next?"}],
            context_length=4096,
            project_summaries=[
                {"layer": "quick", "content": "Current project goal: ship the prototype."},
                {"layer": "deep", "content": "Long-term context: keep the architecture modular."},
            ],
        )
        system_text = "\n".join(item["content"] for item in messages if item["role"] == "system")
        self.assertIn("Current project goal", system_text)
        self.assertIn("Long-term context", system_text)

    def test_empty_project_name_is_rejected(self):
        with self.assertRaises(ValueError):
            create_project("   ", path=self.db)


if __name__ == "__main__":
    unittest.main()
