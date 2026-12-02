"""Comments in your brand voice, and the keyword DM ("Comment LOOP and I'll send it")."""

from __future__ import annotations

import re
from datetime import timedelta

from . import store
from .config import NotConfigured, business
from .connectors import google, instagram
from .util import iso, now, parse_iso, tracked_link


def keyword() -> str:
    return (business()["lead_magnet"].get("keyword") or "").strip()


def has_keyword(text: str, kw: str | None = None) -> bool:
    kw = kw if kw is not None else keyword()
    return bool(kw and re.search(rf"(?<![A-Za-z0-9]){re.escape(kw)}(?![A-Za-z0-9])", text or "", re.I))


def _store_comment(rep, channel, cid, post_id, author, author_id, text, created_at):
    _, created = store.insert_unique(
        "comments", ("channel", "external_id"), channel=channel, external_id=str(cid),
        post_external_id=post_id, author=author, author_id=author_id, text=text or "",
        created_at=iso(parse_iso(created_at)) if created_at else iso(),
        keyword=keyword() if has_keyword(text) else None)
    rep["added"] += int(created)


def sync_comments(days: int = 7) -> dict:
    rep = {"step": "comments", "added": 0, "skipped": [], "errors": []}
    cutoff = now() - timedelta(days=days)
    try:
        for media in instagram.recent_media():
            when = parse_iso(media.get("timestamp"))
            if when and when < cutoff - timedelta(days=30):
                continue  # old posts rarely get new comments; keep the call count down
            for c in instagram.comments(media["id"]):
                _store_comment(rep, "instagram", c["id"], media["id"], c.get("username"),
                               (c.get("from") or {}).get("id"), c.get("text"), c.get("timestamp"))
    except NotConfigured as e:
        rep["skipped"].append(str(e))
    except Exception as e:
        rep["errors"].append(f"instagram: {e}")
    try:
        channel_id = google.youtube_my_channel_id()
        for c in google.youtube_comments(channel_id):
            _store_comment(rep, "youtube", c["id"], c["video_id"], c["author"], c["author_id"], c["text"], c["created_at"])
    except NotConfigured as e:
        rep["skipped"].append(str(e))
    except Exception as e:
        rep["errors"].append(f"youtube: {e}")
    return rep


def pending(limit: int = 50) -> list[dict]:
    return store.rows("SELECT * FROM comments WHERE status IN ('new','dm_sent') AND reply_text IS NULL "
                      "ORDER BY created_at DESC LIMIT ?", limit)


def _post_reply(c: dict, text: str) -> None:
    if c["channel"] == "instagram":
        instagram.reply(c["external_id"], text)
    elif c["channel"] == "youtube":
        google.youtube_reply(c["external_id"], text)
    else:
        raise ValueError(f"replies on {c['channel']} aren't supported")


def reply(comment_id: int, text: str) -> dict:
    """Draft a reply. It posts straight away only if engage.auto_reply is on; otherwise it waits for approval."""
    c = store.get("comments", comment_id)
    if not c:
        raise KeyError(f"no comment {comment_id}")
    if business()["engage"]["auto_reply"]:
        _post_reply(c, text)
        store.update("comments", comment_id, reply_text=text, replied_at=iso(), status="replied")
        store.log("agent", "comment.reply", f"comment:{comment_id}", auto=True)
    else:
        store.update("comments", comment_id, reply_text=text, status="reply_drafted")
        store.log("agent", "comment.reply_drafted", f"comment:{comment_id}")
    return store.get("comments", comment_id)


def approve_replies(ids: list[int] | None, approver: str, via: str) -> dict:
    from .publish import HUMAN_VIA
    if via not in HUMAN_VIA:
        raise PermissionError("replies are approved by a person, not an agent")
    rep = {"posted": [], "errors": []}
    rows = store.rows("SELECT * FROM comments WHERE status='reply_drafted'")
    for c in rows:
        if ids and c["id"] not in ids:
            continue
        try:
            _post_reply(c, c["reply_text"])
            store.update("comments", c["id"], replied_at=iso(), status="replied")
            store.log(approver, "comment.reply_approved", f"comment:{c['id']}", via=via)
            rep["posted"].append(c["id"])
        except Exception as e:
            rep["errors"].append(f"comment {c['id']}: {e}")
    return rep


def ignore(comment_id: int) -> None:
    store.update("comments", comment_id, status="ignored")


def _code_for(post_external_id: str | None) -> str:
    if post_external_id:
        row = store.one("SELECT p.code FROM posts s JOIN packages p ON p.id=s.package_id WHERE s.external_id=?",
                        post_external_id)
        if row:
            return row["code"]
    return "organic"


def send_keyword_dms(dry_run: bool = False) -> dict:
    """DM everyone who commented the keyword on Instagram (one private reply each, within 7 days)."""
    b = business()
    magnet = b["lead_magnet"]
    rep = {"sent": [], "skipped": [], "errors": []}
    if not b["engage"]["auto_dm"]:
        rep["skipped"].append("engage.auto_dm is off in config/business.json")
        return rep
    if not (magnet.get("url") and magnet.get("keyword")):
        rep["skipped"].append("set lead_magnet.keyword and lead_magnet.url in config/business.json")
        return rep
    cutoff = iso(now() - timedelta(days=7))
    for c in store.rows("SELECT * FROM comments WHERE channel='instagram' AND keyword IS NOT NULL "
                        "AND dm_sent_at IS NULL AND created_at >= ?", cutoff):
        link = tracked_link(magnet["url"], _code_for(c["post_external_id"]), "instagram", medium="dm")
        text = magnet["dm_template"].format(name=(c["author"] or "there"), magnet=magnet.get("name") or "Here it is",
                                            link=link, keyword=magnet["keyword"])
        if dry_run:
            rep["sent"].append({"comment": c["id"], "text": text, "dry_run": True})
            continue
        try:
            instagram.private_reply(c["external_id"], text)
            store.update("comments", c["id"], dm_text=text, dm_sent_at=iso(),
                         status="dm_sent" if c["status"] == "new" else c["status"])
            store.log("mkt", "comment.keyword_dm", f"comment:{c['id']}")
            rep["sent"].append({"comment": c["id"]})
        except NotConfigured as e:
            rep["skipped"].append(str(e))
            break
        except Exception as e:
            rep["errors"].append(f"comment {c['id']}: {e}")
    return rep
