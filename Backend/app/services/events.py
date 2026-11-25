"""Bounded single-process change notifications, without private report data."""
import asyncio
from contextlib import asynccontextmanager


class FeedEvents:
    def __init__(self):
        self._subscribers: set[asyncio.Queue] = set()

    @asynccontextmanager
    async def subscribe(self):
        queue: asyncio.Queue = asyncio.Queue(maxsize=1)
        self._subscribers.add(queue)
        try:
            yield queue
        finally:
            self._subscribers.discard(queue)

    async def publish(self):
        for queue in tuple(self._subscribers):
            if not queue.full():
                queue.put_nowait({"type": "feed_updated"})


feed_events = FeedEvents()
