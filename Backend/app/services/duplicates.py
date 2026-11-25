"""Spatial + text-similarity matching of crisis reports (FR-05).

A new report is compared with recent nearby reports. A near-identical report
from the same person is a repeat submission; similar reports from different
people are independent corroboration. Both are shown to reviewers; neither
publishes or rejects anything automatically.
"""
import math
from collections import Counter
from dataclasses import dataclass

from app.models.reports import Crisis
from app.services.geo import distance_km
from app.services.text_normalize import canonical_tokens

WINDOW_HOURS = 6
RADIUS_KM = 3.0
# Same category within RADIUS_KM needs this similarity; any category needs STRONG.
SIMILARITY = 0.45
STRONG_SIMILARITY = 0.7


def features(text: str) -> Counter:
    """Canonical word tokens plus character trigrams, which tolerate typos."""
    tokens = canonical_tokens(text)
    grams = Counter(tokens)
    for token in tokens:
        padded = f" {token} "
        grams.update(padded[i:i + 3] for i in range(len(padded) - 2))
    return grams


def cosine(left: Counter, right: Counter) -> float:
    if not left or not right:
        return 0.0
    dot = sum(value * right[key] for key, value in left.items() if key in right)
    return dot / (math.sqrt(sum(v * v for v in left.values())) * math.sqrt(sum(v * v for v in right.values())))


def report_text(report: Crisis) -> str:
    parts = [report.title, report.description]
    if report.titleUr and report.titleUr != report.title:
        parts.append(report.titleUr)
    return " ".join(parts)


@dataclass(frozen=True)
class Match:
    report: Crisis
    reporter_id: str | None
    similarity: float
    distance_km: float


def find_matches(candidate: Crisis, recent: list[tuple[Crisis, str | None]]) -> list[Match]:
    """Recent nearby reports describing the same event, most similar first."""
    target = features(report_text(candidate))
    matches = []
    for report, reporter_id in recent:
        if report.id == candidate.id or report.status == "rejected":
            continue
        distance = distance_km(candidate.latitude, candidate.longitude, report.latitude, report.longitude)
        if distance > RADIUS_KM:
            continue
        similarity = cosine(target, features(report_text(report)))
        needed = SIMILARITY if report.category == candidate.category else STRONG_SIMILARITY
        if similarity >= needed:
            matches.append(Match(report, reporter_id, round(similarity, 3), round(distance, 2)))
    return sorted(matches, key=lambda match: match.similarity, reverse=True)


def assess(candidate: Crisis, reporter_id: str, recent: list[tuple[Crisis, str | None]]) -> dict:
    """Score adjustment and reviewer flags for duplicate / corroborating reports."""
    matches = find_matches(candidate, recent)
    repeats = [m for m in matches if m.reporter_id == reporter_id]
    others = {m.reporter_id or m.report.id for m in matches if m.reporter_id != reporter_id}
    adjustment = (-15 if repeats else 0) + min(10, 5 * len(others))
    flags = []
    if repeats:
        flags.append("Possible repeat submission: you reported a very similar incident nearby recently")
    if others:
        flags.append(f"Similar to {len(others)} recent nearby report(s) from other people")
    return {"score": max(0, min(100, 50 + adjustment * 2.5)), "adjustment": adjustment, "assessed": True,
            "repeat_submission": bool(repeats), "corroborating_reports": len(others),
            "matches": [{"id": m.report.id, "similarity": m.similarity, "distance_km": m.distance_km,
                         "status": m.report.status} for m in matches[:5]],
            "flags": flags}
