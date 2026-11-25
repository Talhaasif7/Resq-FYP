"""Reporter trust and volunteer badge contracts."""
from typing import Literal

from pydantic import BaseModel, Field, computed_field

from app.models.reports import Crisis

STARTING_TRUST = 50
VERIFIED_BONUS = 10
REJECTED_PENALTY = 5
# Reviews completed needed for each volunteer badge level.
BADGE_THRESHOLDS = ((100, 3, "gold"), (25, 2, "silver"), (5, 1, "bronze"))


def badge_for(reviews: int) -> tuple[int, str]:
    for minimum, level, name in BADGE_THRESHOLDS:
        if reviews >= minimum:
            return level, name
    return 0, "new"


class Reputation(BaseModel):
    trustScore: int = Field(default=STARTING_TRUST, ge=0, le=100)
    reportsSubmitted: int = 0
    reportsVerified: int = 0
    reportsRejected: int = 0
    reviewsCompleted: int = 0

    @computed_field
    @property
    def badgeLevel(self) -> int:
        return badge_for(self.reviewsCompleted)[0]

    @computed_field
    @property
    def badge(self) -> Literal["new", "bronze", "silver", "gold"]:
        return badge_for(self.reviewsCompleted)[1]  # type: ignore[return-value]

    @computed_field
    @property
    def nextBadgeAt(self) -> int | None:
        higher = [minimum for minimum, _, _ in BADGE_THRESHOLDS if minimum > self.reviewsCompleted]
        return min(higher) if higher else None


class SimilarReport(BaseModel):
    id: str
    title: str
    status: str
    similarity: float = Field(ge=0, le=1)
    distanceKm: float = Field(ge=0)


class ReviewCrisis(Crisis):
    """Moderation queue item. Reporter trust and matches are shown to reviewers only."""
    reporterTrustScore: int = Field(default=STARTING_TRUST, ge=0, le=100)
    similarReports: list[SimilarReport] = []
