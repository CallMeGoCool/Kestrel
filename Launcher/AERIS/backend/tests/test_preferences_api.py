"""Tests for persisted workspace preferences."""
import unittest
from unittest.mock import patch

from app.api import preferences

class WorkspacePreferencesTests(unittest.TestCase):
    def test_defaults_are_returned_when_unconfigured(self):
        with patch.object(preferences, "get_setting", return_value={}), \
             patch.object(preferences, "get_default_profile", return_value=None):
            result = preferences.read_preferences()
        self.assertIsNone(result["model"])
        self.assertFalse(result["thinking"])
        self.assertEqual(result["context_by_model"], {})

    def test_updates_merge_model_context_preferences(self):
        stored = {
            "model": "qwen",
            "assistant_profile_id": None,
            "thinking": False,
            "context_by_model": {"qwen": 16384},
        }
        with patch.object(preferences, "get_setting", return_value=stored), \
             patch.object(preferences, "get_default_profile", return_value=None), \
             patch.object(preferences, "set_setting") as save:
            result = preferences.update_preferences(
                preferences.PreferencesUpdate(
                    thinking=True,
                    context_by_model={"llama": 32768},
                )
            )
        self.assertTrue(result["thinking"])
        self.assertEqual(result["context_by_model"], {"qwen": 16384, "llama": 32768})
        save.assert_called_once()

    def test_missing_remembered_assistant_falls_back_to_default_profile(self):
        with patch.object(preferences, "get_setting", return_value={}), \
             patch.object(preferences, "get_default_profile", return_value={"id": "default-profile"}):
            result = preferences.read_preferences()

        self.assertEqual(result["assistant_profile_id"], "default-profile")

    def test_invalid_context_window_is_rejected(self):
        with patch.object(preferences, "get_setting", return_value={}), \
             patch.object(preferences, "get_default_profile", return_value=None):
            with self.assertRaises(Exception):
                preferences.update_preferences(
                    preferences.PreferencesUpdate(context_by_model={"qwen": 1})
                )

if __name__ == "__main__":
    unittest.main()
