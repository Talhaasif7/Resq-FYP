"""Public contracts, independent of storage and scoring implementations."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Category = Literal["floods", "earthquakes", "security", "fire", "protest", "roadblock", "landslide", "smog",
                   "heatwave", "other"]
Severity = Literal["moderate", "high", "critical"]


class ReportInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=5, max_length=160)
    title_ur: str | None = Field(default=None, max_length=160)
    description: str = Field(min_length=20, max_length=5000)
    description_ur: str | None = Field(default=None, max_length=5000)
    category: Category
    severity: Severity = "moderate"
    location: str = Field(min_length=2, max_length=200)
    latitude: float = Field(ge=23.0, le=37.5, allow_inf_nan=False)
    longitude: float = Field(ge=60.0, le=78.0, allow_inf_nan=False)


class AnalysisItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    score: float = Field(ge=0, le=100)
    assessed: bool = True


class VerificationAnalysis(BaseModel):
    linguistic: AnalysisItem
    nlp: AnalysisItem
    historical: AnalysisItem
    consistency: AnalysisItem
    duplicates: AnalysisItem | None = None


class VerificationResult(BaseModel):
    ai_trust_rating: int = Field(ge=0, le=100)
    tier: Literal["Flagged", "Needs Review", "Verified"]
    should_broadcast: bool
    mode: Literal["heuristic", "ml"] = "heuristic"
    analysis: VerificationAnalysis
    flags: list[str]
    recommendation: str


class Crisis(BaseModel):
    id: str
    title: str
    titleUr: str
    description: str = ""
    descriptionUr: str = ""
    location: str
    locationUr: str
    category: Category
    severity: Severity
    trustScore: int = Field(ge=0, le=100)
    verified: bool = False
    createdAt: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    latitude: float
    longitude: float
    source: Literal["community", "official", "demo"] = "community"
    status: Literal["pending", "suspicious", "verified", "rejected"] = "pending"
    # Lifecycle (set on verification): when it stops being active, and the
    # routing avoidance radius chosen by the reviewer.
    expiresAt: datetime | None = None
    # Whether automated analysis flagged it as suspicious at submission (for statistics).
    aiFlagged: bool = False
    hazardRadiusM: int | None = Field(default=None, ge=50, le=10000)


class ReportResponse(BaseModel):
    verification: VerificationResult
    new_report: Crisis


class VoteInput(BaseModel):
    report_id: UUID
    action: Literal["upvote", "downvote"]
    # Affected area for routing, chosen by the reviewer when verifying.
    hazard_radius_m: int | None = Field(default=None, ge=50, le=10000)


class ResolveInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: str = Field(min_length=5, max_length=300)


class ExtendInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hours: int = Field(ge=1, le=72)


class Shelter(BaseModel):
    id: str
    name: str
    nameUr: str
    city: str
    cityUr: str
    address: str
    latitude: float
    longitude: float
    capacity: int = Field(gt=0)
    occupancy: int = Field(ge=0)
    phone: str | None = None
    updatedAt: datetime
    facilities: list[str] = []

    @model_validator(mode="after")
    def occupancy_within_capacity(self) -> "Shelter":
        if self.occupancy > self.capacity:
            raise ValueError("Occupancy cannot exceed capacity")
        return self
