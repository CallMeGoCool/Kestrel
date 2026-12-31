"""Document extraction and bounded image preprocessing for chat attachments.

Original uploads are immutable. This module only reads originals and creates
in-memory, model-ready derivatives for the active request.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from app.database import DATA_ROOT

MAX_EXTRACTED_CHARS = 2_000_000
MAX_CONTEXT_CHARS = 8_000
MAX_IMAGE_BYTES = 3 * 1024 * 1024
MAX_IMAGE_EDGE = 1600
MAX_IMAGES_PER_MESSAGE = 4
MAX_VIDEO_DURATION_SECONDS = 600
MAX_AUDIO_DURATION_SECONDS = 1800
MAX_TRANSCRIPT_CHARS = 30_000
CODE_EXTENSIONS = {
    '.py', '.js', '.jsx', '.ts', '.tsx', '.mjs', '.c', '.h', '.cc', '.cpp', '.hpp',
    '.cs', '.java', '.go', '.rs', '.rb', '.php', '.swift', '.kt', '.kts',
    '.sh', '.bash', '.ps1', '.bat', '.sql', '.r', '.lua', '.pl', '.vue', '.svelte',
    '.yaml', '.yml', '.toml', '.ini',
}
_WHISPER_MODEL = None
_WHISPER_MODEL_PATH = None
_WHISPER_LOCK = threading.Lock()


class AttachmentProcessingError(ValueError):
    """An attachment could not be safely prepared for model context."""


def _safe_upload_path(storage_path: str | Path) -> Path:
    roots = (
        (DATA_ROOT / "files" / "uploads").resolve(),
        (DATA_ROOT / "files" / "generated").resolve(),
    )
    candidate = Path(storage_path).resolve()
    if not any(root in candidate.parents for root in roots) or not candidate.is_file():
        raise AttachmentProcessingError("The attachment is missing from AERIS-managed storage.")
    return candidate


def _xml_text(data: bytes, tags: set[str] | None = None) -> str:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise AttachmentProcessingError("The Office document contains invalid XML.") from exc
    values = []
    for node in root.iter():
        name = node.tag.rsplit("}", 1)[-1]
        if node.text and (tags is None or name in tags):
            value = node.text.strip()
            if value:
                values.append(value)
    return "\n".join(values)


def _extract_docx_part(data: bytes) -> str:
    """Extract DOCX paragraphs and tables while retaining their row/cell structure."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise AttachmentProcessingError("The Office document contains invalid XML.") from exc

    def paragraph_text(node: ET.Element) -> str:
        return "".join(
            child.text or ""
            for child in node.iter()
            if child.tag.rsplit("}", 1)[-1] == "t"
        ).strip()

    output: list[str] = []
    table_number = 0
    body = next((node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "body"), root)
    for block in body:
        kind = block.tag.rsplit("}", 1)[-1]
        if kind == "p":
            value = paragraph_text(block)
            if value:
                output.append(value)
        elif kind == "tbl":
            rows: list[list[str]] = []
            for row in block:
                if row.tag.rsplit("}", 1)[-1] != "tr":
                    continue
                cells: list[str] = []
                for cell in row:
                    if cell.tag.rsplit("}", 1)[-1] != "tc":
                        continue
                    paragraphs = [
                        paragraph_text(node)
                        for node in cell.iter()
                        if node.tag.rsplit("}", 1)[-1] == "p"
                    ]
                    cells.append(" / ".join(value for value in paragraphs if value))
                if any(cells):
                    rows.append(cells)
            if rows:
                table_number += 1
                width = max(len(row) for row in rows)
                output.append(f"[Table {table_number}: {len(rows)} rows × {width} columns]")
                output.extend(" | ".join(row + [""] * (width - len(row))) for row in rows)
    return "\n".join(output)


def _extract_pptx_slide(data: bytes) -> str:
    """Extract slide text and table cells in their visual object order."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise AttachmentProcessingError("The PowerPoint slide contains invalid XML.") from exc

    shape_tree = next(
        (node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "spTree"),
        root,
    )
    output: list[str] = []
    table_number = 0
    for shape in shape_tree:
        kind = shape.tag.rsplit("}", 1)[-1]
        if kind == "sp":
            value = " ".join(
                node.text.strip()
                for node in shape.iter()
                if node.tag.rsplit("}", 1)[-1] == "t" and node.text and node.text.strip()
            )
            if value:
                output.append(value)
        elif kind == "graphicFrame":
            table = next(
                (node for node in shape.iter() if node.tag.rsplit("}", 1)[-1] == "tbl"),
                None,
            )
            if table is None:
                continue
            rows: list[list[str]] = []
            for row in table:
                if row.tag.rsplit("}", 1)[-1] != "tr":
                    continue
                cells: list[str] = []
                for cell in row:
                    if cell.tag.rsplit("}", 1)[-1] != "tc":
                        continue
                    value = " ".join(
                        node.text.strip()
                        for node in cell.iter()
                        if node.tag.rsplit("}", 1)[-1] == "t" and node.text and node.text.strip()
                    )
                    cells.append(value)
                if any(cells):
                    rows.append(cells)
            if rows:
                table_number += 1
                width = max(len(row) for row in rows)
                output.append(f"[Table {table_number}: {len(rows)} rows × {width} columns]")
                output.extend(" | ".join(row + [""] * (width - len(row))) for row in rows)
    return "\n".join(output)


def _extract_office(path: Path, suffix: str) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > 5000 or sum(info.file_size for info in infos) > 100 * 1024 * 1024:
                raise AttachmentProcessingError("The Office document expands beyond the safe extraction limit.")
            if any(info.compress_size and info.file_size / info.compress_size > 200 for info in infos):
                raise AttachmentProcessingError("The Office document has an unsafe compression ratio.")
            names = archive.namelist()
            if suffix == ".docx":
                document = archive.read("word/document.xml") if "word/document.xml" in names else b""
                parts = [_extract_docx_part(document)] if document else []
                parts.extend(
                    _xml_text(archive.read(n), {"t"})
                    for n in sorted(names)
                    if re.fullmatch(r"word/header\d+\.xml|word/footer\d+\.xml", n)
                )
                return "\n\n".join(part for part in parts if part)
            if suffix == ".pptx":
                slides = sorted(
                    (n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                    key=lambda n: int(re.search(r"slide(\d+)", n).group(1)),
                )
                return "\n\n".join(
                    f"Slide {i + 1}\n" + _extract_pptx_slide(archive.read(name))
                    for i, name in enumerate(slides)
                )
            if suffix == ".xlsx":
                shared = []
                if "xl/sharedStrings.xml" in names:
                    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                    shared = [
                        "".join(node.text or "" for node in item.iter() if node.tag.rsplit("}", 1)[-1] == "t")
                        for item in root
                    ]

                # Keep workbook-defined sheet names and map them to their XML parts.
                sheet_names: dict[str, str] = {}
                if "xl/workbook.xml" in names:
                    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
                    relationships = {}
                    if "xl/_rels/workbook.xml.rels" in names:
                        rel_root = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
                        relationships = {
                            item.attrib.get("Id", ""): item.attrib.get("Target", "")
                            for item in rel_root
                        }
                    for sheet in workbook.iter():
                        if sheet.tag.rsplit("}", 1)[-1] != "sheet":
                            continue
                        rel_id = next((value for key, value in sheet.attrib.items() if key.rsplit("}", 1)[-1] == "id"), "")
                        target = relationships.get(rel_id, "")
                        if target:
                            normalized = target.lstrip("/")
                            if not normalized.startswith("xl/"):
                                normalized = "xl/" + normalized
                            sheet_names[normalized] = sheet.attrib.get("name") or f"Sheet {len(sheet_names) + 1}"

                sheets = sorted(
                    (n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
                    key=lambda n: int(re.search(r"sheet(\d+)", n).group(1)),
                )
                output = []
                for index, name in enumerate(sheets):
                    root = ET.fromstring(archive.read(name))
                    sheet_name = sheet_names.get(name, f"Sheet {index + 1}")
                    rows = []
                    for row in root.iter():
                        if row.tag.rsplit("}", 1)[-1] != "row":
                            continue
                        row_number = row.attrib.get("r", str(len(rows) + 1))
                        cells_by_column: dict[int, tuple[str, str]] = {}
                        max_column = 0
                        for cell in row:
                            if cell.tag.rsplit("}", 1)[-1] != "c":
                                continue
                            address = cell.attrib.get("r", "")
                            match = re.match(r"([A-Z]+)(\d+)", address.upper())
                            if not match:
                                continue
                            column_number = 0
                            for letter in match.group(1):
                                column_number = column_number * 26 + ord(letter) - 64
                            value_node = next((x for x in cell if x.tag.rsplit("}", 1)[-1] == "v"), None)
                            value = value_node.text if value_node is not None else ""
                            if cell.attrib.get("t") == "inlineStr":
                                value = "".join(
                                    node.text or ""
                                    for node in cell.iter()
                                    if node.tag.rsplit("}", 1)[-1] == "t"
                                )
                            if cell.attrib.get("t") == "s" and value:
                                try:
                                    value = shared[int(value)]
                                except (ValueError, IndexError):
                                    value = ""
                            cells_by_column[column_number] = (address, value)
                            max_column = max(max_column, column_number)
                        if not max_column:
                            continue
                        cells = []
                        for column_number in range(1, max_column + 1):
                            address, value = cells_by_column.get(column_number, ("", ""))
                            column_name = ""
                            current = column_number
                            while current:
                                current, remainder = divmod(current - 1, 26)
                                column_name = chr(65 + remainder) + column_name
                            cells.append({
                                "address": address or f"{column_name}{row_number}",
                                "value": value,
                            })
                        rows.append({"row": int(row_number), "cells": cells})
                    output.append(
                        f"Sheet: {sheet_name}\n"
                        "[Rows preserve Excel row numbers, cell addresses and empty cells; values are plain text.]\n"
                        + "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
                    )
                return "\n\n".join(output)
    except zipfile.BadZipFile as exc:
        raise AttachmentProcessingError("The Office document is not a valid ZIP-based document.") from exc
    except ET.ParseError as exc:
        raise AttachmentProcessingError("The Office document contains invalid XML.") from exc
    return ""


class _VisibleHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style", "noscript"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style", "noscript"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


def _extract_pdf_text_and_scanned_pages(path: str | Path) -> tuple[str, list[int], int]:
    """Extract PDF text and return zero-based page indexes with no text layer."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise AttachmentProcessingError(
            "PDF reading needs pypdf. Install backend/requirements-attachments.txt."
        ) from exc
    reader = PdfReader(str(path), strict=False)
    if len(reader.pages) > 500:
        raise AttachmentProcessingError("PDFs are limited to 500 pages for chat extraction.")
    pages: list[str] = []
    scanned_pages: list[int] = []
    extracted_chars = 0
    for index, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        if text.strip():
            part = f"[Page {index + 1}]\n{text}"
            pages.append(part)
            extracted_chars += len(part)
        else:
            scanned_pages.append(index)
        if extracted_chars >= MAX_EXTRACTED_CHARS:
            break
    return "\n\n".join(pages)[:MAX_EXTRACTED_CHARS], scanned_pages, len(reader.pages)


def render_pdf_pages(path: str | Path, page_indexes: list[int], limit: int) -> list[dict[str, Any]]:
    """Render selected scanned PDF pages as bounded JPEGs for vision-capable Ollama models."""
    if limit <= 0 or not page_indexes:
        return []
    try:
        import pypdfium2 as pdfium
        from PIL import Image
    except ImportError as exc:
        raise AttachmentProcessingError(
            "This PDF contains scanned pages. Visual PDF reading needs pypdfium2 and Pillow; "
            "install backend/requirements-attachments.txt."
        ) from exc
    rendered: list[dict[str, Any]] = []
    document = None
    try:
        source = _safe_upload_path(path)
        document = pdfium.PdfDocument(str(source))
        if len(document) > 500:
            raise AttachmentProcessingError("PDFs are limited to 500 pages for chat extraction.")
        for page_index in page_indexes[:limit]:
            if page_index < 0 or page_index >= len(document):
                continue
            page = document[page_index]
            bitmap = None
            image = None
            try:
                page_width, page_height = page.get_size()
                if page_width * 1.25 * page_height * 1.25 > 50_000_000:
                    raise AttachmentProcessingError("A rendered PDF page exceeds the safe image-size limit.")
                bitmap = page.render(scale=1.25)
                source_image = bitmap.to_pil()
                try:
                    image = source_image.convert("RGB")
                finally:
                    source_image.close()
                if image.width * image.height > 50_000_000:
                    raise AttachmentProcessingError("A rendered PDF page exceeds the safe image-size limit.")
                image.thumbnail((MAX_IMAGE_EDGE, MAX_IMAGE_EDGE), Image.Resampling.LANCZOS)
                buffer = io.BytesIO()
                image.save(buffer, format="JPEG", quality=82, optimize=True)
                if buffer.tell() > MAX_IMAGE_BYTES:
                    buffer = io.BytesIO()
                    image.save(buffer, format="JPEG", quality=70, optimize=True)
                if buffer.tell() > MAX_IMAGE_BYTES:
                    raise AttachmentProcessingError(
                        f"PDF page {page_index + 1} is too detailed to prepare within the image limit."
                    )
                rendered.append({
                    "page": page_index + 1,
                    "base64": base64.b64encode(buffer.getvalue()).decode("ascii"),
                })
            finally:
                if image is not None:
                    image.close()
                if bitmap is not None:
                    bitmap.close()
                page.close()
    except AttachmentProcessingError:
        raise
    except Exception as exc:
        raise AttachmentProcessingError(f"Could not render scanned PDF pages: {exc}") from exc
    finally:
        if document is not None:
            document.close()
    return rendered

def extract_document_text(path: str | Path) -> str:
    source = _safe_upload_path(path)
    suffix = source.suffix.lower()
    try:
        if suffix == ".pdf":
            result, _, _ = _extract_pdf_text_and_scanned_pages(source)
        elif suffix in {".docx", ".pptx", ".xlsx"}:
            result = _extract_office(source, suffix)
        elif suffix in CODE_EXTENSIONS:
            # Decode source bytes directly so CRLF/LF line endings and indentation
            # survive; do not normalize or reformat the original source.
            result = source.read_bytes().decode("utf-8-sig")
        elif suffix in {".txt", ".md", ".csv", ".tsv", ".json", ".xml"}:
            raw = source.read_text(encoding="utf-8-sig", errors="replace")
            if suffix == ".json":
                try:
                    raw = json.dumps(json.loads(raw), ensure_ascii=False, indent=2)
                except json.JSONDecodeError:
                    pass
            elif suffix in {".csv", ".tsv"}:
                delimiter = "\t" if suffix == ".tsv" else ","
                rows = list(csv.reader(io.StringIO(raw), delimiter=delimiter))
                raw = "[Tabular data represented as JSON row arrays; each array preserves cell boundaries and empty cells.]\n" + "\n".join(
                    json.dumps(row, ensure_ascii=False) for row in rows
                )
            elif suffix == ".xml":
                raw = _xml_text(raw.encode("utf-8"))
            result = raw
        elif suffix == ".html":
            parser = _VisibleHTML()
            parser.feed(source.read_text(encoding="utf-8-sig", errors="replace"))
            result = "\n".join(parser.parts)
        else:
            raise AttachmentProcessingError("This attachment is not a supported document.")
    except (OSError, UnicodeError, zipfile.BadZipFile) as exc:
        raise AttachmentProcessingError(f"Could not read {source.name}: {exc}") from exc
    return result[:MAX_EXTRACTED_CHARS]


def _chunks(text: str, size: int = 1200, overlap: int = 160) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > size:
            if current:
                chunks.append(current)
                current = ""
            start = 0
            while start < len(paragraph):
                chunks.append(paragraph[start:start + size])
                start += size - overlap
            continue
        if current and len(current) + len(paragraph) + 2 > size:
            chunks.append(current)
            current = paragraph
        else:
            current = (current + "\n\n" + paragraph).strip()
    if current:
        chunks.append(current)
    return chunks


def select_relevant_text(text: str, query: str, limit: int = MAX_CONTEXT_CHARS) -> str:
    """Select relevant chunks with bounded BM25-style lexical ranking.

    Phrase matches and heading-like lines receive a small boost. Selected
    passages return in source order. This is local lexical retrieval, not
    semantic embeddings.
    """
    if len(text) <= limit:
        return text
    chunks = _chunks(text)
    def tokens(value: str) -> list[str]:
        return re.findall(r"[\w]{2,}", value.lower())

    stop_words = {
        "the", "and", "for", "are", "was", "were", "with", "that", "this",
        "from", "into", "onto", "your", "you", "can", "could", "would",
        "should", "what", "when", "where", "which", "who", "how", "why",
        "does", "did", "has", "have", "had", "its", "their", "there",
        "about", "please", "tell", "show", "find", "explain", "document",
        "file", "attached", "attachment",
    }
    query_tokens = [term for term in tokens(query) if term not in stop_words]
    if not query_tokens:
        query_tokens = tokens(query)
    if not query_tokens:
        return text[:limit]

    frequencies = [tokens(chunk) for chunk in chunks]
    document_frequency: dict[str, int] = {}
    for words in frequencies:
        for term in set(words):
            document_frequency[term] = document_frequency.get(term, 0) + 1
    average_length = sum(map(len, frequencies)) / max(1, len(frequencies))
    query_phrase = " ".join(query_tokens)
    ranked: list[tuple[float, int, str]] = []
    for index, (chunk, words) in enumerate(zip(chunks, frequencies)):
        counts: dict[str, int] = {}
        for term in words:
            counts[term] = counts.get(term, 0) + 1
        length_norm = 0.25 + 0.75 * len(words) / max(1.0, average_length)
        score = 0.0
        for term in query_tokens:
            tf = counts.get(term, 0)
            if not tf:
                continue
            df = document_frequency.get(term, 0)
            inverse = max(0.0, math.log(1 + (len(chunks) - df + 0.5) / (df + 0.5)))
            score += inverse * (tf * 2.2) / (tf + 1.2 * length_norm)
        lowered = " ".join(words)
        if len(query_phrase) >= 5 and query_phrase in lowered:
            score += 2.0
        if any(line.strip().startswith(("#", "[Page", "[Table", "Slide ")) for line in chunk.splitlines()):
            score *= 1.08
        ranked.append((score, index, chunk))

    ranked.sort(key=lambda item: (-item[0], item[1]))
    selected: list[tuple[int, str]] = []
    used = 0
    for _score, index, chunk in ranked:
        separator_cost = 30 if selected else 0
        if len(chunk) + separator_cost > limit - used:
            continue
        selected.append((index, chunk))
        used += len(chunk) + separator_cost
        if used >= limit:
            break
    if not selected:
        return text[:limit]
    selected.sort(key=lambda item: item[0])
    return "\n\n[… relevant sections selected …]\n\n".join(chunk for _, chunk in selected)


def preprocess_image(path: str | Path) -> dict[str, Any]:
    """Correct EXIF orientation and downscale/compress an image in memory."""
    source = _safe_upload_path(path)
    try:
        from PIL import Image, ImageOps
        Image.MAX_IMAGE_PIXELS = 50_000_000
    except ImportError as exc:
        raise AttachmentProcessingError(
            "Image preprocessing needs Pillow. Install backend/requirements-attachments.txt."
        ) from exc
    try:
        with Image.open(source) as opened:
            if opened.width * opened.height > 50_000_000:
                raise AttachmentProcessingError("Images larger than 50 megapixels cannot be processed safely.")
            image = ImageOps.exif_transpose(opened)
            image.thumbnail((MAX_IMAGE_EDGE, MAX_IMAGE_EDGE), Image.Resampling.LANCZOS)
            if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
                rgba = image.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.getchannel("A"))
                image = background
            elif image.mode != "RGB":
                image = image.convert("RGB")
            quality = 88
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=quality, optimize=True)
            while buffer.tell() > MAX_IMAGE_BYTES and quality > 62:
                quality -= 6
                buffer = io.BytesIO()
                image.save(buffer, format="JPEG", quality=quality, optimize=True)
            if buffer.tell() > MAX_IMAGE_BYTES:
                raise AttachmentProcessingError("The image is too detailed to prepare within the processing limit.")
            data = buffer.getvalue()
            return {
                "mime_type": "image/jpeg",
                "width": image.width,
                "height": image.height,
                "size_bytes": len(data),
                "base64": base64.b64encode(data).decode("ascii"),
            }
    except AttachmentProcessingError:
        raise
    except Exception as exc:
        raise AttachmentProcessingError(f"Could not preprocess image {source.name}: {exc}") from exc


def _ffmpeg_executable() -> str:
    """Resolve a bundled imageio-ffmpeg binary or a system ffmpeg executable."""
    configured = os.getenv("AERIS_FFMPEG_PATH", "").strip()
    if configured:
        candidate = Path(configured).expanduser()
        if candidate.is_file():
            return str(candidate)
        resolved = shutil.which(configured)
        if resolved:
            return resolved
        raise AttachmentProcessingError("AERIS_FFMPEG_PATH does not point to an executable ffmpeg binary.")
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        executable = shutil.which("ffmpeg")
        if executable:
            return executable
    raise AttachmentProcessingError(
        "Audio/video processing needs FFmpeg. Install backend/requirements-attachments.txt "
        "or install FFmpeg and add it to PATH."
    )


def _probe_media(path: str | Path) -> dict[str, Any]:
    """Read duration and stream presence from FFmpeg's input metadata."""
    source = _safe_upload_path(path)
    executable = _ffmpeg_executable()
    try:
        result = subprocess.run(
            [executable, "-hide_banner", "-i", str(source)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise AttachmentProcessingError("Timed out while inspecting the media file.") from exc
    except OSError as exc:
        raise AttachmentProcessingError(f"Could not start FFmpeg: {exc}") from exc
    details = (result.stderr or "") + "\n" + (result.stdout or "")
    duration_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", details)
    duration = None
    if duration_match:
        hours, minutes, seconds = duration_match.groups()
        duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    return {
        "duration": duration,
        "has_video": bool(re.search(r"Stream #\S+.*Video:", details, re.IGNORECASE)),
        "has_audio": bool(re.search(r"Stream #\S+.*Audio:", details, re.IGNORECASE)),
        "details": details[-3000:],
    }


def _format_media_timestamp(seconds: float) -> str:
    value = max(0, int(seconds))
    hours, remainder = divmod(value, 3600)
    minutes, whole_seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d}"


def extract_video_frames(path: str | Path, limit: int = MAX_IMAGES_PER_MESSAGE) -> list[dict[str, Any]]:
    """Sample up to four evenly distributed, bounded JPEG frames from a video."""
    source = _safe_upload_path(path)
    if limit <= 0:
        return []
    metadata = _probe_media(source)
    if not metadata["has_video"]:
        raise AttachmentProcessingError("The uploaded video does not contain a readable video stream.")
    duration = metadata.get("duration")
    if not isinstance(duration, (int, float)) or duration <= 0:
        raise AttachmentProcessingError("FFmpeg could not determine the video's duration.")
    if duration > MAX_VIDEO_DURATION_SECONDS:
        raise AttachmentProcessingError(
            f"Videos are limited to {MAX_VIDEO_DURATION_SECONDS // 60} minutes for chat analysis."
        )
    executable = _ffmpeg_executable()
    fractions = (0.05, 0.35, 0.65, 0.95)
    frames: list[dict[str, Any]] = []
    for fraction in fractions[:min(limit, MAX_IMAGES_PER_MESSAGE)]:
        timestamp = min(max(0.0, duration * fraction), max(0.0, duration - 0.05))
        try:
            result = subprocess.run(
                [
                    executable, "-hide_banner", "-loglevel", "error",
                    "-ss", f"{timestamp:.3f}", "-i", str(source),
                    "-frames:v", "1", "-vf",
                    f"scale={MAX_IMAGE_EDGE}:{MAX_IMAGE_EDGE}:force_original_aspect_ratio=decrease",
                    "-q:v", "7", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1",
                ],
                capture_output=True,
                timeout=45,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AttachmentProcessingError("Timed out while extracting a video frame.") from exc
        except OSError as exc:
            raise AttachmentProcessingError(f"Could not extract a video frame: {exc}") from exc
        data = result.stdout or b""
        if result.returncode != 0 or not data.startswith(b"\xff\xd8"):
            continue
        if len(data) > MAX_IMAGE_BYTES:
            raise AttachmentProcessingError("A sampled video frame exceeds the 3 MB image processing limit.")
        frames.append({
            "timestamp": _format_media_timestamp(timestamp),
            "seconds": round(timestamp, 3),
            "base64": base64.b64encode(data).decode("ascii"),
        })
    if not frames:
        raise AttachmentProcessingError("FFmpeg could not extract readable frames from this video.")
    return frames


def _transcribe_wav(path: str | Path) -> str:
    """Transcribe a normalized WAV using an explicitly configured local Whisper model."""
    global _WHISPER_MODEL, _WHISPER_MODEL_PATH
    configured = os.getenv("AERIS_WHISPER_MODEL", "").strip()
    if not configured:
        raise AttachmentProcessingError(
            "Audio transcription is not configured. Set AERIS_WHISPER_MODEL to a local "
            "faster-whisper model directory and install backend/requirements-attachments.txt."
        )
    model_path = Path(configured).expanduser().resolve()
    if not model_path.is_dir():
        raise AttachmentProcessingError(
            "AERIS_WHISPER_MODEL must point to an existing local faster-whisper model directory. "
            "AERIS will not download speech models automatically."
        )
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise AttachmentProcessingError(
            "Audio transcription needs faster-whisper. Install backend/requirements-attachments.txt."
        ) from exc
    with _WHISPER_LOCK:
        if _WHISPER_MODEL is None or _WHISPER_MODEL_PATH != str(model_path):
            try:
                # CPU int8 keeps speech recognition away from the Ollama/ComfyUI GPU slot.
                _WHISPER_MODEL = WhisperModel(str(model_path), device="cpu", compute_type="int8")
                _WHISPER_MODEL_PATH = str(model_path)
            except Exception as exc:
                raise AttachmentProcessingError(f"Could not load the local Whisper model: {exc}") from exc
        model = _WHISPER_MODEL
    try:
        segments, _info = model.transcribe(
            str(path), beam_size=3, vad_filter=True, condition_on_previous_text=False
        )
        output = []
        used = 0
        for segment in segments:
            text = str(getattr(segment, "text", "")).strip()
            if not text:
                continue
            start = _format_media_timestamp(float(getattr(segment, "start", 0.0)))
            end = _format_media_timestamp(float(getattr(segment, "end", 0.0)))
            line = f"[{start}–{end}] {text}"
            if used + len(line) + 1 > MAX_TRANSCRIPT_CHARS:
                output.append("[Transcript truncated to the configured character limit.]")
                break
            output.append(line)
            used += len(line) + 1
        return "\n".join(output) if output else "[No speech was detected in this audio.]"
    except AttachmentProcessingError:
        raise
    except Exception as exc:
        raise AttachmentProcessingError(f"Audio transcription failed: {exc}") from exc


def transcribe_audio(path: str | Path) -> str:
    """Normalize an uploaded audio file and transcribe it with the local Whisper model."""
    source = _safe_upload_path(path)
    metadata = _probe_media(source)
    if not metadata["has_audio"]:
        raise AttachmentProcessingError("The uploaded audio file does not contain a readable audio stream.")
    duration = metadata.get("duration")
    if not isinstance(duration, (int, float)) or duration <= 0:
        raise AttachmentProcessingError("FFmpeg could not determine the audio duration.")
    if duration > MAX_AUDIO_DURATION_SECONDS:
        raise AttachmentProcessingError("Audio recordings are limited to 30 minutes for chat transcription.")
    executable = _ffmpeg_executable()
    with tempfile.TemporaryDirectory(prefix="aeris-audio-") as temp_dir:
        wav_path = Path(temp_dir) / "normalized.wav"
        try:
            result = subprocess.run(
                [
                    executable, "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(source), "-vn", "-ac", "1", "-ar", "16000",
                    "-c:a", "pcm_s16le", str(wav_path),
                ],
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AttachmentProcessingError("Timed out while preparing audio for transcription.") from exc
        except OSError as exc:
            raise AttachmentProcessingError(f"Could not prepare audio for transcription: {exc}") from exc
        if result.returncode != 0 or not wav_path.is_file():
            detail = (result.stderr or "Unknown FFmpeg error")[-500:]
            raise AttachmentProcessingError(f"Could not decode the audio file: {detail}")
        return _transcribe_wav(wav_path)


def _transcribe_video_audio(path: str | Path) -> str | None:
    """Best-effort transcription of a video's audio track; visual analysis can continue without it."""
    metadata = _probe_media(path)
    if not metadata["has_audio"]:
        return None
    duration = metadata.get("duration")
    if not isinstance(duration, (int, float)) or duration <= 0:
        return "[Audio track present, but its duration could not be determined.]"
    if duration > MAX_AUDIO_DURATION_SECONDS:
        return "[Audio track was not transcribed because it exceeds the 30-minute transcription limit.]"
    executable = _ffmpeg_executable()
    try:
        with tempfile.TemporaryDirectory(prefix="aeris-video-audio-") as temp_dir:
            wav_path = Path(temp_dir) / "audio.wav"
            result = subprocess.run(
                [
                    executable, "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(_safe_upload_path(path)), "-vn", "-ac", "1", "-ar", "16000",
                    "-t", str(MAX_AUDIO_DURATION_SECONDS), "-c:a", "pcm_s16le", str(wav_path),
                ],
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
            if result.returncode != 0 or not wav_path.is_file():
                return "[Audio track was detected but could not be decoded for transcription.]"
            try:
                return _transcribe_wav(wav_path)
            except AttachmentProcessingError as exc:
                return f"[Video audio was not transcribed: {exc}]"
    except (OSError, subprocess.TimeoutExpired):
        return "[Video audio was detected but could not be prepared for transcription.]"


def prepare_chat_attachments(
    items: list[dict[str, Any]],
    query: str,
    selected_tables: dict[str, str] | None = None,
) -> tuple[str, list[str]]:
    """Return bounded text context and ordered image/video-frame payloads for Ollama."""
    documents: list[str] = []
    images: list[str] = []
    visual_sources: list[str] = []
    per_file_budget = max(400, MAX_CONTEXT_CHARS // max(1, len(items)))
    for item in items:
        path = item.get("storage_path")
        name = item.get("original_name") or "attachment"
        suffix = Path(name).suffix.lower()
        selected_table = (selected_tables or {}).get(str(item.get("id") or ""))
        if selected_table:
            try:
                selection_data = json.loads(selected_table)
            except json.JSONDecodeError as exc:
                raise AttachmentProcessingError("The selected table range is not valid structured data.") from exc
            if (
                suffix not in {".csv", ".tsv"}
                or not isinstance(selection_data, dict)
                or selection_data.get("type") != "aeris.table-selection.v1"
                or not isinstance(selection_data.get("ranges"), list)
                or not selection_data["ranges"]
            ):
                raise AttachmentProcessingError("A table selection must reference a CSV/TSV attachment and contain valid selected ranges.")
            documents.append(
                f"[User-selected table cells from {name}; only the selected ranges are supplied below.]\n"
                + json.dumps(selection_data, ensure_ascii=False)
            )
            continue
        if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
            if len(images) >= MAX_IMAGES_PER_MESSAGE:
                raise AttachmentProcessingError(
                    f"A maximum of {MAX_IMAGES_PER_MESSAGE} visual frames/images can be sent in one message."
                )
            images.append(preprocess_image(path)["base64"])
            visual_sources.append(name)
        elif suffix in {".mp4", ".mov", ".mkv", ".webm"}:
            remaining = MAX_IMAGES_PER_MESSAGE - len(images)
            metadata = _probe_media(path)
            frames = extract_video_frames(path, remaining) if remaining else []
            for frame in frames:
                images.append(frame["base64"])
                visual_sources.append(f"{name} at {frame['timestamp']}")
            duration = metadata.get("duration")
            duration_text = f"{duration:.1f} seconds" if isinstance(duration, (int, float)) else "unknown duration"
            parts = [
                f"[Video: {name}; duration {duration_text}; {len(frames)} representative frames sampled.]"
            ]
            if frames:
                parts.append(
                    "[Sampled frame timestamps: "
                    + ", ".join(frame["timestamp"] for frame in frames)
                    + ". The visual frame payloads follow in this order.]"
                )
            if metadata.get("has_audio"):
                transcript = _transcribe_video_audio(path)
                if transcript:
                    parts.append("[Video audio transcript with segment timestamps]\n" + transcript)
            documents.append("\n".join(parts))
        elif suffix in {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".aac"}:
            transcript = transcribe_audio(path)
            documents.append(f"[Audio transcript: {name}]\n{transcript}")
        elif suffix == ".pdf":
            text, scanned_pages, total_pages = _extract_pdf_text_and_scanned_pages(_safe_upload_path(path))
            parts = []
            if text.strip():
                parts.append(select_relevant_text(text, query, limit=per_file_budget))
            if scanned_pages:
                remaining = MAX_IMAGES_PER_MESSAGE - len(images)
                rendered = render_pdf_pages(path, scanned_pages, remaining) if remaining else []
                for page in rendered:
                    images.append(page["base64"])
                    visual_sources.append(f"{name}, page {page['page']}")
                if rendered:
                    parts.append(
                        "[Scanned PDF pages rendered for visual analysis: "
                        + ", ".join(str(page["page"]) for page in rendered)
                        + ".]"
                    )
                omitted = len(scanned_pages) - len(rendered)
                if omitted > 0:
                    parts.append(
                        f"[{omitted} additional scanned page(s) were not attached because the per-message visual limit is {MAX_IMAGES_PER_MESSAGE} images.]"
                    )
            if not parts:
                parts.append("[No extractable text or scanned page images were available.]")
            documents.append(f"[Document: {name} · {total_pages} page(s)]\n" + "\n".join(parts))
        else:
            text = extract_document_text(path)
            if not text.strip():
                documents.append(f"[{name}: no extractable text was found.]")
            elif suffix in CODE_EXTENSIONS:
                if len(text) > per_file_budget:
                    notice = f"[Source truncated: {len(text) - per_file_budget} additional characters were not included to fit the chat context budget.]\n"
                    source = notice + text[:max(0, per_file_budget - len(notice))]
                else:
                    source = text
                documents.append(f"[Source code: {name}; original line breaks and indentation preserved]\n{source}")
            else:
                relevant = select_relevant_text(text, query, limit=per_file_budget)
                documents.append(f"[Document: {name}]\n{relevant}")
    if visual_sources:
        documents.append(
            "[Visual attachments are supplied to the model in this order: "
            + "; ".join(visual_sources)
            + ".]"
        )
    context = "\n\n".join(documents)
    if len(context) > MAX_CONTEXT_CHARS:
        context = context[:MAX_CONTEXT_CHARS] + "\n[… document/media context truncated to fit the chat budget …]"
    return context, images
