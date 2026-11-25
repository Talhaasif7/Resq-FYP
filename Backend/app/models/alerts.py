from datetime import datetime
from typing import Literal

from pydantic import BaseModel,Field,model_validator
from app.models.reports import Crisis


class AlertEvent(BaseModel):
    type: Literal["alert_published"]
    event_id: str=Field(min_length=8,max_length=128)
    published_at: datetime
    alert: Crisis

    @model_validator(mode="after")
    def published_only(self) -> "AlertEvent":
        if not self.alert.verified or self.alert.status!="verified":
            raise ValueError("Only published incidents may be broadcast")
        return self
