"""Standard Web Push (RFC 8030/8291/8292) delivery, isolated from socket latency.

No third-party push account is needed: the server signs each request with its
own VAPID key and encrypts the payload for the browser's push subscription.
Chrome, Edge, Firefox and Safari (macOS, and iOS 16.4+ home-screen apps) each
route the message through their vendor's push service.
"""
import asyncio
import base64
import json
import logging
import time
from urllib.parse import urlsplit

import httpx

from app.core.config import settings
from app.db.notifications import NotificationRepository

logger = logging.getLogger(__name__)

# Only browser vendor push services may receive server requests. A subscription
# is client-supplied data, so an arbitrary endpoint would let any approved user
# make the API POST to internal hosts.
PUSH_SERVICE_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.services.mozilla.com")
PUSH_SERVICE_SUFFIXES = (".push.apple.com", ".notify.windows.com")
MAX_CONCURRENT_SENDS = 16


def in_alert_area(device: dict, alert: dict) -> bool:
    """FR-12 broadcast zone: devices that chose an area only get alerts inside it.
    Devices without an area receive every alert (nationwide)."""
    radius = device.get("radius_km")
    latitude, longitude = device.get("latitude"), device.get("longitude")
    if not radius or latitude is None or longitude is None:
        return True
    from app.services.geo import distance_km
    return distance_km(latitude, longitude, alert["latitude"], alert["longitude"]) <= radius


def b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def allowed_push_endpoint(endpoint: str) -> bool:
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    return (parts.scheme == "https" and parts.port in (None, 443) and not parts.username and not parts.password
            and (host in PUSH_SERVICE_HOSTS or host.endswith(PUSH_SERVICE_SUFFIXES)))


def parse_subscription(token: str) -> dict | None:
    """Return a validated stored subscription, or None for unusable rows."""
    try:
        data = json.loads(token)
        endpoint, keys = data["endpoint"], data["keys"]
        if not (isinstance(endpoint, str) and allowed_push_endpoint(endpoint)):
            return None
        if len(b64url_decode(keys["p256dh"])) != 65 or len(b64url_decode(keys["auth"])) != 16:
            return None
        return {"endpoint": endpoint, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]}}
    except (ValueError, KeyError, TypeError):
        return None


class WebPushService:
    def __init__(self):
        self.vapid = None

    def configure(self):
        self.vapid = None
        if not (settings.WEBPUSH_VAPID_PRIVATE_KEY and settings.WEBPUSH_VAPID_PUBLIC_KEY and settings.WEBPUSH_SUBJECT):
            return
        try:
            from cryptography.hazmat.primitives import serialization
            from py_vapid import Vapid02
            vapid = Vapid02.from_raw(settings.WEBPUSH_VAPID_PRIVATE_KEY.encode())
            public = vapid.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
            if public != b64url_decode(settings.WEBPUSH_VAPID_PUBLIC_KEY):
                raise ValueError("VAPID public key does not match the private key")
            if not settings.WEBPUSH_SUBJECT.startswith(("mailto:", "https://")):
                raise ValueError("VAPID subject must be a mailto: or https: URL")
            self.vapid = vapid
        except Exception:
            logger.warning("Web Push configuration invalid; local notifications remain available")

    @property
    def available(self) -> bool:
        return self.vapid is not None

    @staticmethod
    def alert_message(event: dict) -> dict:
        """Bilingual push message for a published outbox alert."""
        alert = event["alert"]
        demo = alert.get("source") == "demo"
        return {"event_id": event["event_id"], "published_at": event["published_at"], "severity": alert["severity"],
                "url": "/dashboard",
                "en": {"title": ("Simulation: " if demo else "") + alert["title"], "body": alert["location"]},
                "ur": {"title": ("مشق: " if demo else "") + alert["titleUr"], "body": alert["locationUr"]}}

    @staticmethod
    def payload(message: dict, language: str) -> bytes:
        text = message["ur" if language == "ur" else "en"]
        return json.dumps({"event_id": message["event_id"], "title": text["title"][:180], "body": text["body"][:200],
                           "published_at": message["published_at"], "severity": message["severity"],
                           "url": message.get("url", "/dashboard")}, ensure_ascii=False).encode()

    def request(self, message: dict, device: dict) -> tuple[str, dict[str, str], bytes] | None:
        from pywebpush import WebPusher
        subscription = parse_subscription(device["token"])
        if subscription is None:
            return None
        endpoint = subscription["endpoint"]
        parts = urlsplit(endpoint)
        claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + 12 * 3600,
                  "sub": settings.WEBPUSH_SUBJECT}
        body = WebPusher(subscription).encode(self.payload(message, device["language"]), "aes128gcm")["body"]
        headers = {**self.vapid.sign(claims), "TTL": "120", "Urgency": "high",
                   "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream"}
        return endpoint, headers, body

    async def send(self, item: dict, device: dict, client: httpx.AsyncClient) -> str:
        """Deliver an outbox event or a message to one browser: sent, invalid, failed or unconfigured."""
        if not self.available:
            return "unconfigured"
        message = item if "en" in item else self.alert_message(item)
        try:
            prepared = self.request(message, device)
        except Exception:
            # Keys that are not a valid P-256 point cannot ever be encrypted for.
            prepared = None
        if prepared is None:
            return "invalid"
        endpoint, headers, body = prepared
        try:
            response = await client.post(endpoint, headers=headers, content=body)
        except httpx.HTTPError:
            return "failed"
        # 404/410 mean the browser unsubscribed or the subscription expired.
        if response.status_code in (404, 410):
            return "invalid"
        return "sent" if 200 <= response.status_code < 300 else "failed"

    async def deliver(self, event: dict, devices: list[dict], client: httpx.AsyncClient) -> list[str]:
        limit = asyncio.Semaphore(MAX_CONCURRENT_SENDS)

        async def one(device: dict) -> str:
            async with limit:
                return await self.send(event, device, client)
        return list(await asyncio.gather(*(one(device) for device in devices)))

    async def notify(self, repository: NotificationRepository, message: dict, user_ids: list[str],
                     client: httpx.AsyncClient | None = None) -> int:
        """Send one urgent message to specific users' devices; returns deliveries accepted."""
        if not self.available or not user_ids:
            return 0
        devices = await asyncio.to_thread(repository.devices_for, user_ids)
        if not devices:
            return 0
        if client is not None:
            results = await self.deliver(message, devices, client)
        else:
            async with httpx.AsyncClient(timeout=10, follow_redirects=False, trust_env=False) as owned:
                results = await self.deliver(message, devices, owned)
        for device, status in zip(devices, results):
            if status == "invalid":
                await asyncio.to_thread(repository.invalidate, device["token"])
        return results.count("sent")

    async def run(self, repository: NotificationRepository):
        async with httpx.AsyncClient(timeout=10, follow_redirects=False, trust_env=False) as client:
            while True:
                try:
                    if self.available:
                        events = await asyncio.to_thread(repository.claim, "push")
                        devices = await asyncio.to_thread(repository.devices) if events else []
                        for event in events:
                            nearby = [device for device in devices if in_alert_area(device, event["alert"])]
                            results = await self.deliver(event, nearby, client)
                            for device, status in zip(nearby, results):
                                if status == "invalid":
                                    await asyncio.to_thread(repository.invalidate, device["token"])
                            failed = results.count("failed")
                            if failed:
                                logger.warning("Web Push: %d of %d deliveries failed", failed, len(results))
                            await asyncio.to_thread(repository.ack, "push", [event["event_id"]])
                except Exception:
                    logger.warning("Web Push delivery failed; leased events will retry")
                await asyncio.sleep(1 if self.available else 30)


web_push = WebPushService()
