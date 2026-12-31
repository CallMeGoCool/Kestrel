"""Tests for bounded document extraction and image preprocessing."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import types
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

    def test_extracts_source_code_without_normalizing_line_endings(self):
        path = self.upload_dir / "calculator.py"
        original = b"def total(a, b):\r\n    return a + b\r\n"
        path.write_bytes(original)
        self.assertEqual(processing.extract_document_text(path), original.decode("utf-8"))

    def test_prepares_source_code_with_explicit_truncation(self):
        path = self.upload_dir / "large.py"
        source = "def calculate(value):\n    return value * 2\n" * 300
        path.write_text(source, encoding="utf-8")
        context, images = processing.prepare_chat_attachments(
            [{"storage_path": str(path), "original_name": "large.py"}], "review this code",
        )
        self.assertIn("[Source code: large.py;", context)
        self.assertIn("original line breaks and indentation preserved", context)
        self.assertIn("[Source truncated:", context)
        self.assertEqual(images, [])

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
                '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Second slide</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>',
            )
            archive.writestr(
                "ppt/slides/slide1.xml",
                '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>First slide</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>',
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
        self.assertIn('"address": "A1", "value": "Revenue"', result)
        self.assertIn('"address": "B1", "value": "100"', result)
        self.assertIn("Sheet: Sheet 1", result)

    def test_xlsx_preserves_sheet_names_row_numbers_and_empty_cells(self):
        path = self.upload_dir / "sparse.xlsx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(
                "xl/workbook.xml",
                '<workbook xmlns="urn:s" xmlns:r="urn:r"><sheets><sheet name="Quarterly Revenue" sheetId="1" r:id="rId1"/></sheets></workbook>',
            )
            archive.writestr(
                "xl/_rels/workbook.xml.rels",
                '<Relationships xmlns="urn:rel"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
            )
            archive.writestr(
                "xl/worksheets/sheet1.xml",
                '<worksheet xmlns="urn:s"><sheetData><row r="4"><c r="A4" t="inlineStr"><is><t>North</t></is></c><c r="C4"><v>42</v></c></row></sheetData></worksheet>',
            )
        result = processing.extract_document_text(path)
        self.assertIn("Sheet: Quarterly Revenue", result)
        self.assertIn('"row": 4', result)
        self.assertIn('"address": "B4", "value": ""', result)
        self.assertIn('"address": "C4", "value": "42"', result)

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
            conversation["id"], "notes.txt", b"follow-up reference",            path=db, data_root=data_root,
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

    def test_prepares_multiple_documents_with_separate_source_labels(self):
        first = self.upload_dir / "project-plan.txt"
        second = self.upload_dir / "technical-review.txt"
        first.write_text("Project plan: deliver the prototype in March.", encoding="utf-8")
        second.write_text("Technical review: measured latency is 12 milliseconds.", encoding="utf-8")
        context, images = processing.prepare_chat_attachments(
            [
                {"storage_path": str(first), "original_name": "project-plan.txt"},
                {"storage_path": str(second), "original_name": "technical-review.txt"},
            ],
            "Compare the project plan and technical review",
        )
        self.assertIn("[Document: project-plan.txt]", context)
        self.assertIn("deliver the prototype in March", context)
        self.assertIn("[Document: technical-review.txt]", context)
        self.assertIn("measured latency is 12 milliseconds", context)
        self.assertEqual(images, [])

    def test_extracts_bounded_video_frames_with_timestamps(self):
        path = self.upload_dir / "clip.mp4"
        path.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        fake_frame = b"\xff\xd8sample-jpeg\xff\xd9"
        completed = subprocess.CompletedProcess([], 0, stdout=fake_frame, stderr=b"")
        with patch.object(processing, "_probe_media", return_value={
            "duration": 20.0, "has_video": True, "has_audio": False, "details": "",
        }), patch.object(processing, "_ffmpeg_executable", return_value="ffmpeg"), patch.object(
            processing.subprocess, "run", return_value=completed,
        ) as run:
            frames = processing.extract_video_frames(path)
        self.assertEqual(len(frames), 4)
        self.assertEqual([frame["timestamp"] for frame in frames], [
            "00:00:01", "00:00:07", "00:00:13", "00:00:19",
        ])
        self.assertEqual(run.call_count, 4)

    def test_video_processing_includes_sampled_frame_manifest(self):
        path = self.upload_dir / "clip.mp4"
        path.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        fake_frame = b"\xff\xd8sample-jpeg\xff\xd9"
        completed = subprocess.CompletedProcess([], 0, stdout=fake_frame, stderr=b"")
        with patch.object(processing, "_probe_media", return_value={
            "duration": 20.0, "has_video": True, "has_audio": False, "details": "",
        }), patch.object(processing, "_ffmpeg_executable", return_value="ffmpeg"), patch.object(
            processing.subprocess, "run", return_value=completed,
        ):
            context, images = processing.prepare_chat_attachments(
                [{"storage_path": str(path), "original_name": "clip.mp4"}],
                "Summarize this clip",
            )
        self.assertEqual(len(images), 4)
        self.assertIn("[Video: clip.mp4; duration 20.0 seconds; 4 representative frames sampled.]", context)
        self.assertIn("clip.mp4 at 00:00:07", context)

    def test_video_duration_limit_is_enforced(self):
        path = self.upload_dir / "long.mp4"
        path.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        with patch.object(processing, "_probe_media", return_value={
            "duration": processing.MAX_VIDEO_DURATION_SECONDS + 1,
            "has_video": True, "has_audio": False, "details": "",
        }):
            with self.assertRaisesRegex(processing.AttachmentProcessingError, "limited to"):
                processing.extract_video_frames(path)

    def test_audio_transcript_uses_local_whisper_model_and_timestamps(self):
        model_dir = self.root / "whisper-model"
        model_dir.mkdir()
        wav = self.root / "audio.wav"
        wav.write_bytes(b"RIFF")
        class FakeSegment:
            start = 1.2
            end = 2.8
            text = "AERIS audio test"
        class FakeWhisperModel:
            def __init__(self, model_path, device, compute_type):
                self.config = (model_path, device, compute_type)
            def transcribe(self, audio_path, **kwargs):                return iter([FakeSegment()]), types.SimpleNamespace(language="en")
        fake_module = types.ModuleType("faster_whisper")
        fake_module.WhisperModel = FakeWhisperModel
        with patch.dict(os.environ, {"AERIS_WHISPER_MODEL": str(model_dir)}), patch.dict(
            sys.modules, {"faster_whisper": fake_module},
        ), patch.object(processing, "_WHISPER_MODEL", None), patch.object(
            processing, "_WHISPER_MODEL_PATH", None,
        ):
            transcript = processing._transcribe_wav(wav)
        self.assertIn("[00:00:01–00:00:02] AERIS audio test", transcript)

    def test_audio_transcription_requires_explicit_local_model_configuration(self):
        wav = self.root / "audio.wav"
        wav.write_bytes(b"RIFF")
        with patch.dict(os.environ, {"AERIS_WHISPER_MODEL": ""}):
            with self.assertRaisesRegex(processing.AttachmentProcessingError, "AERIS_WHISPER_MODEL"):
                processing._transcribe_wav(wav)

    def test_audio_attachment_adds_timestamped_transcript_to_context(self):
        path = self.upload_dir / "voice.wav"
        path.write_bytes(b"RIFF" + b"\x00" * 4 + b"WAVE")
        with patch.object(processing, "transcribe_audio", return_value="[00:00:01–00:00:02] Hello there"):
            context, images = processing.prepare_chat_attachments(
                [{"storage_path": str(path), "original_name": "voice.wav"}],
                "What does the recording say?",
            )
        self.assertIn("[Audio transcript: voice.wav]", context)
        self.assertIn("Hello there", context)
        self.assertEqual(images, [])

    def test_context_manager_preserves_model_facing_images(self):
        from app.chat.context_manager import build_context_messages

        messages = build_context_messages(
            history=[{"role": "user", "content": "Describe this image", "images": ["c2FtcGxl"]}],
            context_length=4096,
        )
        self.assertEqual(messages[-1].get("images"), ["c2FtcGxl"])

    @unittest.skipUnless(
        importlib.util.find_spec("pypdf") and importlib.util.find_spec("pypdfium2"),
        "pypdf and pypdfium2 are optional attachment dependencies",
    )
    def test_renders_scanned_pdf_pages_as_vision_images_with_page_provenance(self):
        import base64
        from pypdf import PdfWriter

        path = self.upload_dir / "scanned.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=320, height=240)
        with path.open("wb") as output:
            writer.write(output)

        context, images = processing.prepare_chat_attachments(
            [{"storage_path": str(path), "original_name": "scanned.pdf"}],
            "Describe the scanned page",
        )
        self.assertEqual(len(images), 1)
        self.assertIn("scanned PDF pages rendered for visual analysis: 1", context)
        self.assertIn("scanned.pdf, page 1", context)
        self.assertTrue(base64.b64decode(images[0]).startswith(b"\xff\xd8"))

    @unittest.skipUnless(
        importlib.util.find_spec("pypdf") and importlib.util.find_spec("pypdfium2"),
        "pypdf and pypdfium2 are optional attachment dependencies",
    )
    def test_scanned_pdf_rendering_respects_four_image_message_limit(self):
        from pypdf import PdfWriter

        path = self.upload_dir / "many-scanned-pages.pdf"
        writer = PdfWriter()
        for _ in range(5):
            writer.add_blank_page(width=160, height=120)
        with path.open("wb") as output:
            writer.write(output)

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



    def test_selected_csv_ranges_are_the_only_table_content_prepared_for_chat(self):
        path = self.upload_dir / "scores.csv"
        path.write_text("Name,Score\\nAda,98\\nGrace,95\\n", encoding="utf-8")
        selection = {
            "type": "aeris.table-selection.v1",
            "ranges": [{
                "range": {"top": 1, "bottom": 1, "left": 0, "right": 1},
                "column_indexes": [1, 2],
                "headers": ["Name", "Score"],
                "rows": [{"row": 2, "cells": ["Ada", "98"]}],
                "tsv": "Name\\tScore\\nAda\\t98",
            }],
        }
        context, images = processing.prepare_chat_attachments(
            [{"id": "upload-1", "storage_path": str(path), "original_name": "scores.csv"}],
            "Review the selected row",
            selected_tables={"upload-1": json.dumps(selection)},
        )
        self.assertIn("User-selected table cells from scores.csv", context)
        self.assertIn('"row": 2', context)
        self.assertIn('"Ada"', context)
        self.assertNotIn("Grace", context)
        self.assertEqual(images, [])

    def test_rejects_table_selection_for_non_csv_attachment(self):
        selection = json.dumps({
            "type": "aeris.table-selection.v1",
            "ranges": [{"rows": [{"row": 2, "cells": ["Ada"]}]}],
        })
        with self.assertRaisesRegex(processing.AttachmentProcessingError, "CSV/TSV"):
            processing.prepare_chat_attachments(
                [{"id": "upload-1", "storage_path": str(self.upload_dir / "scores.xlsx"), "original_name": "scores.xlsx"}],
                "Review the selected row",
                selected_tables={"upload-1": selection},
            )

if __name__ == "__main__":
    unittest.main()