"""Chat attachment upload and retrieval endpoints."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote, unquote

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse

from app.chat.conversations import get_conversation
from app.services.document_processing import AttachmentProcessingError, extract_document_text
from app.services.file_storage import (
    FileUploadError,
    MAX_UPLOAD_BYTES,
    delete_upload,
    get_upload,
    list_uploads,
    save_upload,
    rename_upload,
)

router = APIRouter(prefix="/files", tags=["Files"])


@router.post("/{conversation_id}", status_code=201)
async def upload_conversation_file(conversation_id: str, request: Request):
    """Upload one raw file body; the original filename is supplied in X-File-Name."""
    if get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    filename = unquote(request.headers.get("x-file-name", ""))
    if not filename:
        raise HTTPException(status_code=422, detail="X-File-Name header is required.")

    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Files must be 25 MB or smaller.")

    try:
        return save_upload(
            conversation_id,
            filename,
            bytes(chunks),
            request.headers.get("content-type"),
        )
    except FileUploadError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{conversation_id}")
def get_conversation_files(conversation_id: str):
    if get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return list_uploads(conversation_id)


@router.get("/{conversation_id}/{file_id}/preview")
def preview_conversation_file(conversation_id: str, file_id: str):
    """Return safe inline previews for supported attachments."""
    item = get_upload(file_id)
    if item is None or item["conversation_id"] != conversation_id:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    path = Path(item["storage_path"]).resolve()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Attachment file is missing from AERIS storage.")
    filename = item.get("original_name") or path.name
    suffix = Path(filename).suffix.lower()
    if suffix in {".docx", ".pptx", ".xlsx"}:
        try:
            text = extract_document_text(path)
        except AttachmentProcessingError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=f"Could not preview this document: {exc}") from exc
        return {"id": file_id, "filename": filename, "text": text[:60_000]}
    if suffix in {".txt", ".md", ".csv", ".json", ".xml", ".html"}:
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            raise HTTPException(status_code=422, detail=f"Could not preview this document: {exc}") from exc
        return {"id": file_id, "filename": filename, "text": text[:60_000]}
    preview_types = {
        ".pdf", ".png", ".jpg", ".jpeg", ".webp",
        ".mp4", ".mov", ".mkv", ".webm",
        ".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".aac",
    }
    if suffix not in preview_types:
        raise HTTPException(status_code=415, detail="Preview is not supported for this file type.")
    return FileResponse(
        path,
        media_type=item.get("mime_type") or "application/octet-stream",
        headers={
            "Content-Disposition": "inline; filename*=UTF-8''" + quote(filename),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/{conversation_id}/{file_id}")
def rename_conversation_file(conversation_id: str, file_id: str, payload: dict = Body(...)):
    item = get_upload(file_id)
    if item is None or item["conversation_id"] != conversation_id:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    try:
        return rename_upload(file_id, str(payload.get("name", "")))
    except FileUploadError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/{conversation_id}/{file_id}/download")
def download_conversation_file(conversation_id: str, file_id: str):
    item = get_upload(file_id)
    if item is None or item["conversation_id"] != conversation_id:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    path = Path(item["storage_path"]).resolve()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Attachment file is missing from AERIS storage.")
    return FileResponse(
        path,
        media_type=item.get("mime_type") or "application/octet-stream",
        filename=item.get("original_name") or path.name,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.delete("/{conversation_id}/{file_id}", status_code=204)
def remove_conversation_file(conversation_id: str, file_id: str):
    item = get_upload(file_id)
    if item is None or item["conversation_id"] != conversation_id:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    try:
        if not delete_upload(file_id):
            raise HTTPException(status_code=404, detail="Attachment not found.")
    except FileUploadError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return None


# Generated documents are kept separate from immutable chat uploads.
from pydantic import BaseModel, ConfigDict, Field
from app.api.capabilities import require_capability
from app.services.document_creation import (
    DocumentCreationError,
    delete_generated_document,
    get_generated_document,
    list_generated_documents,
    rename_generated_document,
    save_generated_document,
)


class GeneratedDocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    blueprint: dict
    format: str = Field(min_length=2, max_length=8)


class GeneratedDocumentRename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)


@router.get("/{conversation_id}/generated")
def get_generated_conversation_files(conversation_id: str):
    if get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return list_generated_documents(conversation_id)


@router.post("/{conversation_id}/generated", status_code=201)
def create_generated_conversation_file(conversation_id: str, payload: GeneratedDocumentCreate):
    require_capability("file_creation")
    if get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    try:
        return save_generated_document(conversation_id, payload.blueprint, payload.format)
    except DocumentCreationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/{conversation_id}/generated/{file_id}/preview")
def preview_generated_conversation_file(conversation_id: str, file_id: str):
    item = get_generated_document(conversation_id, file_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Generated document not found.")
    path = Path(item["storage_path"]).resolve()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Generated document is missing from AERIS storage.")
    return FileResponse(
        path,
        media_type=item.get("mime_type") or "application/octet-stream",
        headers={
            "Content-Disposition": "inline; filename*=UTF-8''" + quote(item.get("original_name") or path.name),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{conversation_id}/generated/{file_id}/download")
def download_generated_conversation_file(conversation_id: str, file_id: str):
    item = get_generated_document(conversation_id, file_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Generated document not found.")
    path = Path(item["storage_path"]).resolve()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Generated document is missing from AERIS storage.")
    return FileResponse(
        path,
        media_type=item.get("mime_type") or "application/octet-stream",
        filename=item.get("original_name") or path.name,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.patch("/{conversation_id}/generated/{file_id}")
def rename_generated_conversation_file(conversation_id: str, file_id: str, payload: GeneratedDocumentRename):
    try:
        return rename_generated_document(conversation_id, file_id, payload.name)
    except DocumentCreationError as exc:
        raise HTTPException(status_code=404 if "not found" in str(exc).lower() else 422, detail=str(exc)) from exc


@router.delete("/{conversation_id}/generated/{file_id}", status_code=204)
def remove_generated_conversation_file(conversation_id: str, file_id: str):
    try:
        if not delete_generated_document(conversation_id, file_id):
            raise HTTPException(status_code=404, detail="Generated document not found.")
    except DocumentCreationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return None
