import pytest

from app.services import moderation
from app.services.moderation import moderate, rule_check


@pytest.mark.parametrize("text", [
    "Where is the nearest shelter in Gulberg?",
    "Sarak band hai kya Ravi pul ke paas?",
    "کیا راوی پل کے پاس سڑک بند ہے؟",
    "Is Route 4 open? Call 1122 if anyone is injured.",
    "My dog was hurt in the flood, which vet is open?",
    "Rescue 1122 number is 1122, police is 15.",
])
def test_ordinary_safety_posts_are_allowed(text):
    assert rule_check(text).allowed


@pytest.mark.parametrize("text,category", [
    ("you are a fucking liar", "abuse"),
    ("f*ck you", "abuse"),
    ("sh1t information", "abuse"),
    ("ye banda harami hai", "abuse"),
    ("Tum beghairat ho", "abuse"),
    ("یہ آدمی حرامی ہے", "abuse"),
    ("I will kill him if he comes", "threat"),
    ("isko jaan se maar do", "threat"),
    ("My CNIC is 35202-1234567-1 please help", "personal_data"),
    ("Flood victims: send donations via JazzCash 0300-1234567", "fraud"),
    ("سیلاب زدگان کے لیے چندہ اس نمبر پر بھیجیں 03001234567", "fraud"),
    ("See www.example.com for updates", "link"),
    ("helppppppppppppp", "spam"),
])
def test_rule_layer_blocks_with_a_reason(text, category):
    verdict = rule_check(text)
    assert not verdict.allowed and verdict.category == category and verdict.reason


def test_phone_number_alone_is_allowed_for_coordination():
    assert rule_check("Contact the camp warden at 0300-1234567").allowed


def test_model_layer_rejects_confident_off_topic_questions_only(monkeypatch):
    from app.services.verification import verification_engine

    def classifier(text, labels, multi_label=False):
        label = "unrelated topic" if "cricket" in text else "emergency or safety question"
        return {"labels": [label, *[item for item in labels if item != label]], "scores": [0.9, 0.05, 0.03, 0.01, 0.01]}
    monkeypatch.setattr(verification_engine, "classifier", classifier)
    monkeypatch.setattr(verification_engine, "models_loaded", True)
    rejected = moderate("Who will win the cricket match tonight?", "question")
    assert not rejected.allowed and rejected.category == "ml:unrelated topic"
    assert moderate("Who will win the cricket match tonight?", "answer").allowed
    assert moderate("Which roads are flooded in Lahore?", "question").allowed


def test_model_layer_is_skipped_without_models(monkeypatch):
    from app.services.verification import verification_engine
    monkeypatch.setattr(verification_engine, "models_loaded", False)
    assert moderation.model_check("Who will win the cricket match tonight?").allowed


def test_api_returns_moderation_reason(client, citizen):
    response = client.post("/api/v1/qa/questions", json={
        "title": "Donation request for flood", "body": "Send money by EasyPaisa to 03001234567 for flood families"})
    assert response.status_code == 422 and "fraud" in response.json()["detail"]
