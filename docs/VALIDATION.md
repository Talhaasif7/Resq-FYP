# Validation record

Initially checked on 19 November 2026 in the supplied Windows workspace, with subsequent authentication, account-approval, routing, official-ingestion, alert-broadcast, community and report-evidence checks through 22 November 2026. Migrations 01-08 are applied to the connected Supabase database. Migrations 09-10 are prepared and passed a rollback-only check, but are not applied. The application remains locally hosted. No real emergency submission or email-delivery test was performed.

The shared-page UI revision was rechecked on 20 November 2026. Coverage includes all four account flows, profile, verified and pending volunteer views, shelter filtering, the safety guide, 404, automatic motion behavior without an in-app toggle, live device reduced-motion changes and animation on every route. Public and private page layouts were checked in desktop English/light mode and mobile Urdu/dark mode, with additional 320-pixel overflow checks. Queue failures are distinguished from empty queues, and review submission is tested with controlled fixtures. Additional landing-page checks covered English and Urdu at 320, 390, 768, 1024 and 1440 CSS pixels in light mode, plus phone and desktop dark mode, with no horizontal overflow in the light-mode size checks or violations in the selected axe rules.

The Google authentication revision was then checked on 20 November 2026: 42 backend tests, 15 frontend unit tests and 34 browser tests passed. New checks cover S256 proof forwarding, strict callback allowlists, transaction expiry/state, blocked tab storage, provider cancellation/unavailability, sanitized access sessions, protected-route return paths and exactly one code exchange under React StrictMode. The live local `/auth/google/start` endpoint returned HTTP 503 because the configured Supabase account service could not be reached. After project resumption and provider configuration, a live check confirmed `external.google=true`. The local Google-start endpoint returned HTTP 200, and Supabase returned an HTTP 302 Google authorization redirect with the supplied Client ID and expected provider callback. A real Google account consent and token exchange remains a user integration check; see [the activation guide](GOOGLE_AUTH_SETUP.md).

| Check | Result |
| --- | --- |
| Backend pytest suite | 142 passed; 16 opt-in scenarios skipped in the default run |
| Real PostGIS checks | 11 functional scenarios passed; revised 49.12 km spatial benchmark passed separately |
| Frontend unit tests | 26 passed |
| Chrome browser suite | 61 passed in the preceding full run; the new source-advisory panel has focused unit coverage |
| Strict TypeScript, including unchecked indexed access and unused declarations | Passed |
| ESLint | Passed without warnings or errors |
| Prettier check | Passed |
| Production frontend build | Passed |
| npm dependency audit, full dependency tree after updates | 0 vulnerabilities reported |
| npm production dependency audit | 0 vulnerabilities reported |
| Git whitespace check | Passed |

The final account-approval revision passed 62 backend tests, 15 frontend unit tests and all 44 Chrome browser tests. After visual inspection, shared account textarea styling was corrected; all 10 approval browser scenarios were rerun successfully, and the production build/format check passed again. Approval forms, pending/rejected/approved states, administrator and delegated reviewer queues, identity document downloads, emergency calling while restricted, English/Urdu mobile layouts and animation on the new routes are covered. Screenshots of the new application and review pages were inspected.

The backend tests cover persistence, unauthenticated requests, role spoofing, invalid coordinates/categories, reputation spoofing, independent moderation, self-review, duplicate/concurrent reviews, WebSocket invalidation, SOS acknowledgements, recovery-token forwarding, password preservation, sanitized failures, CORS, production configuration, Urdu digits and per-request credential isolation in the HTTP pool. The account-approval revision additionally tests pending Google/email accounts, direct API bypass attempts, editable metadata claims, administrator/delegated reviewer permissions, private KYC access, required identity fields, approval audit records, atomic concurrent decisions, rejected application revisions, duplicate signup and persistent five-attempt/15-minute login lockout.

Frontend tests cover malformed responses, cancellation, timeouts, expired/corrupt sessions, blocked storage, persistent language semantics, desktop/mobile rendering, English/Urdu navigation, light/dark contrast, filters/search, draft retention, API authorization, GPS recording, sample-mode isolation, shelter capacities, keyboard interaction, focus restoration, live invalidation and unavailable map tiles.

The browser suite runs selected axe WCAG A/AA rules. It is not a complete manual WCAG certification. Screenshots were inspected for the landing page, light/dark dashboards, all account layouts, shelter directory, safety guide, profile, volunteer queue and 404, including English/Urdu mobile layouts. Additional landing-page checks at 320, 390, 768 and 1024 CSS pixels in both languages found no horizontal overflow or violations in the selected axe rules. Browser APIs and backend responses in these tests use controlled fixtures; real provider access and real device voices need integration testing.

The production build emits the interactive map separately (approximately 156 kB JavaScript and 15 kB CSS before compression). Page routes are split as well. The Manrope variable font is served locally; no third-party font request is required to render the interface. Bundle sizes are observations, not measurements of emergency response latency.

The preinstalled Python environment emits one Starlette `python_multipart` deprecation warning. The SWC plugin emits a non-failing suggestion to use the standard React plugin with Vite's newer bundler. Neither warning changes the test outcome.

PostGIS routing, official publication/review, account SQL functions, the alert outbox and community storage have been exercised against the connected Supabase database. The migration runner verified private table/function permissions and rolled back synthetic account-operation checks. The 09-10 migration preview identified exactly two pending files; its rollback-only execution and permission checks passed. Incident evidence and answer votes are implemented and tested locally, but need those two migrations for connected Supabase use. PMD CAP/RSS was fetched read-only: its latest English item was expired and the Urdu index was empty on 22 November 2026. The NDMA-labelled CAP feed held obsolete Rwanda test data and was excluded. Local tests verify two-minute polling configuration, current/expired/test filtering, source URL restrictions, duplicate suppression, a new-item WebSocket invalidation, safe public projection, and dashboard updates without reload. Direct NDMA/PDMA provider endpoints, SMS OTP and Firebase project activation remain unconnected. Availability, concurrent-user capacity and scoring precision remain unmeasured; see [the architecture audit](ARCHITECTURE.md).

On 20 November 2026, the project owner explicitly selected the first administrator email. The matching Supabase Auth account was confirmed as email-verified; its server-controlled administrator role was updated and read back successfully. Using a fresh provider user response, the server account policy returned approved/administrator/reviewer access for that account. The live local frontend and API returned HTTP 200; unauthenticated `/accounts/review` returned HTTP 401. This administrator operation did not create a browser session, impersonate a user, send email or submit an incident. Subsequent controlled migrations enabled the Supabase report/account store; `REPORT_STORE=supabase` is now active locally.

Email code, password and Google flows are covered with controlled provider responses in automated tests. Actual email delivery/template configuration, SMS and a real Google consent flow have not been validated end to end. Account SQL functions have passed rollback integration checks. See [the account approval guide](ACCOUNT_APPROVAL.md) for the distinction between implemented safeguards and provider/deployment requirements.

## Hazard-aware routing, 21 November 2026

Migration 04 enables private PostGIS/pgRouting road tables, incident hazard lifecycle fields and a read-only routing role. An OpenStreetMap import loaded 33,445 nodes and 38,979 road segments for the Central Lahore pilot. The running API returned HTTP 200 for health/coverage and HTTP 401 for an anonymous route request. A native FastAPI TestClient check used the real async database/session/service pipeline with an isolated authentication fixture and returned a 5.14 km road route containing 147 geometry positions. It did not create a user, log in as an existing account or persist any route/location history.

The twelve real PostGIS scenarios cover road-following detours with an independent `ST_Intersects` assertion, exact FR-09 fallback, surrounded origins outside individual circles, four excluded hazard lifecycle states, one-way direction, incomplete boundary coverage, same-edge projections, dynamic hazard/version changes and a near-50 km performance case. Synthetic roads and hazards are created within transactions and rolled back; no synthetic crisis reports are published. The default suite also tests endpoint authorization, input bounds, capacity/missing-data errors, timeout handling and sanitized database failures; importer tests cover access rules, direction, incomplete extracts and grade separation.

The 49.12 km benchmark used 9,860 road segments and three hazards; initial measured spatial calculations were approximately 0.55–0.74 seconds including their query round trips. Real-road profiling found a cold JIT compilation delay, so routing transactions explicitly disable JIT. On the 38,979-edge pilot, the measured 5.14 km spatial calculation with JIT disabled took approximately 0.54–0.97 seconds. One subsequent full integration run passed all eleven functional cases but the benchmark hit the 1.9-second application deadline; an isolated transport-inclusive retry also timed out. Follow-up `EXPLAIN ANALYZE` on the same rollback benchmark measured database execution at 0.080–0.162 seconds and query round trips at 0.289–0.484 seconds. Parameter-bound profiling also returned valid routes in 0.67–1.26 seconds. These observations are consistent with intermittent remote-transport delay rather than excessive spatial execution. The NFR-04 test now measures server execution, planning and output serialization with PostgreSQL 17's `EXPLAIN (ANALYZE, SERIALIZE TEXT, FORMAT JSON)`, logs network time separately and validates a real route result. Application timeout behavior remains independently tested; no runtime deadline was relaxed to pass the benchmark.

The revised benchmark passed with server planning/execution/serialization times of **0.147, 0.099 and 0.100 seconds** and observed query round trips of **0.342, 0.289 and 0.289 seconds**. The returned route measured 49,120.15 m. The eleven functional cases passed in the preceding complete integration run; this revised performance case was verified separately.

The runtime retains a 1,600 ms PostgreSQL statement deadline and a 1.9-second application calculation deadline; slow requests return 504 and clear the route. Native API smoke requests, including session preparation/transport but using a test authentication fixture, took approximately 1.7–3.0 seconds across observed runs. Authentication and connection setup add separate latency. These are scenario measurements, not a concurrent-user, all-route or end-to-end latency certification.

Seven new Chrome scenarios verify green geometry, longitude/latitude conversion, bearer forwarding, route removal on failure/no-path/expiry, GPS/map/coverage selection, pending/demo restrictions and Urdu mobile accessibility/overflow. The complete 51-test Chrome suite passed. Routing desktop/mobile screenshots were inspected, and strict TypeScript, ESLint, 15 frontend unit tests, formatting and the production build passed. Browser responses remain controlled fixtures; native database checks are separate.

Coverage is currently Central Lahore only. Turn-by-turn navigation, OSM turn-restriction relations, traffic, vehicle clearance, physical road availability and unreported hazards are not modeled. See [routing setup and operational limits](SAFE_ROUTING.md).

## Official ingestion, 21 November 2026

The new 22-case mock/local suite passed, covering complete trusted events, incomplete/unconfirmed/stale/expired data, advisory trust flags, replay/revision/cross-source duplicate handling, administrator correction/approval/discard, unauthorized access, mock isolation, malformed JSON recovery, network downtime, expiry, protected official moderation and actual FastAPI lifespan polling/client shutdown. The complete backend suite passed 105 tests with 13 opt-in database cases skipped. After preserving a neutral trust score for corrected human approvals, all 22 ingestion cases passed again. A separate real PostGIS integration passed for atomic official publication, null human attribution, expiry, duplicate detection and revision-safe review/replay. All synthetic official incidents and inbox/audit entries were rolled back. Migration 05 then passed the controlled runner's permission/account checks and was committed. No mock events were published to the live database. Native health/feed/coverage checks returned HTTP 200, anonymous admin access returned 401, and the service-role adapter read an empty official inbox successfully.

That initial revision kept ingestion disabled. The subsequent live-simulator revision below replaces that default with an always-running startup worker and a built-in dynamic source; agency deliveries still need approved real URLs. Real JSON/XML provider contracts and live delivery SLAs are not certified. The feature supplies an admin API rather than a new React admin review screen. See [official ingestion setup and limits](OFFICIAL_FEEDS.md).


## Default live simulator, 21 November 2026

The complete backend suite passed 113 tests with 14 opt-in database scenarios skipped. Eight new regression cases cover fallback/source precedence, cycle-stable changing coordinates/severities/timestamps, actual advisory trust scoring, immediate startup-to-feed/queue ingestion through the internal ASGI endpoint, reserved simulator-source validation and label-preserving administrator approval. The lifecycle test's injected transport was updated for the optimized internal-only client, and the complete suite passed again.

A separate real PostGIS rollback check passed for simulation publication with real spatial points and exclusion of those samples from real route hazards. Migration 06 passed the controlled migration runner's permission/account checks and was applied. The running API was reloaded and automatically published two labelled simulation alerts, with one uncertain simulation in the private pending queue; no manual poll/ingestion endpoint was called. These intentionally persisted application records expire after ten minutes and differ from test fixtures that roll back.

A native Chrome test against the running frontend/API (without mocked feed responses) confirmed the simulation banner, sample incident cards, automatic map loading and rendered markers. Its English screenshot was inspected; the same test also passed at 390 CSS pixels in Urdu/RTL with no horizontal overflow. Tile requests were deliberately aborted in this browser test to verify marker rendering despite unavailable basemap tiles. All 52 Chrome tests passed, and the expanded Urdu native check passed again separately. Strict TypeScript, the production frontend build and ESLint passed. The service remains a ResQ exercise source, not a certified NDMA/PDMA delivery connection.

## Real-time alerts, 22 November 2026

The complete backend suite passed **123 tests** with 15 optional database cases skipped. The new backend tests exercise durable SQLite publication, published-only projection, token ownership/approval, socket heartbeat and cleanup, duplicate suppression, outbox retries, and the no-Firebase configuration. A separate rollback-only PostGIS trigger/claim/ack check passed; migration 07 passed the controlled permission/account checks and was applied. A committed, labelled simulation sample reached a native running WebSocket in **0.9041 seconds**. The local isolated backend delivery test measured **0.4812 seconds**. These are single-event observations, not load-test certification.

The frontend unit suite passed **18 tests**, including three service-worker push-payload cases. Strict TypeScript, ESLint, formatting and the production build passed. The complete **55-test Chrome suite** passed, including three new cases for immediate toast/feed/map updates, duplicate suppression, language-specific voice, malformed/stale frames, ping/pong and reconnect. Firebase was not configured, so no actual FCM device delivery was tested. See [real-time alert setup and limits](REALTIME_ALERTS.md).

## Community chat and Q&A, 22 November 2026

Five new local backend cases passed for public Q&A, independent account approval, client role-spoof prevention, verified-answer authority, persisted room messages, profanity/link filtering, moderator hiding and blocked unapproved/exercise rooms. The complete backend suite passed **128 tests** with 16 optional database cases skipped. Migration 08 passed the controlled rollback-only permission/account check, then was applied to the connected Supabase project. A separate real PostGIS test passed for private community rows, official-answer constraint and atomic flag/hide/audit; every synthetic row was rolled back. The running API returned HTTP 200 and an empty thread list from the real Supabase Q&A table.

Three frontend component tests passed for Q&A authority controls and live chat authentication/message/removal handling; the full frontend unit suite passed **21 tests**. Strict TypeScript, ESLint, formatting and the production build passed. The complete **57-test Chrome suite** passed, including two new scenarios for public Q&A, Urdu RTL mobile accessibility, incident-room authentication, live messaging and hide events. The subsequent navigation change was checked in the three affected Chrome scenarios; one ambiguous test selector was corrected and its mobile keyboard/accessibility case passed on rerun. Browser responses in those scenarios are controlled fixtures; native database checks are separate.

## Phase 1 gap closure (25 November 2026)

Implemented: standard Web Push replacing Firebase, shelter administration and nearby search, reporter reputation and volunteer badges, the SOS lifecycle and responder queue, reviewer/administrator push reminders, offline snapshots with an installable app shell, Roman Urdu normalization and duplicate detection, multilingual Q&A/chat moderation, the administrator-configurable suspicious threshold, chat presence and reconnect queueing, and spoken route guidance.

- Backend: **237 passed**, 16 optional database cases skipped. Web Push tests decrypt the RFC 8291 body with a simulated browser key and verify the ES256 VAPID signature; subscription endpoints outside vendor push services are rejected.
- Frontend: strict TypeScript, ESLint, Prettier and the production build passed; **39 unit tests** passed.
- Browser (Chrome, mocked APIs): **67 passed**. The live-simulator spec is an integration test that needs the API on port 8000 and was not run, because that API writes simulated alerts into the connected Supabase project. A browser test found and fixed a form-reset bug in shelter administration.
- Not verified: Web Push delivery to a physical device, Supabase behaviour of migrations 11-13 (not yet applied), and the zero-shot moderation model with real weights.

### NDMA/PDMA page readers (26 November 2026)

Backend **248 passed** (16 optional database cases skipped), frontend **40 unit tests** passed, typecheck/lint/format clean. Parsers are tested against trimmed copies of the real NDMA alerts, NDMA advisories and PDMA Sindh pages. A live read-only run against the real sites (into a temporary SQLite file) ingested 11 current NDMA alerts and 1 NDMA advisory document as pending review; PDMA Sindh had no advisory from the last 7 days. PDMA Punjab refused connections from the development network.

### Bilingual voice for every alert (26 November 2026)

Backend **259 passed**, frontend **40 unit** and **68 browser** tests passed (typecheck, lint, format clean). Voice tests use a stand-in engine: scripts, number spelling, caching, the audio endpoint, pre-generation and the device-voice fallback are covered. **Not verified with the real models:** the English and Urdu speech models (`facebook/mms-tts-*`) could not be downloaded on the development network (about 20 KB/s), so Urdu translation quality, speech quality and synthesis time are untested. Machine-translated Urdu has not been reviewed by a person.

### Usual route vs safe alternative, and a real database run (26 November 2026)

All 14 migrations were applied to a disposable local PostgreSQL 16 + PostGIS 3.5 + pgRouting 3.7 container (Docker image `pgrouting/pgrouting:16-3.5-3.7.3`) with a small Supabase stand-in (`Backend/tests/fixtures/supabase_stub.sql`). This is the first execution of migrations 09–14. With the opt-in database tests enabled, the **whole backend suite passed (278 tests)**, including three new routing cases: a crisis on the usual road marks it BLOCKED and names the crisis while the safe route detours; a clear road reports no blockers and matches the safe route; with no safe path the blockage is still explained. A rollback-only SQL check confirmed the reputation triggers (+10 for a verified report, review counted), the SOS lifecycle defaults and one-open-SOS-per-person index, and admin settings.

On the 9,860-edge, 49 km benchmark with three hazards on the straight road, the safe calculation took 0.07–0.10 s and the full request including the usual-route comparison 0.15 s (usual route 47.9 km, blocked by all three; safe alternative 49.1 km). Frontend: 40 unit and **70 browser** tests passed.

To repeat locally:

```powershell
docker run -d --name resq-postgis-test -e POSTGRES_PASSWORD=resq-local-test -p 127.0.0.1:55432:5432 pgrouting/pgrouting:16-3.5-3.7.3
Get-Content Backend/tests/fixtures/supabase_stub.sql | docker exec -i resq-postgis-test psql -U postgres
Get-ChildItem Backend/app/db/migrations/*.sql | Sort-Object Name | ForEach-Object { Get-Content $_ | docker exec -i resq-postgis-test psql -v ON_ERROR_STOP=1 -U postgres }
$env:RESQ_RUN_POSTGIS_TESTS='1'; $env:ROUTING_SSL_MODE='disable'; $env:ROUTING_DB_POOLER_HOST=''
$env:DATABASE_URL='postgresql://postgres:resq-local-test@127.0.0.1:55432/postgres'
python -m pytest Backend/tests -q
```

`ROUTING_SSL_MODE=disable` is for this disposable container only; production configuration rejects it.

### Supabase migrations 09–14 applied (26 November 2026)

The runner's read-only preview reported exactly 09–14 pending on PostgreSQL 17.6. Its checksum comparison now ignores LF/CRLF differences (migration 06 had been recorded with CRLF line endings and is identical apart from them); any real content change still stops the run. `--check` staged all six, passed the browser-role permission checks and the rollback-only account function checks, and rolled back; `--apply` then committed them in one transaction. A follow-up preview shows nothing pending and row-level security on every public table. Read-only checks through the application adapters confirmed reputation, platform settings and the SOS queue on Supabase, and that `resq_route`/`resq_route_blockers` are executable by the routing role but not by browser roles.

### Lifecycle, categories, regional alerts, statistics (29 November 2026)

Migration 15 and the matching API/UI were verified on the local PostGIS container: the full backend suite **302 passed** with the real-database tests (new: smog/heatwave do not block roads; verifying with a 120 m radius sets the radius and a 12-hour fire period with exactly one outbox event; resolving reopens the road). Frontend: typecheck, lint, **40 unit** and **75 browser** tests passed. Migration 15 was then applied to Supabase after a passing `--check` (a read-only count showed no existing crisis affected by the expiry backfill); nothing is pending, row-level security covers every public table, and `/verify/stats` reads from Supabase. Not yet done: sending a real decision email (the SMTP call is covered with a stand-in).
