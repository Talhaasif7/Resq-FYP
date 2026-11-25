"""Pre-generates English and Urdu audio as soon as alerts are published, so
pressing play (or an automatic critical alert) does not wait for synthesis."""
import asyncio
import logging

from app.services.events import feed_events
from app.services.voice import audio_file, cached_audio, voice_engine

logger = logging.getLogger(__name__)
SCAN_SECONDS = 60


class VoiceWarmer:
    def __init__(self, report_factory, official_factory):
        self.report_factory, self.official_factory = report_factory, official_factory

    def _scripts(self) -> list[dict[str, str]]:
        from app.services.cap_feeds import public_cap_advisory
        from app.services.voice_scripts import advisory_script, incident_script
        translate = voice_engine.translate
        scripts = [incident_script(crisis, translate) for crisis in self.report_factory().list_reports(limit=30)]
        for record in self.official_factory().cap_advisories()[:30]:
            advisory = public_cap_advisory(record)
            if advisory:
                scripts.append(advisory_script(advisory, translate))
        return scripts

    def warm_once(self) -> int:
        made = 0
        for script in self._scripts():
            for language in ("en", "ur"):
                text = script[language]
                if text.strip() and cached_audio(text, language) is None:
                    try:
                        audio_file(text, language)
                        made += 1
                    except Exception:
                        logger.warning("Voice pre-generation failed for one alert")
        return made

    async def run(self) -> None:
        while not voice_engine.ready:
            if voice_engine.state == "failed":
                return
            await asyncio.sleep(5)
        async with feed_events.subscribe() as updates:
            while True:
                try:
                    made = await asyncio.to_thread(self.warm_once)
                    if made:
                        logger.info("Pre-generated %d voice track(s)", made)
                except Exception:
                    logger.warning("Voice pre-generation pass failed")
                try:
                    # New alerts/advisories wake the warmer immediately; otherwise rescan periodically.
                    await asyncio.wait_for(updates.get(), SCAN_SECONDS)
                except TimeoutError:
                    pass
