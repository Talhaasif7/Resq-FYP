"""Small, explicit abuse checks and bounded process-local room fanout."""
import asyncio
import time
import unicodedata
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import HTTPException

from app.models.community import Role
from app.services.accounts import AccountAccess
from app.services.moderation import Kind, moderate


def screen_text(value: str, *, minimum: int, maximum: int, kind: Kind = "chat") -> str:
    clean = unicodedata.normalize("NFKC", value).strip()
    if not minimum <= len(clean) <= maximum:
        raise HTTPException(422, "Message length is outside the allowed range.")
    verdict = moderate(clean, kind)
    if not verdict.allowed:
        raise HTTPException(422, verdict.reason)
    return clean


def role_for(access: AccountAccess) -> Role:
    if access.view.is_admin:
        return "admin"
    if access.view.role == "volunteer" and access.view.verification_status == "verified":
        return "volunteer"
    return "citizen"


def require_approved(access: AccountAccess) -> None:
    if access.view.status != "approved":
        raise HTTPException(403, "An approved ResQ account is required to contribute.")


def require_moderator(access: AccountAccess) -> None:
    require_approved(access)
    if role_for(access) == "citizen":
        raise HTTPException(403, "Only verified volunteers and administrators may moderate.")


class PostingLimit:
    def __init__(self):
        self._times: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check(self, user_id: str, channel: str) -> None:
        now = time.monotonic()
        async with self._lock:
            # Expire old keys, including users who never post again.
            if len(self._times) > 5000:
                for key in tuple(self._times):
                    if not self._times[key] or self._times[key][-1] < now - 60:
                        del self._times[key]
            times = self._times[(user_id, channel)]
            while times and times[0] < now - 60:
                times.popleft()
            limit = 10 if channel == "chat" else 3
            if (times and now - times[-1] < 2) or len(times) >= limit:
                raise HTTPException(429, "Please wait before posting again.")
            times.append(now)


posting_limit = PostingLimit()


class ChatRooms:
    def __init__(self):
        # Each connection's queue maps to its account, so presence counts people, not tabs.
        self.rooms: dict[str, dict[asyncio.Queue, str]] = defaultdict(dict)

    def participants(self, crisis_id: str) -> int:
        return len(set(self.rooms.get(crisis_id, {}).values()))

    @asynccontextmanager
    async def subscribe(self, crisis_id: str, user_id: str = ""):
        queue: asyncio.Queue = asyncio.Queue(maxsize=64)
        self.rooms[crisis_id][queue] = user_id or str(id(queue))
        self.broadcast(crisis_id, {"type": "presence", "count": self.participants(crisis_id)})
        try:
            yield queue
        finally:
            self.rooms[crisis_id].pop(queue, None)
            if not self.rooms[crisis_id]:
                self.rooms.pop(crisis_id, None)
            else:
                self.broadcast(crisis_id, {"type": "presence", "count": self.participants(crisis_id)})

    def broadcast(self, crisis_id: str, event: dict) -> None:
        for queue in tuple(self.rooms.get(crisis_id, {})):
            if queue.full():
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait({"type": "resync_required"})
            else:
                queue.put_nowait(event)


chat_rooms = ChatRooms()
