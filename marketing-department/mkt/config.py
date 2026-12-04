"""Paths, .env loading and the business settings every agent shares."""

from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path

ROOT = Path(os.environ.get("MKT_ROOT") or Path(__file__).resolve().parent.parent)
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "out"
ENV_FILE = ROOT / ".env"
AGENTS_DIR = ROOT / ".claude" / "agents"


class NotConfigured(Exception):
    """A service has no credentials. Callers skip it; nothing is invented in its place."""


def _parse_env(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
            val = val[1:-1]
        else:
            val = re.split(r"(?:^|\s)#", val, maxsplit=1)[0].strip()  # KEY=value   # comment
        out[key] = val
    return out


_env_loaded = False


def load_env() -> None:
    global _env_loaded
    if _env_loaded:
        return
    _env_loaded = True
    if ENV_FILE.exists():
        for key, val in _parse_env(ENV_FILE.read_text()).items():
            os.environ.setdefault(key, val)


def env(name: str, default=None):
    load_env()
    val = os.environ.get(name, "")
    return val if val != "" else default


def need(service: str, *names: str):
    """Return the named env values, or raise NotConfigured naming what is missing."""
    load_env()
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        raise NotConfigured(f"{service} is not connected (set {', '.join(missing)} in .env)")
    vals = tuple(os.environ[n] for n in names)
    return vals[0] if len(vals) == 1 else vals


def set_env(updates: dict) -> None:
    """Write keys into .env, replacing existing lines and keeping everything else."""
    lines = ENV_FILE.read_text().splitlines() if ENV_FILE.exists() else []
    seen = set()
    for i, line in enumerate(lines):
        s = line.strip()
        if "=" in s and not s.startswith("#"):
            key = s.split("=", 1)[0].strip()
            if key in updates:
                lines[i] = f"{key}={updates[key]}"
                seen.add(key)
    for key, val in updates.items():
        if key not in seen:
            lines.append(f"{key}={val}")
    ENV_FILE.write_text("\n".join(lines) + "\n")
    os.chmod(ENV_FILE, 0o600)
    os.environ.update({k: str(v) for k, v in updates.items()})


DEFAULTS = {
    "business_name": "",
    "niche": "",
    "niche_terms": [],
    "geo": "US",
    "language": "en",
    "timezone": "UTC",
    "icp": "",
    "offer": {"name": "", "booking_url": "", "payment_url": ""},
    "lead_magnet": {
        "keyword": "LOOP",
        "name": "",
        "url": "",
        "dm_template": "Here you go, {name}! {magnet}: {link}",
    },
    "content_mix": {"short_form_script": 3, "linkedin_post": 5, "newsletter": 1},
    "channels": {"instagram": True, "tiktok": True, "youtube": True, "linkedin": True, "x": True, "email": True},
    "posting_times": {
        "instagram": "11:30", "tiktok": "18:00", "youtube": "15:00",
        "linkedin": "08:30", "x": "12:00", "email": "07:00",
    },
    "competitors": {"youtube_channel_ids": []},
    "news_feeds": [],
    "score_weights": {
        "revenue_usd": 1.0, "booked_call": 250, "install": 0, "save": 2, "share": 3,
        "comment": 1, "like": 0.2, "view": 0.002,
    },
    "winners": {"top_fraction": 0.1, "lookback_days": 28, "min_age_hours": 48},
    "booked_call_pattern": r"(discovery|intro|strategy|sales|booking|consult)",
    "engage": {"auto_reply": False, "auto_dm": True},
    "approval": {"minutes_per_item": 0.7},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for key, val in (over or {}).items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], val)
        else:
            out[key] = val
    return out


_business = None


def business(reload: bool = False) -> dict:
    global _business
    if _business is None or reload:
        path = CONFIG_DIR / "business.json"
        data = json.loads(path.read_text()) if path.exists() else {}
        _business = _merge(DEFAULTS, data)
    return _business


def enabled_channels() -> list[str]:
    return [c for c, on in business()["channels"].items() if on]


def brand_voice() -> str:
    path = CONFIG_DIR / "brand-voice.md"
    return path.read_text() if path.exists() else ""
