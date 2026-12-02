"""Phase 01a, Research: pull raw signals into research_items. Agents do the judging.

Every function returns a report: what was added, what was skipped (service not
connected) and what failed. Nothing is ever filled in with made-up data.
"""

from __future__ import annotations

from datetime import timedelta

from . import engage, store
from .config import NotConfigured, business
from .connectors import google, hubspot, instagram, web
from .util import iso, is_question, now, parse_iso, week_label


def _report(step: str) -> dict:
    return {"step": step, "added": 0, "seen": 0, "skipped": [], "errors": []}


def _save(report: dict, kind: str, source: str, external_id: str, text: str, url=None, score=0.0, meta=None):
    report["seen"] += 1
    _, created = store.insert_unique(
        "research_items", ("source", "external_id"), kind=kind, source=source, external_id=str(external_id),
        text=text, url=url, score=score, meta=meta, week=week_label())
    report["added"] += int(created)


def _guard(report: dict, label: str, fn):
    try:
        return fn()
    except NotConfigured as e:
        report["skipped"].append(str(e))
    except Exception as e:  # one bad source must not stop the rest
        report["errors"].append(f"{label}: {e}")
    return None


def _growth(value) -> float:
    text = str(value).lower().replace(",", "").replace("+", "").replace("%", "")
    if "breakout" in text:
        return 5000.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def trends(terms: list[str] | None = None, geo: str | None = None) -> dict:
    b = business()
    terms = terms or b["niche_terms"]
    geo = geo or b["geo"]
    rep = _report("trends")
    if not terms:
        rep["skipped"].append("add niche_terms to config/business.json")
        return rep
    week = week_label()
    for term in terms:
        rising = _guard(rep, f"google trends '{term}'", lambda t=term: web.rising_queries(t, geo)) or []
        for r in rising:
            _save(rep, "trend", "google_trends", f"{week}:{term}:{r['query']}", r["query"],
                  score=_growth(r["value"]), meta={"seed": term, "growth": r["value"], "geo": geo})
    trending = _guard(rep, "trending now", lambda: web.trending_now(geo)) or []
    words = {w.lower() for t in terms for w in t.split() if len(w) > 3}
    for t in trending:
        haystack = " ".join([t["query"] or ""] + [n or "" for n in t["news"]]).lower()
        if any(w in haystack for w in words):
            _save(rep, "trend", "google_trends_rss", f"{week}:{t['query']}", t["query"],
                  score=_growth(t.get("traffic")), meta={"traffic": t.get("traffic"), "news": t["news"][:3]})
    return rep


def questions(days: int = 14) -> dict:
    """What buyers ask: question-shaped comments and DMs."""
    rep = _report("questions")
    synced = engage.sync_comments(days)
    rep["skipped"] += synced["skipped"]
    rep["errors"] += synced["errors"]
    since = iso(now() - timedelta(days=days))
    for c in store.rows("SELECT * FROM comments WHERE created_at >= ? ORDER BY created_at DESC", since):
        if is_question(c["text"]):
            _save(rep, "question", f"{c['channel']}_comment", c["external_id"], c["text"],
                  meta={"author": c["author"], "channel": c["channel"], "post": c["post_external_id"]})
    dms = _guard(rep, "instagram DMs", instagram.conversations) or []
    cutoff = now() - timedelta(days=days)
    for m in dms:
        when = parse_iso(m.get("created_at"))
        if is_question(m["text"]) and (when is None or when >= cutoff):
            _save(rep, "question", "instagram_dm", m["id"], m["text"], meta={"author": m.get("author")})
    return rep


def keywords(seeds: list[str] | None = None) -> dict:
    rep = _report("keywords")
    seeds = seeds or business()["niche_terms"]
    if not seeds:
        rep["skipped"].append("add niche_terms to config/business.json")
    for seed in seeds:
        for s in _guard(rep, f"autocomplete '{seed}'", lambda x=seed: web.question_suggestions(x)) or []:
            _save(rep, "keyword", "autocomplete", f"{seed}:{s}", s, meta={"seed": seed})
    return rep


def news() -> dict:
    rep = _report("news")
    feeds = business()["news_feeds"]
    if not feeds:
        rep["skipped"].append("add news_feeds (RSS/Atom URLs) to config/business.json")
    for url in feeds:
        for item in _guard(rep, url, lambda u=url: web.feed(u)) or []:
            _save(rep, "news", "rss", item["url"] or item["title"], item["title"], url=item["url"],
                  meta={"feed": url, "published": item["published"], "summary": item["summary"]})
    return rep


def competitors() -> dict:
    rep = _report("competitors")
    ids = business()["competitors"]["youtube_channel_ids"]
    if not ids:
        rep["skipped"].append("add competitors.youtube_channel_ids to config/business.json")
    for cid in ids:
        for v in _guard(rep, f"youtube {cid}", lambda c=cid: google.youtube_channel_recent(c)) or []:
            age_days = max((now() - parse_iso(v["published_at"])).total_seconds() / 86400, 0.5)
            _save(rep, "competitor", "youtube", v["id"], v["title"], url=f"https://youtube.com/watch?v={v['id']}",
                  score=round(v["views"] / age_days, 1),
                  meta={"channel": v["channel"], "views": v["views"], "likes": v["likes"],
                        "comments": v["comments"], "published_at": v["published_at"]})
    return rep


def crm(days: int = 30) -> dict:
    rep = _report("crm")
    since_ms = int((now() - timedelta(days=days)).timestamp() * 1000)
    for n in _guard(rep, "hubspot notes", lambda: hubspot.notes_since(since_ms)) or []:
        if n["text"].strip():
            _save(rep, "crm_note", "hubspot", n["id"], n["text"][:4000], meta={"created": n["created"]})
    return rep


def items(kind: str | None = None, days: int = 7, limit: int = 200) -> list[dict]:
    since = iso(now() - timedelta(days=days))
    if kind:
        return store.rows("SELECT * FROM research_items WHERE kind=? AND created_at>=? ORDER BY score DESC, id DESC LIMIT ?",
                          kind, since, limit)
    return store.rows("SELECT * FROM research_items WHERE created_at>=? ORDER BY kind, score DESC LIMIT ?", since, limit)


def run_all(days: int = 14) -> list[dict]:
    return [trends(), questions(days), keywords(), news(), competitors(), crm()]
