"""Bounded async polling; trust comes from source policy, never payload claims."""
import asyncio
import hashlib
import json
import logging
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from uuid import NAMESPACE_URL, uuid5

import httpx
from pydantic import ValidationError

from app.db.official_feeds import OfficialRepository
from app.models.official_feeds import OfficialEvent, OfficialRecord, OfficialSource
from app.models.reports import Crisis
from app.services.cap_feeds import current_cap_links, parse_cap_advisory
from app.services.agency_scrapers import (PUNJAB_PAGES, parse_kp_weather, parse_ndma_advisories, parse_ndma_alerts,
                                          parse_punjab_page, parse_sindh_page,
                                          sindh_alert_pages)
from app.services.events import feed_events

logger = logging.getLogger(__name__)
POLL_INTERVAL_SECONDS = 120
# Public agency websites are read at most every 15 minutes to keep load negligible.
SCRAPE_INTERVAL_SECONDS = 900
SCRAPED_FORMATS = frozenset({"ndma_alerts", "ndma_advisories", "pdma_sindh", "pdma_punjab", "pdma_kp"})
PAGE_LIMIT = 2097152

ALERT_TERMS = re.compile(
    r"alert|advisory|warning|flood|rain|smog|heatwave|earthquake|landslide|cyclone|fire|disaster",
    re.IGNORECASE,
)


class AgencyLinks(HTMLParser):
    def __init__(self, page_url: str):
        super().__init__(convert_charrefs=True)
        self.page_url = page_url
        self.links: list[tuple[str, str]] = []
        self.href: str | None = None
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.text = []
        elif tag == "img" and self.href:
            alt = dict(attrs).get("alt")
            if alt:
                self.text.append(alt)

    def handle_data(self, data: str) -> None:
        if self.href:
            self.text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag != "a" or not self.href:
            return
        url = urljoin(self.page_url, self.href)
        title = " ".join(" ".join(self.text).split())
        self.href = None
        self.text = []
        origin, target = urlsplit(self.page_url), urlsplit(url)
        if target.scheme != "https" or target.hostname != origin.hostname or not target.path:
            return
        if not ALERT_TERMS.search(title + " " + target.path):
            return
        if len(title) < 8 or title.lower() in {"view", "read more", "download"}:
            title = "Official advisory requiring location review"
        self.links.append((url[:2048], title[:160]))


def parse_official_html(source: OfficialSource, content: bytes) -> list[dict]:
    parser = AgencyLinks(source.url)
    parser.feed(content.decode("utf-8", errors="replace"))
    seen: set[str] = set()
    events: list[dict] = []
    for url, title in parser.links:
        if url in seen:
            continue
        seen.add(url)
        # Public web notices rarely contain trustworthy point coordinates.
        # They remain pending until an administrator verifies and supplies them.
        events.append({
            "event_id": url, "title": title, "description": title,
            "source_url": url, "confirmed": False,
        })
        if len(events) == 100:
            break
    return events


def make_incident(event: OfficialEvent, record_id: str, score: int = 50, *, simulation: bool = False) -> Crisis:
    title = event.title if not simulation or event.title.startswith("Simulation:") else f"Simulation: {event.title}"
    title_ur = event.title_ur or title
    if simulation and not title_ur.startswith("مشق:"):
        title_ur = f"مشق: {title_ur}"
    return Crisis(id=record_id, title=title, titleUr=title_ur,
        description=event.description, location=event.location, locationUr=event.location,
        category=event.category, severity=event.severity, trustScore=score, verified=True,
        status="verified", source="demo" if simulation else "official", createdAt=event.timestamp,
        latitude=event.latitude, longitude=event.longitude)


def prepare(source: OfficialSource, raw: dict) -> tuple[OfficialRecord, Crisis | None]:
    from app.services.verification import verification_engine
    encoded = json.dumps(raw, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
    external_id = raw.get("event_id")
    identity = external_id if isinstance(external_id, str) and 0 < len(external_id) <= 160 else fingerprint
    record_id = str(uuid5(NAMESPACE_URL, f"resq:official:{source.id}:{identity}"))
    reasons: list[str] = []
    candidate = None
    incident = None
    analysis = None
    try:
        event = OfficialEvent.model_validate(raw)
        candidate = event.model_dump(mode="json")
        analysis = verification_engine.verify_report(title=event.title,description=event.description,
            category=event.category,location=event.location,reporter_trust_score=100,
            title_ur=event.title_ur,description_ur=event.description_ur)
        if not event.confirmed:
            reasons.append("Source has not confirmed this event")
        if analysis["flags"] or analysis["ai_trust_rating"] < 60:
            reasons.append("Advisory trust analysis requires manual review")
        if not source.auto_publish:
            reasons.append("Source is not authorized for automatic publication")
        if source.is_mock and not source.simulation:
            reasons.append("Mock data cannot be published to the live feed")
        if not reasons:
            incident = make_incident(event,record_id,analysis["ai_trust_rating"],simulation=source.simulation)
    except ValidationError as exc:
        # Field names/reasons only: do not leak the submitted payload into logs.
        reasons = ["Invalid or missing event fields: " + ", ".join(".".join(map(str,e["loc"])) for e in exc.errors(include_input=False))]
    record = OfficialRecord(id=record_id,source_id=source.id,agency="ResQ simulation" if source.simulation else source.agency,is_mock=source.is_mock,
        fingerprint=fingerprint,raw=raw,candidate=candidate,reasons=reasons,analysis=analysis,is_simulation=source.simulation,
        status="PUBLISHED" if incident else "PENDING_ADMIN_REVIEW")
    return record, incident


def get_feed_sources() -> list[OfficialSource]:
    from app.core.config import settings
    if settings.OFFICIAL_FEED_SOURCES:
        return settings.OFFICIAL_FEED_SOURCES
    sources = [OfficialSource(id=agency.lower(),agency=agency,url=url,is_mock=False,auto_publish=True)
        for agency,url in (("NDMA",settings.NDMA_FEED_URL),("PDMA",settings.PDMA_FEED_URL)) if url]
    if sources:
        return sources
    fallback = [OfficialSource(id="resq-simulator",agency="NDMA",url="http://resq.internal/api/v1/mock/agency-feed",
        is_mock=True,auto_publish=True,simulation=True)]
    if settings.ENVIRONMENT != "test":
        fallback.append(OfficialSource(id="pmd-cap",agency="PMD",
            url="https://cap-sources.s3.amazonaws.com/pk-pmd-en/rss.xml",
            is_mock=False,auto_publish=False,format="cap_rss"))
        if settings.SCRAPE_AGENCY_PAGES:
            from app.models.official_feeds import SCRAPED_SOURCES
            fallback.extend(OfficialSource(id=source_id,agency=agency,url=url,is_mock=False,auto_publish=False,format=fmt)
                            for fmt,(source_id,agency,url) in SCRAPED_SOURCES.items())
    return fallback


class OfficialFeedPoller:
    def __init__(self, sources: list[OfficialSource], repository: OfficialRepository, client: httpx.AsyncClient):
        self.sources, self.repository, self.client = sources, repository, client
        self.health: dict[str, str] = {}
        self.last_polled: dict[str, float] = {}

    async def _page(self, url: str) -> bytes:
        async with self.client.stream("GET", url) as response:
            response.raise_for_status()
            if "html" not in response.headers.get("content-type", ""):
                raise ValueError("Expected html")
            content = bytearray()
            async for chunk in response.aiter_bytes():
                content.extend(chunk)
                if len(content) > PAGE_LIMIT:
                    raise ValueError("Page exceeds size limit")
        return bytes(content)

    async def _sindh_advisories(self, homepage: bytes) -> list[dict]:
        items: list[dict] = []
        for page in sindh_alert_pages(homepage):
            try:
                items.extend(parse_sindh_page(await self._page(page), page))
            except (httpx.HTTPError, ValueError):
                logger.warning("PDMA Sindh advisory page unavailable or changed")
        return items[:100]

    async def _punjab_advisories(self, first_page: bytes) -> list[dict]:
        # The configured page must parse (a redesign marks the source unavailable); the other
        # lists are best effort so one broken list does not hide the rest.
        items = parse_punjab_page(first_page, PUNJAB_PAGES[0])
        for page in PUNJAB_PAGES[1:]:
            try:
                items.extend(parse_punjab_page(await self._page(page), page))
            except (httpx.HTTPError, ValueError):
                logger.warning("PDMA Punjab advisory list unavailable or changed")
        return items[:100]

    async def _cap_advisories(self, content: bytes) -> list[dict]:
        links = current_cap_links(content)
        semaphore = asyncio.Semaphore(4)

        async def read(link: str) -> dict | None:
            async with semaphore:
                try:
                    async with self.client.stream("GET", link) as response:
                        response.raise_for_status()
                        if "xml" not in response.headers.get("content-type", ""):
                            raise ValueError("Expected CAP XML")
                        document = bytearray()
                        async for chunk in response.aiter_bytes():
                            document.extend(chunk)
                            if len(document) > 1048576:
                                raise ValueError("CAP item exceeds size limit")
                    return parse_cap_advisory(document, link)
                except (httpx.HTTPError, ValueError, TimeoutError):
                    logger.warning("PMD CAP item unavailable or invalid")
                    return None

        return [item for item in await asyncio.gather(*(read(link) for link in links)) if item is not None]

    async def poll_once(self) -> None:
        loop = asyncio.get_running_loop()
        for source in self.sources:
            if source.format in SCRAPED_FORMATS:
                if loop.time() - self.last_polled.get(source.id, -SCRAPE_INTERVAL_SECONDS) < SCRAPE_INTERVAL_SECONDS:
                    continue
                self.last_polled[source.id] = loop.time()
            try:
                async with asyncio.timeout(90):
                    async with self.client.stream("GET", source.url) as response:
                        response.raise_for_status()
                        expected = ("html" if source.format == "html" or source.format in SCRAPED_FORMATS
                                    else "xml" if source.format == "cap_rss" else "json")
                        if expected not in response.headers.get("content-type", ""):
                            raise ValueError(f"Expected {expected}")
                        content = bytearray()
                        async for chunk in response.aiter_bytes():
                            content.extend(chunk)
                            if len(content) > (PAGE_LIMIT if expected == "html" else 1048576):
                                raise ValueError("Feed exceeds size limit")
                    if source.format == "html":
                        items = parse_official_html(source, content)
                    elif source.format == "cap_rss":
                        items = await self._cap_advisories(content)
                    elif source.format == "ndma_alerts":
                        items = parse_ndma_alerts(bytes(content))
                    elif source.format == "ndma_advisories":
                        items = parse_ndma_advisories(bytes(content))
                    elif source.format == "pdma_sindh":
                        items = await self._sindh_advisories(bytes(content))
                    elif source.format == "pdma_punjab":
                        items = await self._punjab_advisories(bytes(content))
                    elif source.format == "pdma_kp":
                        items = parse_kp_weather(bytes(content), source.url)
                    else:
                        data = json.loads(content, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
                        items = data.get("events") if isinstance(data, dict) else data
                    if not isinstance(items, list) or len(items) > 100:
                        raise ValueError("Expected at most 100 events")
                    for item in items:
                        raw = item if isinstance(item, dict) else {"invalid_item": item}
                        if len(json.dumps(raw)) > 32768:
                            raise ValueError("Event exceeds 32 KiB")
                        record, incident = await asyncio.to_thread(prepare, source, raw)
                        # Finish an atomic storage operation before cancellation closes transports.
                        operation = asyncio.create_task(asyncio.to_thread(self.repository.ingest,record,incident))
                        try:
                            saved = await asyncio.shield(operation)
                        except asyncio.CancelledError:
                            await asyncio.gather(operation,return_exceptions=True)
                            raise
                        if saved.received_at == record.received_at and (
                            saved.status == "PUBLISHED" or source.format == "cap_rss" or source.format in SCRAPED_FORMATS
                        ):
                            await feed_events.publish()
                    advisory_source = source.format == "cap_rss" or source.format in SCRAPED_FORMATS
                    self.health[source.id] = "ok_no_current_alerts" if advisory_source and not items else "ok"
            except (httpx.HTTPError, ValueError, TimeoutError):
                self.health[source.id] = "source_unavailable_or_invalid"
                logger.warning("Official source unavailable or invalid: %s", source.id)
            except Exception:
                self.health[source.id] = "ingestion_failed"
                logger.error("Official ingestion failed: %s", source.id)

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            started = loop.time()
            await self.poll_once()
            await asyncio.sleep(max(1, POLL_INTERVAL_SECONDS-(loop.time()-started)))
