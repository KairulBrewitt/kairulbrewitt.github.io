"""Short-lived OAuth access tokens, cached in data/tokens.json (mode 600).

Providers that rotate refresh tokens (X, TikTok) store the newest one here too,
so the refresh token in .env is only the first one.
"""

from __future__ import annotations

import json
import os
import time

from ..config import DATA_DIR

PATH = DATA_DIR / "tokens.json"


def _load() -> dict:
    try:
        return json.loads(PATH.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def _save(data: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(data, indent=2))
    os.chmod(PATH, 0o600)


def cached(provider: str) -> str | None:
    entry = _load().get(provider) or {}
    if entry.get("access_token") and entry.get("expires_at", 0) > time.time() + 120:
        return entry["access_token"]
    return None


def refresh_token(provider: str, fallback: str | None) -> str | None:
    return (_load().get(provider) or {}).get("refresh_token") or fallback


def store(provider: str, access_token: str, expires_in: int | float | None, refresh: str | None = None) -> str:
    data = _load()
    entry = data.get(provider) or {}
    entry["access_token"] = access_token
    entry["expires_at"] = time.time() + float(expires_in or 3600)
    if refresh:
        entry["refresh_token"] = refresh
    data[provider] = entry
    _save(data)
    return access_token
