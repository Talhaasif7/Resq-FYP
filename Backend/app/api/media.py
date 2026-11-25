"""Authenticated upload and private retrieval of incident evidence."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.db.media import IncidentMedia, MediaRepository, get_media_repository
from app.services.accounts import AccountAccess, get_account_access
from app.services.rate_limit import RateLimiter

router = APIRouter(prefix="/verify/report", tags=["report evidence"])

MIME: dict[str, tuple[str, int, bytes]] = {
    "image/jpeg": ("image", 10_000_000, b"\xff\xd8\xff"),
    "image/png": ("image", 10_000_000, b"\x89PNG\r\n\x1a\n"),
    "image/webp": ("image", 10_000_000, b"RIFF"),
    "audio/webm": ("audio", 10_000_000, b"\x1a\x45\xdf\xa3"),
    "audio/ogg": ("audio", 10_000_000, b"OggS"),
    "audio/mp4": ("audio", 10_000_000, b"ftyp"),
    "video/webm": ("video", 20_000_000, b"\x1a\x45\xdf\xa3"),
    "video/mp4": ("video", 20_000_000, b"ftyp"),
}


class MediaView(BaseModel):
    id: str
    kind: Literal["image", "audio", "video"]
    content_type: str
    size: int
    language: Literal["en", "ur"] | None
    created_at: str


def _access(report_id: UUID, access: AccountAccess, repository: MediaRepository, *, upload: bool) -> tuple[str, str, str]:
    if access.view.status != "approved":
        raise HTTPException(403, "An approved ResQ account is required.")
    record = repository.report_access(str(report_id))
    if record is None:
        raise HTTPException(404, "Incident report not found.")
    owner, status, source = record
    moderator = access.view.is_admin or (
        access.view.role == "volunteer" and access.view.verification_status == "verified"
    )
    if upload:
        if owner != access.user.id or source != "community":
            raise HTTPException(403, "Only the report author can attach evidence.")
        if status not in {"pending", "suspicious"}:
            raise HTTPException(409, "Evidence cannot be changed after review.")
    elif owner != access.user.id and not moderator:
        raise HTTPException(403, "Only the author or a verified reviewer can view evidence.")
    return record


def _valid_content(content_type: str, data: bytes) -> tuple[str, int]:
    spec = MIME.get(content_type)
    if not spec:
        raise HTTPException(415, "Unsupported evidence format.")
    kind, maximum, signature = spec
    if not data or len(data) > maximum:
        raise HTTPException(413, "Evidence file is empty or exceeds its size limit.")
    offset = 4 if content_type.endswith("/mp4") else 0
    if data[offset:offset + len(signature)] != signature:
        raise HTTPException(415, "File contents do not match the selected format.")
    if content_type == "image/webp" and data[8:12] != b"WEBP":
        raise HTTPException(415, "File contents do not match the selected format.")
    return kind, maximum


@router.post("/{report_id}/media", response_model=MediaView, status_code=201)
async def upload_media(
    report_id: UUID,
    request: Request,
    file: UploadFile = File(...),
    language: Literal["en", "ur"] | None = Form(None),
    access: AccountAccess = Depends(get_account_access),
    repository: MediaRepository = Depends(get_media_repository),
):
    _access(report_id, access, repository, upload=True)
    limiter: RateLimiter = request.app.state.rate_limiter
    await limiter.check("evidence-ip", request.client.host if request.client else "unknown", 10)
    content_type = (file.content_type or "").split(";")[0].lower()
    if content_type not in MIME:
        raise HTTPException(415, "Unsupported evidence format.")
    kind, maximum, _ = MIME[content_type]
    if (kind == "audio") != (language is not None):
        raise HTTPException(400, "Audio evidence requires an English or Urdu language; other evidence must omit it.")
    if await run_in_threadpool(repository.count, str(report_id)) >= 4:
        raise HTTPException(409, "A report can have at most four evidence files.")
    data = await file.read(maximum + 1)
    _valid_content(content_type, data)
    media = IncidentMedia(
        id=str(uuid4()), report_id=str(report_id), kind=kind, content_type=content_type,
        size=len(data), language=language, created_at=datetime.now(timezone.utc).isoformat(),
    )
    await run_in_threadpool(repository.save, media, data)
    return MediaView.model_validate(media.__dict__)


@router.get("/{report_id}/media", response_model=list[MediaView])
async def list_media(
    report_id: UUID,
    access: AccountAccess = Depends(get_account_access),
    repository: MediaRepository = Depends(get_media_repository),
):
    await run_in_threadpool(_access, report_id, access, repository, upload=False)
    rows = await run_in_threadpool(repository.list, str(report_id))
    return [MediaView.model_validate(row.__dict__) for row in rows]


@router.get("/{report_id}/media/{media_id}")
async def download_media(
    report_id: UUID, media_id: UUID,
    access: AccountAccess = Depends(get_account_access),
    repository: MediaRepository = Depends(get_media_repository),
):
    await run_in_threadpool(_access, report_id, access, repository, upload=False)
    record = await run_in_threadpool(repository.read, str(report_id), str(media_id))
    if record is None:
        raise HTTPException(404, "Evidence file not found.")
    meta, data = record
    extension = {
        "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
        "audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a",
        "video/webm": "webm", "video/mp4": "mp4",
    }[meta.content_type]
    return Response(
        content=data, media_type=meta.content_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="resq-evidence-{meta.id}.{extension}"',
        },
    )
