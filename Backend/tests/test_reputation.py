from uuid import uuid4

import pytest

from app.models.reports import Crisis
from app.models.reputation import Reputation, badge_for
from app.services.auth_provider import CurrentUser, get_current_user


def report(source="community"):
    return Crisis(id=str(uuid4()), title="Water over the road", titleUr="سڑک پر پانی", location="Lahore",
                  locationUr="لاہور", category="floods", severity="moderate", trustScore=60, latitude=31.5,
                  longitude=74.3, source=source)


def test_new_users_start_at_neutral_trust(repository):
    assert repository.reputation("nobody") == Reputation()
    assert Reputation().trustScore == 50 and Reputation().badge == "new"


def test_verified_report_adds_ten_and_rejected_subtracts_five(repository):
    first, second, third = report(), report(), report()
    for item in (first, second, third):
        repository.save_report(item, "reporter")
    repository.vote(first.id, "volunteer-a", "upvote")
    repository.vote(second.id, "volunteer-a", "upvote")
    repository.vote(third.id, "volunteer-b", "downvote")
    reputation = repository.reputation("reporter")
    assert reputation.trustScore == 50 + 10 + 10 - 5
    assert (reputation.reportsSubmitted, reputation.reportsVerified, reputation.reportsRejected) == (3, 2, 1)
    assert repository.reputation("volunteer-a").reviewsCompleted == 2
    assert repository.reputation("volunteer-b").reviewsCompleted == 1


def test_trust_is_clamped_between_zero_and_one_hundred(repository):
    for action, expected in (("upvote", 100), ("downvote", 0)):
        reporter = f"reporter-{action}"
        for _ in range(12):
            item = report()
            repository.save_report(item, reporter)
            repository.vote(item.id, "volunteer", action)
        assert repository.reputation(reporter).trustScore == expected


def test_rejected_duplicate_and_self_votes_do_not_change_reputation(repository):
    from app.db.reports import DuplicateVoteError
    item = report()
    repository.save_report(item, "reporter")
    with pytest.raises(ValueError):
        repository.vote(item.id, "reporter", "upvote")
    repository.vote(item.id, "volunteer", "upvote")
    with pytest.raises(DuplicateVoteError):
        repository.vote(item.id, "volunteer", "upvote")
    assert repository.reputation("reporter").trustScore == 60
    assert repository.reputation("volunteer").reviewsCompleted == 1


@pytest.mark.parametrize("reviews,level,name", [(0, 0, "new"), (4, 0, "new"), (5, 1, "bronze"),
                                                 (25, 2, "silver"), (99, 2, "silver"), (100, 3, "gold")])
def test_badge_levels(reviews, level, name):
    assert badge_for(reviews) == (level, name)
    assert Reputation(reviewsCompleted=reviews).badgeLevel == level


def test_next_badge_threshold():
    assert Reputation(reviewsCompleted=3).nextBadgeAt == 5
    assert Reputation(reviewsCompleted=30).nextBadgeAt == 100
    assert Reputation(reviewsCompleted=150).nextBadgeAt is None


def test_submission_uses_earned_reputation_and_review_queue_shows_it(client, app, citizen, report_data, repository, monkeypatch):
    from app.services import verification
    seen = []
    original = verification.verification_engine.verify_report

    def spy(**kwargs):
        seen.append(kwargs["reporter_trust_score"])
        return original(**kwargs)
    monkeypatch.setattr(verification.verification_engine, "verify_report", spy)
    earlier = report()
    repository.save_report(earlier, citizen.id)
    repository.vote(earlier.id, "volunteer-x", "upvote")

    assert client.post("/verify/report", json=report_data).status_code == 201
    assert seen == [60]
    me = client.get("/verify/reputation").json()
    assert me["trustScore"] == 60 and me["reportsSubmitted"] == 2 and me["badge"] == "new"

    from conftest import approve_account
    from app.db.accounts import get_account_repository
    approve_account(app.dependency_overrides[get_account_repository](), "volunteer-2")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id="volunteer-2", app_metadata={"role": "volunteer", "verification_status": "verified"})
    queue = client.get("/verify/review").json()
    assert [item["reporterTrustScore"] for item in queue] == [60]


def test_public_feed_does_not_expose_reporter_trust(client, repository):
    item = report()
    repository.save_report(item, "reporter")
    repository.vote(item.id, "volunteer", "upvote")
    assert "reporterTrustScore" not in client.get("/verify/feed").json()[0]


def test_official_reports_do_not_count_as_submissions(repository):
    repository.save_report(report(source="official"), "official-feed")
    assert repository.reputation("official-feed").reportsSubmitted == 0
