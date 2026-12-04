"""Phase 03, Track: metrics per post, booked calls and revenue, attribution to the
exact post, scoring, and the top-10% winners that feed next week's queue."""

from __future__ import annotations

import math
import re
from datetime import timedelta

from . import apps, store
from .config import NotConfigured, business, env
from .connectors import google, hubspot, instagram, linkedin, stripe, tiktok, x
from .util import iso, now, parse_iso, utm_from_text


# --- metrics -------------------------------------------------------------------

def _record(post_id: int, views=0, likes=0, comments=0, shares=0, saves=0, raw=None) -> None:
    store.insert("metrics", post_id=post_id, captured_at=iso(), views=int(views or 0), likes=int(likes or 0),
                 comments=int(comments or 0), shares=int(shares or 0), saves=int(saves or 0), raw=raw)


def sync_metrics(days: int = 60) -> dict:
    rep = {"step": "metrics", "updated": 0, "skipped": [], "errors": []}
    since = iso(now() - timedelta(days=days))
    posts = store.rows("SELECT * FROM posts WHERE status='posted' AND external_id IS NOT NULL AND posted_at >= ?", since)
    by_channel: dict[str, list] = {}
    for p in posts:
        by_channel.setdefault(p["channel"], []).append(p)

    def guarded(channel, fn):
        try:
            fn()
        except NotConfigured as e:
            rep["skipped"].append(str(e))
        except Exception as e:
            rep["errors"].append(f"{channel}: {e}")

    def ig():
        for p in by_channel.get("instagram", []):
            m = instagram.insights(p["external_id"])
            _record(p["id"], m["views"], m["likes"], m["comments"], m["shares"], m["saves"], m["raw"])
            rep["updated"] += 1

    def yt():
        posts_ = by_channel.get("youtube", [])
        stats = google.youtube_stats([p["external_id"] for p in posts_]) if posts_ else {}
        for p in posts_:
            s = (stats.get(p["external_id"]) or {}).get("statistics", {})
            _record(p["id"], s.get("viewCount"), s.get("likeCount"), s.get("commentCount"), raw=s)
            rep["updated"] += 1

    def tt():
        posts_ = [p for p in by_channel.get("tiktok", []) if p["external_id"].isdigit()]
        for i in range(0, len(posts_), 20):
            stats = tiktok.video_stats([p["external_id"] for p in posts_[i:i + 20]])
            for p in posts_[i:i + 20]:
                s = stats.get(p["external_id"]) or {}
                _record(p["id"], s.get("view_count"), s.get("like_count"), s.get("comment_count"),
                        s.get("share_count"), raw=s)
                rep["updated"] += 1

    def li():
        for p in by_channel.get("linkedin", []):
            s = linkedin.social_stats(p["external_id"])
            _record(p["id"], likes=s["likes"], comments=s["comments"], raw=s)
            rep["updated"] += 1

    def xx():
        posts_ = by_channel.get("x", [])
        stats = x.metrics([p["external_id"] for p in posts_]) if posts_ else {}
        for p in posts_:
            s = stats.get(p["external_id"]) or {}
            _record(p["id"], s.get("impression_count"), s.get("like_count"), s.get("reply_count"),
                    (s.get("retweet_count") or 0) + (s.get("quote_count") or 0), s.get("bookmark_count"), raw=s)
            rep["updated"] += 1

    for channel, fn in (("instagram", ig), ("youtube", yt), ("tiktok", tt), ("linkedin", li), ("x", xx)):
        if by_channel.get(channel):
            guarded(channel, fn)
    return rep


# --- conversions -----------------------------------------------------------------

def _conv(rep, kind, source, external_id, **vals):
    _, created = store.insert_unique("conversions", ("source", "external_id"), kind=kind, source=source,
                                     external_id=str(external_id), **vals)
    rep["added"] += int(created)


def sync_conversions(days: int = 30) -> dict:
    rep = {"step": "conversions", "added": 0, "skipped": [], "errors": []}
    start = now() - timedelta(days=days)
    try:
        for s in stripe.paid_sessions(int(start.timestamp())):
            _conv(rep, "revenue", "stripe", s["id"], email=(s["email"] or "").lower() or None, code=s["code"],
                  amount_cents=s["amount_cents"], currency=s["currency"], occurred_at=iso(parse_iso(s["created"])),
                  meta={"metadata": s["metadata"]})
    except NotConfigured as e:
        rep["skipped"].append(str(e))
    except Exception as e:
        rep["errors"].append(f"stripe: {e}")

    source = env("BOOKED_CALLS_SOURCE") or ("google_calendar" if env("GOOGLE_REFRESH_TOKEN") else "hubspot")
    pattern = re.compile(business()["booked_call_pattern"], re.I)
    try:
        if source == "hubspot":
            for m in hubspot.meetings_since(int(start.timestamp() * 1000)):
                _conv(rep, "booked_call", "hubspot", m["id"], email=(m["email"] or "").lower() or None,
                      occurred_at=iso(parse_iso(m["created"])), scheduled_for=iso(parse_iso(m["start"])) if m["start"] else None,
                      title=m["title"])
        else:
            for ev in google.calendar_events(iso(start), iso(now() + timedelta(days=21))):
                if ev.get("status") == "cancelled" or not pattern.search(ev.get("summary") or ""):
                    continue
                guests = [a for a in ev.get("attendees", []) if not a.get("self") and not a.get("organizer")]
                start_at = (ev.get("start") or {}).get("dateTime") or (ev.get("start") or {}).get("date")
                utm = utm_from_text(ev.get("description"))
                _conv(rep, "booked_call", "google_calendar", ev["id"],
                      email=(guests[0].get("email") or "").lower() if guests else None,
                      code=utm.get("utm_content"), channel=utm.get("utm_source"),
                      occurred_at=iso(parse_iso(ev.get("created"))) if ev.get("created") else iso(),
                      scheduled_for=iso(parse_iso(start_at)), title=ev.get("summary"))
    except NotConfigured as e:
        rep["skipped"].append(str(e))
    except Exception as e:
        rep["errors"].append(f"{source}: {e}")
    return rep


def attribute() -> dict:
    """Tie each booked call / sale to the post that caused it.

    Order of evidence: the code on the conversion itself (Stripe client_reference_id,
    utm_content in the booking), then an earlier attributed conversion from the same
    email, then the contact's first-touch UTMs in HubSpot."""
    rep = {"step": "attribution", "attributed": 0, "unattributed": 0, "errors": []}
    pkgs = {p["code"]: p for p in store.rows("SELECT id, code FROM packages WHERE code IS NOT NULL")}
    hubspot_cache: dict[str, dict] = {}
    hubspot_ok = bool(env("HUBSPOT_TOKEN"))
    for conv in store.rows("SELECT * FROM conversions WHERE package_id IS NULL ORDER BY occurred_at"):
        code, channel = conv.get("code"), conv.get("channel")
        if (not code or code not in pkgs) and conv.get("email"):
            prior = store.one("SELECT code, channel FROM conversions WHERE email=? AND package_id IS NOT NULL "
                              "ORDER BY occurred_at LIMIT 1", conv["email"])
            if prior:
                code, channel = prior["code"], channel or prior["channel"]
            elif hubspot_ok:
                if conv["email"] not in hubspot_cache:
                    try:
                        props = hubspot.contact_by_email(conv["email"]) or {}
                        hubspot_cache[conv["email"]] = hubspot.utm_for(props) if props else {}
                    except Exception as e:
                        rep["errors"].append(f"hubspot {conv['email']}: {e}")
                        hubspot_cache[conv["email"]] = {}
                utm = hubspot_cache[conv["email"]]
                code = utm.get("utm_content") or code
                channel = channel or utm.get("utm_source")
        pkg = pkgs.get(code or "")
        if not pkg:
            rep["unattributed"] += 1
            continue
        post = store.one("SELECT id FROM posts WHERE package_id=? AND channel=?", pkg["id"], channel or "") \
            or store.one("SELECT id FROM posts WHERE package_id=? AND status='posted' ORDER BY id LIMIT 1", pkg["id"])
        store.update("conversions", conv["id"], code=code, channel=channel, package_id=pkg["id"],
                     post_id=post["id"] if post else None)
        rep["attributed"] += 1
    return rep


# --- scoring -----------------------------------------------------------------------

def _latest_metrics(post_id: int) -> dict:
    return store.one("SELECT * FROM metrics WHERE post_id=? ORDER BY captured_at DESC, id DESC LIMIT 1", post_id) or {}


def report(days: int | None = None) -> list[dict]:
    w = business()["score_weights"]
    sql = "SELECT * FROM packages WHERE status IN ('published','partially_published')"
    pkgs = store.rows(sql + " ORDER BY id DESC")
    cutoff = now() - timedelta(days=days) if days else None
    rows = []
    for pkg in pkgs:
        posts = store.rows("SELECT * FROM posts WHERE package_id=? AND status='posted'", pkg["id"])
        first = min((parse_iso(p["posted_at"]) for p in posts if p["posted_at"]), default=None)
        if cutoff and (not first or first < cutoff):
            continue
        totals = {"views": 0, "likes": 0, "comments": 0, "shares": 0, "saves": 0}
        per_channel = {}
        for p in posts:
            m = _latest_metrics(p["id"])
            for k in totals:
                totals[k] += m.get(k) or 0
            per_channel[p["channel"]] = {"url": p["url"], "views": m.get("views") or 0}
        calls = store.scalar("SELECT COUNT(*) FROM conversions WHERE package_id=? AND kind='booked_call'", pkg["id"]) or 0
        revenue = store.scalar("SELECT COALESCE(SUM(amount_cents),0) FROM conversions WHERE package_id=? AND kind='revenue'",
                               pkg["id"]) or 0
        installs = apps.installs_for_package(pkg["id"])
        currency = store.scalar("SELECT currency FROM conversions WHERE package_id=? AND kind='revenue' LIMIT 1", pkg["id"]) or "usd"
        score = (w["revenue_usd"] * revenue / 100 + w["booked_call"] * calls + w.get("install", 0) * installs + w["save"] * totals["saves"]
                 + w["share"] * totals["shares"] + w["comment"] * totals["comments"] + w["like"] * totals["likes"]
                 + w["view"] * totals["views"])
        rows.append({"package_id": pkg["id"], "code": pkg["code"], "label": f"{_kind_label(pkg)} #{pkg['id']}",
                     "title": pkg["title"], "kind": pkg["kind"], "posted_at": iso(first) if first else None,
                     **totals, "booked_calls": calls, "installs": installs, "revenue_cents": revenue, "currency": currency,
                     "score": round(score, 1), "channels": per_channel})
    ranked = sorted(rows, key=lambda r: r["score"])
    for i, r in enumerate(ranked):
        r["percentile"] = round(100 * (i + 1) / len(ranked)) if ranked else 0
    return sorted(rows, key=lambda r: r["score"], reverse=True)


def _kind_label(pkg: dict) -> str:
    from .publish import KINDS
    return KINDS.get(pkg["kind"], "Post")


def winners(top_fraction: float | None = None) -> list[dict]:
    cfg = business()["winners"]
    top = top_fraction or cfg["top_fraction"]
    min_age = now() - timedelta(hours=cfg["min_age_hours"])
    eligible = [r for r in report(cfg["lookback_days"]) if r["posted_at"] and parse_iso(r["posted_at"]) <= min_age]
    n = max(1, math.ceil(len(eligible) * top)) if eligible else 0
    return [dict(r, winner=True) for r in eligible[:n] if r["score"] > 0]


def sync_all() -> list[dict]:
    return [sync_metrics(), sync_conversions(), attribute()]
