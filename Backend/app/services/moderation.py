"""Content moderation for Q&A and chat (FR-16, FR-17).

Layer 1 (always on) is a multilingual rule set covering English, Roman Urdu and
Urdu script: abuse, threats, public identity numbers and donation fraud.
Layer 2 runs only when ENABLE_ML_MODELS has loaded the multilingual zero-shot
classifier: it rejects new questions that are clearly spam, abusive or
unrelated to safety. Both layers explain the reason to the poster; neither
replaces human flagging by verified volunteers.
"""
import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from app.services.text_normalize import normalize

logger = logging.getLogger(__name__)
Kind = Literal["question", "answer", "chat"]

# Strong abuse only; words with innocent meanings (e.g. "dog") are excluded.
_ABUSE = {
    "fuck", "fucking", "fck", "fcking", "fuk", "fuking", "motherfucker", "shit", "bitch", "bastard", "asshole", "slut", "whore", "cunt", "dickhead",
    "harami", "haramzada", "haramzadi", "haraamzada", "kamina", "kameena", "kamini", "beghairat", "be-ghairat",
    "kanjar", "kanjri", "chutiya", "chutia", "gandu", "randi", "behenchod", "bhenchod", "benchod", "madarchod",
    "maderchod", "bc", "mc", "ullu ka patha", "ullu ka pattha",
    "حرامی", "حرامزادہ", "حرام زادہ", "کمینہ", "کمینی", "بے غیرت", "بےغیرت", "کنجر", "چوتیا", "گانڈو", "رنڈی",
}
_THREATS = re.compile(
    r"\b(?:i(?:'ll| will| am going to) (?:kill|shoot|hurt)|kill (?:him|her|them|you)|jaan se maar|maar (?:do|dalo|dunga|doonga|dalunga)"
    r"|qatl kar)\b|جان سے مار|قتل کر دو|مار ڈالو", re.IGNORECASE)
_LINK = re.compile(r"(?:https?://|www\.)", re.IGNORECASE)
_REPEATED = re.compile(r"(.)\1{9,}")
# Pakistani CNIC: 13 digits, optionally 5-7-1 with dashes.
_CNIC = re.compile(r"(?<!\d)\d{5}-?\d{7}-?\d(?!\d)")
_PHONE = re.compile(r"(?:\+92|0092|0)3\d{2}[\s-]?\d{7}(?!\d)")
_PAYMENT = re.compile(r"jazz\s?cash|easy\s?paisa|send money|paise bhej|paisay bhej|donat|bank account|account number|"
                      r"چندہ|عطیہ|پیسے بھیج|اکاؤنٹ نمبر", re.IGNORECASE)
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "@": "a", "$": "s", "!": "i", "*": ""})

ML_LABELS = ["emergency or safety question", "spam or advertisement", "abusive or hateful message",
             "political argument", "unrelated topic"]
ML_REJECT_CONFIDENCE = 0.6


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str = ""
    category: str = ""


def _abusive(text: str) -> bool:
    plain = normalize(text)
    variants = {plain, plain.translate(_LEET)}
    for variant in variants:
        words = re.findall(r"[a-z]+|[ء-غف-يٱ-ۓ]+", variant)
        joined = " ".join(words)
        if any(word in _ABUSE for word in words) or any(" " in term and term in joined for term in _ABUSE):
            return True
        # Letter-spaced evasion such as "f u c k".
        if any(term in "".join(words) for term in ("motherfucker", "behenchod", "madarchod", "haramzada")):
            return True
    return False


def rule_check(text: str) -> Verdict:
    clean = unicodedata.normalize("NFKC", text)
    if _abusive(clean):
        return Verdict(False, "Abusive language is not allowed.", "abuse")
    if _THREATS.search(clean):
        return Verdict(False, "Threats of violence are not allowed. If someone is in danger, call 15 or 1122.", "threat")
    if _CNIC.search(clean):
        return Verdict(False, "Do not post national identity (CNIC) numbers publicly.", "personal_data")
    if _PAYMENT.search(clean) and _PHONE.search(clean):
        return Verdict(False, "Payment or donation requests with phone numbers are blocked to prevent relief fraud. "
                              "Ask a ResQ administrator to share verified relief channels.", "fraud")
    if _LINK.search(clean):
        return Verdict(False, "Links are not allowed. Describe the information in your own words.", "link")
    if _REPEATED.search(clean.casefold()):
        return Verdict(False, "Repeated characters are not allowed.", "spam")
    words = re.findall(r"\w+", clean.casefold())
    if len(words) >= 12 and len(set(words)) <= 2:
        return Verdict(False, "Repeated messages are not allowed.", "spam")
    return Verdict(True)


def model_check(text: str) -> Verdict:
    """Zero-shot relevance/safety check; allows the post if the model is unavailable."""
    from app.services.verification import verification_engine
    classifier = verification_engine.classifier if verification_engine.models_loaded else None
    if classifier is None:
        return Verdict(True)
    try:
        output = classifier(text[:1000], ML_LABELS, multi_label=False)
    except Exception:
        logger.warning("Moderation model unavailable; rule checks only")
        return Verdict(True)
    label, confidence = output["labels"][0], output["scores"][0]
    if label != ML_LABELS[0] and confidence >= ML_REJECT_CONFIDENCE:
        return Verdict(False, "Your question was not published due to content policy: it does not appear to be an "
                              "emergency or safety question.", f"ml:{label}")
    return Verdict(True)


def moderate(text: str, kind: Kind) -> Verdict:
    verdict = rule_check(text)
    if verdict.allowed and kind == "question":
        verdict = model_check(text)
    return verdict
