"""Validated configuration; optional integrations must not prevent API startup."""
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from app.models.official_feeds import OfficialSource

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    ENVIRONMENT: Literal["development", "test", "production"] = "development"
    SUPABASE_URL: str = ""
    SUPABASE_ANON_KEY: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    DATABASE_URL: str = ""
    FRONTEND_URL: str = "http://localhost:8080"
    CORS_ORIGINS: list[str] = ["http://localhost:8080", "http://127.0.0.1:8080"]
    ALLOWED_HOSTS: list[str] = ["localhost", "127.0.0.1", "testserver"]
    REDIS_URL: str = ""
    REPORT_STORE: Literal["sqlite", "supabase"] = "sqlite"
    SQLITE_PATH: str = str(BASE_DIR / "data" / "resq.sqlite3")
    # Operator-managed UUIDs. Never infer the first administrator from signup order.
    ACCOUNT_ADMIN_USER_IDS: list[str] = []
    ROUTING_ENABLED: bool = False
    OFFICIAL_FEED_SOURCES: list[OfficialSource] = []
    NDMA_FEED_URL: str = ""
    PDMA_FEED_URL: str = ""
    # Read the public NDMA alerts/advisories and PDMA Sindh pages (review-only intake).
    SCRAPE_AGENCY_PAGES: bool = True
    # Standard Web Push (VAPID). Generate with Backend/scripts/generate_vapid_keys.py.
    WEBPUSH_VAPID_PUBLIC_KEY: str = ""
    WEBPUSH_VAPID_PRIVATE_KEY: str = ""
    WEBPUSH_SUBJECT: str = ""
    ROUTING_DB_POOLER_HOST: str = ""
    ROUTING_SSL_ROOT_CERT: str = str(BASE_DIR / "config" / "supabase-root-ca.crt")
    ROUTING_STATEMENT_TIMEOUT_MS: int = 1600
    # "disable" only for a disposable local test database; production requires verify-full.
    ROUTING_SSL_MODE: Literal["verify-full", "disable"] = "verify-full"
    ENABLE_ML_MODELS: bool = False
    # Server-side English + Urdu voice for every alert (local models, ~600 MB download once).
    ENABLE_VOICE_MODELS: bool = True
    VOICE_CACHE_DIR: str = str(BASE_DIR / "data" / "voice")
    API_TIMEOUT_SECONDS: float = 10.0
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_MAIL: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_SERVICE: str = "gmail"

    model_config = SettingsConfigDict(env_file=str(BASE_DIR / ".env"), extra="ignore")

    @model_validator(mode="after")
    def validate_production(self) -> "Settings":
        if len({source.id for source in self.OFFICIAL_FEED_SOURCES}) != len(self.OFFICIAL_FEED_SOURCES):
            raise ValueError("Official feed source IDs must be unique")
        if self.ENVIRONMENT == "production" and any(source.is_mock and not source.simulation for source in self.OFFICIAL_FEED_SOURCES):
            raise ValueError("Production cannot poll mock sources")
        for agency, url in (("NDMA",self.NDMA_FEED_URL),("PDMA",self.PDMA_FEED_URL)):
            if url:
                OfficialSource(id=agency.lower(),agency=agency,url=url,is_mock=False,auto_publish=True)
        if not 100 <= self.ROUTING_STATEMENT_TIMEOUT_MS <= 1800:
            raise ValueError("Routing statement timeout must leave headroom within the 2-second calculation budget")
        if self.ENVIRONMENT == "production":
            if not self.REDIS_URL.startswith(("redis://", "rediss://")):
                raise ValueError("Production requires a Redis URL for distributed rate limiting")
            if self.ROUTING_SSL_MODE != "verify-full":
                raise ValueError("Production routing requires verified TLS")
            if not self.ROUTING_ENABLED or not self.DATABASE_URL:
                raise ValueError("Production health requires an enabled PostGIS routing database")
            if self.REPORT_STORE != "supabase" or not self.SUPABASE_SERVICE_ROLE_KEY or not self.SUPABASE_ANON_KEY:
                raise ValueError("Production requires the Supabase/PostGIS report store")
            if not self.SUPABASE_URL.startswith("https://"):
                raise ValueError("Production requires an HTTPS Supabase URL")
            if not self.FRONTEND_URL.startswith("https://"):
                raise ValueError("Production account redirects require an HTTPS frontend URL")
            if "*" in self.CORS_ORIGINS or any(not x.startswith("https://") for x in self.CORS_ORIGINS):
                raise ValueError("Production CORS origins must be explicit HTTPS origins")
            if not self.ALLOWED_HOSTS or any("*" in host or "/" in host for host in self.ALLOWED_HOSTS):
                raise ValueError("Production allowed hosts must be explicit hostnames")
            frontend_host = urlsplit(self.FRONTEND_URL).hostname
            if frontend_host not in self.ALLOWED_HOSTS:
                raise ValueError("Production allowed hosts must include the frontend hostname")
            for origin in self.CORS_ORIGINS:
                parsed = urlsplit(origin)
                if not parsed.hostname or parsed.path or parsed.query or parsed.fragment:
                    raise ValueError("CORS origins must contain only a scheme and host")
        return self
settings = Settings()
