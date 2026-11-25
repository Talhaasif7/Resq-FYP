# Real-time emergency alerts

ResQ broadcasts newly published, verified incidents through `/ws/alerts`. The dashboard updates its feed and map without a reload and shows a high-contrast, bilingual alert. Critical incidents also trigger the selected English or Urdu device voice when the browser permits speech. The built-in Lahore simulator uses the same path, with explicit simulation labels.

## Delivery path

1. An independent moderation decision or trusted official ingestion commits a verified incident. SQLite development and PostgreSQL migration `07_alert_broadcast.sql` add an alert to a private transactional outbox in the same commit.
2. A lifespan-owned dispatcher checks the outbox every 0.5 seconds, validates a public `AlertEvent` payload and broadcasts it to connected sockets. Private report fields are removed by the output model. The separate Web Push worker handles closed-app delivery and cannot delay socket delivery.
3. The React listener validates each frame, ignores unverified, stale or duplicate events, updates its cached incident list and triggers a REST refresh to reconcile the full feed. The map reads the same list. A browser notification is optional and requires user permission.

The socket sends a `connected` frame, then `ping` after 15 seconds without an alert; clients reply `pong`. Connections that stop responding are closed after 40 seconds. Each client has a 64-event queue. An overflowing client receives `resync_required` and reconnects to fetch the current feed. The outbox claims a 30-second lease and only delivers events from the last five minutes; the UI refuses alert pop-ups for events more than two minutes old or over 30 seconds in the future. Retries can deliver an event more than once after a crash, so the UI deduplicates event IDs and OS notification tags.

## Browser and device setup

On the dashboard, select **Enable device alerts** to request browser notification permission. Foreground toasts and the map work without permission. Without VAPID keys, an open browser can still show a local notification, including when that tab is in the background. A fully closed app receives alerts only once Web Push is configured. Select **Enable critical voice** from a user gesture if the browser requires one; the matching installed English or Urdu speech voice is required. A service worker cannot play TTS while the page is closed.

The public `GET /notifications/config` reports whether Web Push is configured and returns the public VAPID key. An approved account registers its browser `PushSubscription` (`{"subscription":{"endpoint","keys":{"p256dh","auth"}},"language"}`) with `POST /notifications/device`; the owner can unregister with `POST /notifications/device/remove`, including after their approval is withdrawn. The private device table stores the canonical subscription with its hash, enforces a ten-device per-user cap and only lists devices active in the last 30 days. Endpoints must be HTTPS URLs on a browser vendor push service (Google, Mozilla, Apple or Microsoft); any other host is rejected so a client-supplied subscription cannot make the API call internal addresses. Public configuration never contains the private key. Browser `Disable device alerts` also unsubscribes the local push subscription when possible.

To activate closed-app background push, generate a VAPID key pair and put it in `Backend/.env`. No Firebase or other third-party account is required: the API signs each request with its own key (RFC 8292) and encrypts the payload for the subscribing browser (RFC 8291, `aes128gcm`).

```powershell
python Backend/scripts/generate_vapid_keys.py
```

```dotenv
WEBPUSH_VAPID_PUBLIC_KEY=<printed public key>
WEBPUSH_VAPID_PRIVATE_KEY=<printed private key, keep secret>
WEBPUSH_SUBJECT=mailto:alerts@your-domain.example
```

The private key must derive the configured public key, or push stays disabled with a warning. Rotating keys invalidates existing subscriptions; the frontend detects a changed key and subscribes again the next time device alerts are enabled. Serve the frontend over HTTPS or localhost, allow notifications, and sign in with an approved account before enabling device alerts. The bundled `/resq-notifications-sw.js` decrypts nothing itself (the browser does), validates the payload and opens a same-origin dashboard notification. Push services answering 404/410 cause the stale subscription to be deleted.

Browser support: Chrome, Edge, Firefox and Opera on desktop and Android; Safari on macOS 13+; iOS/iPadOS 16.4+ only after the user adds ResQ to the home screen.

## Deployment limits and verification

The WebSocket connection manager is process-local. Run one API worker for this implementation. Multiple workers or replicas need a shared broker so every process can broadcast each committed event to its own connected clients; database outbox leasing alone does not provide cross-worker fanout. The current device query is capped at 1,000 and up to 16 sends run concurrently; capacity, sustained sub-three-second latency and real-device delivery need load and device testing. Outbox retention and delivery monitoring need an operator policy.

The local rollback-only PostGIS trigger/claim/ack check passed. A native committed sample incident reached a running socket in **0.9041 seconds**; the isolated local backend test measured **0.4812 seconds**. These are measured scenarios, not an all-load SLA. Browser tests cover reconnect/ping, immediate feed and map update, duplicate suppression, Urdu and English voice, and notification worker behavior. Backend tests decrypt the encrypted body with a simulated browser key and verify the VAPID signature; delivery to a physical device needs the VAPID keys configured.

References: [RFC 8030 Web Push](https://www.rfc-editor.org/rfc/rfc8030), [RFC 8291 message encryption](https://www.rfc-editor.org/rfc/rfc8291), [RFC 8292 VAPID](https://www.rfc-editor.org/rfc/rfc8292), [MDN Push API](https://developer.mozilla.org/en-US/docs/Web/API/Push_API), [MDN Notifications API](https://developer.mozilla.org/en-US/docs/Web/API/Notifications_API).
