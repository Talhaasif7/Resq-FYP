"""Administrator-maintained shelter records and proximity search contracts."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.reports import Shelter


class ShelterInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=3, max_length=120)
    nameUr: str = Field(min_length=2, max_length=120)
    city: str = Field(min_length=2, max_length=80)
    cityUr: str = Field(min_length=2, max_length=80)
    address: str = Field(min_length=5, max_length=240)
    latitude: float = Field(ge=23.0, le=37.5, allow_inf_nan=False)
    longitude: float = Field(ge=60.0, le=78.0, allow_inf_nan=False)
    capacity: int = Field(gt=0, le=100000)
    occupancy: int = Field(ge=0, le=100000)
    # Only verified numbers belong here; the public page renders a tel: link.
    phone: str | None = Field(default=None, max_length=20)
    facilities: list[str] = Field(default=[], max_length=12)
    active: bool = True

    @model_validator(mode="after")
    def consistent(self) -> "ShelterInput":
        import re
        if self.occupancy > self.capacity:
            raise ValueError("Occupancy cannot exceed capacity")
        if self.phone == "":
            self.phone = None
        if self.phone is not None and not re.fullmatch(r"\+?[0-9][0-9 \-]{2,18}", self.phone):
            raise ValueError("Phone must contain only digits, spaces, dashes and an optional leading +")
        cleaned = [item.strip() for item in self.facilities]
        if any(not 1 <= len(item) <= 40 for item in cleaned):
            raise ValueError("Each facility must be 1-40 characters")
        self.facilities = list(dict.fromkeys(cleaned))
        return self


class ShelterProposal(ShelterInput):
    """A shelter registered by a member of the public; it is hidden until verified."""
    active: Literal[False] = False


class ShelterReview(BaseModel):
    """Verification state. Shelters added by an administrator are verified at creation."""
    status: Literal["pending", "verified", "rejected"]
    submitted_by: str
    submitted_at: datetime
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    note: str | None = None


class ShelterDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["verified", "rejected"]
    note: str = Field(min_length=5, max_length=500)


class OccupancyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    occupancy: int = Field(ge=0, le=100000)


class ShelterRecord(Shelter):
    """Administrator view, including inactive shelters."""
    active: bool
    review: ShelterReview | None = None


class ShelterSubmission(ShelterRecord):
    """A pending/decided registration as shown to reviewers and to its submitter."""
    submitted_by_name: str | None = None


class NearbyShelter(Shelter):
    distanceKm: float


class NearbyShelters(BaseModel):
    # 20 km first, then the documented 50 km expansion, then nearest within 100 km.
    radiusKm: Literal[20, 50, 100]
    expanded: bool
    shelters: list[NearbyShelter]
