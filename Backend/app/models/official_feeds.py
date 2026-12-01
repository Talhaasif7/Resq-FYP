"""Operator-configured sources and untrusted external event contracts."""
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from app.models.reports import Category, ReportInput, Severity


# Public agency pages read by app/services/agency_scrapers.py: (id, agency, exact URL).
SCRAPED_SOURCES = {
    "ndma_alerts": ("ndma-alerts", "NDMA", "https://ndma.gov.pk/alerts"),
    "ndma_advisories": ("ndma-advisories", "NDMA", "https://ndma.gov.pk/advisories"),
    "pdma_sindh": ("pdma-sindh", "PDMA", "https://pdma.gos.pk/"),
    "pdma_punjab": ("pdma-punjab", "PDMA", "https://pdma.punjab.gov.pk/weather-advisory"),
    "pdma_kp": ("pdma-kp", "PDMA", "https://rms.pdma.gov.pk/KPWeatherAdvisory.aspx"),
}
# Advisory sources whose pending records feed the public "source advisories" panel.
ADVISORY_SOURCE_IDS = ("pmd-cap", "ndma-alerts", "ndma-advisories", "pdma-sindh", "pdma-punjab", "pdma-kp")


class OfficialSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    agency: Literal["NDMA", "PDMA", "PMD"]
    url: str
    is_mock: bool = True
    auto_publish: bool = False
    simulation: bool = False
    format: Literal["json", "html", "cap_rss", "ndma_alerts", "ndma_advisories", "pdma_sindh", "pdma_punjab",
                    "pdma_kp"] = "json"

    @model_validator(mode="after")
    def trusted_transport(self) -> "OfficialSource":
        url = urlsplit(self.url)
        host = url.hostname or ""
        if self.simulation:
            if self.format != "json":
                raise ValueError("The built-in simulator only serves JSON")
            if self.id != "resq-simulator" or self.url != "http://resq.internal/api/v1/mock/agency-feed" or not self.is_mock:
                raise ValueError("Simulation publication is reserved for the built-in ResQ generator")
            return self
        if url.username or url.password or url.fragment or url.query:
            raise ValueError("Feed URLs cannot contain credentials, query strings or fragments")
        scraped = SCRAPED_SOURCES.get(self.format)
        if scraped:
            if (self.id, self.agency, self.url) != scraped or self.is_mock or self.auto_publish:
                raise ValueError("Agency page readers are fixed public pages that always require review")
            return self
        if self.format == "cap_rss":
            if (self.agency != "PMD" or self.is_mock or self.auto_publish
                or self.url != "https://cap-sources.s3.amazonaws.com/pk-pmd-en/rss.xml"):
                raise ValueError("Only the PMD CAP review feed is supported")
            return self
        if self.is_mock:
            if host not in {"localhost", "127.0.0.1", "::1"} or url.scheme not in {"http", "https"}:
                raise ValueError("Mock feeds must use a loopback endpoint")
            if self.auto_publish:
                raise ValueError("Mock feeds cannot publish live incidents")
        elif url.scheme != "https" or not host.endswith(".gov.pk") or url.port not in {None, 443}:
            raise ValueError("Official feeds require an explicitly configured HTTPS government host")
        if self.format == "html" and (self.is_mock or self.auto_publish):
            raise ValueError("Scraped advisories must be official and require administrator review")
        return self


class OfficialEvent(ReportInput):
    category: Category = Field(validation_alias=AliasChoices("category", "event_type"))
    severity: Severity
    event_id: str | None = Field(default=None, min_length=1, max_length=160)
    timestamp: datetime
    expires_at: datetime
    confirmed: StrictBool

    @field_validator("category", mode="before")
    @classmethod
    def normalize_event_type(cls, value):
        return {"flood":"floods", "earthquake":"earthquakes", "road_block":"roadblock", "road blockage":"roadblock",
                "heat wave":"heatwave"}.get(value, value) if isinstance(value,str) else value

    @field_validator("latitude", "longitude", mode="before")
    @classmethod
    def reject_boolean_coordinates(cls, value):
        if isinstance(value, bool):
            raise ValueError("Coordinates must be numbers")
        return value

    @model_validator(mode="after")
    def current_event(self) -> "OfficialEvent":
        now = datetime.now(timezone.utc)
        if self.timestamp.tzinfo is None or self.expires_at.tzinfo is None:
            raise ValueError("Event timestamps require an explicit timezone")
        if not now - timedelta(days=1) <= self.timestamp <= now + timedelta(minutes=5):
            raise ValueError("Event is stale or future dated")
        if not self.timestamp < self.expires_at <= self.timestamp + timedelta(days=7) or self.expires_at <= now:
            raise ValueError("Invalid or expired validity window")
        return self


class OfficialRecord(BaseModel):
    id: str
    source_id: str
    agency: str
    is_mock: bool
    is_simulation: bool = False
    fingerprint: str
    raw: dict[str, Any]
    candidate: dict[str, Any] | None = None
    reasons: list[str]
    analysis: dict[str, Any] | None = None
    status: Literal["PENDING_ADMIN_REVIEW", "PUBLISHED", "DISCARDED"]
    revision: int = 1
    received_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reviewed_by: str | None = None
    review_reason: str | None = None


class PublicAdvisory(BaseModel):
    id: str
    agency: Literal["PMD", "NDMA", "PDMA"] = "PMD"
    source_label: str = "PMD · Alert Hub"
    hazard: str | None = None
    agency_severity: str | None = None
    impact: str | None = None
    advice: str | None = None
    document: bool = False
    title: str
    description: str
    area: str
    issued_at: datetime
    expires_at: datetime
    source_url: str


class OfficialDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "discard"]
    revision: int = Field(ge=1)
    reason: str = Field(min_length=5, max_length=1000)
    corrected_event: OfficialEvent | None = None
