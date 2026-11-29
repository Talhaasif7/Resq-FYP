"""NDMA / PDMA public-page readers, using trimmed copies of the real pages (25 Nov 2026)."""
import asyncio
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.models.official_feeds import OfficialSource
from app.services.agency_scrapers import (allowed_source_link, parse_ndma_advisories, parse_ndma_alerts,
                                          parse_sindh_page, safe_url, sindh_alert_pages, SINDH_HOSTS)

FIXTURES = Path(__file__).parent / "fixtures" / "agency"
NOV_26 = datetime(2026, 11, 26, 6, tzinfo=timezone.utc)
OCT_2 = datetime(2026, 10, 2, 6, tzinfo=timezone.utc)


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_ndma_alerts_reads_embedded_json_and_maps_priority_and_hazard():
    items = parse_ndma_alerts(fixture("ndma_alerts.html"), now=NOV_26)
    titles = [item["title"] for item in items]
    # The two identical smog alerts NDMA republished count once; September items are archive.
    assert titles == ["Smog Alert", "Rainfall Alert Punjab"]
    smog, rain = items
    assert smog["agency_severity"] == "Severe" and smog["severity"] == "high"
    assert smog["category"] == "smog" and rain["category"] == "floods"
    assert rain["location"] == "Punjab" and rain["confirmed"] is False
    assert rain["event_id"].startswith("ndma-alert-") and rain["advice"] and rain["impact"]
    assert 23 <= rain["latitude"] <= 37.5 and rain["source_url"] == "https://ndma.gov.pk/alerts"
    assert rain["timestamp"] < rain["expires_at"]


def test_ndma_alerts_fail_loudly_if_the_page_changes():
    with pytest.raises(ValueError):
        parse_ndma_alerts(b"<html><body>redesigned</body></html>")


def test_ndma_advisories_pair_each_pdf_with_its_own_title_and_date():
    items = parse_ndma_advisories(fixture("ndma_advisories.html"), now=datetime(2026, 10, 10, tzinfo=timezone.utc))
    assert [(item["title"], item["source_url"].rsplit("/", 2)[-2]) for item in items] == [
        ("NDMA Weather Advisory -9 Oct 2026", "October2026"),
        ("NDMA Weather Advisory - 05 October 2026", "October2026"),
    ]
    assert all("//storage" not in item["source_url"] and item["document"] for item in items)
    latest = parse_ndma_advisories(fixture("ndma_advisories.html"), now=NOV_26)
    assert [item["title"] for item in latest] == ["NDMA Drought Watch - 24 Nov 2026"]
    assert latest[0]["source_url"].endswith("/November2026/6b05154028e8a.pdf")


def test_sindh_homepage_lists_current_year_alert_pages_only():
    pages = sindh_alert_pages(fixture("pdma_sindh_home.html"), now=NOV_26)
    assert "https://pdma.gos.pk/monsoon-2026-alerts-advisories/" in pages
    assert "https://pdma.gos.pk/heatwave-alert-2026/" in pages
    assert not any("2025" in page or "situation" in page for page in pages)


def test_sindh_table_rows_become_encoded_pdf_advisories():
    page = "https://pdma.gos.pk/monsoon-2026-alerts-advisories/"
    items = parse_sindh_page(fixture("pdma_sindh_monsoon.html"), page, now=OCT_2)
    assert [item["title"] for item in items][:2] == ["PDMA Sindh Weather Advisory – 30 September 2026",
                                                     "PDMA Sindh Weather Advisory – 29 September 2026"]
    assert items[0]["source_url"].endswith("/Alerts%20%26%20Advisories/Weather%20Advisory%20-%2030%20September%202026.pdf")
    assert items[0]["location"] == "Sindh" and allowed_source_link("pdma-sindh", items[0]["source_url"])
    assert parse_sindh_page(fixture("pdma_sindh_monsoon.html"), page, now=NOV_26) == []


@pytest.mark.parametrize("url", ["http://pdma.gos.pk/x.pdf", "https://evil.example/x.pdf",
                                 "https://user:pass@pdma.gos.pk/x.pdf", "https://pdma.gos.pk:8443/x.pdf"])
def test_links_must_stay_on_the_agency_host(url):
    assert safe_url(url, SINDH_HOSTS) is None


def test_scraped_sources_are_fixed_and_review_only():
    with pytest.raises(ValueError):
        OfficialSource(id="ndma-alerts", agency="NDMA", url="https://ndma.gov.pk/alerts", is_mock=False,
                       auto_publish=True, format="ndma_alerts")
    with pytest.raises(ValueError):
        OfficialSource(id="ndma-alerts", agency="NDMA", url="https://evil.example/alerts", is_mock=False,
                       format="ndma_alerts")


def test_poller_ingests_scraped_advisories_for_review_and_public_panel(repository, monkeypatch):
    from app.db.official_feeds import SQLiteOfficialRepository
    from app.services import agency_scrapers, official_feeds
    from app.services.cap_feeds import public_cap_advisory
    monkeypatch.setattr(agency_scrapers, "datetime", _Frozen)
    pages = {"https://ndma.gov.pk/alerts": fixture("ndma_alerts.html"),
             "https://pdma.gos.pk/": fixture("pdma_sindh_home.html"),
             "https://pdma.gos.pk/monsoon-2026-alerts-advisories/": fixture("pdma_sindh_monsoon.html")}

    def handle(request):
        body = pages.get(str(request.url), b"<html><body><table></table></body></html>")
        return httpx.Response(200, content=body, headers={"content-type": "text/html; charset=UTF-8"})
    sources = [OfficialSource(id="ndma-alerts", agency="NDMA", url="https://ndma.gov.pk/alerts", is_mock=False,
                              format="ndma_alerts"),
               OfficialSource(id="pdma-sindh", agency="PDMA", url="https://pdma.gos.pk/", is_mock=False,
                              format="pdma_sindh")]
    inbox = SQLiteOfficialRepository(repository.path)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            poller = official_feeds.OfficialFeedPoller(sources, inbox, client)
            await poller.poll_once()
            await poller.poll_once()  # within 15 minutes: skipped, no duplicate fetch
            return poller.health
    health = asyncio.run(run())
    # The Sindh fixture's advisories are from September, so none are current on 26 November.
    assert health == {"ndma-alerts": "ok", "pdma-sindh": "ok_no_current_alerts"}
    records = inbox.cap_advisories()
    assert {record.source_id for record in records} == {"ndma-alerts"}
    assert all(record.status == "PENDING_ADMIN_REVIEW" for record in records)
    assert repository.list_reports() == []  # nothing is published to the map automatically
    public = [item for record in records if (item := public_cap_advisory(record, now=_Frozen.now(timezone.utc)))]
    labels = {item.source_label for item in public}
    assert labels == {"NDMA · ndma.gov.pk"}
    rain = next(item for item in public if item.title == "Rainfall Alert Punjab")
    assert rain.agency == "NDMA" and rain.agency_severity == "Severe" and rain.advice


class _Frozen(datetime):
    """Pins "now" for the scraper module to the day the fixtures were captured."""

    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 11, 26, 6, tzinfo=timezone.utc) if tz else datetime(2026, 11, 26, 11)
