"""Tests for bounded document extraction and image preprocessing."""
import tempfile
import unittest
import zipfile
import importlib.util
from pathlib import Path
from unittest.mock import patch

from app.services import document_processing as processing


class DocumentProcessingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.upload_dir = self.root / "files" / "uploads"
        self.upload_dir.mkdir(parents=True)
        self.patch_root = patch.object(processing, "DATA_ROOT", self.root)
        self.patch_root.start()

    def tearDown(self):
        self.patch_root.stop()
        self.temp.cleanup()

    def test_extracts_utf8_text(self):
        path = self.upload_dir / "notes.txt"
        path.write_text("AERIS attachment test", encoding="utf-8")
        self.assertEqual(processing.extract_document_text(path), "AERIS attachment test")

    def test_extracts_json_as_readable_text(self):
        path = self.upload_dir / "data.json"
        path.write_text('{"project":"AERIS","ready":true}', encoding="utf-8")
        result = processing.extract_document_text(path)
        self.assertIn('"project": "AERIS"', result)
        self.assertIn('"ready": true', result)

    def test_extracts_docx_xml_text(self):
        path = self.upload_dir / "report.docx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(
                "word/document.xml",
                '<w:document xmlns:w="urn:w"><w:p><w:r><w:t>Chip design report</w:t></w:r></w:p></w:document>',
            )
        self.assertIn("Chip design report", processing.extract_document_text(path))

    def test_extracts_pptx_slides_in_order(self):
        path = self.upload_dir / "slides.pptx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(
                "ppt/slides/slide2.xml",
                '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:t>Second slide</a:t></p:sld>',
            )
            archive.writestr(
                "ppt/slides/slide1.xml",
                '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:t>First slide</a:t></p:sld>',
            )
        result = processing.extract_document_text(path)
        self.assertLess(result.index("First slide"), result.index("Second slide"))

    def test_extracts_xlsx_cells(self):
        path = self.upload_dir / "table.xlsx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(
                "xl/sharedStrings.xml",
                '<sst xmlns="urn:s"><si><t>Revenue</t></si><si><t>100</t></si></sst>',
            )
            archive.writestr(
                "xl/worksheets/sheet1.xml",
                '<worksheet xmlns="urn:s"><sheetData><row><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row></sheetData></worksheet>',
            )
        result = processing.extract_document_text(path)
        self.assertIn("A1=Revenue", result)
        self.assertIn("B1=100", result)

    def test_relevance_selection_prefers_query_matching_chunk(self):
        text = ("Unrelated gardening notes and soil types.\n\n" * 30) + (
            "RTL synthesis converts hardware description code into a gate-level netlist.\n\n" * 8
        )
        selected = processing.select_relevant_text(text, "RTL synthesis gate-level netlist", limit=1200)
        self.assertIn("RTL synthesis", selected)

    def test_latest_attachment_batch_is_available_for_follow_up_turns(self):
        from app.chat.conversations import add_message, create_conversation
        from app.chat.engine import _latest_attachment_ids
        from app.database import connect, initialize_database
        from app.services.file_storage import save_upload

        db = self.root / "conversation.sqlite3"
        data_root = self.root / "aeris-data"
        initialize_database(db)
        conversation = create_conversation(path=db)
        message = add_message(
            conversation["id"], "user", "Summarize this file", path=db
        )
        upload = save_upload(
            conversation["id"], "notes.txt", b"follow-up reference",
            path=db, data_root=data_root,
        )
        with connect(db) as conn:
            conn.execute(
                "UPDATE media SET message_id = ? WHERE id = ?",
                (message["id"], upload["id"]),
            )
        self.assertEqual(
            _latest_attachment_ids(conversation["id"], db),
            [upload["id"]],
        )

    def test_prepares_document_context_without_mutating_source(self):
        path = self.upload_dir / "notes.txt"
        path.write_text("AERIS can inspect uploaded notes.", encoding="utf-8")
        original = path.read_bytes()
        context, images = processing.prepare_chat_attachments(
            [{"storage_path": str(path), "original_name": "notes.txt"}],
            "inspect uploaded notes",
        )
        self.assertIn("AERIS can inspect uploaded notes.", context)
        self.assertEqual(images, [])
        self.assertEqual(path.read_bytes(), original)

    def test_context_manager_preserves_model_facing_images(self):
        from app.chat.context_manager import build_context_messages

        messages = build_context_messages(
            history=[{"role": "user", "content": "Describe this image", "images": ["c2FtcGxl"]}],
            context_length=4096,
        )
        self.assertEqual(messages[-1].get("images"), ["c2FtcGxl"])

    @unittest.skipUnless(
        importlib.util.find_spec("pypdf") and importlib.util.find_spec("fitz"),
        "pypdf and PyMuPDF are optional attachment dependencies",
    )
    def test_renders_scanned_pdf_pages_as_vision_images_with_page_provenance(self):
        import base64
        import fitz

        path = self.upload_dir / "scanned.pdf"
        document = fitz.open()
        page = document.new_page(width=320, height=240)
        page.draw_rect(fitz.Rect(20, 20, 300, 220), color=(0.2, 0.4, 0.8), fill=(0.2, 0.4, 0.8))
        document.save(path)
        document.close()

        context, images = processing.prepare_chat_attachments(
            [{"storage_path": str(path), "original_name": "scanned.pdf"}],
            "Describe the scanned page",
        )
        self.assertEqual(len(images), 1)
        self.assertIn("scanned PDF pages rendered for visual analysis: 1", context)
        self.assertIn("scanned.pdf, page 1", context)
        self.assertTrue(base64.b64decode(images[0]).startswith(b"\\xff\\xd8"))

    @unittest.skipUnless(
        importlib.util.find_spec("pypdf") and importlib.util.find_spec("fitz"),
        "pypdf and PyMuPDF are optional attachment dependencies",
    )
    def test_scanned_pdf_rendering_respects_four_image_message_limit(self):
        import fitz

        path = self.upload_dir / "many-scanned-pages.pdf"
        document = fitz.open()
        for _ in range(5):
            document.new_page(width=160, height=120)
        document.save(path)
        document.close()

        context, images = processing.prepare_chat_attachments(
            [{"storage_path": str(path), "original_name": "many-scanned-pages.pdf"}],
            "Summarize the pages",
        )
        self.assertEqual(len(images), processing.MAX_IMAGES_PER_MESSAGE)
        self.assertIn("1 additional scanned page(s) were not attached", context)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "Pillow is installed through optional attachment dependencies")
    def test_image_preprocessing_returns_downscaled_jpeg_payload(self):
        from PIL import Image
        import base64

        path = self.upload_dir / "photo.png"
        Image.new("RGBA", (2200, 1200), (20, 40, 60, 128)).save(path)
        result = processing.preprocess_image(path)
        self.assertEqual(result["mime_type"], "image/jpeg")
        self.assertLessEqual(result["width"], processing.MAX_IMAGE_EDGE)
        self.assertLessEqual(result["height"], processing.MAX_IMAGE_EDGE)
        self.assertTrue(base64.b64decode(result["base64"]).startswith(b"\xff\xd8"))

    def test_rejects_paths_outside_upload_directory(self):
        outside = self.root / "private.txt"
        outside.write_text("not an upload", encoding="utf-8")
        with self.assertRaises(processing.AttachmentProcessingError):
            processing.extract_document_text(outside)

    def test_rejects_office_archive_with_unsafe_expansion(self):
        path = self.upload_dir / "large.docx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml", "x" * (2 * 1024 * 1024))
        with self.assertRaises(processing.AttachmentProcessingError):
            processing.extract_document_text(path)


if __name__ == "__main__":
    unittest.main()
