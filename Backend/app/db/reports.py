"""Durable local development store and production Supabase/PostGIS adapter."""
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Protocol
from uuid import uuid4

from app.core.config import settings
from app.db.supabase import database_request
from app.db.sqlite import SQLiteDatabase
from app.models.reports import Crisis
from app.models.reputation import REJECTED_PENALTY, STARTING_TRUST, VERIFIED_BONUS, Reputation
from app.services.incident_lifecycle import active_until, default_radius

logger = logging.getLogger(__name__)


class DuplicateVoteError(Exception):
    pass


class ReportRepository(Protocol):
    def list_reports(self, *, review: bool = False, limit: int = 100) -> list[Crisis]: ...
    def save_report(self, report: Crisis, reporter_id: str) -> Crisis: ...
    def vote(self, report_id: str, voter_id: str, action: str, radius_m: int | None = None) -> Crisis | None: ...
    def get(self, report_id: str) -> Crisis | None: ...
    def resolve(self, report_id: str, actor_id: str, note: str) -> Crisis | None: ...
    def extend(self, report_id: str, hours: int) -> Crisis | None: ...
    def trust_stats(self, days: int) -> dict: ...
    def reputation(self, user_id: str) -> Reputation: ...
    def recent_reports(self, latitude: float, longitude: float) -> list[tuple[Crisis, str | None]]: ...
    def reporter_scores(self, report_ids: list[str]) -> dict[str, int]: ...


def summarise_stats(days: int, rows: list[tuple[Crisis, str, str | None]], *, active_now: int) -> dict:
    """Same definitions as public.resq_trust_stats (migration 15)."""
    from statistics import median
    reviewed = [(c, created, at) for c, created, at in rows if c.status in ("verified", "rejected")]

    def average(status: str):
        scores = [c.trustScore for c, _, _ in reviewed if c.status == status]
        return round(sum(scores) / len(scores), 1) if scores else None
    minutes = [(datetime.fromisoformat(at) - datetime.fromisoformat(created)).total_seconds() / 60
               for _, created, at in reviewed if at]
    return {"days": days, "submitted": len(rows),
            "verified": sum(c.status == "verified" for c, _, _ in reviewed),
            "rejected": sum(c.status == "rejected" for c, _, _ in reviewed),
            "awaiting_review": sum(c.status in ("pending", "suspicious") for c, _, _ in rows),
            "flagged_by_ai": sum(c.aiFlagged for c, _, _ in rows),
            "ai_agreement": round(sum(c.aiFlagged == (c.status == "rejected") for c, _, _ in reviewed) / len(reviewed), 3)
            if reviewed else None,
            "average_score_verified": average("verified"), "average_score_rejected": average("rejected"),
            "median_review_minutes": round(median(minutes), 1) if minutes else None, "active_now": active_now}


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
                -- Verified crisis lifecycle: active period, resolution and review time.
                CREATE TABLE IF NOT EXISTS incident_lifecycle (
                    report_id TEXT PRIMARY KEY REFERENCES reports(id), expires_at TEXT, reviewed_at TEXT,
                    resolved_at TEXT, resolved_by TEXT, resolution_note TEXT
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
            condition = ("verified=0 AND json_extract(payload, '$.status') IN ('pending', 'suspicious')" if review else
                         "verified=1 AND NOT EXISTS (SELECT 1 FROM official_lifecycle life WHERE life.report_id=reports.id "
                         "AND julianday(life.expires_at)<=julianday('now')) AND NOT EXISTS (SELECT 1 FROM incident_lifecycle l "
                         "WHERE l.report_id=reports.id AND (l.resolved_at IS NOT NULL OR julianday(l.expires_at)<=julianday('now')))")
            rows = db.execute(f"SELECT payload, (SELECT expires_at FROM incident_lifecycle l WHERE l.report_id=reports.id) "
                              f"FROM reports WHERE {condition} ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        reports = []
        for payload, expires in rows:
            report = Crisis.model_validate_json(payload)
            if expires:
                report.expiresAt = datetime.fromisoformat(expires)
            reports.append(report)
        return reports

    def get(self, report_id: str) -> Crisis | None:
        with self.connect() as db:
            row = db.execute("SELECT payload FROM reports WHERE id=?", (report_id,)).fetchone()
        return Crisis.model_validate_json(row[0]) if row else None

    def resolve(self, report_id: str, actor_id: str, note: str) -> Crisis | None:
        stamp = datetime.now(timezone.utc).isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT r.payload FROM reports r LEFT JOIN incident_lifecycle l ON l.report_id=r.id "
                             "WHERE r.id=? AND r.verified=1 AND l.resolved_at IS NULL", (report_id,)).fetchone()
            if not row:
                return None
            db.execute("INSERT INTO incident_lifecycle(report_id, resolved_at, resolved_by, resolution_note) VALUES(?,?,?,?) "
                       "ON CONFLICT(report_id) DO UPDATE SET resolved_at=excluded.resolved_at, "
                       "resolved_by=excluded.resolved_by, resolution_note=excluded.resolution_note "
                       "WHERE incident_lifecycle.resolved_at IS NULL", (report_id, stamp, actor_id, note))
            # Official alerts keep their own expiry table; end them as well.
            db.execute("UPDATE official_lifecycle SET expires_at=? WHERE report_id=?", (stamp, report_id))
        return Crisis.model_validate_json(row[0])

    def extend(self, report_id: str, hours: int) -> Crisis | None:
        with self.connect() as db:
            row = db.execute("SELECT r.payload, l.expires_at FROM reports r LEFT JOIN incident_lifecycle l "
                             "ON l.report_id=r.id WHERE r.id=? AND r.verified=1 AND l.resolved_at IS NULL",
                             (report_id,)).fetchone()
            if not row:
                return None
            now = datetime.now(timezone.utc)
            current = datetime.fromisoformat(row[1]) if row[1] else now
            until = (max(current, now) + timedelta(hours=hours)).isoformat()
            db.execute("INSERT INTO incident_lifecycle(report_id, expires_at) VALUES(?,?) ON CONFLICT(report_id) "
                       "DO UPDATE SET expires_at=excluded.expires_at", (report_id, until))
        report = Crisis.model_validate_json(row[0])
        report.expiresAt = datetime.fromisoformat(until)
        return report

    def trust_stats(self, days: int) -> dict:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with self.connect() as db:
            rows = db.execute("SELECT r.payload, r.created_at, l.reviewed_at FROM reports r LEFT JOIN incident_lifecycle l "
                              "ON l.report_id=r.id WHERE r.created_at>? AND json_extract(r.payload,'$.source')='community'",
                              (since,)).fetchall()
        return summarise_stats(days, [(Crisis.model_validate_json(p), c, r) for p, c, r in rows],
                               active_now=len(self.list_reports(limit=200)))

    def save_report(self, report: Crisis, reporter_id: str) -> Crisis:
        with self.connect() as db:
            db.execute("INSERT INTO reports VALUES (?, ?, ?, ?, ?)",
                       (report.id, reporter_id, report.model_dump_json(), report.verified, report.createdAt.isoformat()))
            if report.source == "community":
                db.execute("INSERT INTO user_reputation(user_id, reports_submitted) VALUES (?, 1) ON CONFLICT(user_id) "
                           "DO UPDATE SET reports_submitted=reports_submitted+1", (reporter_id,))
        return report

    def vote(self, report_id: str, voter_id: str, action: str, radius_m: int | None = None) -> Crisis | None:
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
            now = datetime.now(timezone.utc)
            if report.verified:
                # Set in the publishing update itself, so the alert is broadcast once.
                report.hazardRadiusM = radius_m or default_radius(report.category)
                report.expiresAt = active_until(report.category, now)
            db.execute("UPDATE reports SET payload=?, verified=? WHERE id=?",
                       (report.model_dump_json(), report.verified, report.id))
            db.execute("INSERT INTO incident_lifecycle(report_id, expires_at, reviewed_at) VALUES(?,?,?) "
                       "ON CONFLICT(report_id) DO NOTHING",
                       (report.id, report.expiresAt.isoformat() if report.expiresAt else None, now.isoformat()))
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
        params = {"select": "payload,expires_at,hazard_radius_m", "verified": f"eq.{str(not review).lower()}",
                  "order": "created_at.desc", "limit": limit}
        if review:
            params["payload->>status"] = "in.(pending,suspicious)"
        else:
            from datetime import datetime, timezone
            params["resolved_at"] = "is.null"
            params["or"] = f"(expires_at.is.null,expires_at.gt.{datetime.now(timezone.utc).isoformat()})"
        rows = database_request("GET", "incidents", params=params)
        return [self._with_columns(row) for row in rows]

    @staticmethod
    def _with_columns(row: dict) -> Crisis:
        """The columns are authoritative: extending a crisis changes them without
        touching the payload (which would re-broadcast the alert)."""
        report = Crisis.model_validate(row["payload"])
        if row.get("expires_at"):
            report.expiresAt = datetime.fromisoformat(row["expires_at"])
        if row.get("hazard_radius_m") and report.verified:
            report.hazardRadiusM = int(row["hazard_radius_m"])
        return report

    def get(self, report_id: str) -> Crisis | None:
        rows = database_request("GET", "incidents", params={"select": "payload,expires_at,hazard_radius_m",
                                                            "id": f"eq.{report_id}", "limit": 1})
        return self._with_columns(rows[0]) if rows else None

    def resolve(self, report_id: str, actor_id: str, note: str) -> Crisis | None:
        rows = database_request("PATCH", "incidents", params={
            "id": f"eq.{report_id}", "verified": "is.true", "resolved_at": "is.null",
            "select": "payload,expires_at,hazard_radius_m"},
            body={"resolved_at": datetime.now(timezone.utc).isoformat(), "resolved_by": actor_id,
                  "resolution_note": note})
        return self._with_columns(rows[0]) if rows else None

    def extend(self, report_id: str, hours: int) -> Crisis | None:
        current = self.get(report_id)
        if current is None or not current.verified:
            return None
        now = datetime.now(timezone.utc)
        until = max(current.expiresAt or now, now) + timedelta(hours=hours)
        rows = database_request("PATCH", "incidents", params={
            "id": f"eq.{report_id}", "verified": "is.true", "resolved_at": "is.null",
            "select": "payload,expires_at,hazard_radius_m"}, body={"expires_at": until.isoformat()})
        return self._with_columns(rows[0]) if rows else None

    def trust_stats(self, days: int) -> dict:
        return database_request("POST", "rpc/resq_trust_stats", body={"p_days": days})

    def save_report(self, report: Crisis, reporter_id: str) -> Crisis:
        database_request("POST", "incidents", body={"id": report.id, "reporter_id": reporter_id,
                         "payload": report.model_dump(mode="json"), "verified": report.verified,
                         "latitude": report.latitude, "longitude": report.longitude,
                         "created_at": report.createdAt.isoformat()})
        return report

    def vote(self, report_id: str, voter_id: str, action: str, radius_m: int | None = None) -> Crisis | None:
        import httpx
        try:
            # Migration 15: the reviewer's radius and the active period are set in the verifying update.
            result = database_request("POST", "rpc/moderate_incident_with_radius", body={
                "p_report_id": report_id, "p_voter_id": voter_id, "p_action": action, "p_radius_m": radius_m})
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
