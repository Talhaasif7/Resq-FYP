"""Only access-session fields may cross the API authentication boundary."""
from typing import Any
from time import time

from pydantic import BaseModel, Field, model_validator


class SessionUser(BaseModel):
    id: str = Field(min_length=1)
    email: str | None = None
    created_at: str
    user_metadata: dict[str, Any] = Field(default_factory=dict)
    app_metadata: dict[str, Any] = Field(default_factory=dict)


class AccessSession(BaseModel):
    access_token: str = Field(min_length=1)
    expires_in: int = Field(gt=0)
    expires_at: int | None = Field(default=None, gt=0)
    user: SessionUser

    @model_validator(mode="after")
    def normalize_expiration(self):
        self.expires_at = self.expires_at or int(time()) + self.expires_in
        return self
