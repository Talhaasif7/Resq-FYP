"""SOS signal lifecycle contracts (FR-15).

ResQ records and relays an SOS to verified volunteers and administrators; it
never dispatches state emergency services (Phase 1 delimitation).
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SOSStatus = Literal["active", "acknowledged", "resolved", "cancelled"]
OPEN_STATUSES = ("active", "acknowledged")


class SOSInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    latitude: float = Field(ge=23.0, le=37.5, allow_inf_nan=False)
    longitude: float = Field(ge=60.0, le=78.0, allow_inf_nan=False)
    accuracy_m: float | None = Field(default=None, ge=0, le=100000, allow_inf_nan=False)
    # "last_known" when GPS failed and the device sent its most recent saved fix.
    location_source: Literal["gps", "last_known"] = "gps"


class SOSLocationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    latitude: float = Field(ge=23.0, le=37.5, allow_inf_nan=False)
    longitude: float = Field(ge=60.0, le=78.0, allow_inf_nan=False)
    accuracy_m: float | None = Field(default=None, ge=0, le=100000, allow_inf_nan=False)


class SOSSignal(BaseModel):
    """What the sender sees about their own signal."""
    id: str
    status: SOSStatus
    latitude: float
    longitude: float
    accuracy_m: float | None = None
    location_source: Literal["gps", "last_known"] = "gps"
    created_at: datetime
    updated_at: datetime
    acknowledged_at: datetime | None = None


class ResponderSOS(SOSSignal):
    """Responder queue item: contact details come from the approved account."""
    requester_name: str
    requester_phone: str | None = None
    requester_city: str | None = None
    acknowledged_by: str | None = None


class SOSReceipt(BaseModel):
    id: str
    status: SOSStatus
    dispatched: Literal[False] = False
    responders_alerted: int
    message: str
