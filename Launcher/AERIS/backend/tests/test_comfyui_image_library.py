import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.api import comfyui


class AerisImageLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name) / "images"
        (self.root / "generated").mkdir(parents=True)
        (self.root / "ai-edits").mkdir(parents=True)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_library_lists_only_files_that_exist_in_aeris_folders(self):
        generated_id = str(uuid4())
        edited_id = str(uuid4())
        (self.root / "generated" / f"{generated_id}.png").write_bytes(b"generated")
        (self.root / "ai-edits" / f"{edited_id}.webp").write_bytes(b"edited")
        with patch.object(comfyui, "_AERIS_IMAGE_ROOT", self.root), patch.object(
            comfyui.manager, "list_jobs", return_value=[
                {
                    "id": "job-1",
                    "metadata": {"prompt": "A landscape", "kind": "chat_image"},
                    "outputs": [{"aeris_image_id": generated_id}],
                },
                {
                    "id": "job-2",
                    "metadata": {"kind": "ai_edit", "original_prompt": "Make it brighter"},
                    "outputs": [{"aeris_image_id": edited_id}],
                },
            ],
        ):
            records = asyncio.run(comfyui.list_aeris_images())
            self.assertEqual({item["aeris_image_id"] for item in records}, {generated_id, edited_id})
            self.assertEqual({item["category"] for item in records}, {"generated", "ai-edits"})
            (self.root / "generated" / f"{generated_id}.png").unlink()
            remaining = asyncio.run(comfyui.list_aeris_images())
        self.assertEqual([item["aeris_image_id"] for item in remaining], [edited_id])

    def test_job_results_hide_archived_images_deleted_outside_aeris(self):
        existing_id = str(uuid4())
        deleted_id = str(uuid4())
        (self.root / "generated" / f"{existing_id}.png").write_bytes(b"present")
        jobs = [{
            "id": "job",
            "outputs": [
                {"filename": "present.png", "aeris_image_id": existing_id},
                {"filename": "missing.png", "aeris_image_id": deleted_id},
            ],
        }]
        with patch.object(comfyui, "_AERIS_IMAGE_ROOT", self.root), patch.object(
            comfyui.manager, "archive_recent_jobs", new=AsyncMock(return_value=jobs)
        ):
            result = asyncio.run(comfyui.comfyui_jobs())
        self.assertEqual([item["aeris_image_id"] for item in result[0]["outputs"]], [existing_id])


if __name__ == "__main__":
    unittest.main()
