"""Tests for bounded document extraction and image preprocessing."""
import tempfile
import unittest
import zipfile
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

    def test_rejects_paths_outside_upload_directory(self):
        outside = self.root / "private.txt"
        outside.write_text("not an upload", encoding="utf-8")
        with self.assertRaises(processing.AttachmentProcessingError):
            processing.extract_document_text(outside)

    def test_rejects_office_archive_with_unsafe_expansion(self):
        path = self.upload_dir / "large.docx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml", "x" * (101 * 1024 * 1024))
        with self.assertRaises(processing.AttachmentProcessingError):
            processing.extract_document_text(path)


if __name__ == "__main__":
    unittest.main()
