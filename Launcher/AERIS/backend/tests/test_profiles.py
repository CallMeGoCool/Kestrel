
import unittest
import sqlite3

from pathlib import Path
from tempfile import TemporaryDirectory

from app.database import initialize_database
from app.chat.profiles import (
    create_profile,
    list_profiles,
    get_profile,
    update_profile,
    set_default_profile,
    get_default_profile,
    delete_profile,
)


class ProfileTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_aeris.sqlite3"
        initialize_database(self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_create_and_get_profile(self):
        profile = create_profile(
            name="Ananya",
            description="Friendly assistant",
            system_prompt="Be helpful.",
            settings={"temperature": 0.8},
            path=self.db_path,
        )

        self.assertEqual(profile["name"], "Ananya")
        self.assertEqual(profile["description"], "Friendly assistant")
        self.assertEqual(profile["settings"]["temperature"], 0.8)

        fetched = get_profile(profile["id"], self.db_path)
        self.assertEqual(fetched["id"], profile["id"])

    def test_list_profiles(self):
        create_profile("Ananya", path=self.db_path)
        create_profile("Research Assistant", path=self.db_path)

        profiles = list_profiles(self.db_path)

        self.assertEqual(len(profiles), 2)

    def test_update_profile(self):
        profile = create_profile("Ananya", path=self.db_path)

        updated = update_profile(
            profile["id"],
            {
                "name": "Ananya AI",
                "description": "Personal assistant",
            },
            self.db_path,
        )

        self.assertEqual(updated["name"], "Ananya AI")
        self.assertEqual(updated["description"], "Personal assistant")

    def test_default_profile(self):
        create_profile("Ananya", is_default=True, path=self.db_path)

        second = create_profile(
            "Universal Assistant",
            path=self.db_path,
        )

        set_default_profile(second["id"], self.db_path)

        profiles = list_profiles(self.db_path)
        defaults = [p for p in profiles if p["is_default"]]

        self.assertEqual(len(defaults), 1)
        self.assertEqual(defaults[0]["id"], second["id"])

    
    def test_database_prevents_duplicate_defaults(self):
        create_profile(
            "Ananya",
            is_default=True,
            path=self.db_path,
        )

        # Bypass the profile manager to test SQLite's own protection.
        conn = sqlite3.connect(self.db_path)

        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO assistant_profiles (
                        id, name, is_default
                    )
                    VALUES (?, ?, ?)
                    """,
                    ("duplicate-id", "Another Assistant", 1),
                )
        finally:
            conn.close()


    def test_get_default_profile(self):
        expected = create_profile(
            "Default",
            is_default=True,
            settings={"preserve_model_system_prompt": True},
            path=self.db_path,
        )

        actual = get_default_profile(path=self.db_path)

        self.assertEqual(actual["id"], expected["id"])
        self.assertTrue(actual["is_default"])

    def test_delete_profile(self):
        profile = create_profile("Ananya", path=self.db_path)

        self.assertTrue(delete_profile(profile["id"], self.db_path))
        self.assertIsNone(get_profile(profile["id"], self.db_path))
        self.assertFalse(delete_profile(profile["id"], self.db_path))

    def test_empty_name_rejected(self):
        with self.assertRaises(ValueError):
            create_profile("   ", path=self.db_path)

    def test_invalid_settings_rejected(self):
        with self.assertRaises(ValueError):
            create_profile(
                "Ananya",
                settings="not a dictionary",
                path=self.db_path,
            )


if __name__ == "__main__":
    unittest.main()
