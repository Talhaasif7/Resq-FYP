"""Public-page readers for NDMA and PDMA advisories (no official API exists).

Each reader turns a public page into bounded advisory dictionaries shaped like
the PMD CAP intake: title, description, area, issue time, a display window and
the source link. Everything enters the private inbox as PENDING_ADMIN_REVIEW and
is shown publicly only as an unreviewed source advisory. Regional warnings are
never converted into point road hazards automatically.

Sources (robots.txt checked 25 November 2026; scraped paths are allowed):
- https://ndma.gov.pk/alerts: the page embeds its alert list as JSON (`var allAlerts`).
- https://ndma.gov.pk/advisories: a list of dated advisory PDFs.
- https://pdma.gos.pk/ (PDMA Sindh): yearly "Alerts & Advisories" pages with tables.
- https://pdma.punjab.gov.pk/ (PDMA Punjab): weather, flood, heatwave, drought and snow advisory lists
  (dated PDF cards). Checked 1 December 2026; its robots.txt returns 403, so polling stays at one
  request per list every 15 minutes.
- https://rms.pdma.gov.pk/KPWeatherAdvisory.aspx (PDMA Khyber Pakhtunkhwa): the latest dated weather
  advisory PDF. No robots.txt (404). PDMA Balochistan publishes no advisory list (checked 1 Dec 2026).
"""
import html
import json
import re
from datetime import datetime, time, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

PKT = timezone(timedelta(hours=5))
# Only items issued this recently are ingested; older ones are archive pages.
RECENT_DAYS = 7
MAX_ITEMS = 30

NDMA_HOSTS = frozenset({"ndma.gov.pk", "www.ndma.gov.pk", "alert.ndma.gov.pk"})
SINDH_HOSTS = frozenset({"pdma.gos.pk", "www.pdma.gos.pk"})
PUNJAB_HOSTS = frozenset({"pdma.punjab.gov.pk"})
KP_HOSTS = frozenset({"rms.pdma.gov.pk"})
SOURCE_HOSTS = {"ndma-alerts": NDMA_HOSTS, "ndma-advisories": NDMA_HOSTS, "pdma-sindh": SINDH_HOSTS,
                "pdma-punjab": PUNJAB_HOSTS, "pdma-kp": KP_HOSTS}

# NDMA's own priority scale (rendered on its page as Extreme/Severe/Moderate/Minor).
NDMA_PRIORITY = {"1": ("Extreme", "critical"), "2": ("Severe", "high"), "3": ("Moderate", "moderate"),
                 "4": ("Minor", "moderate")}
# NDMA hazard names → ResQ categories (others stay uncategorised for the admin).
NDMA_CATEGORY = {"rain": "floods", "flood": "floods", "flash flood": "floods", "urban flooding": "floods",
                 "glof": "floods", "thunderstorm": "floods", "earthquake": "earthquakes", "landslide": "landslide",
                 "smog": "smog", "heatwave": "heatwave", "heat wave": "heatwave", "fire": "fire",
                 "forest fire": "fire"}
# How long a scraped advisory stays on the public panel after its issue date.
DISPLAY_DAYS = {"ndma-alerts": 3, "ndma-advisories": 5, "pdma-sindh": 3, "pdma-punjab": 3, "pdma-kp": 3}


def clean(value: object, limit: int) -> str:
    text = html.unescape(str(value or ""))
    return " ".join(re.sub(r"<[^>]+>", " ", text).split())[:limit]


def safe_url(url: str, hosts: frozenset[str]) -> str | None:
    """HTTPS link on an allowed agency host, with spaces/ampersands percent-encoded."""
    parts = urlsplit(html.unescape(url.strip()))
    if parts.scheme != "https" or (parts.hostname or "").lower() not in hosts or parts.username or parts.password:
        return None
    if parts.port not in (None, 443):
        return None
    path = quote(re.sub(r"/{2,}", "/", parts.path), safe="/%-._~()")
    return urlunsplit(("https", parts.hostname.lower(), path, "", ""))[:2048]


def issue_window(day: datetime, source_id: str) -> tuple[datetime, datetime]:
    """Agencies publish dates without times: treat 09:00 PKT as the issue time."""
    issued = datetime.combine(day.date(), time(9, 0), PKT)
    expires = datetime.combine(day.date() + timedelta(days=DISPLAY_DAYS[source_id]), time(23, 59), PKT)
    return issued.astimezone(timezone.utc), expires.astimezone(timezone.utc)


def recent(day: datetime, now: datetime) -> bool:
    today = now.astimezone(PKT).date()
    return today - timedelta(days=RECENT_DAYS) <= day.date() <= today + timedelta(days=1)


def parse_day(value: str, formats: tuple[str, ...]) -> datetime | None:
    value = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", " ".join(value.replace(",", " ").split()))
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def _area_from_title(title: str) -> str:
    # "Rainfall Alert KPK", "Flood Alert – Khyber Pakhtunkhwa (KPK), ..." → region part.
    match = re.search(r"\b(?:alert|advisory|warning|update)\b\s*[-–—:]?\s*(.+)$", title, re.IGNORECASE)
    return match.group(1).strip(" -–—:") if match else ""


# ---------------------------------------------------------------- NDMA alerts

_ALL_ALERTS = re.compile(r"var\s+allAlerts\s*=\s*(\[.*?\])\s*;\s*\n", re.S)


def parse_ndma_alerts(content: bytes, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    match = _ALL_ALERTS.search(content.decode("utf-8", errors="replace"))
    if not match:
        raise ValueError("NDMA alerts page no longer embeds the alert list")
    alerts = json.loads(match.group(1))
    if not isinstance(alerts, list):
        raise ValueError("NDMA alert list is not an array")
    items: list[dict] = []
    texts: set[tuple[str, str]] = set()
    for alert in alerts[:500]:
        if not isinstance(alert, dict) or alert.get("status") not in (1, "1"):
            continue
        dates = [parse_day(str(alert.get(key) or ""), ("%d-%m-%y",)) for key in ("created_at", "updated_at")]
        days = [day for day in dates if day]
        if not days:
            continue
        day = max(days)
        if not recent(day, now):
            continue
        title = clean(alert.get("title"), 160)
        description = clean(alert.get("description"), 4000)
        if len(title) < 5 or len(description) < 20 or (title, description) in texts:
            continue  # NDMA sometimes republishes an identical alert under a new id
        texts.add((title, description))
        hazard = clean(alert.get("name"), 60)
        level, severity = NDMA_PRIORITY.get(str(alert.get("priority")), ("Alert", "moderate"))
        issued, expires = issue_window(day, "ndma-alerts")
        item = {
            "event_id": f"ndma-alert-{int(alert['id'])}" if str(alert.get("id", "")).isdigit() else None,
            "title": title,
            "description": description,
            "location": _area_from_title(title) or "Pakistan (see advisory text)",
            "timestamp": issued.isoformat(),
            "expires_at": expires.isoformat(),
            "hazard": hazard,
            "agency_severity": level,
            "severity": severity,
            "impact": clean(alert.get("impact"), 2000),
            "advice": clean(alert.get("action"), 2000),
            "reference": clean(alert.get("dew_ref"), 120),
            "source_url": "https://ndma.gov.pk/alerts",
            "confirmed": False,
        }
        category = NDMA_CATEGORY.get(hazard.lower())
        if category:
            item["category"] = category
        try:
            # A representative point for the region, kept for admins; never a road hazard by itself.
            latitude, longitude = float(alert.get("latitude")), float(alert.get("longitude"))
            if 23 <= latitude <= 37.5 and 60 <= longitude <= 78:
                item["latitude"], item["longitude"] = round(latitude, 6), round(longitude, 6)
        except (TypeError, ValueError):
            pass
        if item["event_id"] is None:
            del item["event_id"]
        items.append(item)
        if len(items) == MAX_ITEMS:
            break
    return items


# ------------------------------------------------------------ NDMA advisories

class _Blocks(HTMLParser):
    """Collects (text, href) pairs in document order for list-style pages."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tokens: list[tuple[str, str]] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "svg"):
            self._skip += 1
        elif tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.tokens.append(("href", href))

    def handle_endtag(self, tag):
        if tag in ("script", "style", "svg") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        text = " ".join(data.split())
        if text and not self._skip:
            self.tokens.append(("text", text))


_ADVISORY_TITLE = re.compile(r"\b(advisory|alert|warning|watch|outlook|update|forecast)\b", re.IGNORECASE)


def parse_ndma_advisories(content: bytes, now: datetime | None = None) -> list[dict]:
    """Each advisory card is a link to its PDF wrapping a title and a "dd Mon yyyy" date."""
    now = now or datetime.now(timezone.utc)
    parser = _Blocks()
    parser.feed(content.decode("utf-8", errors="replace"))
    items: list[dict] = []
    seen: set[str] = set()
    url, title, day = None, "", None
    for kind, value in parser.tokens:
        if kind == "href":
            candidate = safe_url(value, NDMA_HOSTS)
            if candidate and candidate.lower().endswith(".pdf") and "/storage/advisories/" in candidate:
                url, title, day = candidate, "", None
            continue
        if url is None:
            continue
        parsed = parse_day(value, ("%d %b %Y", "%d %B %Y"))
        if parsed:
            day = parsed
        elif not title and _ADVISORY_TITLE.search(value) and len(value) >= 8:
            title = value[:160]
        if not (title and day):
            continue
        if url not in seen and recent(day, now):
            seen.add(url)
            issued, expires = issue_window(day, "ndma-advisories")
            items.append({
                "event_id": "ndma-advisory-" + url.rsplit("/", 1)[-1][:-4][:100],
                "title": title,
                "description": f"{title}. Official NDMA advisory document (PDF) issued "
                               f"{day.strftime('%d %B %Y')}. Open the source document for affected areas and guidance.",
                "location": "Pakistan (see advisory document)",
                "timestamp": issued.isoformat(),
                "expires_at": expires.isoformat(),
                "document": True,
                "source_url": url,
                "confirmed": False,
            })
        url, title, day = None, "", None
        if len(items) == MAX_ITEMS:
            break
    return items


# ---------------------------------------------------------------- PDMA Sindh

# e.g. /monsoon-2026-alerts-advisories/, /heatwave-alert-2026/, /rains-2026-alerts-advisories/
_SINDH_INDEX = re.compile(r"^/(?=[a-z0-9-]*(?:alert|advisor))[a-z0-9-]*?(20\d{2})[a-z0-9-]*/?$")


def sindh_alert_pages(content: bytes, now: datetime | None = None) -> list[str]:
    """Current-year "Alerts & Advisories" pages linked from the PDMA Sindh homepage."""
    now = now or datetime.now(timezone.utc)
    years = {now.astimezone(PKT).year}
    if now.astimezone(PKT).month == 1:
        years.add(now.astimezone(PKT).year - 1)
    pages: list[str] = []
    for href in re.findall(r'href="([^"]+)"', content.decode("utf-8", errors="replace")):
        url = safe_url(urljoin("https://pdma.gos.pk/", html.unescape(href)), SINDH_HOSTS)
        if not url:
            continue
        match = _SINDH_INDEX.match(urlsplit(url).path)
        if match and int(match.group(1)) in years and url.rstrip("/") + "/" not in pages:
            pages.append(url.rstrip("/") + "/")
    return pages[:6]


class _TableRows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[list[str], list[str]]] = []
        self._cells: list[str] | None = None
        self._links: list[str] = []
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._cells, self._links = [], []
        elif tag in ("td", "th") and self._cells is not None:
            self._cell = []
        elif tag == "a" and self._cells is not None:
            href = dict(attrs).get("href")
            if href:
                self._links.append(href)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._cells is not None:
            self._cells.append(" ".join(" ".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._cells is not None:
            self.rows.append((self._cells, self._links))
            self._cells = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def parse_sindh_page(content: bytes, page_url: str, now: datetime | None = None) -> list[dict]:
    """TablePress rows: title | dd-mm-yyyy | month | year | Download (PDF)."""
    now = now or datetime.now(timezone.utc)
    parser = _TableRows()
    parser.feed(content.decode("utf-8", errors="replace"))
    items: list[dict] = []
    seen: set[str] = set()
    for cells, links in parser.rows:
        if len(cells) < 2 or not links:
            continue
        day = parse_day(cells[1], ("%d-%m-%Y", "%d/%m/%Y", "%d %B %Y", "%d %b %Y"))
        url = safe_url(urljoin(page_url, links[0]), SINDH_HOSTS)
        title = clean(cells[0], 120)
        if not (day and url and url.lower().endswith(".pdf") and len(title) >= 4) or url in seen:
            continue
        if not recent(day, now):
            continue
        seen.add(url)
        issued, expires = issue_window(day, "pdma-sindh")
        label = f"PDMA Sindh {title} – {day.strftime('%d %B %Y')}"
        items.append({
            "event_id": "pdma-sindh-" + re.sub(r"[^a-z0-9]+", "-", urlsplit(url).path.lower()).strip("-")[-140:],
            "title": label[:160],
            "description": f"{label}. Official PDMA Sindh document (PDF). Open the source document for affected "
                           "districts and guidance.",
            "location": "Sindh",
            "timestamp": issued.isoformat(),
            "expires_at": expires.isoformat(),
            "document": True,
            "source_url": url,
            "confirmed": False,
        })
        if len(items) == MAX_ITEMS:
            break
    return items


# ---------------------------------------------------------------- PDMA Punjab

# The first list is the configured source page; the poller fetches the others after it.
PUNJAB_PAGES = (
    "https://pdma.punjab.gov.pk/weather-advisory",
    "https://pdma.punjab.gov.pk/flood-advisory",
    "https://pdma.punjab.gov.pk/heatwave-advisory",
    "https://pdma.punjab.gov.pk/drought-advisories",
    "https://pdma.punjab.gov.pk/snow-advisory",
)
_PUNJAB_CARD = re.compile(r"<a\s[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", re.S | re.IGNORECASE)
_PUNJAB_DATE = re.compile(r"<time[^>]*datetime=\"(\d{4}-\d{2}-\d{2})T")
_PUNJAB_TITLE = re.compile(r"class=\"news-title-wrap\"[^>]*>(.*?)</div>", re.S)
# Title words → ResQ categories; anything else is left for the reviewing administrator.
_TITLE_CATEGORY = (("flood", "floods"), ("heatwave", "heatwave"), ("heat wave", "heatwave"), ("smog", "smog"),
                   ("earthquake", "earthquakes"), ("landslide", "landslide"))


def _category(title: str) -> str | None:
    lowered = title.lower()
    return next((category for word, category in _TITLE_CATEGORY if word in lowered), None)


def _document_item(source_id: str, agency: str, area: str, title: str, day: datetime, url: str) -> dict:
    issued, expires = issue_window(day, source_id)
    label = f"{agency} {title} – {day.strftime('%d %B %Y')}"
    item = {
        # The date is part of the id: PDMA Punjab reuses file names such as Weather_Advisory.pdf.
        "event_id": f"{source_id}-{day.strftime('%Y%m%d')}-"
                    + re.sub(r"[^a-z0-9]+", "-", urlsplit(url).path.lower()).strip("-")[-120:],
        "title": label[:160],
        "description": f"{label}. Official {agency} document (PDF). Open the source document for affected "
                       "districts and guidance.",
        "location": area,
        "timestamp": issued.isoformat(),
        "expires_at": expires.isoformat(),
        "document": True,
        "source_url": url,
        "confirmed": False,
    }
    category = _category(title)
    if category:
        item["category"] = category
    return item


def parse_punjab_page(content: bytes, page_url: str, now: datetime | None = None) -> list[dict]:
    """Drupal advisory list: each card links a PDF and carries <time datetime> and a title."""
    now = now or datetime.now(timezone.utc)
    text = content.decode("utf-8", errors="replace")
    if 'class="view-content' not in text:
        if 'class="view-empty' in text:
            return []
        raise ValueError("PDMA Punjab advisory list is missing; the page may have changed")
    items: list[dict] = []
    seen: set[str] = set()
    for href, card in _PUNJAB_CARD.findall(text):
        url = safe_url(urljoin(page_url, href), PUNJAB_HOSTS)
        date, title = _PUNJAB_DATE.search(card), _PUNJAB_TITLE.search(card)
        if not (url and url.lower().endswith(".pdf") and date and title) or url in seen:
            continue
        day = parse_day(date.group(1), ("%Y-%m-%d",))
        name = clean(title.group(1).replace("_", " "), 120)
        if not day or len(name) < 4 or not recent(day, now):
            continue
        seen.add(url)
        items.append(_document_item("pdma-punjab", "PDMA Punjab", "Punjab", name, day, url))
        if len(items) == MAX_ITEMS:
            break
    return items


# ------------------------------------------------------------ PDMA Khyber Pakhtunkhwa

_KP_HEAD = re.compile(r'id="ContentPlaceHolder1_lblHead"[^>]*>(.*?)</span>', re.S)
_KP_DATED = re.compile(r"Dated:\s*(\d{1,2}/\d{1,2}/\d{4})")
_KP_PDF = re.compile(r'<iframe[^>]*src="([^"]+\.pdf)"', re.IGNORECASE)


def parse_kp_weather(content: bytes, page_url: str, now: datetime | None = None) -> list[dict]:
    """The KP PEOC page shows only the latest advisory: "… Dated: dd/mm/yyyy" and the PDF in an iframe."""
    now = now or datetime.now(timezone.utc)
    text = content.decode("utf-8", errors="replace")
    head = _KP_HEAD.search(text)
    if not head:
        raise ValueError("PDMA KP advisory heading is missing; the page may have changed")
    dated, pdf = _KP_DATED.search(head.group(1)), _KP_PDF.search(text)
    if not (dated and pdf):
        return []
    day = parse_day(dated.group(1), ("%d/%m/%Y",))
    url = safe_url(urljoin(page_url, html.unescape(pdf.group(1))), KP_HOSTS)
    if not (day and url) or not recent(day, now):
        return []
    return [_document_item("pdma-kp", "PDMA Khyber Pakhtunkhwa", "Khyber Pakhtunkhwa", "Weather Advisory", day, url)]


def allowed_source_link(source_id: str, url: object) -> bool:
    hosts = SOURCE_HOSTS.get(source_id)
    return bool(hosts and isinstance(url, str) and safe_url(url, hosts) == url)
