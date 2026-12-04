"""Small shared helpers: time, weeks, tracked links, output."""

from __future__ import annotations

import json
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .config import OUT_DIR, business


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None = None) -> str:
    return (dt or now()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)):
        dt = datetime.fromtimestamp(value / 1000 if value > 1e11 else value, timezone.utc)
    else:
        text = str(value).strip()
        if text.isdigit():
            return parse_iso(int(text))
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def tz():
    try:
        return ZoneInfo(business().get("timezone") or "UTC")
    except Exception:
        return timezone.utc


def local_now() -> datetime:
    return now().astimezone(tz())


def week_label(dt: datetime | None = None) -> str:
    year, week, _ = (dt or local_now()).isocalendar()
    return f"{year}-W{week:02d}"


def next_week_label() -> str:
    return week_label(local_now() + timedelta(days=7))


def with_params(url: str, **params) -> str:
    parts = urllib.parse.urlsplit(url)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k not in params]
    query += [(k, str(v)) for k, v in params.items() if v not in (None, "")]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def tracked_link(base: str, code: str, channel: str, medium: str = "social", campaign: str | None = None) -> str:
    """The booking/offer URL tagged so a booked call or sale can be traced to one post."""
    if not base:
        return ""
    parts = urllib.parse.urlsplit(base)
    if parts.netloc == "play.google.com" and parts.path.startswith("/store/apps/details"):
        # Play only reads UTMs from inside referrer=, so tag the link the way Play Console counts it.
        package = dict(urllib.parse.parse_qsl(parts.query)).get("id", "")
        from .apps import play_link
        return play_link(package, channel, medium, campaign, code)
    return with_params(base, utm_source=channel, utm_medium=medium,
                       utm_campaign=campaign or week_label(), utm_content=code)


def payment_link(base: str, code: str) -> str:
    """Stripe Payment Links carry client_reference_id through to the Checkout Session."""
    return with_params(base, client_reference_id=code) if base else ""


def utm_from_text(text: str | None) -> dict:
    """Pull utm_* params out of a URL or any text that contains one."""
    found = {}
    for key, val in re.findall(r"(utm_[a-z]+)=([A-Za-z0-9_.\-%]+)", text or ""):
        found.setdefault(key, urllib.parse.unquote(val))
    return found


QUESTION_RE = re.compile(
    r"\?|^\s*(how|what|why|can|could|does|do|is|are|should|where|when|which|who|any ?one|would|will)\b", re.I)


def is_question(text: str) -> bool:
    return bool(text and QUESTION_RE.search(text))


def out_dir(*parts: str):
    path = OUT_DIR.joinpath(*parts)
    path.mkdir(parents=True, exist_ok=True)
    return path


def emit(obj) -> None:
    print(json.dumps(obj, indent=2, default=str, ensure_ascii=False))


def money(cents: int | float | None, currency: str = "usd") -> str:
    value = (cents or 0) / 100
    symbol = {"usd": "$", "aud": "A$", "eur": "€", "gbp": "£", "jpy": "¥"}.get((currency or "usd").lower(), "$")
    return f"{symbol}{value:,.0f}"
