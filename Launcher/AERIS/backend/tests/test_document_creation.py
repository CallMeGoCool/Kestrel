"""Tests for deterministic document blueprints and generated-file lifecycle."""
import asyncio
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from app.chat.conversations import create_conversation
from app.database import initialize_database
from app.api.capabilities import CapabilityUpdate, update_capability
from app.api.files import (GeneratedBlueprintRequest, GeneratedDocumentCreate, create_generated_conversation_file, get_generated_document_blueprint, prepare_generated_document_blueprint)
from app.models.base import ChatChunk
from app.services import document_creation
from app.services.document_creation import (
    DocumentCreationError,
    delete_generated_document,
    list_generated_documents,
    render_blueprint,
    rename_generated_document,
    save_generated_document,
    validate_blueprint,
)


BLUEPRINT = {
    "version": 1,
    "title": "Quarterly Report",
    "metadata": {"author": "AERIS"},
    "style": {"font_family": "Arial", "font_size": 10, "color": "#20242B", "accent_color": "#3B63C4", "page_size": "A4", "orientation": "portrait", "margins": {"top": 18, "right": 18, "bottom": 18, "left": 18}},
    "blocks": [
        {"type": "heading", "level": 1, "text": "Overview"},
        {"type": "paragraph", "text": "Revenue increased.", "style": {"font_size": 12, "bold": True, "color": "#223344"}},
        {"type": "quote", "text": "Results are preliminary."},
        {"type": "list", "ordered": False, "items": ["North", "South"]},
        {"type": "table", "headers": ["Region", "Revenue"], "rows": [["North", "120"], ["South", "95"]]},
        {"type": "chart", "chart_type": "bar", "title": "Regional Revenue", "categories": ["North", "South"], "series": [{"name": "Revenue", "values": [120, 95]}]},
    ],
}


class DocumentCreationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "aeris.sqlite3"
        self.data = self.root / "data"
        self.previous_db = os.environ.get("AERIS_DB_PATH")
        os.environ["AERIS_DB_PATH"] = str(self.db)
        initialize_database(self.db)
        self.conversation = create_conversation(path=self.db)
        self.data_patch = patch.object(document_creation, "DATA_ROOT", self.data)
        self.data_patch.start()

    def tearDown(self):
        self.data_patch.stop()
        if self.previous_db is None:
            os.environ.pop("AERIS_DB_PATH", None)
        else:
            os.environ["AERIS_DB_PATH"] = self.previous_db
        self.temp.cleanup()

    def test_blueprint_validation_rejects_invalid_shapes(self):
        with self.assertRaises(DocumentCreationError):
            validate_blueprint({"version": 2, "title": "No", "blocks": [{"type": "paragraph", "text": "x"}]})
        with self.assertRaises(DocumentCreationError):
            validate_blueprint({"version": 1, "title": "No", "blocks": [{"type": "unknown"}]})
        with self.assertRaises(DocumentCreationError):
            validate_blueprint({"version": 1, "title": "No", "blocks": [{"type": "table", "headers": ["A"], "rows": [["A", "B"]]}]})
        with self.assertRaises(DocumentCreationError):
            validate_blueprint({"version": 1, "title": "No", "style": {"font_size": 100}, "blocks": [{"type": "paragraph", "text": "x"}]})
        with self.assertRaises(DocumentCreationError):
            validate_blueprint({"version": 1, "title": "No", "style": {"font_family": "Arial; background:url(x)"}, "blocks": [{"type": "paragraph", "text": "x"}]})
        with self.assertRaises(DocumentCreationError):
            validate_blueprint({"version": 1, "title": "No", "blocks": [{"type": "chart", "chart_type": "pie", "categories": ["A"], "series": [{"name": "x", "values": [-1]}]}]})

    def test_markdown_text_html_and_csv_are_deterministic(self):
        for fmt, expected_mime, expected_suffix in (
            ("md", "text/markdown; charset=utf-8", ".md"),
            ("txt", "text/plain; charset=utf-8", ".txt"),
            ("html", "text/html; charset=utf-8", ".html"),
        ):
            first = render_blueprint(BLUEPRINT, fmt)
            second = render_blueprint(BLUEPRINT, fmt)
            self.assertEqual(first, second)
            self.assertEqual(first[1:], (expected_mime, expected_suffix))
            self.assertIn(b"Quarterly Report", first[0])
        markdown, _, _ = render_blueprint(BLUEPRINT, "md")
        self.assertIn(b"Regional Revenue", markdown)
        html_output, _, _ = render_blueprint(BLUEPRINT, "html")
        self.assertIn(b"data:image/png;base64", html_output)
        csv_blueprint = {"version": 1, "title": "Regions", "blocks": [{"type": "table", "headers": ["Region", "Revenue"], "rows": [["North", "120"], ["South", "95"]]}]}
        content, mime, suffix = render_blueprint(csv_blueprint, "csv")
        self.assertTrue(content.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(mime, "text/csv; charset=utf-8")
        self.assertEqual(suffix, ".csv")

    def test_canonical_json_blueprint_can_be_reopened_for_export(self):
        item = save_generated_document(self.conversation["id"], BLUEPRINT, "json")
        self.assertEqual(item["original_name"], "Quarterly-Report.json")
        stored = document_creation.get_generated_document(self.conversation["id"], item["id"])
        canonical_text = Path(stored["storage_path"]).read_text(encoding="utf-8")
        self.assertTrue(canonical_text.endswith("\n"))
        payload = json.loads(canonical_text)
        self.assertEqual(payload["title"], "Quarterly Report")
        reopened = get_generated_document_blueprint(self.conversation["id"], item["id"])
        self.assertEqual(reopened["blueprint"]["title"], "Quarterly Report")
        self.assertEqual(render_blueprint(reopened["blueprint"], "pdf")[2], ".pdf")

    def test_generated_document_persists_blueprint_and_supports_lifecycle(self):
        item = save_generated_document(self.conversation["id"], BLUEPRINT, "md")
        self.assertEqual(item["kind"], "generated")
        self.assertEqual(item["metadata"]["blueprint"]["title"], "Quarterly Report")
        self.assertEqual(len(list_generated_documents(self.conversation["id"])), 1)
        stored = document_creation.get_generated_document(self.conversation["id"], item["id"])
        self.assertTrue(Path(stored["storage_path"]).is_file())
        renamed = rename_generated_document(self.conversation["id"], item["id"], "Final Report.md")
        self.assertEqual(renamed["original_name"], "Final Report.md")
        self.assertTrue(delete_generated_document(self.conversation["id"], item["id"]))
        self.assertEqual(list_generated_documents(self.conversation["id"]), [])

    def test_generation_api_enforces_file_creation_permission(self):
        payload = GeneratedDocumentCreate(blueprint=BLUEPRINT, format="md")
        with self.assertRaises(HTTPException) as raised:
            create_generated_conversation_file(self.conversation["id"], payload)
        self.assertEqual(raised.exception.status_code, 403)
        update_capability("file_creation", CapabilityUpdate(enabled=True))
        item = create_generated_conversation_file(self.conversation["id"], payload)
        self.assertEqual(item["kind"], "generated")

    def test_blueprint_generation_uses_selected_conversation_model(self):
        conversation = create_conversation(model="test-model", path=self.db)
        update_capability("file_creation", CapabilityUpdate(enabled=True))

        class StubProvider:
            request = None

            async def chat(self, request):
                self.request = request
                yield ChatChunk(content=json.dumps(BLUEPRINT), done=True)

        stub = StubProvider()
        with patch("app.api.chat.provider", stub):
            result = asyncio.run(prepare_generated_document_blueprint(
                conversation["id"],
                GeneratedBlueprintRequest(prompt="Create a concise quarterly report."),
            ))
        self.assertEqual(result["model"], "test-model")
        self.assertEqual(result["blueprint"]["title"], "Quarterly Report")
        self.assertEqual(stub.request.model, "test-model")
        self.assertFalse(stub.request.stream)
        self.assertFalse(stub.request.think)

    def test_optional_renderers_create_valid_container_files_when_installed(self):
        for fmt, module, signature in (
            ("docx", "docx", b"PK"),
            ("xlsx", "openpyxl", b"PK"),
            ("pdf", "reportlab", b"%PDF-"),
        ):
            if importlib.util.find_spec(module) is None:
                continue
            content, _, _ = render_blueprint(BLUEPRINT, fmt)
            self.assertTrue(content.startswith(signature))


if __name__ == "__main__":
    unittest.main()
