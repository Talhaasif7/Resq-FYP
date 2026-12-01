"""Read bounded PMD CAP/RSS advisories without treating an area as a point hazard."""
import hashlib
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from xml.etree import ElementTree

from app.models.official_feeds import OfficialRecord, PublicAdvisory

CAP_NAMESPACES = {
    "urn:oasis:names:tc:emergency:cap:1.1",
    "urn:oasis:names:tc:emergency:cap:1.2",
}
PMD_CAP_PREFIX = "https://cap-sources.s3.amazonaws.com/pk-pmd-en/"


def _xml(content: bytes) -> ElementTree.Element:
    if b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
        raise ValueError("XML document types and entities are not accepted")
    try:
        return ElementTree.fromstring(content)
    except ElementTree.ParseError as exc:
        raise ValueError("Malformed CAP XML") from exc


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("CAP timestamp has no timezone")
    return parsed.astimezone(timezone.utc)


def is_pmd_cap_link(url: str) -> bool:
    parsed = urlsplit(url)
    return (
        url.startswith(PMD_CAP_PREFIX)
        and parsed.scheme == "https"
        and parsed.hostname == "cap-sources.s3.amazonaws.com"
        and parsed.port is None
        and not (parsed.username or parsed.password or parsed.query or parsed.fragment)
        and re.fullmatch(r"/pk-pmd-en/[A-Za-z0-9._-]+\.xml", parsed.path) is not None
        and parsed.path != "/pk-pmd-en/rss.xml"
    )


def current_cap_links(content: bytes, now: datetime | None = None) -> list[str]:
    """Return up to 20 recent, same-source CAP documents from the RSS index."""
    now = now or datetime.now(timezone.utc)
    root = _xml(content)
    if root.tag != "rss":
        raise ValueError("Expected an RSS index")
    seen: set[str] = set()
    links: list[str] = []
    for item in root.findall("./channel/item")[:100]:
        link = (item.findtext("link") or "").strip()
        published = (item.findtext("pubDate") or "").strip()
        if not is_pmd_cap_link(link) or link in seen:
            continue
        try:
            issued = parsedate_to_datetime(published)
            if issued.tzinfo is None:
                continue
            issued = issued.astimezone(timezone.utc)
        except (TypeError, ValueError):
            continue
        if not now - timedelta(days=7) <= issued <= now + timedelta(minutes=5):
            continue
        seen.add(link)
        links.append(link)
        if len(links) == 20:
            break
    return links


def parse_cap_advisory(content: bytes, source_url: str, now: datetime | None = None) -> dict | None:
    """Extract a current public CAP advisory for review; never infer point coordinates."""
    if not is_pmd_cap_link(source_url):
        raise ValueError("CAP item leaves the PMD source path")
    now = now or datetime.now(timezone.utc)
    root = _xml(content)
    namespace, separator, name = root.tag[1:].partition("}") if root.tag.startswith("{") else ("", "", root.tag)
    if not separator or namespace not in CAP_NAMESPACES or name != "alert":
        raise ValueError("Expected CAP 1.1 or 1.2 alert")
    def tag(name: str) -> str:
        return f"{{{namespace}}}{name}"

    def field(element: ElementTree.Element, name: str) -> str:
        return (element.findtext(tag(name)) or "").strip()

    if field(root, "status") != "Actual" or field(root, "scope") != "Public":
        return None
    if field(root, "msgType") not in {"Alert", "Update"}:
        return None
    try:
        sent = _utc(field(root, "sent"))
    except ValueError:
        return None
    if not now - timedelta(days=7) <= sent <= now + timedelta(minutes=5):
        return None
    infos = root.findall(tag("info"))
    info = next((entry for entry in infos if field(entry, "language").lower().startswith("en")), infos[0] if infos else None)
    if info is None:
        return None
    try:
        expires = _utc(field(info, "expires"))
    except ValueError:
        return None
    if expires <= now or expires > sent + timedelta(days=7):
        return None
    title = field(info, "headline")[:160] or field(info, "event")[:160]
    description = field(info, "description")[:8000]
    if not title or not description:
        return None
    areas = [field(area, "areaDesc") for area in info.findall(tag("area"))]
    identifier = field(root, "identifier")
    stable_id = identifier[:160] if len(identifier) <= 160 else hashlib.sha256(identifier.encode()).hexdigest()
    return {
        "event_id": stable_id or source_url,
        "title": title,
        "description": description,
        "location": "; ".join(area for area in areas if area)[:500],
        "timestamp": sent.isoformat(),
        "expires_at": expires.isoformat(),
        "cap_event": field(info, "event")[:160],
        "cap_severity": field(info, "severity")[:40],
        "cap_sender": field(root, "sender")[:160],
        "cap_sender_name": field(info, "senderName")[:160],
        "source_url": source_url,
        "confirmed": False,
    }


SOURCE_LABELS = {"pmd-cap": ("PMD", "PMD · Alert Hub"), "ndma-alerts": ("NDMA", "NDMA · ndma.gov.pk"),
                 "ndma-advisories": ("NDMA", "NDMA · advisory document"), "pdma-sindh": ("PDMA", "PDMA Sindh"),
                 "pdma-punjab": ("PDMA", "PDMA Punjab"), "pdma-kp": ("PDMA", "PDMA Khyber Pakhtunkhwa")}


def public_cap_advisory(record: OfficialRecord, now: datetime | None = None) -> PublicAdvisory | None:
    """Expose only a safe, current advisory projection (PMD CAP or scraped NDMA/PDMA) from the private inbox."""
    from app.services.agency_scrapers import allowed_source_link
    if (record.source_id not in SOURCE_LABELS or record.is_mock or record.is_simulation
            or record.status != "PENDING_ADMIN_REVIEW"):
        return None
    raw = record.raw
    url = raw.get("source_url")
    link_ok = is_pmd_cap_link(url) if record.source_id == "pmd-cap" else allowed_source_link(record.source_id, url)
    if not isinstance(url, str) or not link_ok or raw.get("confirmed") is not False:
        return None
    try:
        sent = _utc(raw["timestamp"])
        expires = _utc(raw["expires_at"])
    except (KeyError, TypeError, ValueError):
        return None
    now = now or datetime.now(timezone.utc)
    if not now - timedelta(days=7) <= sent <= now + timedelta(minutes=5) or expires <= now:
        return None
    title = raw.get("title")
    description = raw.get("description")
    area = raw.get("location")
    if not isinstance(title, str) or not title.strip() or not isinstance(description, str) or not description.strip():
        return None
    agency, label = SOURCE_LABELS[record.source_id]

    def text(key: str, limit: int) -> str | None:
        value = raw.get(key)
        return value[:limit] if isinstance(value, str) and value.strip() else None
    return PublicAdvisory(
        id=record.id, agency=agency, source_label=label, title=title[:160], description=description[:1200],
        area=area[:500] if isinstance(area, str) and area.strip() else "Area not specified",
        issued_at=sent, expires_at=expires, source_url=url,
        hazard=text("hazard", 60), agency_severity=text("agency_severity", 40),
        impact=text("impact", 800), advice=text("advice", 800), document=raw.get("document") is True,
    )
