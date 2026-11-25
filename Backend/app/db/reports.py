"""Durable local development store and production Supabase/PostGIS adapter."""
import logging
import sqlite3
from functools import lru_cache
from typing import Protocol
from uuid import uuid4

from app.core.config import settings
from app.db.supabase import database_request
from app.db.sqlite import SQLiteDatabase
from app.models.reports import Crisis
from app.models.reputation import REJECTED_PENALTY, STARTING_TRUST, VERIFIED_BONUS, Reputation

logger = logging.getLogger(__name__)


class DuplicateVoteError(Exception):
    pass


class ReportRepository(Protocol):
    def list_reports(self, *, review: bool = False, limit: int = 100) -> list[Crisis]: ...
    def save_report(self, report: Crisis, reporter_id: str) -> Crisis: ...
    def vote(self, report_id: str, voter_id: str, action: str) -> Crisis | None: ...
    def reputation(self, user_id: str) -> Reputation: ...
    def recent_reports(self, latitude: float, longitude: float) -> list[tuple[Crisis, str | None]]: ...
    def reporter_scores(self, report_ids: list[str]) -> dict[str, int]: ...


class SQLiteReportRepository(SQLiteDatabase):
    """Each call owns its connection; BEGIN IMMEDIATE serializes vote updates."""
    def __init__(self, path: str):
        super().__init__(path)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS reports (
                    id TEXT PRIMARY KEY, reporter_id TEXT NOT NULL, payload TEXT NOT NULL,
                    verified INTEGER NOT NULL, created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS reports_feed ON reports(verified, created_at DESC);
                CREATE TABLE IF NOT EXISTS official_lifecycle(report_id TEXT PRIMARY KEY,expires_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS votes (
                    report_id TEXT NOT NULL REFERENCES reports(id), voter_id TEXT NOT NULL,
                    action TEXT NOT NULL, PRIMARY KEY(report_id, voter_id)
                );
                CREATE TABLE IF NOT EXISTS user_reputation (
                    user_id TEXT PRIMARY KEY,
                    trust_score INTEGER NOT NULL DEFAULT 50 CHECK (trust_score BETWEEN 0 AND 100),
                    reports_submitted INTEGER NOT NULL DEFAULT 0, reports_verified INTEGER NOT NULL DEFAULT 0,
                    reports_rejected INTEGER NOT NULL DEFAULT 0, reviews_completed INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS sos (
                    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, payload TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)
            from app.db.notifications import SQLITE_OUTBOX
            db.executescript(SQLITE_OUTBOX)

    def list_reports(self, *, review: bool = False, limit: int = 100) -> list[Crisis]:
        with self.connect() as db:
            condition = "verified=0 AND json_extract(payload, '$.status') IN ('pending', 'suspicious')" if review else "verified=1 AND NOT EXISTS (SELECT 1 FROM official_lifecycle life WHERE life.report_id=reports.id AND julianday(life.expires_at)<=julianday('now'))"
            rows = db.execute(f"SELECT payload FROM reports WHERE {condition} ORDER BY created_at DESC LIMIT ?",
                              (limit,)).fetchall()
        return [Crisis.model_validate_json(row[0]) for row in rows]

    def save_report(self, report: Crisis, reporter_id: str) -> Crisis:
        with self.connect() as db:
            db.execute("INSERT INTO reports VALUES (?, ?, ?, ?, ?)",
                       (report.id, reporter_id, report.model_dump_json(), report.verified, report.createdAt.isoformat()))
            if report.source == "community":
                db.execute("INSERT INTO user_reputation(user_id, reports_submitted) VALUES (?, 1) ON CONFLICT(user_id) "
                           "DO UPDATE SET reports_submitted=reports_submitted+1", (reporter_id,))
        return report

    def vote(self, report_id: str, voter_id: str, action: str) -> Crisis | None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload, reporter_id FROM reports WHERE id=?", (report_id,)).fetchone()
            if not row:
                return None
            if row[1] == voter_id:
                raise ValueError("You cannot moderate your own report.")
            if Crisis.model_validate_json(row[0]).source in {"official", "demo"}:
                raise ValueError("Official alerts require administrator review.")
            try:
                db.execute("INSERT INTO votes VALUES (?, ?, ?)", (report_id, voter_id, action))
            except sqlite3.IntegrityError:
                raise DuplicateVoteError from None
            report = Crisis.model_validate_json(row[0])
            report.verified = action == "upvote"
            report.status = "verified" if report.verified else "rejected"
            db.execute("UPDATE reports SET payload=?, verified=? WHERE id=?",
                       (report.model_dump_json(), report.verified, report.id))
            # Same transaction as the verdict: verified +10, rejected -5, clamped 0..100.
            delta = VERIFIED_BONUS if report.verified else -REJECTED_PENALTY
            db.execute("INSERT INTO user_reputation(user_id) VALUES (?) ON CONFLICT(user_id) DO NOTHING", (row[1],))
            db.execute("UPDATE user_reputation SET trust_score=MIN(100, MAX(0, trust_score+?)), "
                       "reports_verified=reports_verified+?, reports_rejected=reports_rejected+? WHERE user_id=?",
                       (delta, int(report.verified), int(not report.verified), row[1]))
            db.execute("INSERT INTO user_reputation(user_id, reviews_completed) VALUES (?, 1) ON CONFLICT(user_id) "
                       "DO UPDATE SET reviews_completed=reviews_completed+1", (voter_id,))
            return report

    def recent_reports(self, latitude: float, longitude: float) -> list[tuple[Crisis, str | None]]:
        """Reports from the duplicate window inside a coarse bounding box."""
        from datetime import datetime, timedelta, timezone
        from app.services.duplicates import RADIUS_KM, WINDOW_HOURS
        since = (datetime.now(timezone.utc) - timedelta(hours=WINDOW_HOURS)).isoformat()
        box = RADIUS_KM / 100 + 0.01  # degrees; the exact distance is checked afterwards
        with self.connect() as db:
            rows = db.execute("SELECT payload, reporter_id FROM reports WHERE created_at>? "
                              "AND json_extract(payload,'$.latitude') BETWEEN ? AND ? "
                              "AND json_extract(payload,'$.longitude') BETWEEN ? AND ? "
                              "ORDER BY created_at DESC LIMIT 200",
                              (since, latitude - box, latitude + box, longitude - box, longitude + box)).fetchall()
        return [(Crisis.model_validate_json(payload), reporter) for payload, reporter in rows]

    def reputation(self, user_id: str) -> Reputation:
        with self.connect() as db:
            row = db.execute("SELECT trust_score, reports_submitted, reports_verified, reports_rejected, reviews_completed "
                             "FROM user_reputation WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            return Reputation()
        return Reputation(trustScore=row[0], reportsSubmitted=row[1], reportsVerified=row[2],
                          reportsRejected=row[3], reviewsCompleted=row[4])

    def reporter_scores(self, report_ids: list[str]) -> dict[str, int]:
        if not report_ids:
            return {}
        marks = ",".join("?" * len(report_ids))
        with self.connect() as db:
            rows = db.execute(f"SELECT r.id, COALESCE(u.trust_score, ?) FROM reports r LEFT JOIN user_reputation u "
                              f"ON u.user_id=r.reporter_id WHERE r.id IN ({marks})", (STARTING_TRUST, *report_ids)).fetchall()
        return dict(rows)


class SupabaseReportRepository:
    def list_reports(self, *, review: bool = False, limit: int = 100) -> list[Crisis]:
        params = {"select": "payload", "verified": f"eq.{str(not review).lower()}", "order": "created_at.desc", "limit": limit}
        if review:
            params["payload->>status"] = "in.(pending,suspicious)"
        else:
            from datetime import datetime, timezone
            params["resolved_at"] = "is.null"
            params["or"] = f"(expires_at.is.null,expires_at.gt.{datetime.now(timezone.utc).isoformat()})"
        rows = database_request("GET", "incidents", params=params)
        return [Crisis.model_validate(row["payload"]) for row in rows]

    def save_report(self, report: Crisis, reporter_id: str) -> Crisis:
        database_request("POST", "incidents", body={"id": report.id, "reporter_id": reporter_id,
                         "payload": report.model_dump(mode="json"), "verified": report.verified,
                         "latitude": report.latitude, "longitude": report.longitude,
                         "created_at": report.createdAt.isoformat()})
        return report

    def vote(self, report_id: str, voter_id: str, action: str) -> Crisis | None:
        import httpx
        try:
            result = database_request("POST", "rpc/moderate_incident", body={
                "p_report_id": report_id, "p_voter_id": voter_id, "p_action": action})
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 409:
                raise DuplicateVoteError from None
            if exc.response.status_code == 400:
                raise ValueError("You cannot moderate your own report.") from None
            raise
        return Crisis.model_validate(result) if result else None

    def recent_reports(self, latitude: float, longitude: float) -> list[tuple[Crisis, str | None]]:
        from datetime import datetime, timedelta, timezone
        from app.services.duplicates import RADIUS_KM, WINDOW_HOURS
        since = (datetime.now(timezone.utc) - timedelta(hours=WINDOW_HOURS)).isoformat()
        box = RADIUS_KM / 100 + 0.01
        rows = database_request("GET", "incidents", params=[
            ("select", "payload,reporter_id"), ("created_at", f"gt.{since}"),
            ("latitude", f"gte.{latitude - box}"), ("latitude", f"lte.{latitude + box}"),
            ("longitude", f"gte.{longitude - box}"), ("longitude", f"lte.{longitude + box}"),
            ("order", "created_at.desc"), ("limit", "200")])
        return [(Crisis.model_validate(row["payload"]), row.get("reporter_id")) for row in rows]

    def reputation(self, user_id: str) -> Reputation:
        import httpx
        try:
            rows = database_request("GET", "user_reputation", params={
                "select": "trust_score,reports_submitted,reports_verified,reports_rejected,reviews_completed",
                "user_id": f"eq.{user_id}"})
        except httpx.HTTPStatusError:
            # Migration 11 not yet applied: report the neutral starting score.
            logger.warning("Reputation store unavailable; using the starting trust score")
            return Reputation()
        if not rows:
            return Reputation()
        row = rows[0]
        return Reputation(trustScore=row["trust_score"], reportsSubmitted=row["reports_submitted"],
                          reportsVerified=row["reports_verified"], reportsRejected=row["reports_rejected"],
                          reviewsCompleted=row["reviews_completed"])

    def reporter_scores(self, report_ids: list[str]) -> dict[str, int]:
        import httpx
        if not report_ids:
            return {}
        try:
            incidents = database_request("GET", "incidents", params={
                "select": "id,reporter_id", "id": f"in.({','.join(report_ids)})"})
            reporters = sorted({row["reporter_id"] for row in incidents if row.get("reporter_id")})
            scores = {row["user_id"]: row["trust_score"] for row in database_request("GET", "user_reputation", params={
                "select": "user_id,trust_score", "user_id": f"in.({','.join(reporters)})"})} if reporters else {}
        except httpx.HTTPStatusError:
            logger.warning("Reputation store unavailable; using the starting trust score")
            return {}
        return {row["id"]: scores.get(row["reporter_id"], STARTING_TRUST) for row in incidents}


@lru_cache(maxsize=1)
def get_report_repository() -> ReportRepository:
    if settings.REPORT_STORE == "supabase":
        return SupabaseReportRepository()
    return SQLiteReportRepository(settings.SQLITE_PATH)
