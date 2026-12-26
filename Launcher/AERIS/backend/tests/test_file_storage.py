"""Tests for safe local attachment storage."""
import tempfile
import unittest
from pathlib import Path

from app.chat.conversations import create_conversation
from app.database import initialize_database
from app.services.file_storage import (
    FileUploadError,
    delete_upload,
    get_upload,
    list_uploads,
    save_upload,
)


class FileStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.db = self.root / "aeris.sqlite3"
        self.data_root = self.root / "data"
        initialize_database(self.db)
        self.conversation = create_conversation(path=self.db)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_upload_is_stored_under_aeris_data_and_listed_for_conversation(self):
        item = save_upload(
            self.conversation["id"], "../notes.txt", b"Hello AERIS",
            "text/plain", path=self.db, data_root=self.data_root,
        )
        self.assertEqual(item["original_name"], "notes.txt")
        self.assertEqual(item["size_bytes"], 11)
        self.assertEqual(item["kind"], "upload")
        self.assertNotIn("storage_path", item)
        stored = get_upload(item["id"], path=self.db)
        self.assertEqual(Path(stored["storage_path"]).read_bytes(), b"Hello AERIS")
        self.assertEqual([entry["id"] for entry in list_uploads(
            self.conversation["id"], path=self.db
        )], [item["id"]])

    def test_rejects_unsupported_extensions_and_invalid_signatures(self):
        with self.assertRaises(FileUploadError):
            save_upload(self.conversation["id"], "payload.exe", b"bad",
                        path=self.db, data_root=self.data_root)
        with self.assertRaises(FileUploadError):
            save_upload(self.conversation["id"], "fake.pdf", b"not a pdf",
                        path=self.db, data_root=self.data_root)
        with self.assertRaises(FileUploadError):
            save_upload(self.conversation["id"], "empty.txt", b"",
                        path=self.db, data_root=self.data_root)

    def test_rejects_oversized_upload(self):
        with self.assertRaises(FileUploadError):
            save_upload(
                self.conversation["id"], "large.txt", b"x" * (25 * 1024 * 1024 + 1),
                path=self.db, data_root=self.data_root,
            )

    def test_delete_removes_only_aeris_managed_upload(self):
        item = save_upload(
            self.conversation["id"], "notes.md", b"# notes",
            path=self.db, data_root=self.data_root,
        )
        stored = Path(get_upload(item["id"], path=self.db)["storage_path"])
        self.assertTrue(stored.exists())
        self.assertTrue(delete_upload(item["id"], path=self.db, data_root=self.data_root))
        self.assertFalse(stored.exists())
        self.assertIsNone(get_upload(item["id"], path=self.db))

    def test_rejects_unknown_conversation(self):
        with self.assertRaises(LookupError):
            save_upload("missing", "notes.txt", b"hello",
                        path=self.db, data_root=self.data_root)

    def test_file_routes_are_registered(self):
        from app.main import app
        paths = app.openapi()["paths"]
        self.assertIn("/api/files/{conversation_id}", paths)
        self.assertIn("/api/files/{conversation_id}/{file_id}/download", paths)


if __name__ == "__main__":
    unittest.main()
