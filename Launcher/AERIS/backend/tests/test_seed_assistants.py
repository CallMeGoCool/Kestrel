"""Regression tests for reserved AERIS assistant profiles."""
import tempfile
import unittest
from pathlib import Path

from app.chat.profiles import list_profiles, update_profile
from app.chat.seed_assistants import seed_starter_assistants
from app.database import initialize_database, set_setting


class StarterAssistantSeedTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "aeris.sqlite3"
        initialize_database(self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_universal_chat_is_restored_even_when_starter_seed_flag_is_set(self):
        # Simulate a workspace upgraded from a version whose one-time seed
        # completed before Universal Chat was included in the reserved set.
        set_setting("aeris.starter_assistants_seeded", True, path=self.db_path)

        seed_starter_assistants(path=self.db_path)

        profiles = list_profiles(path=self.db_path)
        names = [item["name"] for item in profiles]
        self.assertIn("Default", names)
        self.assertIn("Universal Chat", names)

        default = next(item for item in profiles if item["name"] == "Default")
        universal = next(item for item in profiles if item["name"] == "Universal Chat")
        self.assertTrue(default["is_default"])
        self.assertFalse(universal["is_default"])
        self.assertTrue(default["settings"]["preserve_model_system_prompt"])

    def test_reseeding_does_not_duplicate_or_overwrite_universal_chat(self):
        seed_starter_assistants(path=self.db_path)
        profiles = list_profiles(path=self.db_path)
        universal = next(item for item in profiles if item["name"] == "Universal Chat")

        custom_prompt = "A user-customised Universal Chat prompt."
        update_profile(
            universal["id"],
            {"system_prompt": custom_prompt},
            path=self.db_path,
        )

        seed_starter_assistants(path=self.db_path)

        profiles = list_profiles(path=self.db_path)
        universal_profiles = [item for item in profiles if item["name"] == "Universal Chat"]
        self.assertEqual(len(universal_profiles), 1)
        self.assertEqual(universal_profiles[0]["system_prompt"], custom_prompt)


if __name__ == "__main__":
    unittest.main()
