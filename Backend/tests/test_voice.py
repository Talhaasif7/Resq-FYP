"""Bilingual voice for every alert, tested with a stand-in engine (no model download)."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.models.official_feeds import PublicAdvisory
from app.models.reports import Crisis
from app.services import voice
from app.services.voice import sentences, speakable
from app.services.voice_scripts import advisory_script, incident_script


def crisis(**changes):
    values = dict(id=str(uuid4()), title="Flood water near the Swat bridge", titleUr="Flood water near the Swat bridge",
                  description="Water has reached the bridge approach. The road is blocked.", location="Swat",
                  locationUr="Swat", category="floods", severity="critical", trustScore=80, verified=True,
                  status="verified", latitude=34.77, longitude=72.36)
    return Crisis(**(values | changes))


def fake_translate(text: str) -> str:
    return f"[اردو] {text}"


@pytest.fixture
def engine(monkeypatch, tmp_path):
    from app.core.config import settings
    monkeypatch.setattr(settings, "VOICE_CACHE_DIR", str(tmp_path / "voice"))
    calls = []

    def synthesize(text, language):
        calls.append((language, text))
        return b"ID3" + f"{language}:{len(text)}".encode()
    monkeypatch.setattr(voice.voice_engine, "state", "ready")
    monkeypatch.setattr(voice.voice_engine, "translate", fake_translate)
    monkeypatch.setattr(voice.voice_engine, "synthesize", synthesize)
    return calls


def test_numbers_are_spelled_out_for_each_language():
    assert speakable("Call 1122 or 15 now", "en") == "Call one one two two or fifteen now"
    assert speakable("Rescue 1122", "ur") == "ایک ایک دو دو"
    urdu = speakable("بارش 2 دن تک، NDMA", "ur")
    assert "دو" in urdu and "NDMA" not in urdu and "2" not in urdu


def test_long_descriptions_are_split_into_sentences_within_a_limit():
    text = "First sentence. Second sentence! " + "Long. " * 600
    parts = sentences(text, limit=100)
    assert parts[:2] == ["First sentence.", "Second sentence!"] and sum(map(len, parts)) <= 100


def test_incident_script_reads_full_description_in_both_languages():
    script = incident_script(crisis(), fake_translate)
    assert script["en"] == ("Volunteer verified alert. Flood water near the Swat bridge. Location: Swat. "
                            "Severity: Critical. Water has reached the bridge approach. The road is blocked.")
    assert "[اردو] Water has reached the bridge approach." in script["ur"]
    assert "انتہائی سنگین خطرہ" in script["ur"] and script["ur"].startswith("رضاکار سے تصدیق شدہ الرٹ")


def test_reporters_urdu_text_is_used_instead_of_machine_translation():
    script = incident_script(crisis(titleUr="سوات پل کے قریب سیلاب", locationUr="سوات",
                                    descriptionUr="پانی پل تک پہنچ گیا ہے۔"), fake_translate)
    assert "[اردو]" not in script["ur"] and "پانی پل تک پہنچ گیا ہے۔" in script["ur"]


def test_simulation_alerts_say_they_are_exercises():
    script = incident_script(crisis(source="demo", title="Simulation: Road closure", titleUr="مشق: سڑک بند"), None)
    assert script["en"].startswith("ResQ exercise, not a real emergency. Road closure.")
    assert script["ur"].startswith("ریسکیو مشق")


def test_without_translation_urdu_still_has_what_was_written_in_urdu():
    script = incident_script(crisis(titleUr="سوات پل کے قریب سیلاب"), None)
    assert "سوات پل کے قریب سیلاب" in script["ur"] and "Water" not in script["ur"]


def test_advisory_script_includes_level_and_advice():
    now = datetime.now(timezone.utc)
    advisory = PublicAdvisory(id=str(uuid4()), agency="NDMA", title="Rainfall Alert Punjab", description="Heavy rain.",
                              area="Punjab", issued_at=now, expires_at=now + timedelta(days=1),
                              source_url="https://ndma.gov.pk/alerts", agency_severity="Severe",
                              advice="Avoid streams.")
    script = advisory_script(advisory, fake_translate)
    assert script["en"].endswith("Level: Severe. Heavy rain. Advice: Avoid streams.")
    assert script["ur"].startswith("این ڈی ایم اے کی ہدایت") and "[اردو] Avoid streams." in script["ur"]


def test_api_serves_scripts_and_cached_audio_for_published_alerts(client, repository, engine):
    published = crisis()
    repository.save_report(published, "reporter")
    script = client.get(f"/api/v1/voice/incident/{published.id}").json()
    assert script["engine"] == "ready" and not script["en"]["ready"]
    assert script["ur"]["audio_url"] == f"/api/v1/voice/incident/{published.id}/ur.mp3"

    for language in ("en", "ur"):
        response = client.get(f"/api/v1/voice/incident/{published.id}/{language}.mp3")
        assert response.status_code == 200 and response.headers["content-type"] == "audio/mpeg"
        assert response.content.startswith(b"ID3" + language.encode())
    client.get(f"/api/v1/voice/incident/{published.id}/en.mp3")
    assert [language for language, _ in engine] == ["en", "ur"]  # second request served from cache
    assert client.get(f"/api/v1/voice/incident/{published.id}").json()["en"]["ready"]


def test_unpublished_or_unknown_alerts_have_no_voice(client, repository, engine):
    pending = crisis(verified=False, status="pending")
    repository.save_report(pending, "reporter")
    assert client.get(f"/api/v1/voice/incident/{pending.id}").status_code == 404
    assert client.get(f"/api/v1/voice/incident/{uuid4()}/en.mp3").status_code == 404
    assert client.get("/api/v1/voice/incident/not-a-uuid").status_code == 422
    assert client.get(f"/api/v1/voice/incident/{uuid4()}/fr.mp3").status_code == 422


def test_audio_waits_for_models_and_scripts_still_work(client, repository, monkeypatch):
    monkeypatch.setattr(voice.voice_engine, "state", "loading")
    published = crisis()
    repository.save_report(published, "reporter")
    script = client.get(f"/api/v1/voice/incident/{published.id}").json()
    assert script["engine"] == "loading" and script["en"]["audio_url"] is None and script["en"]["text"]
    response = client.get(f"/api/v1/voice/incident/{published.id}/en.mp3")
    assert response.status_code == 503 and response.headers["retry-after"] == "15"


def test_warmer_pregenerates_both_languages_for_new_alerts(repository, engine):
    from app.db.official_feeds import SQLiteOfficialRepository
    from app.services.voice_warmer import VoiceWarmer
    repository.save_report(crisis(), "reporter")
    official = SQLiteOfficialRepository(repository.path)
    warmer = VoiceWarmer(lambda: repository, lambda: official)
    assert warmer.warm_once() == 2
    assert warmer.warm_once() == 0
    assert sorted(language for language, _ in engine) == ["en", "ur"]
