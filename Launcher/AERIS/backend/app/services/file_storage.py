"""Safe local file storage for AERIS chat attachments."""
from __future__ import annotations

import json
import mimetypes
import os
import re
import uuid
from pathlib import Path
from typing import Any, Iterable

from app.database import DATA_ROOT, connect
from app.chat.conversations import get_conversation


MAX_UPLOAD_BYTES = 25 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024
CODE_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".c", ".h", ".cc", ".cpp", ".hpp",
    ".cs", ".java", ".go", ".rs", ".rb", ".php", ".swift", ".kt", ".kts",
    ".sh", ".bash", ".ps1", ".bat", ".sql", ".r", ".lua", ".pl", ".vue", ".svelte",
    ".yaml", ".yml", ".toml", ".ini",
}
ALLOWED_EXTENSIONS = {
    ".pdf", ".docx", ".pptx", ".xlsx",
    ".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", *CODE_EXTENSIONS,
    ".png", ".jpg", ".jpeg", ".webp",
    ".mp4", ".mov", ".mkv", ".webm",
    ".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".aac",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".aac"}
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS
DOCUMENT_EXTENSIONS = ALLOWED_EXTENSIONS - IMAGE_EXTENSIONS - MEDIA_EXTENSIONS


class FileUploadError(ValueError):
    """An attachment failed validation or storage."""


def _safe_name(filename: str) -> tuple[str, str]:
    if not isinstance(filename, str) or not filename.strip():
        raise FileUploadError("A filename is required.")
    # Treat both slash styles as path separators, including Windows paths.
    leaf = filename.replace("\\", "/").split("/")[-1].strip()
    leaf = re.sub(r"[\x00-\x1f\x7f]", "", leaf)
    suffix = Path(leaf).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise FileUploadError(
            "Unsupported file type. Supported: PDF, DOCX, PPTX, XLSX, "
            "TXT, Markdown, CSV, JSON, XML, HTML, source-code/configuration files, PNG, JPG, WEBP, MP4, MOV, MKV, WEBM, WAV, MP3, M4A, FLAC, OGG, OPUS and AAC."
        )
    stem = Path(leaf).stem.strip() or "attachment"
    return (stem[:120] + suffix, suffix)


def _validate_signature(data: bytes, suffix: str) -> None:
    if not data:
        raise FileUploadError("The uploaded file is empty.")
    if suffix == ".pdf" and not data.startswith(b"%PDF-"):
        raise FileUploadError("The file does not have a valid PDF signature.")
    if suffix == ".png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise FileUploadError("The file does not have a valid PNG signature.")
    if suffix in {".jpg", ".jpeg"} and not data.startswith(b"\xff\xd8\xff"):
        raise FileUploadError("The file does not have a valid JPEG signature.")
    if suffix == ".webp" and not (data.startswith(b"RIFF") and data[8:12] == b"WEBP"):
        raise FileUploadError("The file does not have a valid WEBP signature.")
    if suffix in {".docx", ".pptx", ".xlsx"} and not data.startswith(b"PK\x03\x04"):
        raise FileUploadError("The file does not have a valid Office Open XML signature.")
    if suffix in ({".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html"} | CODE_EXTENSIONS):
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise FileUploadError("Text files must use UTF-8 encoding.") from exc
    if suffix == ".wav" and not (data.startswith(b"RIFF") and data[8:12] == b"WAVE"):
        raise FileUploadError("The file does not have a valid WAV signature.")
    if suffix == ".flac" and not data.startswith(b"fLaC"):
        raise FileUploadError("The file does not have a valid FLAC signature.")
    if suffix in {".ogg", ".opus"} and not data.startswith(b"OggS"):
        raise FileUploadError("The file does not have a valid OGG/Opus signature.")
    if suffix == ".mp3" and not (
        data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0)
    ):
        raise FileUploadError("The file does not have a valid MP3 signature.")
    if suffix == ".aac" and not (
        len(data) > 1 and data[0] == 0xFF and data[1] & 0xF6 == 0xF0
    ):
        raise FileUploadError("The file does not have a valid AAC signature.")
    if suffix in {".m4a", ".mp4", ".mov"} and b"ftyp" not in data[:32]:
        raise FileUploadError("The file does not have a valid ISO Base Media (M4A/MP4/MOV) signature.")
    if suffix in {".mkv", ".webm"} and not data.startswith(b"\x1a\x45\xdf\xa3"):
        raise FileUploadError("The file does not have a valid Matroska/WebM signature.")


def _serialize(row) -> dict[str, Any]:
    result = dict(row)
    result["metadata"] = json.loads(result.pop("metadata_json", "{}"))
    result.pop("storage_path", None)
    return result


def save_upload(
    conversation_id: str,
    filename: str,
    content: bytes,
    content_type: str | None = None,
    *,
    path: str | Path | None = None,
    data_root: str | Path | None = None,
) -> dict[str, Any]:
    """Validate and persist one attachment, linking it to its conversation."""
    if not get_conversation(conversation_id, path=path):
        raise LookupError("Conversation not found.")
    safe_name, suffix = _safe_name(filename)
    if not isinstance(content, bytes):
        raise FileUploadError("Upload content must be bytes.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise FileUploadError("Files must be 25 MB or smaller.")
    _validate_signature(content, suffix)

    mime_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    if content_type and content_type.split(";", 1)[0].strip().lower() not in {
        mime_type.lower(), "application/octet-stream"
    }:
        # Extension and file signature are authoritative; never trust a
        # browser-supplied content type as a validation signal.
        pass

    root = Path(data_root).resolve() if data_root is not None else DATA_ROOT.resolve()
    upload_dir = (root / "files" / "uploads").resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_id = str(uuid.uuid4())
    stored_path = (upload_dir / (file_id + suffix)).resolve()
    if upload_dir not in stored_path.parents:
        raise FileUploadError("Invalid storage destination.")
    stored_path.write_bytes(content)

    try:
        with connect(path) as conn:
            conn.execute(
                """
                INSERT INTO media (
                    id, conversation_id, message_id, kind, storage_path,
                    mime_type, original_name, size_bytes, metadata_json
                ) VALUES (?, ?, NULL, 'upload', ?, ?, ?, ?, ?)
                """,
                (
                    file_id, conversation_id, str(stored_path), mime_type,
                    safe_name, len(content),
                    json.dumps({"extension": suffix, "source": "chat_attachment"}),
                ),
            )
            row = conn.execute(
                "SELECT * FROM media WHERE id = ?", (file_id,)
            ).fetchone()
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise
    return _serialize(row)


def list_uploads(
    conversation_id: str,
    *,
    path: str | Path | None = None,
) -> list[dict[str, Any]]:
    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM media
            WHERE conversation_id = ? AND kind = 'upload'
            ORDER BY created_at DESC, rowid DESC
            """,
            (conversation_id,),
        ).fetchall()
    return [_serialize(row) for row in rows]


def get_upload(
    file_id: str,
    *,
    path: str | Path | None = None,
) -> dict[str, Any] | None:
    with connect(path) as conn:
        row = conn.execute(
            "SELECT * FROM media WHERE id = ? AND kind = 'upload'",
            (file_id,),
        ).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["metadata"] = json.loads(result.pop("metadata_json", "{}"))
    return result


def delete_upload(
    file_id: str,
    *,
    path: str | Path | None = None,
    data_root: str | Path | None = None,
) -> bool:
    root = Path(data_root).resolve() if data_root is not None else DATA_ROOT.resolve()
    upload_dir = (root / "files" / "uploads").resolve()
    with connect(path) as conn:
        row = conn.execute(
            "SELECT storage_path FROM media WHERE id = ? AND kind = 'upload'",
            (file_id,),
        ).fetchone()
        if row is None:
            return False
        stored_path = Path(row["storage_path"]).resolve()
        if upload_dir not in stored_path.parents:
            raise FileUploadError("Refusing to delete a file outside the AERIS upload directory.")
        conn.execute("DELETE FROM media WHERE id = ?", (file_id,))
    stored_path.unlink(missing_ok=True)
    return True


def rename_upload(
    file_id: str,
    filename: str,
    *,
    path: str | Path | None = None,
) -> dict[str, Any]:
    """Rename an upload's display name without changing its stored bytes or type."""
    safe_name, suffix = _safe_name(filename)
    with connect(path) as conn:
        row = conn.execute(
            "SELECT * FROM media WHERE id = ? AND kind = 'upload'",
            (file_id,),
        ).fetchone()
        if row is None:
            raise FileUploadError("Attachment not found.")
        current_suffix = Path(row["original_name"] or "").suffix.lower()
        if suffix != current_suffix:
            raise FileUploadError("A document rename cannot change its file extension.")
        conn.execute(
            "UPDATE media SET original_name = ? WHERE id = ? AND kind = 'upload'",
            (safe_name, file_id),
        )
        updated = conn.execute(
            "SELECT * FROM media WHERE id = ? AND kind = 'upload'",
            (file_id,),
        ).fetchone()
    return _serialize(updated)

