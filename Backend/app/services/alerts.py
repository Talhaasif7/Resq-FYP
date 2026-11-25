"""Nonblocking bounded socket fanout, heartbeats and durable outbox delivery."""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import WebSocket, WebSocketDisconnect

from app.core.config import settings
from app.db.notifications import NotificationRepository
from app.services.events import feed_events
from app.models.alerts import AlertEvent
from pydantic import ValidationError

logger=logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self):
        self.clients: set[asyncio.Queue] = set()

    @asynccontextmanager
    async def subscribe(self):
        queue: asyncio.Queue = asyncio.Queue(maxsize=64)
        self.clients.add(queue)
        try:
            yield queue
        finally:
            self.clients.discard(queue)

    async def broadcast(self, event: dict) -> None:
        for queue in tuple(self.clients):
            if queue.full():
                # Force resynchronization rather than silently losing an alert.
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait({"type":"resync_required"})
            else:
                queue.put_nowait(event)

    async def connect(self, socket: WebSocket) -> None:
        origin=socket.headers.get("origin")
        if origin and origin not in settings.CORS_ORIGINS:
            await socket.close(code=1008)
            return
        await socket.accept()
        async with self.subscribe() as queue:
            async def send():
                await socket.send_json({"type":"connected"})
                while True:
                    try:
                        event=await asyncio.wait_for(queue.get(),15)
                    except TimeoutError:
                        event={"type":"ping"}
                    await asyncio.wait_for(socket.send_json(event),1)
                    if event["type"]=="resync_required":
                        await socket.close(code=1013)
                        return
            async def receive():
                while True:
                    message=await asyncio.wait_for(socket.receive_text(),40)
                    if len(message)>128 or message not in {'pong','ping','{"type":"pong"}','{"type":"ping"}'}:
                        await socket.close(code=1008)
                        return
            tasks=[asyncio.create_task(send()),asyncio.create_task(receive())]
            try:
                await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks,return_exceptions=True)
                try:
                    await socket.close()
                except (RuntimeError,WebSocketDisconnect):
                    pass


connection_manager=ConnectionManager()


class AlertDispatcher:
    def __init__(self, repository: NotificationRepository, manager: ConnectionManager = connection_manager):
        self.repository,self.manager=repository,manager

    async def dispatch_once(self) -> int:
        events=await asyncio.to_thread(self.repository.claim,"ws")
        for event in events:
            try:
                public=AlertEvent.model_validate(event)
            except ValidationError:
                logger.warning("Invalid public alert event skipped")
                continue
            await self.manager.broadcast(public.model_dump(mode="json"))
        if events:
            await feed_events.publish()
            await asyncio.to_thread(self.repository.ack,"ws",[event["event_id"] for event in events])
        return len(events)

    async def run(self):
        while True:
            try:
                count=await self.dispatch_once()
            except Exception:
                logger.warning("Alert outbox unavailable; retrying")
                await asyncio.sleep(5)
                continue
            await asyncio.sleep(0 if count else 0.5)
