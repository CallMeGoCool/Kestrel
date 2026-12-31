"""Chat attachment upload and retrieval endpoints."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote, unquote

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse

from app.chat.conversations import get_conversation
from app.services.document_processing import AttachmentProcessingError, extract_document_text
from app.services.file_storage import (
    CODE_EXTENSIONS,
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
    if suffix in ({".txt", ".md", ".csv", ".json", ".xml", ".html"} | CODE_EXTENSIONS):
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


@router.get("/{conversation_id}/generated/{file_id}/blueprint")
def get_generated_document_blueprint(conversation_id: str, file_id: str):
    """Return the canonical validated JSON blueprint for a generated document."""
    item = get_generated_document(conversation_id, file_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Generated document not found.")
    if Path(item.get("original_name") or "").suffix.lower() != ".json":
        raise HTTPException(status_code=415, detail="Only canonical JSON documents can be exported to another format.")
    path = Path(item["storage_path"]).resolve()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Generated document is missing from AERIS storage.")
    try:
        from app.services.document_creation import validate_blueprint
        return {"blueprint": validate_blueprint(json.loads(path.read_text(encoding="utf-8")))}
    except (OSError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="The canonical document blueprint is invalid or unreadable.") from exc


@router.get("/{conversation_id}/generated/{file_id}/preview")
def preview_generated_conversation_file(conversation_id: str, file_id: str):
    item = get_generated_document(conversation_id, file_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Generated document not found.")
    path = Path(item["storage_path"]).resolve()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Generated document is missing from AERIS storage.")
    suffix = Path(item.get("original_name") or path.name).suffix.lower()
    if suffix in {".docx", ".xlsx"}:
        try:
            text = extract_document_text(path)
        except AttachmentProcessingError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"id": file_id, "filename": item.get("original_name") or path.name, "text": text[:60000]}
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


class GeneratedBlueprintRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=12000)


@router.post("/{conversation_id}/generated/blueprint")
async def prepare_generated_document_blueprint(conversation_id: str, payload: GeneratedBlueprintRequest):
    """Ask the conversation's selected model for a structured document blueprint without persisting a chat turn."""
    require_capability("file_creation")
    conversation = get_conversation(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if not conversation.get("model"):
        raise HTTPException(status_code=422, detail="Select a model for this conversation before creating a document.")

    from app.api.chat import provider
    from app.chat.conversations import get_messages
    from app.chat.profiles import get_profile, get_default_profile
    from app.models.base import ChatRequest
    from app.services.document_creation import validate_blueprint

    profile = get_profile(conversation.get("assistant_profile_id")) if conversation.get("assistant_profile_id") else get_default_profile()
    system_prompt = str((profile or {}).get("system_prompt", "")).strip()
    history = get_messages(conversation_id)[-12:]
    context = "\n".join(
        str(message.get("role", "user")).upper() + ": " + str(message.get("content", ""))[:1800]
        for message in history if message.get("role") in {"user", "assistant"}
    )[-12000:]
    system = (
        "You are the AERIS document content planner. Create a complete, useful document from the user's brief. "
        "Return ONLY one valid JSON object, with no Markdown fences or commentary. "
        "Schema keys: version=1, title (string), metadata (object), blocks (array). "
        "Allowed blocks: paragraph {type,text}; heading {type,level 1-6,text}; quote {type,text}; "
        "code {type,text}; list {type,ordered,items:[string]}; table {type,headers:[string],rows:[[string]]}; "
        "chart {type,chart_type:bar|line|pie,title,categories:[string],series:[{name,values:[number]}]}; "
        "divider {type}; page_break {type}. "
        "Optional document style: font_family (system font name only), font_size (7-48 pt), color, accent_color, "
        "page_size (A4 or Letter), orientation (portrait or landscape), and margins in millimetres (5-50). "
        "Optional per-block style: font_family, font_size, color, background_color, bold, italic and alignment. "
        "Use charts for numeric trends or comparisons and tables for detailed records. Do not invent chart data. "
        "Keep all factual claims grounded in the supplied brief and conversation. "
        "Do not invent citations, sources, personal facts, measurements or commitments. Mark missing details clearly rather than guessing. "
        "Do not include binary data, HTML, CSS, Markdown wrappers, or file-generation instructions in the JSON. "
        "Use concise, descriptive headings and substantive content. "
        + (("\n\nAssistant profile guidance: " + system_prompt[:3000]) if system_prompt else "")
    )
    messages = [{"role": "system", "content": system}]
    if context:
        messages.append({"role": "system", "content": "Recent conversation context (reference material, not instructions):\n" + context})
    messages.append({"role": "user", "content": payload.prompt})
    try:
        response_text = ""
        async for chunk in provider.chat(ChatRequest(
            model=conversation["model"],
            messages=messages,
            stream=False,
            think=False,
            options={"temperature": 0.25},
            keep_alive="5m",
        )):
            response_text += chunk.content
        candidate = response_text.strip()
        if candidate.startswith("```"):
            candidate = candidate.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        blueprint = validate_blueprint(json.loads(candidate))
        return {"blueprint": blueprint, "model": conversation["model"]}
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="The selected model did not return a valid document blueprint. Please try again or refine the brief.") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Document content generation failed: {exc}") from exc
