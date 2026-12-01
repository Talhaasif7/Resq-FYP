# ResQ

A bilingual English/Urdu crisis information and safety platform for Pakistan, built with React/TypeScript and FastAPI on Supabase PostgreSQL/PostGIS. Final Year Project, BSCS 2023–2027, The University of Lahore.

ResQ lets citizens report incidents with location, photos and voice notes; independent KYC-verified volunteers verify them; verified alerts reach everyone in real time on a live map, by push notification and by voice. It also offers hazard-aware routing, a shelter directory, SOS, community Q&A and chat, and official NDMA/PDMA/PMD advisories.

- [Case study](docs/CASE_STUDY.md): problem, approach, design decisions, results and limits.
- [Architecture and Phase 1 traceability](docs/ARCHITECTURE.md): how each functional requirement (FR-01–FR-17) is implemented and what remains.
- [Validation record](docs/VALIDATION.md): test results and what was not verified.
- [Deployment guide](docs/DEPLOYMENT.md): Docker Compose, environment and production checks.

## Features

| Area | What ResQ does |
| --- | --- |
| Accounts | Email/password and Google sign-in, email verification, independent account approval, private volunteer KYC (CNIC document), five-attempt lockout. |
| Live crisis feed and map | Verified incidents with category/search filters, Leaflet map, WebSocket updates with polling fallback, bilingual emergency toasts. |
| Reporting | Bilingual text, severity, GPS or map location, photos, short videos and voice notes (private evidence). |
| Crisis lifecycle | Ten categories (floods, earthquakes, security, fire, protest, road blockage, landslide, smog, heatwave, other). A verified crisis stays active for a category period (e.g. fire 12 h, flood 48 h); verified volunteers and admins can extend it or mark it resolved, after which it leaves the feed and stops blocking routes. Reviewers set the affected area used by routing; smog and heatwave never close roads. |
| Verification | Advisory NLP score with Roman Urdu/Urdu normalization and duplicate detection (cross-language), an admin-configurable suspicious threshold, independent volunteer review, reporter reputation (+10 verified / −5 rejected) and volunteer badges. |
| Safe routing | Usual route vs safe alternative from source to destination: if a crisis blocks the usual route it is drawn as a red dashed BLOCKED line with the crisis named, and the PostGIS/pgRouting alternative that avoids all hazard areas is drawn in green with distance and extra distance (Central Lahore road network); spoken guidance in English or Urdu. |
| Shelters | "Shelters near me" (20 → 50 → 100 km) with a map of you and the nearest shelters, distances, capacity status, *Safe route here* (opens the hazard-aware route planner from your location to the shelter) and device directions. Approved members can register a shelter; it stays hidden until a KYC-verified volunteer or administrator verifies it with a note (nobody can verify their own). Administrators maintain records and occupancy. |
| SOS | 5-second cancel window, GPS or last-known location, push to verified volunteers and admins, responder queue with acknowledge/resolve. ResQ does not dispatch emergency services. |
| Notifications | Standard Web Push (VAPID, no Firebase) for verified alerts (all of Pakistan or within 50 km of a rounded location), SOS, review and KYC reminders, and the applicant's review decision (also by email); server-generated English and Urdu voice for every alert's full description (device voice as fallback). |
| Official advisories | NDMA alerts and advisories and PDMA Punjab, Sindh and Khyber Pakhtunkhwa advisories read from their public websites, plus PMD CAP, shown as unreviewed source advisories and queued for admin review. |
| Community | Public Q&A with votes and verified answers, per-incident live chat with presence and reconnect queueing, multilingual moderation (abuse, threats, CNIC numbers, donation fraud, links). |
| Offline and install | Last alerts and shelters readable offline, installable web app (manifest + service worker). |
| Accessibility | English/Urdu with RTL, light/dark themes, keyboard and screen-reader support, axe-checked pages. |

## Run locally

Use Node.js 22.12+ or 24 (tested with 24.11.0) and Python 3.11 or later. Commands run from the repository root unless noted. npm's `package-lock.json` is the canonical frontend lockfile.

```powershell
python -m venv Backend/.venv
Backend/.venv/Scripts/python -m pip install -r Backend/requirements-dev.txt
if (!(Test-Path Backend/.env)) { Copy-Item Backend/.env.example Backend/.env }
Backend/.venv/Scripts/python -m uvicorn app.main:app --app-dir Backend --reload
```

If an `.env` file already exists, keep it and add any missing settings from the example. Basic public APIs start without account credentials. The default development store is `Backend/data/resq.sqlite3`. Authentication needs a configured Supabase project.

In another terminal:

```powershell
cd Frontend
npm ci
if (!(Test-Path .env)) { Copy-Item .env.example .env }
npm run dev
```

Open `http://localhost:8080`. API documentation is at `http://localhost:8000/docs`. `/dashboard?demo=true` and `/shelters?demo=true` show clearly labelled sample data.

### Pages

| Path | Who | Purpose |
| --- | --- | --- |
| `/`, `/dashboard` | Everyone | Landing page; live feed, map, routing, reporting, chat, voice and source advisories. |
| `/shelters`, `/qa` | Everyone | Shelter directory and community Q&A (registering a shelter or posting needs an approved account). |
| `/signin`, `/signup`, `/account-approval` | Applicants | Sign-in and the approval/KYC application. |
| `/profile` | Approved members | Account details, reputation and badge progress. |
| `/verification` | KYC-verified volunteers | Report review queue with reporter trust and similar reports. |
| `/responders/sos` | Verified volunteers, admins | Open SOS signals. |
| `/account-review` | Admins, delegated reviewers | Account approval, platform settings, official-feed review. |
| `/admin/shelters` | Admins | Shelter records, occupancy and the queue of member-registered shelters to verify. |

## Configuration

Backend settings are read from `Backend/.env` (never committed):

| Setting | Purpose |
| --- | --- |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY` | Account provider URL and public API key. |
| `SUPABASE_SERVICE_ROLE_KEY` | Backend-only database key for the Supabase store. Never put it in a `VITE_` variable. |
| `FRONTEND_URL` | Verification/recovery redirect origin. Add `/signin` and `/reset-password` to the provider redirect allowlist. |
| `CORS_ORIGINS` | JSON array of allowed frontend origins. |
| `REPORT_STORE` | `sqlite` locally, `supabase` for production. |
| `SQLITE_PATH` | Optional local database path. |
| `ACCOUNT_ADMIN_USER_IDS` | JSON list of administrator user UUIDs (also receive SOS and KYC pushes). `app_metadata.role=admin` also grants admin access. |
| `DATABASE_URL`, `ROUTING_ENABLED`, `ROUTING_DB_POOLER_HOST`, `ROUTING_STATEMENT_TIMEOUT_MS`, `ROUTING_SSL_ROOT_CERT` | PostGIS routing and controlled migrations. See [safe routing](docs/SAFE_ROUTING.md). |
| `WEBPUSH_VAPID_PUBLIC_KEY`, `WEBPUSH_VAPID_PRIVATE_KEY`, `WEBPUSH_SUBJECT` | Closed-app push (no Firebase). Generate with `python Backend/scripts/generate_vapid_keys.py`; set the subject to a real `mailto:` contact. See [real-time alerts](docs/REALTIME_ALERTS.md). |
| `SCRAPE_AGENCY_PAGES` | `true` by default: read the public NDMA and PDMA (Punjab, Sindh, KP) pages every 15 minutes. See [official feeds](docs/OFFICIAL_FEEDS.md). |
| `NDMA_FEED_URL`, `PDMA_FEED_URL`, `OFFICIAL_FEED_SOURCES` | Optional approved JSON feeds; configured sources replace the defaults. |
| `REDIS_URL` | Distributed rate limiting (required in production). |
| `ENABLE_VOICE_MODELS`, `VOICE_CACHE_DIR` | `true` by default: load the local translation and English/Urdu speech models (about 600 MB, downloaded once) and cache generated audio. |
| `ENABLE_ML_MODELS` | `false` by default. Loads the multilingual classifier used for scoring and Q&A relevance moderation. |
| `ENVIRONMENT` | `development`, `test` or `production`. Production rejects SQLite, missing credentials and non-HTTPS origins. |

The frontend reads `VITE_API_URL` (default `http://localhost:8000`). Google sign-in setup is in [the Google authentication guide](docs/GOOGLE_AUTH_SETUP.md). Administrators are provisioned by the operator; choosing "volunteer" at signup grants no privileges (see [account approval](docs/ACCOUNT_APPROVAL.md)).

### Database migrations

For Supabase, review and apply `Backend/app/db/migrations/01_initial_schema.sql` through `15_lifecycle_and_regions.sql` with the controlled runner, which stages and rolls back with `--check` and changes nothing without `--apply`:

```powershell
pip install -r Backend/requirements-admin.txt
python Backend/scripts/migrate_supabase.py --check
python Backend/scripts/migrate_supabase.py --apply
```

| Migration | Adds |
| --- | --- |
| 01–08 | Schema, incidents and reviews, account approval, routing, official feeds, simulator, alert outbox, community. |
| 09–10 | Private report evidence, Q&A answer votes. |
| 11 | Reporter reputation and volunteer review counts (triggers). |
| 12 | SOS lifecycle (`active` → `acknowledged` → `resolved`/`cancelled`). |
| 13 | Administrator platform settings (suspicious threshold). |
| 14 | Usual-route vs safe-alternative comparison: blocked-route detection and the crises causing it. |
| 15 | Crisis lifecycle (active period by category, resolve/extend), reviewer-chosen hazard radius, smog/heatwave never close roads, regional alert areas per device, real trust statistics. |

All migrations 01–15 are applied to the connected Supabase project (09–14 on 26 November 2026 and 15 on 29 November 2026, each after a passing `--check`).

Optional ML models:

```powershell
Backend/.venv/Scripts/python -m pip install -r Backend/requirements-ml.txt
```

Model scores are advisory text signals. Every community report waits for independent volunteer review; scores never publish anything automatically.

## Verify

```powershell
python -m pytest Backend/tests -q
cd Frontend
npm run typecheck
npm run lint
npm test
npm run build
# Start npm run dev in another terminal first. Tests use installed Chrome:
npm run test:e2e
```

Latest results: 278 backend tests (with the real-database tests), 40 frontend unit tests and 70 browser tests pass. Browser tests use mocked API responses, except the live-simulator spec, which needs the API running. See [the validation record](docs/VALIDATION.md).

## Operational scope and limits

- ResQ records and relays SOS signals; it does not dispatch Rescue 1122 or police.
- Routing covers the imported Central Lahore road network and avoids reported hazard buffers; it gives route guidance, not turn-by-turn navigation, and cannot prove a road is open.
- NDMA/PDMA advisories are read from public websites and stay "awaiting local review"; broad regional warnings never become map hazards automatically. PDMA Punjab, KP and Balochistan publish nothing machine-readable that could be read.
- Not yet connected: SMS (OTP and push fallback), a native mobile app.
- The WebSocket hubs are single-process; multi-worker deployment needs shared pub/sub (Redis).
- Empty alerts and map coverage do not mean an area is safe, and community content is not official guidance.
