# Official government feed and public-page review intake

The FastAPI lifespan starts an async poller immediately and aims to poll every two minutes. Without configured sources, development and production use the built-in simulator plus a PMD CAP/RSS review feed; isolated tests use only the simulator. The simulator runs through the real internal ASGI endpoint, without a listening socket or outbound network. External fetches use verified TLS, no redirects, 15-second timeouts, a 90-second per-source limit and bounded responses. A slow set of configured sources can extend the cycle; one failed source does not stop the others. Shutdown cancels polling, drains atomic storage work and closes the client.

No documented public NDMA/PDMA JSON API contract was established, so ResQ reads their public pages (next section). The [NDMA alerts](https://ndma.gov.pk/alerts) and [PDMA Punjab](https://pdma.punjab.gov.pk/) pages are public information sources, not JSON APIs. [Alert Hub](https://cap.alert-hub.org/index.html) lists English/Urdu NDMA and PMD CAP/RSS links. On 22 November 2026, the PMD English endpoint returned valid XML, but its latest item was issued 10 November and expired 14 November; the Urdu feed was empty. The NDMA-labelled feed contained old test alerts with a Rwanda publisher, so ResQ does not accept it as a trusted NDMA integration. The PMD feed is an intermediary, not proof of government origin: current items enter admin review and never create map hazards automatically. The simulator is explicitly labelled as a ResQ exercise. An optional bounded HTML extractor can stage NDMA/PDMA advisory links for review without inventing coordinates. PDF extraction remains unimplemented.

## NDMA and PDMA public-page readers

NDMA and PDMA publish no machine-readable API, so ResQ reads their public websites (`app/services/agency_scrapers.py`). The readers are on by default (`SCRAPE_AGENCY_PAGES=true`) and run with the poller, but each site is fetched at most every 15 minutes, identifying itself as `ResQ-public-advisory-reader/1.0`. The NDMA and PDMA Sindh robots.txt files were checked on 25 November 2026 and allow the scraped paths. On 1 December 2026, PDMA Punjab's robots.txt returned 403 (no readable rules) and PDMA KP's reporting host had none (404); polling stays at one request per page every 15 minutes.

| Source ID | Page | What is read |
| --- | --- | --- |
| `ndma-alerts` | `https://ndma.gov.pk/alerts` | The alert list the page embeds as JSON (`var allAlerts`): title, description, impact, advised action, hazard, NDMA priority (1 Extreme, 2 Severe, 3 Moderate, 4 Minor), representative coordinates and date. Identical republished alerts are merged. |
| `ndma-advisories` | `https://ndma.gov.pk/advisories` | Dated advisory cards and their PDF links. |
| `pdma-sindh` | `https://pdma.gos.pk/` | The current year's "Alerts & Advisories" pages linked from the homepage (for example `/monsoon-2026-alerts-advisories/`), then their tables (title, dd-mm-yyyy date, PDF). |
| `pdma-punjab` | `https://pdma.punjab.gov.pk/weather-advisory`, then `/flood-advisory`, `/heatwave-advisory`, `/drought-advisories`, `/snow-advisory` | Each list's advisory cards: PDF link, `<time datetime>` date and title. Flood/heatwave/smog titles set the category; the date is part of the event ID because Punjab reuses file names such as `Weather_Advisory.pdf`. A broken extra list is skipped with a warning; an empty list (`view-empty`) is normal. |
| `pdma-kp` | `https://rms.pdma.gov.pk/KPWeatherAdvisory.aspx` | PDMA Khyber Pakhtunkhwa's latest weather advisory: the "Dated: dd/mm/yyyy" heading and the PDF shown on the page. |

Only items issued in the last 7 days are ingested (at most 30 per source). The sites give dates without times, so 09:00 PKT is used as the issue time; NDMA alerts and PDMA (Sindh, Punjab, KP) advisories are shown for 3 days and NDMA advisory documents for 5 days after issue. Links must stay on the agency's HTTPS host and are percent-encoded. Every item enters the private inbox as `PENDING_ADMIN_REVIEW` with `confirmed=false` and appears in the public **Source advisories** panel labelled "Awaiting local review", with agency severity, hazard and advice where available. Nothing is published to the incident map automatically: NDMA's coordinates are a representative point for a whole region, so an administrator must confirm a precise location before approving an incident. PDF contents are not parsed; the panel links to the document.

Not covered: PDMA Balochistan (`pdma.gob.pk`) publishes no advisory list and links to the PMD regional office instead (checked 1 December 2026). PDMA Punjab, unreachable from the development network on 25 November 2026, was reachable and added on 1 December 2026; `pdma.kp.gov.pk` is only the generic KP portal, so PDMA KP is read from its PEOC reporting host. A live read-only run on 1 December 2026 (temporary SQLite inbox) fetched all five Punjab lists and the KP page successfully; the newest items (Punjab drought advisory of 23 November, KP and Punjab weather advisories of 10 November) were older than 7 days, so nothing was current. If a site changes its layout, the reader reports `source_unavailable_or_invalid` in `/api/v1/admin/official-feeds/status` instead of producing wrong data; tests use trimmed copies of the real pages in `Backend/tests/fixtures/agency/`. Set `SCRAPE_AGENCY_PAGES=false` to stop reading the sites.

## Source configuration

Apply migrations 01–06 before using the Supabase adapter; they are applied to the connected project. The default needs no feed configuration:

```dotenv
NDMA_FEED_URL=
PDMA_FEED_URL=
OFFICIAL_FEED_SOURCES=[]
```

Restart the API and open `/dashboard`. The simulator's five-minute data window generates two high-confidence samples (earthquake inspection and road closure) and one unconfirmed flood sample, with changing coordinates in the Lahore pilot, severities, timestamps and descriptions. They pass through the existing analysis pipeline. Passing samples publish automatically to the same PostGIS incident table and invalidate the React feed; unconfirmed samples enter the admin queue. Each published sample expires after ten minutes. Window-stable IDs/payloads prevent duplicate insertion on repeated two-minute polls or server restarts. The dashboard loads the map automatically, labels sample cards and displays an English/Urdu simulation banner. Pending simulation records are also labelled `ResQ simulation` in the admin API. Approved simulation records retain sample labels. Exercise alerts are excluded from real hazard routing by migration 06, so generated emergencies cannot block real navigation. The PMD CAP poll runs independently; stale or empty PMD data does not stop the simulator.

For approved direct JSON feeds, set `NDMA_FEED_URL` and/or `PDMA_FEED_URL` to HTTPS `.gov.pk` endpoints. Explicit `OFFICIAL_FEED_SOURCES` entries take precedence; configured sources replace both defaults. Direct JSON endpoints retain the existing source allowlist/validation rules. `OFFICIAL_FEEDS_ENABLED` has been removed; old environment values are ignored rather than disabling the worker.

## PMD CAP/RSS review intake

The default PMD source is `https://cap-sources.s3.amazonaws.com/pk-pmd-en/rss.xml`, with `agency=PMD`, `format=cap_rss`, `auto_publish=false`. The poller accepts up to 20 recent links from that exact source path. Linked CAP XML must be `Actual`, `Public`, `Alert`/`Update`, timezone-aware and unexpired. Test, expired, malformed, cross-host and cross-source items are skipped. `ok_no_current_alerts` means the endpoint was reachable but had no current advisories. XML document types/entities and responses over 1 MiB are rejected. The public `GET /api/v1/official-advisories` exposes only current PMD title, short description, area, times and a source link from the private inbox. The bilingual dashboard panel labels them as awaiting local review and updates from the existing WebSocket signal, with a 30-second browser polling fallback. New items do not trigger verified crisis voice/push notifications. Area polygons/descriptions are never converted to point road hazards. Admins must independently confirm the source and event before publication. This intermediary may be stale or unavailable; do not rely on it as the only warning channel.

To obtain direct NDMA/PDMA integration, request a documented machine-readable feed from the [NDMA contact office](https://www.ndma.gov.pk/contact) and [PDMA Punjab](https://pdma.punjab.gov.pk/). Ask for endpoint URL, authentication and reuse terms, event schema, update/retraction semantics, expiry, severity, geospatial coverage, and test credentials. Do not send service secrets in chat or add them to the frontend. The [Pakistan government FAQ](https://pakistan.gov.pk/index.php/FAQS) directs disaster-data requests to NDMA. The existing JSON adapter can consume an approved `.gov.pk` endpoint once its contract is validated.

For public-page review intake, first check the agency's reuse terms/robots instructions and obtain permission if required. Then configure an explicitly reviewed page URL:

```dotenv
OFFICIAL_FEED_SOURCES=[{"id":"ndma-page","agency":"NDMA","url":"https://ndma.gov.pk/alerts","is_mock":false,"auto_publish":false,"format":"html"}]
```

The extractor follows no links, accepts only same-host HTTPS advisory links, reads at most 2 MiB, stages at most 100 unique entries and polls on the same two-minute cycle. Scraped entries are always `PENDING_ADMIN_REVIEW` and are not presented as current public advisories because the page links lack reliable expiry/area metadata. Admins see them in the account review page's **Official feed review** section and must independently confirm the source, fill current timestamps, category and precise coordinates, then approve or discard. The source page's HTML can change; check the per-source health status and queue routinely. Configuring a page replaces the built-in defaults. Do not use page scraping as the sole emergency warning source.

The older separate loopback mock remains available for malformed-feed/review exercises:

```powershell
python -m uvicorn mock_official_feeds:app --app-dir Backend/scripts --host 127.0.0.1 --port 8090
```

Ordinary configured mock sources must be loopback URLs, cannot auto-publish or be approved into live incidents, and are rejected in production. The built-in simulator is a separate reserved source: only source ID `resq-simulator` at the exact internal URL can use simulation publication, and it always writes `source=demo`, never `source=official`. Direct official sources must use HTTPS on an explicit `.gov.pk` host without URL credentials/query parameters. The sole CAP exception is the exact allowlisted PMD Alert Hub URL, which cannot auto-publish. Feed payloads cannot grant themselves trusted-source or simulator status. No API credential is invented or embedded in code.

Run exactly one polling API process for this deployment. Atomic database operations prevent duplicate publication across workers, but the current scheduler does not provide distributed polling leases; multiple processes would each fetch the sources. The existing feed WebSocket hub also remains process-local.

## JSON contract

The response is an array of events or an object containing `events`. Each event is at most 32 KiB:

```json
{
  "event_id": "agency-stable-id",
  "title": "Official flood advisory",
  "description": "Detailed advisory from the issuing authority, at least twenty characters.",
  "event_type": "flood",
  "severity": "high",
  "location": "Lahore",
  "latitude": 31.52,
  "longitude": 74.35,
  "timestamp": "2026-11-21T15:00:00+05:00",
  "expires_at": "2026-11-22T15:00:00+05:00",
  "confirmed": true
}
```

Use current timestamps when testing. Events older than 24 hours, more than five minutes ahead, without timezone-aware timestamps, expired, or with validity windows longer than seven days require correction/review. Category accepts `category` or `event_type`, with `flood`/`earthquake` normalized to existing `floods`/`earthquakes`; supported categories remain floods, earthquakes and security. Other hazard categories require explicit model/UI support and are queued. Severity must explicitly be moderate, high or critical. Coordinates use the platform's Pakistan bounds. Optional `title_ur` and `description_ur` use the existing report contract. Missing coordinates/title/location are never guessed.

## Trust, deduplication and publication

Valid events go through the existing verification engine. Its text analysis remains advisory, and does not establish factuality. Automatic publication additionally requires an operator-authorized real source, `confirmed=true`, a score of at least 60 and no analysis flags. The `trustScore` records the analysis score; human approval is independently audited. Corrected text receives a neutral score of 50 rather than an invented perfect analysis score. Unconfirmed, incomplete, stale, unsupported or ambiguous events enter `PENDING_ADMIN_REVIEW` with the original payload, validation field names and analysis/reasons. Malformed whole-document JSON, oversized responses and network failures cannot be turned into incidents and instead mark the source unhealthy; the admin status endpoint exposes the latest process-local result.

The stable source ID plus upstream event ID determines incident identity; when event ID is absent, a canonical-payload hash provides exact replay deduplication. Identical retries do not insert an incident or audit record twice. Changed payloads with the same event ID increment the revision and require admin review, preserving the previous approved incident until its expiry. Possible duplicates of existing incidents (same title/description and category, nearby coordinates, within one hour) are queued rather than published again. These are conservative exact-text/proximity checks, not semantic deduplication or proof that two emergencies are identical. Stable provider IDs are strongly recommended.

Inbox persistence, duplicate checking, incident publication and append-only audit insertion run within one transaction. PostgreSQL uses an advisory lock and row locks; SQLite uses `BEGIN IMMEDIATE`. Review requires the current revision, so concurrent/replayed decisions return 409. Official incidents have `source=official`, `verified=true` and the real coordinates; they appear through the existing public feed/map and feed invalidations, and participate in PostGIS hazard avoidance. PostgreSQL expiry and local expiry tracking remove expired official alerts from the feed; PostGIS excludes expired hazards. Ordinary community voting cannot change official alerts. Retractions and new provider-specific event categories need explicit adapter/lifecycle support; a revised advisory does not silently delete an older approved warning.

## Administrator API

- `GET /api/v1/admin/official-feeds/pending`: up to 100 oldest pending records, including reasons and raw/candidate data.
- `GET /api/v1/admin/official-feeds/status`: polling enablement and latest per-source outcome. This status is process-local, not a monitoring history.
- `POST /api/v1/admin/official-feeds/{id}/decision`: `{ "action": "approve" | "discard", "revision": 1, "reason": "Independent verification details", "corrected_event": { ... } }`. Complete current corrected data is mandatory when the stored candidate is invalid, and `confirmed` must be true for approval. Discard does not need corrected data.

All three admin endpoints require a fresh authenticated administrator, not a volunteer/delegated community reviewer, and return `Cache-Control: no-store`. The simulator endpoint is public, returns `Cache-Control: no-store`, and only generates JSON; requesting it does not insert records or trigger ingestion. Browser database roles cannot read the inbox/audit or call publication RPCs; the routing role has no access either. The account-review page includes an administrator-only official-feed review section. Account approval and ordinary community incident moderation retain their existing rules.

## Validation

`Backend/tests/test_official_feeds.py` covers auto-publication through a controlled trusted-source fixture, replay/revision/cross-source duplicate handling, incomplete/unconfirmed/stale/expired events, trust flags, admin correction/approval/discard, unauthorized access, mock isolation, network downtime, malformed JSON recovery, expiry and community moderation restrictions. An opt-in real PostGIS case stages migration 05 when needed and tests atomic publication, nullable official attribution, expiry, duplicate detection and revision-safe approval, entirely inside a rollback transaction.

```powershell
python -m pytest Backend/tests/test_official_feeds.py -q
$env:RESQ_RUN_POSTGIS_TESTS='1'
python -m pytest Backend/tests/test_official_feeds.py -k postgis -q
```

`Backend/tests/test_live_simulator.py` additionally covers dynamic cycle generation, real trust scoring, automatic startup-to-feed/queue ingestion through the internal ASGI endpoint, fallback/source precedence, reserved-source validation, label-preserving admin approval and rollback PostGIS publication/routing exclusion. The browser suite includes a native dashboard test against the running API, without mocked feed responses.

The remote integration check requires the same verified pooler/CA configuration as routing. Test fixtures roll back, while normal application startup intentionally persists clearly labelled, expiring simulation records. No test or simulator creates Auth users or changes account authority. Real agency schemas, freshness and delivery availability require an approved source integration; an active simulator is not a live agency connection.
