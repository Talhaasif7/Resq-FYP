"""Preview or atomically apply ResQ migrations to the configured Supabase project.

Credentials are read from the environment/Backend/.env, never command arguments.
Install Backend/requirements-admin.txt before running. No change occurs without --apply.
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

from dotenv import dotenv_values

BACKEND = Path(__file__).resolve().parents[1]
MIGRATIONS = BACKEND / "app" / "db" / "migrations"
TABLES = ("profiles", "incidents", "incident_reviews", "shelters", "sos_signals",
          "account_applications", "account_documents", "account_audit", "login_attempts")


class MigrationError(Exception):
    pass


def connection_parameters(database_url: str, supabase_url: str, pooler_host: str | None,
                          root_cert: str) -> dict:
    project_host = urlsplit(supabase_url).hostname or ""
    if not re.fullmatch(r"[a-z0-9]{20}\.supabase\.co", project_host):
        raise MigrationError("Configure the intended hosted SUPABASE_URL first.")
    project = project_host.split(".")[0]
    database = urlsplit(database_url)
    if database.scheme not in {"postgres", "postgresql"} or not database.password:
        raise MigrationError("Configure a PostgreSQL DATABASE_URL with its database password.")
    host = database.hostname or ""
    username = unquote(database.username or "postgres")
    if host != f"db.{project}.supabase.co" and not (
        re.fullmatch(r"aws-\d+-[a-z0-9-]+\.pooler\.supabase\.com", host)
        and username.endswith(f".{project}")
    ):
        raise MigrationError("DATABASE_URL must belong to the configured Supabase project.")
    if pooler_host:
        if not re.fullmatch(r"aws-\d+-[a-z0-9-]+\.pooler\.supabase\.com", pooler_host):
            raise MigrationError("Use an official Supabase session pooler hostname.")
        host = pooler_host
        username = f"postgres.{project}"
    return {"host": host, "port": 5432 if pooler_host else database.port or 5432,
            "dbname": unquote(database.path.lstrip("/") or "postgres"),
            "user": username, "password": unquote(database.password),
            "sslmode": "verify-full", "sslrootcert": root_cert,
            "connect_timeout": 10, "prepare_threshold": None,
            "application_name": "resq_migration", "autocommit": True}


def ledger(connection) -> dict[str, str]:
    if not connection.execute("SELECT to_regclass('public.resq_schema_migrations')").fetchone()[0]:
        return {}
    return dict(connection.execute("SELECT version, sha256 FROM public.resq_schema_migrations").fetchall())


def digests(content: bytes) -> set[str]:
    """Checksums that count as unchanged: Git may store the same SQL with LF or
    CRLF line endings depending on the checkout, which is not a content change."""
    lf = content.replace(b"\r\n", b"\n")
    return {sha256(variant).hexdigest() for variant in (content, lf, lf.replace(b"\n", b"\r\n"))}


def preview(connection, files: list[Path]) -> dict:
    applied = ledger(connection)
    pending = []
    for file in files:
        if file.name in applied and applied[file.name] not in digests(file.read_bytes()):
            raise MigrationError(f"Applied migration has changed: {file.name}. Add a new migration instead.")
        if file.name not in applied:
            pending.append(file.name)
    rows = connection.execute("SELECT c.relname,c.relrowsecurity FROM pg_class c JOIN pg_namespace n "
                              "ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind='r'").fetchall()
    return {"pending": pending, "public_tables": [{"name": name, "rls": rls} for name, rls in rows],
            "postgres_version": connection.info.server_version, "applied": list(applied)}


def validate_permissions(connection) -> None:
    routing = connection.execute("SELECT to_regclass('public.routing_edges')").fetchone()[0] is not None
    private_tables = TABLES[1:] + (("routing_regions","routing_nodes","routing_edges","routing_versions") if routing else ())
    official = connection.execute("SELECT to_regclass('public.official_events')").fetchone()[0] is not None
    if official:
        private_tables += ("official_events", "official_feed_audit")
    notifications = connection.execute("SELECT to_regclass('public.alert_outbox')").fetchone()[0] is not None
    if notifications:
        private_tables += ("alert_outbox", "notification_devices")
    community = connection.execute("SELECT to_regclass('public.community_entries')").fetchone()[0] is not None
    if community:
        private_tables += ("community_entries", "community_flags")
    media = connection.execute("SELECT to_regclass('public.incident_media')").fetchone()[0] is not None
    if media:
        private_tables += ("incident_media",)
        bucket = connection.execute("SELECT public FROM storage.buckets WHERE id='report-evidence'").fetchone()
        if not bucket or bucket[0]:
            raise MigrationError("Report evidence storage bucket must exist and remain private.")
    upvotes = connection.execute("SELECT to_regclass('public.community_upvotes')").fetchone()[0] is not None
    if upvotes:
        private_tables += ("community_upvotes",)
    for table in private_tables:
        for role in ("anon", "authenticated"):
            readable, writable = connection.execute(
                "SELECT has_table_privilege(%s,%s,'SELECT'),has_table_privilege(%s,%s,'INSERT,UPDATE,DELETE')",
                (role, f"public.{table}", role, f"public.{table}"),
            ).fetchone()
            if readable or writable:
                raise MigrationError(f"Browser role has direct access to private table {table}.")
    signatures = ("submit_account_application(uuid,text,jsonb,jsonb)",
                  "review_account_application(uuid,uuid,jsonb,boolean)",
                  "track_login(text,text,double precision)", "moderate_incident(uuid,uuid,text)")
    if routing:
        signatures += ("resq_safe_route(double precision,double precision,double precision,double precision)",)
    if official:
        signatures += ("ingest_official_event(jsonb,jsonb)","review_official_event(jsonb,jsonb,integer)",
                       "publish_official_incident(jsonb,jsonb)")
    if notifications:
        signatures += ("claim_alert_events(text)","ack_alert_events(text,text[])","register_notification_device(uuid,text,text)")
    if community:
        signatures += ("moderate_community_entry(uuid,uuid,text)",)
    if upvotes:
        signatures += ("upvote_community_answer(uuid,uuid)", "community_answer_counts(uuid[])")
    for signature in signatures:
        for role in ("anon", "authenticated"):
            if connection.execute("SELECT has_function_privilege(%s,%s,'EXECUTE')", (role, f"public.{signature}")).fetchone()[0]:
                raise MigrationError("A private database function is callable by a browser role.")
    if connection.execute("SELECT has_table_privilege('service_role','public.account_audit','UPDATE,DELETE,TRUNCATE')").fetchone()[0]:
        raise MigrationError("The application service role can alter the account audit trail.")
    if routing:
        for table in ("account_applications","account_documents","account_audit","sos_signals"):
            if connection.execute("SELECT has_table_privilege('resq_router',%s,'SELECT')", (f"public.{table}",)).fetchone()[0]:
                raise MigrationError("The routing role can read unrelated private account or GPS data.")


def validate_account_functions(connection) -> None:
    """Exercise real service-role functions in a savepoint that is always rolled back."""
    from psycopg.types.json import Jsonb
    from uuid import uuid4

    principal = connection.execute(
        "SELECT u.id,u.email FROM auth.users u LEFT JOIN public.account_applications a ON a.user_id=u.id "
        "WHERE u.email_confirmed_at IS NOT NULL AND a.user_id IS NULL ORDER BY u.created_at LIMIT 1"
    ).fetchone()
    with connection.transaction(force_rollback=True):
        connection.execute("SET LOCAL ROLE service_role")
        identifier = f"resq-deployment-check-{uuid4()}"
        for _ in range(5):
            connection.execute("SELECT public.track_login(%s,'failure',1000000)", (identifier,))
        if connection.execute("SELECT public.track_login(%s,'check',1000001)", (identifier,)).fetchone()[0]:
            raise MigrationError("Database login lockout check failed.")
        if not connection.execute("SELECT public.track_login(%s,'check',1000901)", (identifier,)).fetchone()[0]:
            raise MigrationError("Database login lockout expiry check failed.")
        if principal:
            user_id, email = principal
            application = {"full_name": "Deployment validation", "city": "Lahore", "phone": "+923000000000",
                           "role": "citizen", "cnic": None, "coverage_area": None, "reason": None}
            result = connection.execute("SELECT public.submit_account_application(%s,%s,%s,NULL)",
                                        (user_id, email, Jsonb(application))).fetchone()[0]
            if not result or result["status"] != "pending" or result["can_review_accounts"]:
                raise MigrationError("Database account submission check failed.")
            decision = {"decision": "approved", "revision": 1, "reason": "Rollback-only deployment validation", "grant_reviewer": False}
            result = connection.execute("SELECT public.review_account_application(%s,%s,%s,true)",
                                        (user_id, user_id, Jsonb(decision))).fetchone()[0]
            if result is not None:
                raise MigrationError("Database self-approval prevention check failed.")
    print(json.dumps({"rollback_only_function_checks": "passed", "application_exercised": bool(principal)}), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--apply", action="store_true", help="Commit all pending migrations in one transaction")
    action.add_argument("--check", action="store_true", help="Stage and validate migrations, then roll everything back")
    parser.add_argument("--pooler-host", help="Official session pooler hostname when direct IPv6 is unavailable")
    parser.add_argument("--ssl-root-cert", default=os.environ.get("PGSSLROOTCERT") or str(BACKEND / "config" / "supabase-root-ca.crt"))
    args = parser.parse_args()
    values = {**dotenv_values(BACKEND / ".env"), **os.environ}
    try:
        import psycopg
        parameters = connection_parameters(values.get("DATABASE_URL", ""), values.get("SUPABASE_URL", ""),
                                           args.pooler_host, args.ssl_root_cert)
        files = sorted(MIGRATIONS.glob("[0-9][0-9]_*.sql"))
        if not files:
            raise MigrationError("No migrations found.")
        with psycopg.connect(**parameters) as connection:
            with connection.transaction():
                connection.execute("SET TRANSACTION READ ONLY")
                state = preview(connection, files)
            print(json.dumps({"target_host": parameters["host"], **state}), flush=True)
            if not (args.apply or args.check):
                return 0
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            backup = BACKEND / ".test-tmp" / "production" / f"schema-before-{stamp}.json"
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_text(json.dumps(state, indent=2), encoding="utf-8")
            with connection.transaction(force_rollback=args.check):
                connection.execute("SET LOCAL lock_timeout='5s'")
                connection.execute("SET LOCAL statement_timeout='120s'")
                connection.execute("SET LOCAL search_path=public,extensions")
                connection.execute("SELECT pg_advisory_xact_lock(hashtextextended('resq_schema_migrations',0))")
                state = preview(connection, files)
                connection.execute("CREATE TABLE IF NOT EXISTS public.resq_schema_migrations "
                                   "(version text PRIMARY KEY,sha256 text NOT NULL,applied_at timestamptz NOT NULL DEFAULT now())")
                connection.execute("ALTER TABLE public.resq_schema_migrations ENABLE ROW LEVEL SECURITY")
                connection.execute("REVOKE ALL ON public.resq_schema_migrations FROM anon,authenticated,service_role")
                connection.execute("GRANT SELECT ON public.resq_schema_migrations TO service_role")
                for file in files:
                    if file.name in state["pending"]:
                        connection.execute(file.read_text(encoding="utf-8"), prepare=False)
                        connection.execute("INSERT INTO public.resq_schema_migrations(version,sha256) VALUES(%s,%s)",
                                           (file.name, sha256(file.read_bytes()).hexdigest()))
                        print(json.dumps({"staged": file.name}), flush=True)
                validate_permissions(connection)
                validate_account_functions(connection)
                connection.execute("NOTIFY pgrst, 'reload schema'")
            print(json.dumps({"committed": [] if args.check else state["pending"], "rollback_check": args.check,
                              "permissions_verified": True}), flush=True)
        return 0
    except ImportError:
        print("Install Backend/requirements-admin.txt before running migrations.", file=sys.stderr)
    except MigrationError as exc:
        print(str(exc), file=sys.stderr)
    except Exception as exc:
        # Database exceptions can include connection strings or private query data.
        print(json.dumps({"migration_failed": type(exc).__name__, "sqlstate": getattr(exc, "sqlstate", None),
                          "committed": False, "hint": "Check database connectivity, TLS certificate and database credentials."}), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
