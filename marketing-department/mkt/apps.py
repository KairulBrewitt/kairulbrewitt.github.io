"""The products being marketed: claim files, Play links that carry attribution, a claims lint,
and the Play Console install import.

Each app has a file in config/apps/<id>.json with its store id, claims (what may be said, and
whether it is free or paid), the never-say list and house style. Writers, the claims checker and
the creative agents all read the same file, so a fact is fixed once.
"""

from __future__ import annotations

import csv
import io
import json
import re
import urllib.parse
from pathlib import Path

from . import store
from .config import CONFIG_DIR
from .util import iso, parse_iso, week_label

APPS_DIR = CONFIG_DIR / "apps"
PLAY_BASE = "https://play.google.com/store/apps/details"

_DASHES = re.compile("[–—]")
_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿\U0001F1E6-\U0001F1FF]")
_NEGATION = re.compile(r"\b(no|not|never|without|zero|none)\b[^.!?\n]{0,25}$", re.I)


def load_all(directory: Path | None = None) -> dict[str, dict]:
    d = directory or APPS_DIR
    out = {}
    for path in sorted(d.glob("*.json")):
        data = json.loads(path.read_text())
        out[data.get("id") or path.stem] = data
    return out


def get(app_id: str, directory: Path | None = None) -> dict:
    apps = load_all(directory)
    key = (app_id or "").lower()
    if key not in apps:
        raise ValueError(f"unknown app {app_id!r}; known: {', '.join(apps) or 'none (add config/apps/<id>.json)'}")
    return apps[key]


# --- links ----------------------------------------------------------------------------

def play_link(package: str, source: str, medium: str = "social", campaign: str | None = None,
              content: str | None = None) -> str:
    """A Play Store link whose UTM tags survive to Play Console.

    Play ignores utm_* as ordinary query params. They have to sit, URL-encoded, inside
    `referrer=`; then Play Console's acquisition reports count store visits and installs per
    utm_source / utm_campaign, and the referrer reaches the app's install referrer."""
    ref = {"utm_source": source, "utm_medium": medium, "utm_campaign": campaign or week_label()}
    if content:
        ref["utm_content"] = content
    query = urllib.parse.urlencode({"id": package, "referrer": urllib.parse.urlencode(ref)})
    return f"{PLAY_BASE}?{query}"


def link_for(app_id: str, code: str | None, channel: str, medium: str = "social",
             campaign: str | None = None, directory: Path | None = None) -> str:
    app = get(app_id, directory)
    return play_link(app["package"], channel, medium, campaign, code)


def is_play_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(url or "")
    return parts.netloc == "play.google.com" and parts.path.startswith("/store/apps/details")


# --- claims lint ----------------------------------------------------------------------

def lint(text: str, app_id: str | None = None, *, on_screen: bool = False,
         directory: Path | None = None) -> dict:
    """Check copy against the app's never-say list and house style.

    Returns {"ok": bool, "problems": [{"rule", "match", "why"}]}. `on_screen` also bans emoji
    (on-screen text and captions in the house style). Lint catches the known traps; it does not
    prove a claim true, so the claims checker still reads the claims list."""
    apps = load_all(directory)
    targets = [get(app_id, directory)] if app_id else list(apps.values())
    problems = []
    lower = text or ""
    if _DASHES.search(lower):
        problems.append({"rule": "no-dashes", "match": _DASHES.search(lower).group(0),
                         "why": "House style: no em or en dashes. Use a comma, colon or full stop."})
    if on_screen and _EMOJI.search(lower):
        problems.append({"rule": "no-emoji", "match": _EMOJI.search(lower).group(0),
                         "why": "House style: no emoji in on-screen text or captions."})
    seen = set()
    for app in targets:
        for word in (app.get("houseStyle") or {}).get("bannedWords", []):
            m = re.search(rf"\b{re.escape(word)}\b", lower, re.I)
            if m and ("banned", word.lower()) not in seen:
                seen.add(("banned", word.lower()))
                problems.append({"rule": "banned-word", "match": m.group(0), "why": "On the banned word list."})
        for rule in app.get("neverSay", []):
            for m in re.finditer(rule["pattern"], lower, re.I):
                if rule.get("allowNegated") and _NEGATION.search(lower[max(0, m.start() - 40):m.start()]):
                    continue
                key = (app.get("id"), rule["pattern"])
                if key in seen:
                    continue
                seen.add(key)
                problems.append({"rule": f"never-say:{app.get('id')}", "match": m.group(0), "why": rule["why"]})
    return {"ok": not problems, "problems": problems}


def claims(app_id: str, tier: str | None = None, directory: Path | None = None) -> list[dict]:
    app = get(app_id, directory)
    return [c for c in app.get("claims", []) if not tier or c.get("tier") == tier]


# --- Play Console import --------------------------------------------------------------

_HEADER_ALIASES = {
    "date": ("date", "day"),
    "utm_source": ("utm source", "utm_source", "source"),
    "utm_campaign": ("utm campaign", "utm_campaign", "campaign"),
    "utm_content": ("utm content", "utm_content", "content"),
    "installs": ("store listing acquisitions", "acquisitions", "installs", "installers",
                 "new users", "first-time installers", "user acquisitions"),
    "visitors": ("store listing visitors", "visitors"),
}


def _decode(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def _map_headers(headers: list[str]) -> dict[str, int]:
    found = {}
    norm = [h.strip().lower() for h in headers]
    for field, aliases in _HEADER_ALIASES.items():
        for alias in aliases:
            hits = [i for i, h in enumerate(norm) if h == alias or h.startswith(alias + " (")]
            if hits:
                found[field] = hits[0]
                break
    return found


def import_play_csv(raw: bytes, app_id: str, directory: Path | None = None) -> dict:
    """Store installs from a Play Console acquisition export (CSV, UTF-8 or UTF-16).

    Each row becomes one `install` conversion carrying its count in meta. Rows tagged with a
    utm_content that matches a package code are attributed to that package; the rest are kept as
    campaign or channel totals. Re-importing the same file never double counts."""
    get(app_id, directory)
    text = _decode(raw)
    dialect = "excel-tab" if text.split("\n", 1)[0].count("\t") > text.split("\n", 1)[0].count(",") else "excel"
    reader = list(csv.reader(io.StringIO(text), dialect=dialect))
    if not reader:
        return {"imported": 0, "attributed": 0, "skipped_rows": 0, "error": "empty file"}
    cols = _map_headers(reader[0])
    if "installs" not in cols:
        return {"imported": 0, "attributed": 0, "skipped_rows": len(reader) - 1,
                "error": f"no installs column found in headers {reader[0]}"}
    pkgs = {p["code"]: p["id"] for p in store.rows("SELECT id, code FROM packages WHERE code IS NOT NULL")}
    imported = attributed = skipped = 0

    def cell(row, field):
        i = cols.get(field)
        return row[i].strip() if i is not None and i < len(row) else ""

    for row in reader[1:]:
        if not any(c.strip() for c in row):
            continue
        try:
            count = int(float(cell(row, "installs").replace(",", "") or 0))
        except ValueError:
            skipped += 1
            continue
        if count <= 0:
            continue
        date, source, campaign, content = (cell(row, f) for f in ("date", "utm_source", "utm_campaign", "utm_content"))
        ext = f"{app_id}|{date}|{source}|{campaign}|{content}"
        package_id = pkgs.get(content) if content else None
        when = parse_iso(date) if re.match(r"^\d{4}-\d{2}-\d{2}", date) else None
        meta = {"app": app_id, "count": count, "utm_campaign": campaign or None}
        visitors = cell(row, "visitors")
        if visitors:
            meta["visitors"] = visitors
        _, created = store.insert_unique("conversions", ("source", "external_id"), kind="install",
                                         source="play_console", external_id=ext, code=content or None,
                                         channel=source or None, package_id=package_id,
                                         occurred_at=iso(when) if when else iso(), title=f"{app_id} installs",
                                         meta=meta)
        if created:
            imported += 1
            attributed += int(package_id is not None)
    return {"imported": imported, "attributed": attributed, "skipped_rows": skipped}


def installs_for_package(package_id: int) -> int:
    total = 0
    for r in store.rows("SELECT meta FROM conversions WHERE package_id=? AND kind='install'", package_id):
        total += int((r.get("meta") or {}).get("count") or 1)
    return total
