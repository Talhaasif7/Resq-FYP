# Live community chat and emergency Q&A

ResQ now has incident-specific group chat on the dashboard and public question threads on `/qa`. The existing safety guide remains available through its tab or `/qa?tab=guide`. These are **community contributions**, not independently verified crisis reports. Only an approved ResQ account can post or join chat. A new Google or email signup cannot contribute until the independent account review is complete.

## API and permissions

| Route | Access | Behavior |
| --- | --- | --- |
| `GET /api/v1/qa/questions` | Public | Latest 50 visible questions and up to 200 recent visible answers. |
| `POST /api/v1/qa/questions` | Approved member | Create a bounded question. |
| `POST /api/v1/qa/questions/{id}/answers` | Approved member | Answer a visible question. `official_verified=true` requires an approved KYC verified volunteer or administrator. |
| `POST /api/v1/community/entries/{id}/flag` | Verified volunteer or administrator | Record a reason and hide a chat message, question or answer. The database update and audit insert share a transaction. |
| `WS /ws/chat/{crisis_id}` | Approved member | Live room for a currently published, unresolved, unexpired **real** incident. Exercise incidents cannot open rooms. |

WebSocket clients send `{ "type": "auth", "token": "..." }` as their first frame within eight seconds. The access token is never placed in the WebSocket URL. The server validates the bearer session, current approval and incident before sending history. It rechecks account approval and incident status before every message. A client sends `{ "type": "send", "body": "..." }`; the server persists the message and broadcasts a typed `message` event to room members. `history`, `hidden`, `ping`, `error` and `resync_required` frames complete the protocol. A connection sends pings when idle and drops stale clients. Browser reconnects use backoff. The room retains the latest 100 visible messages.

The server derives `citizen`, `volunteer` or `admin` labels from trusted account records and server-controlled Auth metadata. The browser cannot assign its own role or verified badge. Q&A lists never expose author IDs, email, phone, CNIC or private moderation reasons. An “Official Verified Answer” badge identifies a ResQ volunteer/admin action; it does **not** mean a government agency issued the guidance. The UI tells readers to follow official and emergency-service instructions in immediate danger.

## Safety and operations

Inputs have length limits, Unicode normalization, basic profanity/URL/repetition checks and per-account posting limits (chat: ten per minute; Q&A: three per minute, with at least two seconds between posts). These checks limit common abuse; they cannot prove that a claim is true. Verified volunteers and admins can flag and hide inaccurate or inappropriate content with a stored reason. Hidden entries are excluded from history and Q&A reads, and live rooms receive a `hidden` event. The moderation audit is private. There is currently no unhide/review appeal flow; moderators should verify evidence before hiding.

Migration `08_community.sql` provides private `community_entries` and `community_flags` tables, indexes, constraints and an atomic moderation function in the connected Supabase Postgres database. Browser database roles have no direct table or function access; FastAPI owns authorization and access through the service role. SQLite mirrors the storage for local development/tests.

The WebSocket room manager and rate limiter are process-local. Use one FastAPI worker for this implementation. Multiple workers need shared pub/sub and a shared rate limiter so messages and moderation events reach every connected process. This feature does not provide professional dispatch, official agency verification, end-to-end encryption, or a guaranteed emergency response time. Question/answer and chat history are capped, with no archive pagination yet; plan retention, moderator coverage and load tests before public deployment.

Verification: backend community tests cover approval, role spoofing, official-answer controls, persisted chat, spam blocking and hiding. The opt-in PostGIS test exercised real private tables and moderation in a rollback transaction. Frontend component tests and Chrome scenarios cover badging, posting controls, live room messaging, Urdu RTL and automated accessibility checks. See [validation results](VALIDATION.md).
