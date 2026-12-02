"""SQLite state for the whole department. One file, no server.

Tables follow the loop: research_items -> ideas -> drafts -> assets -> packages
(what goes to approval) -> posts (one per channel) -> metrics / conversions.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .config import DATA_DIR, env
from .util import iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS research_items(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, source TEXT NOT NULL, external_id TEXT,
  text TEXT NOT NULL, url TEXT, score REAL DEFAULT 0, meta TEXT, week TEXT, created_at TEXT,
  UNIQUE(source, external_id));
CREATE TABLE IF NOT EXISTS ideas(
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, angle TEXT, source TEXT, evidence TEXT,
  score REAL DEFAULT 0, status TEXT DEFAULT 'queued', week TEXT, parent_package_id INTEGER,
  notion_page_id TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS drafts(
  id INTEGER PRIMARY KEY, idea_id INTEGER, kind TEXT NOT NULL, title TEXT, body TEXT,
  meta TEXT, status TEXT DEFAULT 'draft', week TEXT, notion_page_id TEXT,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS assets(
  id INTEGER PRIMARY KEY, draft_id INTEGER, kind TEXT NOT NULL, path TEXT, url TEXT,
  provider TEXT, meta TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS packages(
  id INTEGER PRIMARY KEY, code TEXT UNIQUE, title TEXT NOT NULL, kind TEXT NOT NULL,
  draft_ids TEXT, asset_ids TEXT, channels TEXT, captions TEXT, email TEXT,
  status TEXT DEFAULT 'building', publish_at TEXT, slack_channel TEXT, slack_ts TEXT,
  approved_by TEXT, approved_via TEXT, approved_at TEXT, approved_hash TEXT, edit_notes TEXT,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS posts(
  id INTEGER PRIMARY KEY, package_id INTEGER NOT NULL, channel TEXT NOT NULL, external_id TEXT,
  url TEXT, status TEXT, error TEXT, posted_at TEXT, created_at TEXT, meta TEXT,
  UNIQUE(package_id, channel));
CREATE TABLE IF NOT EXISTS metrics(
  id INTEGER PRIMARY KEY, post_id INTEGER NOT NULL, captured_at TEXT, views INTEGER DEFAULT 0,
  likes INTEGER DEFAULT 0, comments INTEGER DEFAULT 0, shares INTEGER DEFAULT 0,
  saves INTEGER DEFAULT 0, raw TEXT);
CREATE TABLE IF NOT EXISTS conversions(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, source TEXT NOT NULL, external_id TEXT,
  email TEXT, code TEXT, channel TEXT, package_id INTEGER, post_id INTEGER,
  amount_cents INTEGER DEFAULT 0, currency TEXT, occurred_at TEXT, scheduled_for TEXT,
  title TEXT, meta TEXT, created_at TEXT, UNIQUE(source, external_id));
CREATE TABLE IF NOT EXISTS comments(
  id INTEGER PRIMARY KEY, channel TEXT NOT NULL, external_id TEXT NOT NULL, post_external_id TEXT,
  author TEXT, author_id TEXT, text TEXT, kind TEXT DEFAULT 'comment', created_at TEXT,
  keyword TEXT, status TEXT DEFAULT 'new', reply_text TEXT, replied_at TEXT,
  dm_text TEXT, dm_sent_at TEXT, meta TEXT, UNIQUE(channel, external_id));
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, at TEXT, actor TEXT, action TEXT, ref TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS ix_conv_pkg ON conversions(package_id);
CREATE INDEX IF NOT EXISTS ix_metrics_post ON metrics(post_id);
CREATE INDEX IF NOT EXISTS ix_drafts_status ON drafts(status);
"""

JSON_COLS = {"meta", "evidence", "draft_ids", "asset_ids", "channels", "captions", "email", "raw", "detail"}

_conn: sqlite3.Connection | None = None
_lock = threading.RLock()


def db_path() -> Path:
    return Path(env("MKT_DB") or DATA_DIR / "mkt.db")


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        path = db_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(path, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(SCHEMA)
    return _conn


def close() -> None:
    global _conn
    if _conn is not None:
        _conn.close()
        _conn = None


def _enc(col, val):
    if col in JSON_COLS and val is not None and not isinstance(val, str):
        return json.dumps(val, ensure_ascii=False)
    return val


def _dec(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    out = dict(row)
    for col in JSON_COLS & out.keys():
        if isinstance(out[col], str):
            try:
                out[col] = json.loads(out[col])
            except ValueError:
                pass
    return out


def insert(table: str, **vals) -> int:
    if table not in ("metrics", "events", "kv"):
        vals.setdefault("created_at", iso())
    cols = list(vals)
    with _lock:
        cur = conn().execute(
            f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
            [_enc(c, vals[c]) for c in cols])
        conn().commit()
        return cur.lastrowid


def insert_unique(table: str, keys: tuple, **vals) -> tuple[int, bool]:
    """Insert unless a row with the same unique keys exists. Returns (id, created)."""
    where = " AND ".join(f"{k} IS ?" for k in keys)
    with _lock:
        existing = conn().execute(f"SELECT id FROM {table} WHERE {where}", [vals.get(k) for k in keys]).fetchone()
        if existing:
            return existing["id"], False
        return insert(table, **vals), True


def update(table: str, row_id: int, **vals) -> None:
    if not vals:
        return
    if table in ("ideas", "drafts", "packages"):
        vals.setdefault("updated_at", iso())
    sets = ", ".join(f"{c}=?" for c in vals)
    with _lock:
        conn().execute(f"UPDATE {table} SET {sets} WHERE id=?", [_enc(c, v) for c, v in vals.items()] + [row_id])
        conn().commit()


def get(table: str, row_id) -> dict | None:
    with _lock:
        return _dec(conn().execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone())


def rows(sql: str, *args) -> list[dict]:
    with _lock:
        return [_dec(r) for r in conn().execute(sql, args).fetchall()]


def one(sql: str, *args) -> dict | None:
    with _lock:
        return _dec(conn().execute(sql, args).fetchone())


def scalar(sql: str, *args):
    with _lock:
        r = conn().execute(sql, args).fetchone()
        return r[0] if r else None


def log(actor: str, action: str, ref: str = "", **detail) -> None:
    insert("events", at=iso(), actor=actor, action=action, ref=ref, detail=detail or None)


def kv_get(key: str, default=None):
    r = one("SELECT value FROM kv WHERE key=?", key)
    return json.loads(r["value"]) if r else default


def kv_set(key: str, value) -> None:
    with _lock:
        conn().execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (key, json.dumps(value)))
        conn().commit()
