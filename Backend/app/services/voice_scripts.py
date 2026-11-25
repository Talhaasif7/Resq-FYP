"""What each alert says aloud, in English and Urdu (title, place, severity, full description, advice)."""
from typing import Callable

from app.models.official_feeds import PublicAdvisory
from app.models.reports import Crisis
from app.services.voice import has_urdu

SEVERITY = {"moderate": ("Moderate", "درمیانہ خطرہ"), "high": ("High", "زیادہ خطرہ"),
            "critical": ("Critical", "انتہائی سنگین خطرہ")}
Translate = Callable[[str], str]


def _urdu(original_ur: str | None, english: str, translate: Translate | None) -> str:
    """Prefer text written in Urdu; otherwise machine-translate the English if the model is ready."""
    if has_urdu(original_ur):
        return original_ur or ""
    if translate and english.strip():
        return translate(english)
    return ""


def incident_script(crisis: Crisis, translate: Translate | None) -> dict[str, str]:
    if crisis.source == "demo":
        prefix = ("ResQ exercise, not a real emergency.", "ریسکیو مشق، یہ حقیقی ہنگامی صورتحال نہیں۔")
    elif crisis.source == "official":
        prefix = ("Official alert.", "سرکاری الرٹ۔")
    else:
        prefix = ("Volunteer verified alert.", "رضاکار سے تصدیق شدہ الرٹ۔")
    severity_en, severity_ur = SEVERITY.get(crisis.severity, ("", ""))
    title_en = crisis.title.removeprefix("Simulation: ")
    english = " ".join(part for part in (
        prefix[0], f"{title_en}.", f"Location: {crisis.location}.", f"Severity: {severity_en}.",
        crisis.description.strip()) if part)
    urdu_parts = [prefix[1]]
    title_ur = _urdu(crisis.titleUr.removeprefix("مشق: "), title_en, translate)
    location_ur = _urdu(crisis.locationUr, crisis.location, translate)
    description_ur = _urdu(getattr(crisis, "descriptionUr", ""), crisis.description, translate)
    if title_ur:
        urdu_parts.append(f"{title_ur}۔")
    if location_ur:
        urdu_parts.append(f"مقام: {location_ur}۔")
    urdu_parts.append(f"خطرے کی سطح: {severity_ur}۔")
    if description_ur:
        urdu_parts.append(description_ur)
    return {"en": english, "ur": " ".join(urdu_parts)}


def advisory_script(advisory: PublicAdvisory, translate: Translate | None) -> dict[str, str]:
    agency_ur = {"NDMA": "این ڈی ایم اے", "PDMA": "پی ڈی ایم اے", "PMD": "محکمہ موسمیات"}[advisory.agency]
    english_parts = [f"{advisory.agency} advisory, awaiting local review.", f"{advisory.title}.",
                     f"Area: {advisory.area}."]
    if advisory.agency_severity:
        english_parts.append(f"Level: {advisory.agency_severity}.")
    english_parts.append(advisory.description)
    if advisory.advice:
        english_parts.append(f"Advice: {advisory.advice}")
    urdu_parts = [f"{agency_ur} کی ہدایت، مقامی جائزے کی منتظر۔"]
    for english in (advisory.title, advisory.area, advisory.description, advisory.advice or ""):
        text = _urdu(None, english, translate)
        if text:
            urdu_parts.append(text if text.endswith(("۔", "؟", ".")) else f"{text}۔")
    return {"en": " ".join(english_parts), "ur": " ".join(urdu_parts)}
