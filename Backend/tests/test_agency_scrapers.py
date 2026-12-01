"""NDMA / PDMA public-page readers, using trimmed copies of the real pages (25 Nov 2026)."""
import asyncio
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.models.official_feeds import OfficialSource
from app.services.agency_scrapers import (KP_HOSTS, PUNJAB_HOSTS, PUNJAB_PAGES, allowed_source_link,
                                          parse_kp_weather, parse_ndma_advisories, parse_ndma_alerts,
                                          parse_punjab_page, parse_sindh_page, safe_url, sindh_alert_pages,
                                          SINDH_HOSTS)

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


# PDMA Punjab and KP fixtures were captured on 1 December 2026.
NOV_12 = datetime(2026, 11, 12, 6, tzinfo=timezone.utc)
JUL_23 = datetime(2026, 7, 23, 6, tzinfo=timezone.utc)
DEC_1 = datetime(2026, 12, 1, 6, tzinfo=timezone.utc)


def test_punjab_weather_cards_become_dated_pdf_advisories():
    page = PUNJAB_PAGES[0]
    items = parse_punjab_page(fixture("pdma_punjab_weather.html"), page, now=NOV_12)
    assert [item["title"] for item in items] == ["PDMA Punjab Weather Advisory – 10 November 2026"]
    item = items[0]
    assert item["source_url"] == "https://pdma.punjab.gov.pk/system/files/Weather_Advisory.pdf"
    assert item["location"] == "Punjab" and item["document"] is True and item["confirmed"] is False
    # Punjab reuses file names such as Weather_Advisory.pdf, so the date is part of the id.
    assert item["event_id"].startswith("pdma-punjab-20261110-")
    assert "category" not in item  # a general weather advisory is left for the reviewer
    assert allowed_source_link("pdma-punjab", item["source_url"])
    # Only the last week counts: nothing from this list is current on 1 December.
    assert parse_punjab_page(fixture("pdma_punjab_weather.html"), page, now=DEC_1) == []


def test_punjab_flood_alerts_are_categorised_and_encoded():
    items = parse_punjab_page(fixture("pdma_punjab_flood.html"), PUNJAB_PAGES[1], now=JUL_23)
    assert [item["title"] for item in items] == ["PDMA Punjab Flood Advisory – 22 July 2026",
                                                 "PDMA Punjab Flood Advisory – 19 July 2026"]
    assert all(item["category"] == "floods" for item in items)
    june = parse_punjab_page(fixture("pdma_punjab_flood.html"), PUNJAB_PAGES[1],
                             now=datetime(2026, 6, 17, 6, tzinfo=timezone.utc))
    assert june[0]["title"].startswith("PDMA Punjab FLASH FLOOD ALERT")
    assert june[0]["source_url"].endswith("/PEOC_34%20FLASH%20FLOOD%20ALERT%20%2816.06.2026%29.pdf")


def test_punjab_empty_list_is_fine_but_a_changed_page_fails_loudly():
    assert parse_punjab_page(fixture("pdma_punjab_snow_empty.html"), PUNJAB_PAGES[4], now=DEC_1) == []
    with pytest.raises(ValueError):
        parse_punjab_page(b"<html><body>redesigned</body></html>", PUNJAB_PAGES[0])


def test_kp_latest_weather_advisory_reads_day_first_dates():
    page = "https://rms.pdma.gov.pk/KPWeatherAdvisory.aspx"
    items = parse_kp_weather(fixture("pdma_kp_weather.html"), page, now=NOV_12)
    assert [item["title"] for item in items] == ["PDMA Khyber Pakhtunkhwa Weather Advisory – 10 November 2026"]
    assert items[0]["source_url"] == "https://rms.pdma.gov.pk/Advisories/Weather%20Advisory%2010-11-2026.pdf"
    assert items[0]["location"] == "Khyber Pakhtunkhwa" and allowed_source_link("pdma-kp", items[0]["source_url"])
    assert parse_kp_weather(fixture("pdma_kp_weather.html"), page, now=DEC_1) == []
    with pytest.raises(ValueError):
        parse_kp_weather(b"<html><body>redesigned</body></html>", page)


@pytest.mark.parametrize("url,hosts", [("https://pdma.punjab.gov.pk.evil.example/x.pdf", PUNJAB_HOSTS),
                                       ("http://pdma.punjab.gov.pk/x.pdf", PUNJAB_HOSTS),
                                       ("https://pdma.gov.pk/x.pdf", KP_HOSTS)])
def test_new_pdma_links_must_stay_on_their_hosts(url, hosts):
    assert safe_url(url, hosts) is None


def test_punjab_and_kp_poll_into_the_review_inbox(repository, monkeypatch):
    from app.db.official_feeds import SQLiteOfficialRepository
    from app.services import agency_scrapers, official_feeds
    from app.services.cap_feeds import public_cap_advisory

    class Nov12(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOV_12 if tz else datetime(2026, 11, 12, 11)
    monkeypatch.setattr(agency_scrapers, "datetime", Nov12)
    pages = {PUNJAB_PAGES[0]: fixture("pdma_punjab_weather.html"),
             PUNJAB_PAGES[4]: fixture("pdma_punjab_snow_empty.html"),
             "https://rms.pdma.gov.pk/KPWeatherAdvisory.aspx": fixture("pdma_kp_weather.html")}
    fetched = []

    def handle(request):
        fetched.append(str(request.url))
        if str(request.url) == PUNJAB_PAGES[2]:
            return httpx.Response(503)  # one broken list does not hide the others
        body = pages.get(str(request.url), fixture("pdma_punjab_snow_empty.html"))
        return httpx.Response(200, content=body, headers={"content-type": "text/html; charset=UTF-8"})
    sources = [OfficialSource(id="pdma-punjab", agency="PDMA", url=PUNJAB_PAGES[0], is_mock=False,
                              format="pdma_punjab"),
               OfficialSource(id="pdma-kp", agency="PDMA", url="https://rms.pdma.gov.pk/KPWeatherAdvisory.aspx",
                              is_mock=False, format="pdma_kp")]
    inbox = SQLiteOfficialRepository(repository.path)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            poller = official_feeds.OfficialFeedPoller(sources, inbox, client)
            await poller.poll_once()
            return poller.health
    assert asyncio.run(run()) == {"pdma-punjab": "ok", "pdma-kp": "ok"}
    assert sorted(fetched) == sorted([*PUNJAB_PAGES, "https://rms.pdma.gov.pk/KPWeatherAdvisory.aspx"])
    records = inbox.cap_advisories()
    assert {record.source_id for record in records} == {"pdma-punjab", "pdma-kp"}
    assert all(record.status == "PENDING_ADMIN_REVIEW" for record in records)
    assert repository.list_reports() == []  # never published to the map automatically
    public = [item for record in records if (item := public_cap_advisory(record, now=NOV_12))]
    assert {item.source_label for item in public} == {"PDMA Punjab", "PDMA Khyber Pakhtunkhwa"}
    assert all(item.agency == "PDMA" and item.document for item in public)


def test_new_pdma_sources_are_fixed_and_review_only():
    with pytest.raises(ValueError):
        OfficialSource(id="pdma-punjab", agency="PDMA", url="https://pdma.punjab.gov.pk/weather-advisory",
                       is_mock=False, auto_publish=True, format="pdma_punjab")
    with pytest.raises(ValueError):
        OfficialSource(id="pdma-kp", agency="PDMA", url="https://rms.pdma.gov.pk/other.aspx", is_mock=False,
                       format="pdma_kp")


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
