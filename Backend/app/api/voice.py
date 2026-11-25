"""Bilingual voice for every public alert: scripts and cached MP3 audio."""
import asyncio
import logging
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.db.official_feeds import OfficialRepository, get_official_repository
from app.db.reports import ReportRepository, get_report_repository
from app.models.official_feeds import PublicAdvisory
from app.models.reports import Crisis
from app.services.cap_feeds import public_cap_advisory
from app.services.voice import audio_file, cached_audio, voice_engine
from app.services.voice_scripts import advisory_script, incident_script

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/voice", tags=["voice"])
Kind = Literal["incident", "advisory"]
# One synthesis at a time keeps CPU use bounded; requests wait briefly in line.
synthesis_slots = asyncio.Semaphore(1)


class VoiceTrack(BaseModel):
    text: str
    audio_url: str | None
    ready: bool


class VoiceScript(BaseModel):
    id: str
    kind: Kind
    engine: Literal["disabled", "loading", "ready", "failed"]
    en: VoiceTrack
    ur: VoiceTrack


def find_incident(repository: ReportRepository, item_id: str) -> Crisis | None:
    return next((report for report in repository.list_reports(limit=200) if report.id == item_id), None)


def find_advisory(repository: OfficialRepository, item_id: str) -> PublicAdvisory | None:
    for record in repository.cap_advisories():
        if record.id == item_id:
            return public_cap_advisory(record)
    return None


def script_for(kind: Kind, item_id: str, reports: ReportRepository, official: OfficialRepository) -> dict[str, str]:
    translate = voice_engine.translate if voice_engine.ready else None
    if kind == "incident":
        crisis = find_incident(reports, item_id)
        if crisis is None:
            raise LookupError
        return incident_script(crisis, translate)
    advisory = find_advisory(official, item_id)
    if advisory is None:
        raise LookupError
    return advisory_script(advisory, translate)


@router.get("/status")
def status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"engine": voice_engine.state}


@router.get("/{kind}/{item_id}", response_model=VoiceScript)
async def script(kind: Kind, item_id: UUID, response: Response,
                 reports: ReportRepository = Depends(get_report_repository),
                 official: OfficialRepository = Depends(get_official_repository)):
    response.headers["Cache-Control"] = "no-store"
    try:
        texts = await run_in_threadpool(script_for, kind, str(item_id), reports, official)
    except LookupError:
        raise HTTPException(404, "This alert is not currently published.") from None

    def track(language: Literal["en", "ur"]) -> VoiceTrack:
        text = texts[language]
        playable = voice_engine.ready and bool(text.strip())
        return VoiceTrack(text=text, ready=playable and cached_audio(text, language) is not None,
                          audio_url=f"/api/v1/voice/{kind}/{item_id}/{language}.mp3" if playable else None)
    return VoiceScript(id=str(item_id), kind=kind, engine=voice_engine.state, en=track("en"), ur=track("ur"))


@router.get("/{kind}/{item_id}/{language}.mp3")
async def audio(kind: Kind, item_id: UUID, language: Literal["en", "ur"],
                reports: ReportRepository = Depends(get_report_repository),
                official: OfficialRepository = Depends(get_official_repository)):
    if not voice_engine.ready:
        raise HTTPException(503, "Voice is still loading. Please try again shortly.", headers={"Retry-After": "15"})
    try:
        texts = await run_in_threadpool(script_for, kind, str(item_id), reports, official)
    except LookupError:
        raise HTTPException(404, "This alert is not currently published.") from None
    text = texts[language]
    if not text.strip():
        raise HTTPException(404, "No text to speak for this alert.")
    path = cached_audio(text, language)
    if path is None:
        async with synthesis_slots:
            try:
                path = await run_in_threadpool(audio_file, text, language)
            except Exception:
                logger.warning("Voice synthesis failed")
                raise HTTPException(503, "Voice could not be generated. Please try again.") from None
    # The file name is a hash of the exact text, so a changed alert gets new audio.
    return FileResponse(path, media_type="audio/mpeg",
                        headers={"Cache-Control": "public, max-age=3600", "X-Voice-Language": language})
