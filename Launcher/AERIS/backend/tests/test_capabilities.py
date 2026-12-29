"""Tests for persisted workspace capability permissions."""

import os
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException

from app.database import initialize_database
from app.api.capabilities import (
    CapabilityUpdate,
    list_capabilities,
    update_capability,
    require_capability,
)
from app.api.comfyui import _require_comfyui_enabled
from app.database import set_setting


class CapabilityApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "capabilities.sqlite3"
        self.previous_db = os.environ.get("AERIS_DB_PATH")
        os.environ["AERIS_DB_PATH"] = str(self.db)
        initialize_database(self.db)

    def tearDown(self):
        if self.previous_db is None:
            os.environ.pop("AERIS_DB_PATH", None)
        else:
            os.environ["AERIS_DB_PATH"] = self.previous_db
        self.temp.cleanup()

    def test_file_creation_is_disabled_by_default(self):
        result = list_capabilities()
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], "file_creation")
        self.assertFalse(result[0]["enabled"])
        self.assertFalse(result[0]["default_enabled"])

    def test_file_creation_permission_persists_across_reads(self):
        result = update_capability(
            "file_creation",
            CapabilityUpdate(enabled=True),
        )
        self.assertTrue(result["enabled"])
        self.assertTrue(list_capabilities()[0]["enabled"])

        update_capability("file_creation", CapabilityUpdate(enabled=False))
        self.assertFalse(list_capabilities()[0]["enabled"])

    def test_file_creation_backend_guard_uses_persisted_permission(self):
        with self.assertRaises(HTTPException) as raised:
            require_capability("file_creation")
        self.assertEqual(raised.exception.status_code, 403)

        update_capability("file_creation", CapabilityUpdate(enabled=True))
        require_capability("file_creation")

    def test_unknown_capability_is_rejected(self):
        with self.assertRaises(HTTPException) as raised:
            update_capability("unknown", CapabilityUpdate(enabled=True))
        self.assertEqual(raised.exception.status_code, 404)

    def test_comfyui_generation_is_blocked_when_capability_is_disabled(self):
        with self.assertRaises(HTTPException) as raised:
            _require_comfyui_enabled()
        self.assertEqual(raised.exception.status_code, 403)

    def test_comfyui_generation_is_allowed_when_capability_is_enabled(self):
        set_setting("aeris.tools.enabled", {"web_search": False, "comfyui": True})
        _require_comfyui_enabled()


if __name__ == "__main__":
    unittest.main()
