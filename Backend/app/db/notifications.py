"""Durable publication outbox and private device registrations."""
import json
from functools import lru_cache
from hashlib import sha256
from typing import Literal

from app.core.config import settings
from app.db.sqlite import SQLiteDatabase
from app.db.supabase import database_request

Channel = Literal["ws", "push"]


SQLITE_OUTBOX = """
CREATE TABLE IF NOT EXISTS alert_outbox (
 event_id TEXT PRIMARY KEY,payload TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 ws_done INTEGER NOT NULL DEFAULT 0,push_done INTEGER NOT NULL DEFAULT 0,
 ws_lease REAL NOT NULL DEFAULT 0,push_lease REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS notification_devices (
 token_hash TEXT PRIMARY KEY,user_id TEXT NOT NULL,token TEXT NOT NULL,language TEXT NOT NULL,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TRIGGER IF NOT EXISTS report_alert_insert AFTER INSERT ON reports WHEN NEW.verified=1 BEGIN
 INSERT OR IGNORE INTO alert_outbox(event_id,payload) VALUES(resq_event_id(NEW.payload),
 json_object('type','alert_published','event_id',resq_event_id(NEW.payload),
 'published_at',strftime('%Y-%m-%dT%H:%M:%fZ','now'),'alert',json(NEW.payload)));
END;
CREATE TRIGGER IF NOT EXISTS report_alert_update AFTER UPDATE ON reports
WHEN NEW.verified=1 AND (OLD.verified<>1 OR OLD.payload<>NEW.payload) BEGIN
 INSERT OR IGNORE INTO alert_outbox(event_id,payload) VALUES(resq_event_id(NEW.payload),
 json_object('type','alert_published','event_id',resq_event_id(NEW.payload),
 'published_at',strftime('%Y-%m-%dT%H:%M:%fZ','now'),'alert',json(NEW.payload)));
END;
"""


class SQLiteNotificationRepository(SQLiteDatabase):
    def claim(self, channel: Channel) -> list[dict]:
        from time import time
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(f"SELECT event_id,payload FROM alert_outbox WHERE {channel}_done=0 AND {channel}_lease<? "
                "AND created_at>datetime('now','-5 minutes') ORDER BY created_at LIMIT 20",(time(),)).fetchall()
            for event_id,_ in rows:
                db.execute(f"UPDATE alert_outbox SET {channel}_lease=? WHERE event_id=?",(time()+30,event_id))
        return [json.loads(row[1]) for row in rows]

    def ack(self, channel: Channel, ids: list[str]) -> None:
        with self.connect() as db:
            db.executemany(f"UPDATE alert_outbox SET {channel}_done=1 WHERE event_id=?",[(key,) for key in ids])

    def _area_columns(self, db) -> None:
        columns={row[1] for row in db.execute("PRAGMA table_info(notification_devices)")}
        for name,kind in (("latitude","REAL"),("longitude","REAL"),("radius_km","INTEGER")):
            if name not in columns:
                db.execute(f"ALTER TABLE notification_devices ADD COLUMN {name} {kind}")

    def register(self, user_id: str, token: str, language: str, area: dict | None = None) -> None:
        area=area or {}
        with self.connect() as db:
            self._area_columns(db)
            db.execute("INSERT INTO notification_devices(token_hash,user_id,token,language,latitude,longitude,radius_km) VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(token_hash) DO UPDATE SET user_id=excluded.user_id,token=excluded.token,language=excluded.language,"
                "latitude=excluded.latitude,longitude=excluded.longitude,radius_km=excluded.radius_km,updated_at=CURRENT_TIMESTAMP",
                (sha256(token.encode()).hexdigest(),user_id,token,language,area.get("latitude"),area.get("longitude"),area.get("radius_km")))

    def remove(self, user_id: str, token: str) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM notification_devices WHERE user_id=? AND token_hash=?",(user_id,sha256(token.encode()).hexdigest()))

    def devices(self) -> list[dict]:
        with self.connect() as db:
            self._area_columns(db)
            rows=db.execute("SELECT token,language,latitude,longitude,radius_km FROM notification_devices "
                "WHERE updated_at>datetime('now','-30 days') LIMIT 1000").fetchall()
        return [{"token":row[0],"language":row[1],"latitude":row[2],"longitude":row[3],"radius_km":row[4]} for row in rows]

    def devices_for(self, user_ids: list[str]) -> list[dict]:
        if not user_ids:
            return []
        marks=",".join("?"*len(user_ids))
        with self.connect() as db:
            rows=db.execute(f"SELECT token,language FROM notification_devices WHERE user_id IN ({marks}) "
                "AND updated_at>datetime('now','-30 days') LIMIT 1000",tuple(user_ids)).fetchall()
        return [{"token":row[0],"language":row[1]} for row in rows]

    def invalidate(self, token: str) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM notification_devices WHERE token_hash=?",(sha256(token.encode()).hexdigest(),))


class SupabaseNotificationRepository:
    def claim(self, channel: Channel) -> list[dict]:
        return database_request("POST","rpc/claim_alert_events",body={"p_channel":channel})

    def ack(self, channel: Channel, ids: list[str]) -> None:
        database_request("POST","rpc/ack_alert_events",body={"p_channel":channel,"p_ids":ids})

    def register(self, user_id: str, token: str, language: str, area: dict | None = None) -> None:
        if area:
            database_request("POST","rpc/register_notification_device_area",body={"p_user":user_id,"p_token":token,
                "p_language":language,"p_latitude":area["latitude"],"p_longitude":area["longitude"],"p_radius_km":area["radius_km"]})
        else:
            database_request("POST","rpc/register_notification_device",body={"p_user":user_id,"p_token":token,"p_language":language})

    def remove(self, user_id: str, token: str) -> None:
        database_request("DELETE","notification_devices",params={"user_id":f"eq.{user_id}","token_hash":f"eq.{sha256(token.encode()).hexdigest()}"})

    def devices(self) -> list[dict]:
        from datetime import datetime,timedelta,timezone
        return database_request("GET","notification_devices",params={"select":"token,language,latitude,longitude,radius_km",
            "updated_at":f"gt.{(datetime.now(timezone.utc)-timedelta(days=30)).isoformat()}","limit":1000})

    def devices_for(self, user_ids: list[str]) -> list[dict]:
        from datetime import datetime,timedelta,timezone
        if not user_ids:
            return []
        return database_request("GET","notification_devices",params={"select":"token,language","user_id":f"in.({','.join(user_ids)})",
            "updated_at":f"gt.{(datetime.now(timezone.utc)-timedelta(days=30)).isoformat()}","limit":1000})

    def invalidate(self, token: str) -> None:
        database_request("DELETE","notification_devices",params={"token_hash":f"eq.{sha256(token.encode()).hexdigest()}"})


NotificationRepository = SQLiteNotificationRepository | SupabaseNotificationRepository


@lru_cache
def get_notification_repository() -> NotificationRepository:
    if settings.REPORT_STORE == "supabase":
        return SupabaseNotificationRepository()
    from app.db.reports import SQLiteReportRepository
    SQLiteReportRepository(settings.SQLITE_PATH)
    return SQLiteNotificationRepository(settings.SQLITE_PATH)
