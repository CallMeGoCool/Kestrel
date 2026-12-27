"""Document extraction and bounded image preprocessing for chat attachments.

Original uploads are immutable. This module only reads originals and creates
in-memory, model-ready derivatives for the active request.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import re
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


class AttachmentProcessingError(ValueError):
    """An attachment could not be safely prepared for model context."""


def _safe_upload_path(storage_path: str | Path) -> Path:
    root = (DATA_ROOT / "files" / "uploads").resolve()
    candidate = Path(storage_path).resolve()
    if root not in candidate.parents or not candidate.is_file():
        raise AttachmentProcessingError("The attachment is missing from AERIS storage.")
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
                parts = sorted(n for n in names if re.fullmatch(r"word/document.xml|word/header\d+\.xml|word/footer\d+\.xml", n))
                return "\n".join(_xml_text(archive.read(n), {"t"}) for n in parts)
            if suffix == ".pptx":
                slides = sorted(
                    (n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                    key=lambda n: int(re.search(r"slide(\d+)", n).group(1)),
                )
                return "\n\n".join(
                    f"Slide {i + 1}\n" + _xml_text(archive.read(name), {"t"})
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
                sheets = sorted(
                    (n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
                    key=lambda n: int(re.search(r"sheet(\d+)", n).group(1)),
                )
                output = []
                for index, name in enumerate(sheets):
                    root = ET.fromstring(archive.read(name))
                    rows = []
                    for row in root.iter():
                        if row.tag.rsplit("}", 1)[-1] != "row":
                            continue
                        cells = []
                        for cell in row:
                            if cell.tag.rsplit("}", 1)[-1] != "c":
                                continue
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
                            cells.append(f"{cell.attrib.get('r', '')}={value}")
                        if cells:
                            rows.append(" | ".join(cells))
                    output.append(f"Sheet {index + 1}\n" + "\n".join(rows))
                return "\n\n".join(output)
    except zipfile.BadZipFile as exc:
        raise AttachmentProcessingError("The Office document is not a valid ZIP-based document.") from exc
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
        elif suffix in {".txt", ".md", ".csv", ".json", ".xml"}:
            raw = source.read_text(encoding="utf-8-sig", errors="replace")
            if suffix == ".json":
                try:
                    raw = json.dumps(json.loads(raw), ensure_ascii=False, indent=2)
                except json.JSONDecodeError:
                    pass
            elif suffix == ".csv":
                rows = list(csv.reader(io.StringIO(raw)))
                raw = "\n".join(" | ".join(row) for row in rows)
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
    """Rank document chunks by query-term overlap, preserving source order in output."""
    if len(text) <= limit:
        return text
    chunks = _chunks(text)
    terms = {term for term in re.findall(r"[\w]{2,}", query.lower())}
    ranked = []
    for index, chunk in enumerate(chunks):
        words = set(re.findall(r"[\w]{2,}", chunk.lower()))
        score = len(terms & words)
        ranked.append((score, index, chunk))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    selected = []
    used = 0
    for score, index, chunk in ranked:
        if selected and used + len(chunk) + 30 > limit:
            continue
        if len(chunk) > limit - used:
            continue
        selected.append((index, chunk))
        used += len(chunk) + 30
        if used >= limit:
            break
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


def prepare_chat_attachments(items: list[dict[str, Any]], query: str) -> tuple[str, list[str]]:
    """Return bounded document context and base64 image payloads for Ollama."""
    documents: list[str] = []
    images: list[str] = []
    visual_sources: list[str] = []
    for item in items:
        path = item.get("storage_path")
        name = item.get("original_name") or "attachment"
        suffix = Path(name).suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
            if len(images) >= MAX_IMAGES_PER_MESSAGE:
                raise AttachmentProcessingError(f"A maximum of {MAX_IMAGES_PER_MESSAGE} images can be attached to one message.")
            images.append(preprocess_image(path)["base64"])
            visual_sources.append(name)
        elif suffix == ".pdf":
            text, scanned_pages, total_pages = _extract_pdf_text_and_scanned_pages(_safe_upload_path(path))
            parts = []
            if text.strip():
                parts.append(select_relevant_text(text, query))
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
            else:
                relevant = select_relevant_text(text, query)
                documents.append(f"[Document: {name}]\n{relevant}")
    if visual_sources:
        documents.append(
            "[Visual attachments are supplied to the model in this order: "
            + "; ".join(visual_sources)
            + ".]"
        )
    context = "\n\n".join(documents)
    if len(context) > MAX_CONTEXT_CHARS:
        context = context[:MAX_CONTEXT_CHARS] + "\n[… document context truncated to fit the chat budget …]"
    return context, images
