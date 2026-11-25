"""Bilingual voice for every alert: English and Urdu audio generated on the server.

FR-11 / NFR-13. Models run locally (no alert text leaves the server, no API key):
- Helsinki-NLP/opus-mt-en-ur translates English text that has no Urdu version.
- facebook/mms-tts-eng and facebook/mms-tts-urd-script_arabic speak it.
Weights download from the Hugging Face Hub on first start (about 600 MB) and are
cached. MMS-TTS weights are licensed CC-BY-NC 4.0 (non-commercial use).

Audio is MP3 (32 kbit/s mono), cached on disk by a hash of model + text, so a
script is synthesized once and served to everyone.
"""
import hashlib
import logging
import re
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Literal

from app.core.config import settings

logger = logging.getLogger(__name__)
Language = Literal["en", "ur"]

TRANSLATION_MODEL = "Helsinki-NLP/opus-mt-en-ur"
TTS_MODELS = {"en": "facebook/mms-tts-eng", "ur": "facebook/mms-tts-urd-script_arabic"}
MAX_SCRIPT_CHARS = 1600
MAX_CACHE_FILES = 600
_URDU = re.compile(r"[؀-ۿ]")
_SENTENCE = re.compile(r"(?<=[.!?۔؟])\s+|\n+")

_EN_DIGITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_EN_TEENS = ["ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
             "nineteen"]
_EN_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_UR_DIGITS = ["صفر", "ایک", "دو", "تین", "چار", "پانچ", "چھ", "سات", "آٹھ", "نو"]


def has_urdu(text: str | None) -> bool:
    return bool(text and _URDU.search(text))


def _english_number(value: int) -> str:
    if value < 10:
        return _EN_DIGITS[value]
    if value < 20:
        return _EN_TEENS[value - 10]
    if value < 100:
        return _EN_TENS[value // 10] + ("" if value % 10 == 0 else " " + _EN_DIGITS[value % 10])
    if value < 1000:
        rest = value % 100
        return _EN_DIGITS[value // 100] + " hundred" + ("" if not rest else " " + _english_number(rest))
    return " ".join(_EN_DIGITS[int(d)] for d in str(value))


def speakable(text: str, language: Language) -> str:
    """MMS models only know letters: spell numbers out and drop unsupported symbols."""
    text = text.translate({0x06F0 + i: str(i) for i in range(10)} | {0x0660 + i: str(i) for i in range(10)})
    if language == "en":
        text = re.sub(r"\d+", lambda m: _english_number(int(m.group())) if len(m.group()) <= 3
                      else " ".join(_EN_DIGITS[int(d)] for d in m.group()), text)
        text = text.replace("&", " and ").replace("%", " percent")
    else:
        text = re.sub(r"\d", lambda m: f" {_UR_DIGITS[int(m.group())]} ", text)
        text = text.replace("&", " اور ").replace("%", " فیصد")
        # Latin words (acronyms the translation kept) cannot be spoken by the Urdu model.
        text = re.sub(r"[A-Za-z]+", " ", text)
    return " ".join(text.split())


def sentences(text: str, limit: int = MAX_SCRIPT_CHARS) -> list[str]:
    parts, total = [], 0
    for sentence in (part.strip() for part in _SENTENCE.split(text)):
        if not sentence:
            continue
        if total + len(sentence) > limit:
            break
        parts.append(sentence)
        total += len(sentence)
    return parts or [text[:limit]]


class VoiceEngine:
    def __init__(self):
        self.state: Literal["disabled", "loading", "ready", "failed"] = "disabled"
        self._lock = threading.Lock()
        self._models: dict = {}
        self._translations: OrderedDict[str, str] = OrderedDict()

    @property
    def ready(self) -> bool:
        return self.state == "ready"

    def load(self) -> None:
        """Load all three models; called once in a background thread at startup."""
        if self.state in ("loading", "ready"):
            return
        self.state = "loading"
        try:
            import torch
            from transformers import AutoTokenizer, MarianMTModel, MarianTokenizer, VitsModel
            torch.set_num_threads(max(1, min(4, torch.get_num_threads())))
            models = {"translate": (MarianTokenizer.from_pretrained(TRANSLATION_MODEL),
                                    MarianMTModel.from_pretrained(TRANSLATION_MODEL).eval())}
            for language, name in TTS_MODELS.items():
                models[language] = (AutoTokenizer.from_pretrained(name), VitsModel.from_pretrained(name).eval())
            self._models = models
            self.state = "ready"
            logger.info("Bilingual voice models ready")
        except Exception:
            self.state = "failed"
            logger.exception("Voice models unavailable; browsers fall back to device voices")

    def translate(self, text: str) -> str:
        """English → Urdu, sentence by sentence, with a small in-memory cache."""
        if not text.strip() or has_urdu(text):
            return text
        if text in self._translations:
            self._translations.move_to_end(text)
            return self._translations[text]
        import torch
        tokenizer, model = self._models["translate"]
        parts = sentences(text)
        translated: list[str] = []
        with self._lock, torch.inference_mode():
            for start in range(0, len(parts), 12):
                batch = tokenizer(parts[start:start + 12], return_tensors="pt", padding=True, truncation=True,
                                  max_length=256)
                output = model.generate(**batch, max_new_tokens=256, num_beams=3)
                translated.extend(tokenizer.batch_decode(output, skip_special_tokens=True))
        result = " ".join(item.strip() for item in translated if item.strip())
        self._translations[text] = result
        if len(self._translations) > 2000:
            self._translations.popitem(last=False)
        return result

    def synthesize(self, text: str, language: Language) -> bytes:
        """Speak the text and return MP3 bytes."""
        import lameenc
        import numpy as np
        import torch
        tokenizer, model = self._models[language]
        rate = model.config.sampling_rate
        pause = np.zeros(int(rate * 0.3), dtype=np.float32)
        pieces = []
        with self._lock, torch.inference_mode():
            for sentence in sentences(text):
                spoken = speakable(sentence, language)
                if not spoken:
                    continue
                inputs = tokenizer(spoken, return_tensors="pt")
                if inputs["input_ids"].shape[-1] < 2:
                    continue
                torch.manual_seed(0)  # deterministic output for identical text
                pieces += [model(**inputs).waveform[0].numpy().astype(np.float32), pause]
        if not pieces:
            raise ValueError("Nothing speakable in this text")
        audio = np.concatenate(pieces)
        audio = audio / max(1e-6, float(np.abs(audio).max())) * 0.9
        encoder = lameenc.Encoder()
        encoder.set_bit_rate(32)
        encoder.set_in_sample_rate(rate)
        encoder.set_channels(1)
        encoder.set_quality(2)
        pcm = (audio * 32767).astype(np.int16).tobytes()
        return bytes(encoder.encode(pcm) + encoder.flush())


def cache_dir() -> Path:
    path = Path(settings.VOICE_CACHE_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_key(text: str, language: Language) -> str:
    return hashlib.sha256(f"{TTS_MODELS[language]}|{language}|{text}".encode()).hexdigest()


def cached_audio(text: str, language: Language) -> Path | None:
    path = cache_dir() / f"{cache_key(text, language)}.mp3"
    return path if path.exists() else None


def audio_file(text: str, language: Language) -> Path:
    """Return the cached MP3 for this text, synthesizing it if needed."""
    existing = cached_audio(text, language)
    if existing:
        return existing
    path = cache_dir() / f"{cache_key(text, language)}.mp3"
    data = voice_engine.synthesize(text, language)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)
    files = sorted(cache_dir().glob("*.mp3"), key=lambda item: item.stat().st_mtime)
    for old in files[:-MAX_CACHE_FILES]:
        old.unlink(missing_ok=True)
    return path


voice_engine = VoiceEngine()
