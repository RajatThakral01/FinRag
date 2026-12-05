"""Private documents: upload (PDF/HTML/TXT/MD), list, inspect, delete."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, UploadFile

from app import jobs
from app.api import schemas
from app.api.deps import CurrentUser
from app.api.errors import ApiError
from app.core.config import settings
from app.ingestion import uploads

router = APIRouter(prefix="/documents", tags=["documents"])

MAX_DOCUMENTS = 50


@router.get("", response_model=list[schemas.DocumentOut])
def list_documents(user: CurrentUser) -> list[dict[str, Any]]:
    return uploads.list_for(user.id)


@router.post("", response_model=schemas.DocumentCreated, status_code=202)
async def upload_document(file: UploadFile, user: CurrentUser) -> dict[str, Any]:
    """Upload a file; it is parsed and indexed in the background (poll the document or its job)."""
    if len(uploads.list_for(user.id)) >= MAX_DOCUMENTS:
        raise ApiError(
            409, "conflict", f"You can keep up to {MAX_DOCUMENTS} documents. Delete some first."
        )
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise ApiError(
            413, "payload_too_large", f"Files are limited to {settings.max_upload_mb} MB."
        )
    try:
        created = uploads.create(user.id, file.filename or "document.txt", data)
    except uploads.UploadError as e:
        status, code = (
            (415, "unsupported_media_type") if "type" in str(e) else (422, "validation_error")
        )
        raise ApiError(status, code, str(e)) from e
    job = jobs.enqueue("ingest_upload", {"document_id": created["id"], "owner_id": user.id})
    doc = uploads.get_owned(user.id, created["id"])
    assert doc is not None
    return {**doc, "job_id": job["id"]}


@router.get("/{document_id}", response_model=schemas.DocumentOut)
def get_document(document_id: int, user: CurrentUser) -> dict[str, Any]:
    doc = uploads.get_owned(user.id, document_id)
    if doc is None:
        raise ApiError(404, "not_found", "Document not found.")
    return doc


@router.delete("/{document_id}", response_model=schemas.Ok)
def delete_document(document_id: int, user: CurrentUser) -> dict[str, Any]:
    if not uploads.delete_owned(user.id, document_id):
        raise ApiError(404, "not_found", "Document not found.")
    return {"ok": True}
