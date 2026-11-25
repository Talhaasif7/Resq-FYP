from app.services.verification import CrisisVerificationEngine


def test_urdu_digits_and_latin_digits_do_not_create_a_false_contradiction():
    engine = CrisisVerificationEngine()
    result = engine.check_bilingual_consistency("20 people near the bridge", "پل کے قریب ۲۰ افراد ہیں")
    assert not result["contradiction_flag"]


def test_partial_numeric_overlap_does_not_hide_conflicting_counts():
    engine = CrisisVerificationEngine()
    result = engine.check_bilingual_consistency("At 10am there were 500 people", "۱۰ بجے ۲۰ افراد تھے")
    assert result["contradiction_flag"]


def test_missing_translation_is_not_reported_as_perfect_consistency():
    engine = CrisisVerificationEngine()
    result = engine.check_bilingual_consistency("Water at the bridge", "")
    assert not result["assessed"]
    assert result["score"] != 100
