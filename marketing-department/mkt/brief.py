"""The morning brief: one page, three questions. What worked, what's booked, what's next."""

from __future__ import annotations

import math
from datetime import datetime, time, timedelta

from . import store
from .config import NotConfigured, business, env
from .connectors import slack
from .util import iso, local_now, money, parse_iso, tz


def build(day: datetime | None = None) -> dict:
    zone = tz()
    today = (day or local_now()).astimezone(zone)
    start = datetime.combine(today.date(), time.min, zone)
    end = start + timedelta(days=1)
    week_ago = iso(start - timedelta(days=7))

    # What worked: the post that drove the most revenue (then calls) in the last 7 days.
    top = store.one(
        "SELECT p.id, p.kind, p.title, COUNT(CASE WHEN c.kind='booked_call' THEN 1 END) calls, "
        "COALESCE(SUM(CASE WHEN c.kind='revenue' THEN c.amount_cents END),0) revenue, "
        "MAX(c.currency) currency FROM conversions c JOIN packages p ON p.id=c.package_id "
        "WHERE c.occurred_at >= ? GROUP BY p.id ORDER BY revenue DESC, calls DESC LIMIT 1", week_ago)
    worked = None
    if top and (top["calls"] or top["revenue"]):
        from .publish import KINDS
        label = f"{KINDS.get(top['kind'], 'Post')} #{top['id']}"
        parts = [f"{top['calls']} booked call{'s' if top['calls'] != 1 else ''}"]
        if top["revenue"]:
            parts.append(money(top["revenue"], top["currency"]))
        worked = {"package_id": top["id"], "label": label, "title": top["title"], "calls": top["calls"],
                  "revenue_cents": top["revenue"], "line": f"{label} → {' · '.join(parts)}"}

    # What's booked: calls on today's calendar.
    calls = [c for c in store.rows("SELECT * FROM conversions WHERE kind='booked_call' AND scheduled_for IS NOT NULL "
                                   "AND scheduled_for >= ? AND scheduled_for < ? ORDER BY scheduled_for",
                                   iso(start), iso(end))]
    first = parse_iso(calls[0]["scheduled_for"]).astimezone(zone) if calls else None
    booked = {"count": len(calls), "first": first.strftime("%H:%M") if first else None,
              "line": (f"{len(calls)} call{'s' if len(calls) != 1 else ''} today · first at {first:%H:%M}"
                       if calls else "No calls on the calendar today"),
              "calls": [{"at": parse_iso(c["scheduled_for"]).astimezone(zone).strftime("%H:%M"),
                         "title": c["title"], "from": c["code"]} for c in calls]}

    # What's next: the only work left for the human.
    pending = store.scalar("SELECT COUNT(*) FROM packages WHERE status='pending_approval'") or 0
    replies = store.scalar("SELECT COUNT(*) FROM comments WHERE status='reply_drafted'") or 0
    edits = store.scalar("SELECT COUNT(*) FROM packages WHERE status='changes_requested'") or 0
    minutes = max(1, math.floor(pending * business()["approval"]["minutes_per_item"] + replies * 0.1)) if pending or replies else 0
    where = "in Slack" if env("SLACK_APPROVALS_CHANNEL") else "in the dashboard"
    if pending:
        line = f"Approve {pending} draft{'s' if pending != 1 else ''} {where} · {minutes} min"
    elif replies:
        line = f"Approve {replies} comment repl{'ies' if replies != 1 else 'y'} · {minutes} min"
    else:
        line = "Nothing waiting on you"
    nxt = {"approvals": pending, "replies": replies, "revising": edits, "minutes": minutes, "line": line}

    yday = iso(start - timedelta(days=1))
    extras = {
        "posted_yesterday": store.scalar("SELECT COUNT(*) FROM posts WHERE status='posted' AND posted_at >= ? AND posted_at < ?",
                                         yday, iso(start)) or 0,
        "keyword_dms_yesterday": store.scalar("SELECT COUNT(*) FROM comments WHERE dm_sent_at >= ? AND dm_sent_at < ?",
                                              yday, iso(start)) or 0,
        "failed_posts": store.scalar("SELECT COUNT(*) FROM posts WHERE status='failed'") or 0,
        "queued_ideas": store.scalar("SELECT COUNT(*) FROM ideas WHERE status='queued'") or 0,
    }
    return {"date": today.strftime("%a %d %b"), "time": today.strftime("%H:%M"), "what_worked": worked,
            "whats_booked": booked, "whats_next": nxt, "extras": extras, "generated_at": iso()}


def markdown(b: dict, note: str = "") -> str:
    worked = b["what_worked"]["line"] if b["what_worked"] else "No attributed calls or sales in the last 7 days yet"
    lines = [f"# Morning brief · {b['date']}", "", "**What worked**", worked, "", "**What's booked**",
             b["whats_booked"]["line"], "", "**What's next**", b["whats_next"]["line"]]
    e = b["extras"]
    lines += ["", f"_{e['posted_yesterday']} posts went out yesterday · {e['keyword_dms_yesterday']} keyword DMs sent · "
                  f"{e['queued_ideas']} ideas queued{' · ' + str(e['failed_posts']) + ' failed posts need a look' if e['failed_posts'] else ''}_"]
    if note:
        lines += ["", note]
    lines += ["", "1 page · everything else runs itself"]
    return "\n".join(lines)


def slack_blocks(b: dict, note: str = "") -> list:
    worked = b["what_worked"]["line"] if b["what_worked"] else "No attributed calls or sales in the last 7 days yet"
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": f"Morning brief · {b['date']}"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": f":large_green_circle: *What worked*\n{worked}"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": f":large_blue_circle: *What's booked*\n{b['whats_booked']['line']}"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": f":large_yellow_circle: *What's next*\n{b['whats_next']['line']}"}},
    ]
    if note:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": note}})
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "1 page · everything else runs itself"}]})
    return blocks


def send(b: dict, note: str = "") -> dict:
    channel = env("SLACK_BRIEF_CHANNEL") or env("SLACK_APPROVALS_CHANNEL")
    if not channel:
        raise NotConfigured("set SLACK_BRIEF_CHANNEL (a channel ID or your user ID for a DM)")
    msg = slack.post(channel, f"Morning brief · {b['date']}", slack_blocks(b, note))
    store.kv_set("last_brief", {**b, "note": note})
    store.log("mkt", "brief.sent", channel)
    return {"channel": msg["channel"], "ts": msg["ts"]}
