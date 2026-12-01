# Case study: ResQ, real-time crisis alerts and safety for Pakistan

*Final Year Project, BSCS 2023–2027, Department of Computer Science & IT, The University of Lahore.
Team: Talha Asif, Haris Ali, Rahima Nadeem. Advisor: Ahmad Zia. Updated 26 November 2026.*

## 1. The problem

When floods, road blockages, smog or security incidents hit Pakistani cities, people need three answers quickly: *what is happening near me, is it true, and where is safe?* The Phase 1 study found that existing channels answer these poorly:

- **Fragmented tools.** NDMA, PDMA, PMD, traffic and police apps each cover one slice; none combines live incidents, maps, routing and shelters.
- **Misinformation.** Social media spreads unverified and fabricated reports faster than corrections.
- **No hazard-aware routing.** Consumer maps optimise for traffic, not for avoiding a flooded underpass or a protest.
- **Language and literacy barriers.** Most tools are English, text-heavy and unusable for many Urdu speakers.
- **No machine-readable official data.** NDMA and PDMA publish alerts on websites and in PDFs, not through APIs.

## 2. Goals

From the Phase 1 objectives and 17 functional requirements (FR-01 to FR-17):

1. A real-time crisis dashboard backed by PostgreSQL/PostGIS.
2. A routing engine that steers around active hazards.
3. Bilingual Urdu/English interface and voice alerts.
4. Crowdsourced reporting with text, photos and voice.
5. A verification pipeline combining automated analysis with trusted volunteers, so misinformation is filtered before it spreads.

## 3. Approach

### Verification is human-led, with automation as an advisor

The most important design decision: **no automated score ever publishes a community report.** Every report waits for an independent, KYC-verified volunteer, and reporters cannot review their own reports. Automation helps that volunteer decide faster:

- An advisory text score combines linguistic markers, a classifier (heuristic by default, multilingual transformer when enabled), historical plausibility, English/Urdu consistency and the reporter's reputation.
- A **Roman Urdu and Urdu normalization layer** maps spelling variants ("sailab", "selaab", "سیلاب") to shared terms before analysis.
- **Duplicate detection** compares each new report with reports from the last 6 hours within 3 km, using cosine similarity over normalized tokens and character trigrams. It matches the same event across languages (Roman Urdu vs English scored 0.83; an unrelated report scored 0). A repeat by the same person lowers the score; independent nearby reports raise it. Reviewers see the matches.
- **Reputation**: reporters start at 50, gain 10 per verified report and lose 5 per rejected one; volunteers earn bronze/silver/gold badges at 5/25/100 reviews.
- Administrators can tune the "suspicious" threshold (default 40).

### Official information is labelled honestly

NDMA and PDMA have no public API, so ResQ reads their public pages (robots.txt checked):

- **NDMA alerts**: the alerts page embeds its alert list as JSON, so ResQ reads structured fields (hazard, NDMA priority, impact, advised action, date) instead of fragile HTML. A live run on 25 November 2026 collected 11 current alerts (rainfall and smog warnings).
- **NDMA advisories** and **PDMA Punjab, Sindh and Khyber Pakhtunkhwa** advisories: dated PDF documents listed on their pages (Punjab's weather, flood, heatwave, drought and snow lists; KP's latest weather advisory).
- **PMD** CAP alerts through Alert Hub.

These appear in a **Source advisories** panel marked "awaiting local review" and go into an admin inbox. A province-wide rain warning is never turned into a point on the routing map automatically, because a single representative coordinate would block the wrong roads; an administrator must confirm a precise location first. PDMA Balochistan publishes no advisory list, so it is the one province without a reader.

### Real-time delivery without a vendor lock-in

Verified incidents enter a **transactional outbox** in the same database transaction that publishes them, so an alert can never be published without being delivered, or delivered without being published. A dispatcher pushes them over WebSockets (feed, map and bilingual toast update without reloading; a sample reached a client in 0.90 s), and a separate worker sends **standard Web Push**. The team chose Web Push over Firebase Cloud Messaging: the server signs requests with its own VAPID key and encrypts each message for the browser (RFC 8291/8292), so no third-party account is needed. Subscriptions are restricted to browser vendors' push services so client data cannot make the server call internal addresses.

### Safety features

- **Safe routing**: PostGIS/pgRouting computes road routes that exclude buffers around active hazards (Central Lahore network, 38,979 road segments; a 49 km route computed in about 0.6 s, inside the 2 s target). The same request also computes the usual shortest route: if a crisis lies on it, the map shows it as a red dashed BLOCKED line naming the crisis, next to the green safe alternative with its extra distance; otherwise it says there is no crisis on the route. The result is spoken in the user's language. With the comparison the whole request took 0.15 s on the 49 km benchmark.
- **SOS**: a 5-second cancel window prevents accidental alerts; GPS (or the last known location if GPS fails) goes to verified volunteers and administrators by push and into a responder queue where they acknowledge and resolve it. Lock-screen notifications never show names. ResQ states clearly that it does not dispatch emergency services.
- **Shelters**: administrators maintain records; citizens search near them (20 km, widening to 50 and 100 km) with distances and directions.

### Accessibility and resilience

- Full English/Urdu interface with right-to-left layout, light/dark themes, keyboard navigation and automated accessibility (axe) checks on every page.
- **Voice with every alert**: each incident and official advisory can be heard in English and in Urdu, including its full description. Audio is generated on the server by local open models (translation to Urdu, then speech) and cached; the browser's own voice is the fallback. Routes are spoken in the selected language.
- **Offline**: the last verified alerts and shelters are saved and shown when the network fails, labelled with their save time; the app shell is cached and the app is installable.
- **Community**: Q&A and per-incident chat, moderated for abuse in English, Roman Urdu and Urdu (including disguised spellings), threats, public CNIC numbers and donation-fraud requests, a common scam during Pakistani disasters.

## 4. Architecture

```
React 18 + Vite (TypeScript, TanStack Query, Leaflet, service worker)
        │  HTTPS (Zod-validated contracts)        │  WebSockets (/ws/alerts, chat)
        ▼                                          ▼
FastAPI (async) ── auth/approval ── reports & verification ── routing ── SOS ── shelters
        │                │                  │                     │
        │          scoring pool        transactional outbox ──► WebSocket fanout + Web Push worker
        ▼                                                         
Supabase PostgreSQL + PostGIS (+ pgRouting)      Official-feed poller: NDMA/PDMA pages, PMD CAP, simulator
```

Each data store has a SQLite twin for development and tests, behind the same repository interface. Every authority check (approval, volunteer KYC, admin) is enforced on the server; frontend route guards only shape the interface.

## 5. Results

| Measure | Result |
| --- | --- |
| Functional requirements | All 17 have a working implementation; external parts listed in §6 remain. |
| Automated tests | 278 backend (including real PostGIS), 40 frontend unit and 70 browser tests passing (26 Nov 2026). |
| Alert latency | A sample alert reached a WebSocket client in 0.90 s (target < 3 s; single measurement, not a load test). |
| Routing | 49 km route over 9,860 edges with three hazards computed in 0.55–0.74 s (target < 2 s). |
| Push security | Tests decrypt the encrypted push body with a simulated browser key and verify the VAPID signature. |
| Official data | Live scrape on 25 Nov 2026: 11 current NDMA alerts and 1 advisory document ingested for review. |

Browser tests found real bugs during development, for example an admin form that crashed after saving and a notification link check that could open another site; both were fixed.

## 6. Limitations and honest gaps

- **Not measured**: the targets of 500 concurrent users, 99.5% uptime and 0.85 classification precision need load testing and a labelled Pakistani dataset.
- **External integrations not connected**: SMS for OTP and push fallback (needs a provider account), a native React Native app (the installable web app is the current mobile client), and PDMA Punjab/KP/Balochistan data.
- **Deployment**: runs locally against Supabase; migrations 09–13 still need applying; WebSocket hubs are single-process until shared pub/sub is added.
- **Scraping is fragile by nature**: if an agency redesigns its page, the reader reports an error instead of guessing, and needs updating.
- Routing covers only the imported Central Lahore network and is route guidance, not turn-by-turn navigation.

## 7. Lessons learned

1. **Trust must be earned by people, not scores.** Keeping automation advisory made the system safer and easier to explain.
2. **Label uncertainty everywhere.** "Awaiting local review", "saved at", "last known location" and "ResQ does not dispatch" prevent false confidence during emergencies.
3. **Look for structure before scraping HTML.** NDMA's page already embedded clean JSON, which made the reader far more reliable.
4. **Open standards reduce dependency.** Standard Web Push replaced a Firebase dependency with a few hundred lines and no external account.
5. **End-to-end tests pay for themselves** by catching integration bugs that unit tests miss.

## 8. Future work

Fine-tune Urdu and Roman Urdu models on real NDMA/PDMA and social data; add PMD and traffic telemetry to routing; extend road coverage beyond Lahore; parse advisory PDFs to extract affected districts; add SMS and human-reviewed Urdu for critical alerts; build a native app for background GPS; and work with NDMA/PDMA towards an official machine-readable feed.
