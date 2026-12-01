"""PMD CAP intake must be current, bounded, and admin reviewed."""
import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import pytest
from pydantic import ValidationError

from app.db.official_feeds import SQLiteOfficialRepository, get_official_repository
from app.models.official_feeds import OfficialSource
from app.core.config import settings
from app.services.cap_feeds import current_cap_links, parse_cap_advisory, public_cap_advisory
from app.services.events import feed_events
from app.services.official_feeds import OfficialFeedPoller, POLL_INTERVAL_SECONDS, get_feed_sources

RSS_URL = "https://cap-sources.s3.amazonaws.com/pk-pmd-en/rss.xml"
ITEM_URL = "https://cap-sources.s3.amazonaws.com/pk-pmd-en/alert-1.xml"


def source() -> OfficialSource:
    return OfficialSource(id="pmd-cap", agency="PMD", url=RSS_URL,
                          is_mock=False, auto_publish=False, format="cap_rss")


def test_default_sources_include_review_only_pmd_and_simulation(monkeypatch):
    assert POLL_INTERVAL_SECONDS == 120
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "OFFICIAL_FEED_SOURCES", [])
    monkeypatch.setattr(settings, "NDMA_FEED_URL", "")
    monkeypatch.setattr(settings, "PDMA_FEED_URL", "")
    sources = get_feed_sources()
    assert [entry.id for entry in sources] == ["resq-simulator", "pmd-cap", "ndma-alerts", "ndma-advisories", "pdma-sindh",
                                                "pdma-punjab", "pdma-kp"]
    assert sources[0].simulation and sources[0].auto_publish
    assert all(not entry.simulation and not entry.auto_publish for entry in sources[1:])
    monkeypatch.setattr(settings, "SCRAPE_AGENCY_PAGES", False)
    assert [entry.id for entry in get_feed_sources()] == ["resq-simulator", "pmd-cap"]


def rss(issued: datetime, link: str = ITEM_URL) -> bytes:
    return (f"<rss version='2.0'><channel><item><link>{link}</link>"
            f"<pubDate>{format_datetime(issued)}</pubDate></item></channel></rss>").encode()


def cap(issued: datetime, *, status: str = "Actual", expires: datetime | None = None) -> bytes:
    expires = expires or issued + timedelta(hours=2)
    return ("<alert xmlns='urn:oasis:names:tc:emergency:cap:1.2'>"
            "<identifier>pmd-alert-1</identifier><sender>PMD</sender>"
            f"<sent>{issued.isoformat()}</sent><status>{status}</status>"
            "<msgType>Alert</msgType><scope>Public</scope><info><language>en</language>"
            "<event>Rain advisory</event><severity>Moderate</severity>"
            "<senderName>PMD/NWFC</senderName><headline>Rain warning for Lahore</headline>"
            "<description>Heavy rain may affect parts of Lahore and surrounding districts.</description>"
            f"<expires>{expires.isoformat()}</expires>"
            "<area><areaDesc>Lahore and surrounding districts</areaDesc>"
            "<polygon>31.4,74.2 31.5,74.3 31.6,74.2</polygon></area>"
            "</info></alert>").encode()


def test_current_cap_is_public_as_advisory_and_has_no_point(repository, app, client):
    now = datetime.now(timezone.utc)
    inbox = SQLiteOfficialRepository(repository.path)

    def handle(request: httpx.Request) -> httpx.Response:
        if str(request.url) == RSS_URL:
            return httpx.Response(200, content=rss(now), headers={"content-type": "text/xml"})
        assert str(request.url) == ITEM_URL
        return httpx.Response(200, content=cap(now), headers={"content-type": "application/xml"})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            poller = OfficialFeedPoller([source()], inbox, client)
            async with feed_events.subscribe() as notifications:
                await poller.poll_once()
                assert (await asyncio.wait_for(notifications.get(), 0.5))["type"] == "feed_updated"
                await poller.poll_once()
                assert notifications.empty(), "Replay must not broadcast another update"
            assert poller.health["pmd-cap"] == "ok"

    asyncio.run(run())
    pending = inbox.pending()
    assert len(pending) == 1
    assert pending[0].raw["location"] == "Lahore and surrounding districts"
    assert pending[0].raw["source_url"] == ITEM_URL
    assert "latitude" not in pending[0].raw
    assert repository.list_reports() == []
    app.dependency_overrides[get_official_repository] = lambda: inbox
    response = client.get("/api/v1/official-advisories")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert len(response.json()) == 1
    assert response.json()[0]["source_url"] == ITEM_URL
    assert "reasons" not in response.json()[0]
    assert "latitude" not in response.json()[0]


def test_expired_and_test_cap_alerts_are_not_staged(repository):
    now = datetime.now(timezone.utc)
    assert current_cap_links(rss(now - timedelta(days=8)), now) == []
    assert parse_cap_advisory(cap(now, status="Test"), ITEM_URL, now) is None
    assert parse_cap_advisory(cap(now - timedelta(days=2)), ITEM_URL, now) is None
    raw = parse_cap_advisory(cap(now - timedelta(hours=1)), ITEM_URL, now)
    assert raw is not None
    from app.services.official_feeds import prepare
    record, _ = prepare(source(), raw)
    assert public_cap_advisory(record, now + timedelta(hours=2)) is None
    inbox = SQLiteOfficialRepository(repository.path)
    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=rss(now - timedelta(days=8)),
                                           headers={"content-type": "text/xml"})
        )) as client:
            poller = OfficialFeedPoller([source()], inbox, client)
            await poller.poll_once()
            assert poller.health["pmd-cap"] == "ok_no_current_alerts"
    asyncio.run(run())
    assert inbox.pending() == []


def test_cap_source_rejects_untrusted_links_and_xml_entities():
    now = datetime.now(timezone.utc)
    assert current_cap_links(rss(now, "https://other.example/alert.xml"), now) == []
    assert current_cap_links(rss(now, "https://cap-sources.s3.amazonaws.com/pk-ndma-en/alert.xml"), now) == []
    with pytest.raises(ValueError, match="entities"):
        current_cap_links(b"<!DOCTYPE rss [<!ENTITY x 'test'>]><rss/>", now)
    with pytest.raises(ValidationError):
        OfficialSource(id="ndma-cap", agency="NDMA",
                       url="https://cap-sources.s3.amazonaws.com/pk-ndma-en/rss.xml",
                       is_mock=False, auto_publish=False, format="cap_rss")
    with pytest.raises(ValidationError):
        OfficialSource(id="pmd-cap", agency="PMD", url=RSS_URL,
                       is_mock=False, auto_publish=True, format="cap_rss")
