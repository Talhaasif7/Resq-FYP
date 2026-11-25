# ResQ architecture and Phase 1 audit

This review uses `FYP Phase-I Documentation Template_updated (1).docx` in the repository root, the existing React/FastAPI implementation, and `learn.md`. The Word document describes the intended system, including integrations and performance goals that the original source did not implement. Its implementation claims are not evidence of deployed capabilities.

## What the review found

The original frontend had repeated page headers, page-local language providers, unchecked `fetch` responses, disabled TypeScript strictness, simulated media recording, fixed map markers and straight-line “safe routes”, fictional statistics, and local-only identity verification. The backend implemented authentication and a scoring prototype, but kept reports in a process-local Python list. It had no incident or shelter PostGIS schema, live transport, authoritative moderation permissions, or persistent SOS workflow.

The most consequential defects were a password-reset endpoint that ignored its token, a shared mutable Supabase authentication client, client-supplied reputation values, unrestricted voting, credibility scores being treated as incident severity, and an SOS response claiming rescue dispatch when no integration existed.

## Implemented architecture

```mermaid
flowchart LR
    UI[React pages and shared shell] --> I18N[Typed English / Urdu catalog]
    UI --> Query[TanStack Query cache]
    Query --> API[Timeout / cancellation / Zod boundary]
    UI --> WS[Reconnecting WebSocket]
    API --> HTTP[FastAPI / Pydantic contracts]
    HTTP --> Auth[Stateless Supabase Auth adapter]
    Auth --> Approval[Account approval / private KYC / reviewer authority]
    Approval --> Accounts[AccountRepository / audit / login lockouts]
    Accounts --> SQLite
    Accounts --> PG
    HTTP --> Score[Bounded scoring thread pool]
    HTTP --> Repo[ReportRepository protocol]
    Repo --> SQLite[SQLite / development]
    Repo --> PG[Supabase PostgreSQL / PostGIS]
    HTTP --> Routing[Approved route request / typed GeoJSON]
    Routing --> Session[SQLAlchemy async / read-only routing role]
    Session --> Spatial[PostGIS hazard buffers / directed pgRouting]
    Spatial --> PG
    HTTP --> Events[Bounded feed invalidations]
    Events --> WS
    PG --> Outbox[Transactional alert outbox]
    SQLite --> Outbox
    Outbox --> Dispatch[Typed alert dispatcher]
    Dispatch --> WS
    Outbox --> WebPush[Optional Web Push / VAPID worker]
```

### Frontend boundaries

- `lib/contracts.ts`: runtime schemas and inferred TypeScript domain types. Server payloads and saved sessions are untrusted until parsed.
- `lib/api.ts`: one request boundary, bearer authentication, 20-second timeout, abort propagation, response validation, and explicit HTTP/network errors. Mutations are never retried automatically.
- `contexts/AuthContext.tsx`: expiring sessions, cross-tab logout synchronization, real recovery-link tokens, and no local mechanism to grant verification.
- `lib/google-auth.ts`, `pages/AuthCallback.tsx` and `api/google_auth.py`: Google sign-in/sign-up through the configured Supabase provider, S256 PKCE, tab-bound state and verifier, strict callback origins, one-time exchange, URL scrubbing and a filtered access-session response. Google provider credentials stay in Supabase; activation and integration limits are documented in [the setup guide](GOOGLE_AUTH_SETUP.md).
- `contexts/LanguageContext.tsx` and `lib/messages.ts`: one persistent provider for all routes, complete typed message pairs, and document-level `lang` and `dir`. Dialog portals inherit the document language.
- `hooks/use-crisis-feed.ts`: cached reads, legacy invalidation WebSocket, heartbeat detection, fallback polling and cleanup. The separate `hooks/useEmergencyWebSockets.ts` validates committed alert events, reconnects, deduplicates, updates map/feed immediately and refreshes the canonical feed.
- `components/layout`: shared navigation, account layouts, language controls and emergency entry points.
- `components/organisms`: report submission, scoring explanation, map, voice playback and emergency-location recording.
- `components/organisms/SafeRoutePlanner.tsx`: approved-account routing, GPS/map endpoint selection, coverage discovery, bounded response contracts, ten-second refresh and expiry/error removal. `InteractiveMap.tsx` renders returned road geometry in green and hazard polygons separately. Route data is removed on logout and never reused as an error fallback.
- `components/organisms/CommunityChat.tsx`, `CommunityQuestions.tsx`, `CommunityFlag.tsx` and `lib/community.ts`: validated room frames and Q&A responses, live message/flag updates, public thread reads, approved-user forms and role-specific controls. The backend independently enforces every authority check.
- `pages`: composition, filtering, route-specific state and moderation. Public safety information is readable without signing in; submissions and account pages require authentication.

The landing bundle excludes Leaflet, the map stylesheet and account/dashboard page code. The interactive map loads only on request. Native SVG previews need no external requests and are schematic, not navigation maps. Device voice playback never silently falls back to a different language. Missing Urdu voices are explained in Urdu.

Static fixtures in `data/demo.ts` remain isolated behind `?demo=true`. Separately, the always-running built-in agency simulator intentionally persists expiring, clearly labelled `source=demo` exercise alerts through the real ingestion pipeline. The live dashboard shows a bilingual simulation notice and sample card labels; real route calculations exclude exercise hazards. Counts describe the returned feed (latest 100 published reports), not a national census of incidents. Empty results do not establish safety.

Sample views disable report submission and location recording. The emergency dialog's direct-call link is labelled for Punjab; [Punjab Police's official emergency directory](https://punjabpolice.gov.pk/emergency_help) lists Rescue Service 1122 (checked 19 November 2026). Tapping the link opens the device dialler; ResQ does not place a call or dispatch responders automatically.

### Backend boundaries

- `models/reports.py`: bounded Pydantic inputs and explicit output contracts. Category, severity, numeric ranges and report size are validated. Coverage coordinates use a Pakistan bounding box; this is not an exact territorial polygon check.
- `services/auth_provider.py`: stateless Supabase HTTP calls. The provider validates bearer tokens and supplies fresh server-controlled metadata. User-editable metadata and frontend route guards are not authorization boundaries.
- `services/accounts.py`, `api/accounts.py`, `models/accounts.py`, `db/accounts.py`: independent account approval, administrator/authorized member reviews, private volunteer KYC, revision checks, atomic decisions and audit records. Every report/SOS request requires approved account status; incident moderation additionally requires approved KYC or administrator authority. Google never bypasses these checks. See [account approval](ACCOUNT_APPROVAL.md) for the authority matrix and deployment requirements.
- `core/transport.py`: bounded, lifecycle-owned HTTP connection pooling. Bearer credentials are passed on individual requests; the pool holds no mutable Supabase user session.
- `services/verification.py`: retained experimental linguistic, historical and optional multilingual model analysis. Heavy libraries and model downloads are opt-in. Inference runs outside the ASGI event loop, with two concurrent scoring slots and a bounded admission wait. Urdu/Arabic and Latin decimal digits are normalized before numeric consistency checks. Missing translations are shown as unassessed.
- `db/reports.py`: repository protocol, persistent SQLite development implementation and a production Supabase adapter. SQLite uses WAL, per-operation connections, parameterized queries, transactions and unique reviewer constraints. Moderators cannot review their own reports. A recorded review controls publication; AI scores never publish automatically or determine severity.
- `db/notifications.py`, `services/alerts.py`, `api/alerts.py`: private transactional alert outbox, typed public event projection, bounded single-process WebSocket fanout, heartbeat/reconnect protocol, and owner-controlled device token registration. `services/push.py` is the optional independent standard Web Push (VAPID) delivery worker; see [setup and limits](REALTIME_ALERTS.md).
- `api/verify.py`: public verified feed, private review queue, authenticated report/SOS submission, authoritative voting, shelter directory and health/capabilities. `services/events.py` retains bounded legacy feed invalidations.
- `models/official_feeds.py`, `services/official_feeds.py`, `services/cap_feeds.py`, `db/official_feeds.py`, `api/official_feeds.py`: operator-allowlisted JSON sources; a lifespan-owned two-minute async poller; existing advisory analysis; persistent replay/revision/proximity duplicate handling; atomic official publication; expiry and administrator-only inbox/review with optimistic revisions and audit records. Ordinary mock sources cannot publish. The reserved simulator publishes labelled samples through the internal ASGI endpoint. A PMD CAP/RSS intermediary is polled by default; current valid source advisories appear in a separate public panel, pending local review, and cannot create point hazards without independent review. Explicit real sources replace the defaults; see [source configuration and review API](OFFICIAL_FEEDS.md).
- `models/routing.py`, `api/routing.py`, `services/routing.py`, `db/routing.py`: bounded route inputs and GeoJSON outputs; an approved-user endpoint; per-request, repeatable-read read-only async sessions; parameterized spatial calculations and sanitized 422/503/504 errors. PostgreSQL has a 1,600 ms statement deadline; the spatial service has a 1.9-second application deadline.
- `models/community.py`, `db/community.py`, `services/community.py`, `api/community.py`: private persisted Q&A and per-incident chat, server-derived authority labels, first-frame WebSocket bearer authentication, approval rechecks, bounded abuse controls, and verified-volunteer/admin moderation. See [community protocol and limits](COMMUNITY.md).
- `main.py`: application factory, explicit CORS origins, lifecycle-owned optional model warmup, and sanitized unexpected errors.

Migrations 01-08 are applied to the connected Supabase database. Migrations 09-10 for private report media and community answer votes are prepared but not yet applied. They supply geographic points and GiST indexes, incident/review/shelter/SOS tables, atomic moderation/account decisions, private road graphs, the alert outbox/device registry and private community entries/flag audit. Migration 04 adds PostGIS routing, 05 official ingestion, 06 simulation rules, 07 alert broadcast and 08 persisted chat/Q&A with atomic moderation. Official incidents have no invented human reporter account. Original OSM node IDs preserve real road topology and grade separation. An atomic import loaded the Central Lahore pilot; coverage is discoverable through `/routing/coverage`. The application remains locally hosted. See [the spatial calculation and data guide](SAFE_ROUTING.md).

## Phase 1 traceability

| Requirement | Current implementation and remaining work |
| --- | --- |
| FR-01/02 accounts and login | Name/email/city/role/phone registration, Supabase password authentication and Google PKCE, email links/codes, independent account approval, persistent five-attempt/15-minute lockout, expiring bearer sessions and recovery tokens. SMTP, code templates and OAuth settings are deployment dependencies. SMS and the document's 24-hour inactivity policy remain unconfigured. |
| FR-03 crisis feed | Persisted, verified-only feed; category/search filters, push invalidation, polling fallback, explicit stale/error states. Latest 100 records in the UI; API limit capped at 200. |
| FR-04 incident submission | Authenticated bilingual text, observed severity and coordinates, plus optional English/Urdu browser voice recordings, photos and short videos. Evidence is private to the author and verified reviewers, with size/signature checks and a retry path that does not duplicate the report. SQLite stores bytes locally; Supabase uses a private Storage bucket after migration 09. Automated transcription is not connected. |
| FR-05 scoring | Existing prototype made optional and nonblocking. A preprocessing layer normalizes Urdu script (letter forms, diacritics, digits) and maps Roman Urdu/Urdu crisis vocabulary to canonical terms before classification. Duplicate detection compares each new report with reports from the last 6 hours within 3 km (bounding-box query, then great-circle distance) using cosine similarity over canonical tokens and character trigrams, which works across English, Roman Urdu and Urdu: a repeat by the same reporter lowers the advisory score by 15; independent nearby reports raise it by 5 each (max 10). Reviewers see similar reports in the queue. No claim of validated accuracy, misinformation detection precision or independent factual verification. |
| FR-06/07 review | Reports scoring below the administrator-configurable threshold (default 40, range 10–90, `/api/v1/admin/settings`, migration 13) are marked suspicious; all reports wait for independently verified volunteers. Unique per-volunteer decisions, self-review prevention, audit rows and explicit publication. The document duplicates FR-06 in FR-07; UC-07 clarifies volunteer review. Reporter reputation (start 50, verified +10, rejected −5, clamped 0–100) is updated in the same transaction as each verdict (SQLite) or by migration-11 triggers (Supabase); it feeds the advisory score and is shown to reviewers only. Volunteers earn bronze/silver/gold badges at 5/25/100 completed reviews; `/verify/reputation` and the profile page show both. Each new report sends a Web Push (`/verification`) to KYC-verified volunteers, escalating to administrators when none exist, coalesced to one push per 5 minutes. Volunteer coverage areas are free text, so alerts are not yet geographically filtered. |
| FR-08/09 safe routing | Road-constrained PostGIS/pgRouting routes exclude unresolved, unexpired ACTIVE/VERIFIED incident buffers. Returned GeoJSON is checked again before display. HTTP 200 `NO_SAFE_ROUTE_FOUND` preserves the required exact fallback; missing coverage and computation failures remain separate errors. Real OSM coverage currently contains Central Lahore only. Dynamic refresh, expiry, GPS/map selection and green geometry are connected. Maintained road imports and operational hazard lifecycle management remain necessary. Each newly checked route (or the no-safe-route result) is spoken once in the selected language with distance and number of hazard areas avoided, with a replay button; the data has no street-level instructions, so this is route guidance rather than turn-by-turn navigation. |
| FR-10 shelters | Administrator maintenance at `/admin/shelters` (`/api/v1/admin/shelters`: create, edit, close, quick occupancy update) with capacity/coordinate/phone validation. Public `/verify/shelters/nearby` searches 20 km, expands to 50 km and then 100 km (PostGIS `ST_DWithin` on Supabase, great-circle distance on SQLite), returns distance-sorted results, and the page offers *Shelters near me*, distances, *Get directions* (device maps app) and a search-by-city fallback when location is denied. Coordinates are not stored or logged. Deployment must populate real records. |
| FR-11 voice | User-initiated English/Urdu TTS and automatic critical alert playback using the selected device voice, subject to browser speech permissions and installed voices. Missing voices are explained; a service worker cannot speak while the app is closed. |
| FR-12 push | Transactional outbox, typed `/ws/alerts` fanout, live toast/feed/map update, browser notification permission and local notifications. Firebase is replaced by standard Web Push: VAPID-signed, RFC 8291-encrypted delivery, a subscription registry restricted to vendor push services, and the service worker. Closed-app delivery activates once VAPID keys are generated. Multi-worker fanout requires a shared broker. |
| FR-13 volunteer KYC | Private CNIC/document, coverage area and reason submission; administrator approval/rejection with reasons, applicant status and resubmission; backend-authoritative KYC moderation permissions. Identity files are excluded from incident reports and community reviewer responses. Database migration 03 is required for production. Notifications and formal identity-review operations remain deployment work. |
| FR-14 trust panel | Displays real submission analysis, mode and unassessed values; invented percentages and aggregate accuracy statistics removed. |
| FR-15 SOS | A 5-second cancel window precedes sending. Device GPS (with accuracy) is sent; if GPS fails, the last fix saved in the last 6 hours is sent and labelled `last_known` (cleared on sign-out). One open signal per person (`active` → `acknowledged` → `resolved`, or `cancelled` by the sender); repeat taps refresh its location. Verified volunteers and administrators get an immediate Web Push and a `/responders/sos` queue (10-second refresh, contact number, directions, acknowledge/resolve). Lock-screen pushes carry no names. Responses state `dispatched=false`; ResQ has no rescue dispatch integration, consistent with the document's dispatch exclusion. Supabase requires migration 12. |
| FR-16 community Q&A | Public bilingual safety guide and persisted question threads at `/qa`. Approved members post questions/answers and cast one helpful vote per answer; only KYC verified volunteers or admins can mark an answer Official Verified. Verified moderators can flag/hide content with a private audit. Vote storage requires migration 10 in Supabase. Moderation (`services/moderation.py`) applies to questions, answers and chat: a multilingual rule layer (English, Roman Urdu and Urdu abuse including leetspeak and masked spellings, threats, public CNIC numbers, donation-fraud requests with phone numbers, links, spam) always runs; when `ENABLE_ML_MODELS` is on, the multilingual zero-shot classifier also rejects new questions it confidently labels spam, abuse, political argument or unrelated. Posters see the specific reason in English or Urdu. |
| FR-17 community chat | Incident-specific WebSocket rooms for approved accounts, persistent recent history, heartbeat/reconnect, role badges, spam checks and live hide events. Only active real verified incidents open rooms. Cross-worker fanout and shared rate limits remain deployment work. Rooms broadcast presence (distinct people, not tabs), so the widget shows "You are the only one here" or the participant count; up to five messages typed while reconnecting are queued and sent when the room is live again. Chat is scoped per verified incident, which is narrower than the document's per-region default. |

NDMA alerts and advisories and PDMA Sindh advisories are read from their public websites every 15 minutes into the review inbox and the public source-advisory panel (see [official feeds](OFFICIAL_FEEDS.md)); PDMA Punjab, KP and Balochistan publish nothing readable. Approved direct NDMA/PDMA machine-readable endpoints, mobile applications, remain unconnected integrations described in Phase 1. A PMD CAP/RSS intermediary feeds a separate public source-advisory panel while each item awaits local review; its November 2026 feed had no current alerts during verification. The NDMA-labelled Alert Hub feed contained obsolete foreign test data and is not ingested. An opt-in public-page extractor stages same-host NDMA/PDMA advisory links for admin review only; it never treats a scraped page as a verified point hazard. The ingestion worker is always active and the ResQ simulator supplies labelled exercise data. Routing beyond the imported pilot, turn-by-turn instructions, traffic/vehicle-clearance data and OSM turn-restriction relations remain outside the current routing implementation.

## Offline mode

The Phase 1 scope keeps the last known alerts and shelters available offline. The page saves the latest verified feed and shelter directory (public data only) as validated local snapshots for up to seven days and renders them immediately on the next start; when the network fails it labels them with their save time. The production service worker (`/resq-sw.js`) caches the page shell and content-hashed build assets (network-first for pages), so ResQ opens without a connection after one online visit. API responses, review queues, SOS data and identity documents are never cached by the worker. `manifest.webmanifest` makes ResQ installable, which iOS also requires for Web Push. Route calculation still needs a connection, as the document's delimitation states.

## Accessibility and interaction decisions

The design uses opaque, high-contrast surfaces, consistent emergency coral red / caution amber / informational blue / violet and lime action / green review semantics, labels alongside colour, visible focus rings, semantic landmarks, persistent language controls, responsive bottom navigation and mostly 44px action targets. Skeletons represent requests; network failures have explicit retry states. Reduced-motion and forced-colour preferences are respected. Dialogs use Radix focus trapping and keyboard dismissal. Text fields have associated labels; password guidance is a separate description.

Automated axe checks cover the selected WCAG 2 A/AA, 2.1 AA and 2.2 AA rules in browser tests. These tests do not certify complete WCAG conformance. Manual screen-reader review, Urdu linguistic review, 200–400% zoom, native mobile browsers and real-device speech testing remain release checks.

The shared palette, responsive stylesheet boundaries and asset attribution are documented in [the visual design notes](DESIGN.md).

Design references: [WCAG 2.2](https://www.w3.org/TR/WCAG22/), [contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum), [target size](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum). Execution model: [FastAPI concurrency](https://fastapi.tiangolo.com/async/).

## Deployment and performance limits

The Phase 1 targets of 500 concurrent users, <500ms reads, 99.5% availability and model precision remain unmeasured. A native committed sample incident reached a WebSocket in 0.9041 seconds; this is one <3-second scenario, not a sustained broadcast SLA. A real PostGIS routing benchmark with 9,860 edges, three hazards and a 49.12 km route calculated in approximately 0.55-0.74 seconds. This verifies that scenario's <2-second spatial target, not every dataset or concurrent workload. Authentication and connection acquisition are separate from that measurement.

For production, set `ENVIRONMENT=production` and `REPORT_STORE=supabase`, apply the SQL migrations, configure explicit HTTPS origins, and place the services behind TLS. Protect service keys as backend-only secrets. Configure and independently audit moderation account provisioning. Never grant permissions from signup metadata.

The alert and chat WebSocket hubs are process-local. A shared broker (Redis or managed pub/sub), cross-instance invalidation, connection limits, distributed rate limits, request tracing, queue/latency metrics, backups, retention rules for GPS/report/community data, and operational incident response are prerequisites for horizontal scaling. Do not run multiple API workers while assuming the current hubs broadcast across workers; polling provides only eventual alert recovery.

Model loading is a single lifecycle task and disabled by default. Canceling its asyncio wrapper cannot interrupt an ongoing native model download/inference thread. Production NLP should run in a separately managed worker with bounded queues, execution deadlines, warm models and calibrated evaluation datasets.

Sessions currently follow the documented browser-storage approach and inherit its XSS risk. The frontend stores access tokens only and expires them rather than persisting refresh credentials. A deployment requiring stronger session isolation should introduce a same-origin BFF with Secure/HttpOnly cookies, CSRF protection and an explicit renewal policy.
