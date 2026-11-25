from uuid import uuid4

import pytest

from app.models.reports import Crisis
from app.services.duplicates import assess, cosine, features, find_matches
from app.services.text_normalize import canonical_terms, canonical_tokens

BRIDGE = (31.5820, 74.3075)


def crisis(title, description="", *, category="floods", position=BRIDGE, status="pending"):
    return Crisis(id=str(uuid4()), title=title, titleUr=title, description=description, location="Lahore",
                  locationUr="لاہور", category=category, severity="moderate", trustScore=50,
                  latitude=position[0], longitude=position[1], status=status)


@pytest.mark.parametrize("text,expected", [
    ("Sarak band hai, pani bohat zyada hai pul ke qareeb", ["blocked", "bridge", "much", "road", "water"]),
    ("Selaab aa gaya, zakhmi log hain", ["flood", "injured"]),
    ("سڑک بند ہے، پانی بہت زیادہ ہے پل کے قریب", ["blocked", "bridge", "much", "road", "water"]),
])
def test_roman_urdu_and_urdu_map_to_shared_terms(text, expected):
    assert sorted(set(canonical_tokens(text))) == expected


def test_urdu_letter_forms_digits_and_diacritics_are_normalized():
    # Arabic-keyboard yeh/kaf, a diacritic and Urdu digits.
    assert canonical_tokens("سيلاب ۱۲ بجے") == canonical_tokens("سیلاب 12 بجے")
    assert canonical_tokens("زَخمی") == ["injured"]


def test_classifier_hints_list_only_crisis_vocabulary():
    assert canonical_terms("Aag lag gayi market mein, log zakhmi") == ["fire", "injured"]


def test_same_event_matches_across_english_roman_urdu_and_urdu():
    english = features("Road blocked, too much water near the bridge")
    roman = features("Sarak band hai, pani bohat zyada hai pul ke qareeb")
    urdu = features("سڑک بند ہے، پانی بہت زیادہ ہے پل کے قریب")
    unrelated = features("Fire in a market building in Anarkali")
    assert cosine(english, roman) > 0.7 and cosine(english, urdu) > 0.7
    assert cosine(english, unrelated) < 0.1


def test_matches_require_proximity_and_skip_rejected_reports():
    candidate = crisis("Water over the road near Ravi bridge", "Traffic stopped, road blocked by flood water")
    near = crisis("Flood water on bridge road", "Road blocked near the Ravi bridge, water rising")
    far = crisis("Flood water on bridge road", "Road blocked near the bridge, water rising", position=(31.80, 74.30))
    rejected = crisis("Flood water on bridge road", "Road blocked near the bridge, water rising", status="rejected")
    other = crisis("Shop fire in Anarkali", "Smoke from a market building", category="security")
    matches = find_matches(candidate, [(near, "a"), (far, "b"), (rejected, "c"), (other, "d")])
    assert [match.report.id for match in matches] == [near.id]
    assert matches[0].distance_km < 0.1


def test_repeat_submission_lowers_and_corroboration_raises_the_score():
    candidate = crisis("Bridge road flooded", "Water covering the bridge road, traffic stopped")
    mine = crisis("Bridge road flooded", "Water covering the bridge road, traffic stopped")
    theirs = crisis("Flooding on the bridge road", "Bridge road under water and traffic stopped")
    repeat = assess(candidate, "me", [(mine, "me")])
    assert repeat["repeat_submission"] and repeat["adjustment"] == -15
    corroborated = assess(candidate, "me", [(theirs, "someone"), (crisis("Bridge road flooded", "Water on the bridge road"), "another")])
    assert corroborated["corroborating_reports"] == 2 and corroborated["adjustment"] == 10
    assert assess(candidate, "me", [])["adjustment"] == 0


def test_submission_flags_repeat_and_queue_lists_similar_reports(client, app, citizen, report_data, repository):
    first = client.post("/verify/report", json=report_data).json()
    second = client.post("/verify/report", json=report_data).json()
    assert not any("repeat" in flag for flag in first["verification"]["flags"])
    assert any("Possible repeat submission" in flag for flag in second["verification"]["flags"])
    assert second["verification"]["analysis"]["duplicates"]["repeat_submission"] is True
    assert second["new_report"]["trustScore"] < first["new_report"]["trustScore"]

    from app.services.auth_provider import CurrentUser, get_current_user
    from conftest import approve_account
    from app.db.accounts import get_account_repository
    approve_account(app.dependency_overrides[get_account_repository](), "volunteer-dup")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id="volunteer-dup", app_metadata={"role": "volunteer", "verification_status": "verified"})
    queue = {item["id"]: item for item in client.get("/verify/review").json()}
    assert [match["id"] for match in queue[second["new_report"]["id"]]["similarReports"]] == [first["new_report"]["id"]]
