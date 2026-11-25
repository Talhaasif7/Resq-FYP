"""Public community projections and bounded user inputs."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


Role = Literal["citizen", "volunteer", "admin"]
Kind = Literal["chat", "question", "answer"]


class CommunityEntry(BaseModel):
    id: UUID
    kind: Kind
    crisis_id: UUID | None = None
    parent_id: UUID | None = None
    title: str | None = None
    body: str
    authority: Role
    official_verified: bool = False
    upvotes: int = Field(default=0, ge=0)
    created_at: datetime


class QuestionThread(CommunityEntry):
    answers: list[CommunityEntry] = Field(default_factory=list)


class QuestionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=8, max_length=140)
    body: str = Field(min_length=12, max_length=2000)

    @field_validator("title", "body")
    @classmethod
    def trimmed(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Please enter a question")
        return value


class AnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=3, max_length=2000)
    official_verified: bool = False

    @field_validator("body")
    @classmethod
    def trimmed(cls, value: str) -> str:
        return value.strip()


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["send"]
    body: str = Field(min_length=2, max_length=500)

    @field_validator("body")
    @classmethod
    def trimmed(cls, value: str) -> str:
        return value.strip()


class ModerationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=8, max_length=300)

    @field_validator("reason")
    @classmethod
    def trimmed(cls, value: str) -> str:
        return value.strip()
