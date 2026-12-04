"""Text from careers sites: HTML to plain text, and the dates each site writes. PURE.

Everything here is untrusted text from the internet. It is stored and shown as plain
text only (never rendered as HTML); links must be http(s).
"""

import html
import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

MAX_DESCRIPTION_CHARS = 30_000

_BLOCK = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "table"}
_SKIP = {"script", "style", "head", "title"}


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP:
            self._skip += 1
        elif tag == "li":
            self.parts.append("\n• ")
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(value: str | None, limit: int = MAX_DESCRIPTION_CHARS) -> str:
    """Readable plain text: paragraphs and list items kept as lines, at most one blank
    line in a row, spaces collapsed. Entity-escaped HTML (Greenhouse) is unescaped first."""
    if not value:
        return ""
    raw = value
    if "&lt;" in raw and "<" not in raw:
        raw = html.unescape(raw)
    parser = _TextParser()
    parser.feed(raw)
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).split("\n")]
    out: list[str] = []
    for line in lines:
        # Some sites leave a script's placeholder in an empty list item ("undefined").
        if line in ("• undefined", "• null"):
            continue
        if line in ("", "•"):
            if out and out[-1] != "":
                out.append("")
        else:
            out.append(line)
    return "\n".join(out).strip()[:limit]


def plain(value: str | None, limit: int = 300) -> str:
    """One line of plain text (titles, locations, departments)."""
    return " ".join(html.unescape(value or "").split())[:limit]


def clean_location(value: str | None) -> str:
    """ "Hyderabad, , India" -> "Hyderabad, India" (sites leave empty parts)."""
    return ", ".join(part.strip() for part in (value or "").split(",") if part.strip())


def http_url(value: str | None) -> str | None:
    value = (value or "").strip()
    return value if value.startswith(("https://", "http://")) else None


# ------------------------------------------------------------------ dates


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def parse_epoch_ms(value: object) -> datetime | None:
    if not isinstance(value, int | float) or value <= 0:
        return None
    return datetime.fromtimestamp(value / 1000, tz=UTC)


def parse_rfc822(value: str | None) -> datetime | None:
    """RSS pubDate. SuccessFactors writes single-digit hours ("2:01:00 GMT"), which is fine."""
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def parse_long_date(value: str | None) -> datetime | None:
    """amazon.jobs: "November 25, 2026"."""
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%B %d, %Y").replace(tzinfo=UTC)
    except ValueError:
        return None


_POSTED_DAYS = re.compile(r"(\d+)\+?\s+days?\s+ago", re.I)


def parse_workday_posted(value: str | None, now: datetime) -> datetime | None:
    """Workday lists say "Posted Today", "Posted Yesterday", "Posted 3 Days Ago" and
    "Posted 30+ Days Ago". The day is exact; the time is not given (start of that day)."""
    text = (value or "").lower()
    today = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if "today" in text:
        return today
    if "yesterday" in text:
        return today - timedelta(days=1)
    match = _POSTED_DAYS.search(text)
    if match:
        days = int(match.group(1))
        return today - timedelta(days=days + (1 if "+" in text else 0))
    return None


def parse_closing(value: str | None) -> datetime | None:
    """A closing date. A bare day ("2026-12-03", Workday) means applications are open
    all of that day, so it becomes the end of it; a full timestamp is kept as is."""
    if not value:
        return None
    value = value.strip()
    if len(value) == 10:  # YYYY-MM-DD
        day = parse_iso(value)
        return day + timedelta(days=1, microseconds=-1) if day else None
    return parse_iso(value)


def parse_successfactors_date(value: str | None) -> datetime | None:
    """SuccessFactors job-page metadata: "Mon Nov 30 18:30:00 UTC 2026"."""
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%a %b %d %H:%M:%S %Z %Y").replace(tzinfo=UTC)
    except ValueError:
        return None


def slug(name: str) -> str:
    """A key from a name: "Tata Steel Ltd." -> "tata-steel-ltd"."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:64] or "company"
