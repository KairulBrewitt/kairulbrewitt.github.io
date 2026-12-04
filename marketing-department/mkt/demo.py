"""`python3 -m mkt demo`: a separate database (data/demo.db) filled with SAMPLE data
shaped like the reel, so the dashboard can be explored before any keys are added.
Nothing here touches data/mkt.db, and the dashboard badges every view as SAMPLE."""

from __future__ import annotations

import os
import random
from datetime import datetime, time, timedelta

from . import store
from .config import DATA_DIR
from .util import iso, local_now, tz, week_label, next_week_label

S = {"sample": True}


def _at(days_ago: float, hour: int = 11, minute: int = 0) -> str:
    d = (local_now() - timedelta(days=days_ago)).date()
    return iso(datetime.combine(d, time(hour, minute), tz()))


def seed() -> dict:
    path = DATA_DIR / "demo.db"
    os.environ["MKT_DB"] = str(path)
    store.close()
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(f"{path}{suffix}")
        except FileNotFoundError:
            pass
    rnd = random.Random(14)
    store.kv_set("demo", True)
    week, nxt = week_label(), next_week_label()

    # Research ------------------------------------------------------------------
    research = [
        ("trend", "google_trends", "claude code agents", 5000, {"growth": "Breakout", "seed": "claude code"}),
        ("trend", "google_trends", "higgsfield mcp", 900, {"growth": "+900%", "seed": "ai video"}),
        ("trend", "google_trends", "ai marketing automation", 350, {"growth": "+350%", "seed": "ai marketing"}),
        ("trend", "google_trends", "elevenlabs voice clone", 120, {"growth": "+120%", "seed": "ai voice"}),
        ("question", "instagram_comment", "Can AI actually run my content?", 9, {"author": "maya.ops"}),
        ("question", "instagram_dm", "How do I stop posting every day?", 8, {"author": "dan_consults"}),
        ("question", "instagram_comment", "does this work for a service business or just SaaS?", 6, {"author": "tradie.tom"}),
        ("question", "youtube_comment", "what does the approval step look like?", 5, {"author": "Priya K"}),
        ("keyword", "autocomplete", "how to automate content creation with ai", 0, {"seed": "ai content"}),
        ("keyword", "autocomplete", "claude code vs n8n", 0, {"seed": "claude code"}),
        ("competitor", "youtube", "I replaced my marketing team with AI (honest results)", 41200, {"views": 412000}),
        ("news", "rss", "New MCP servers let agents generate video end to end", 0, {}),
    ]
    for i, (kind, source, text, score, meta) in enumerate(research):
        store.insert("research_items", kind=kind, source=source, external_id=f"demo-{i}", text=text,
                     score=score, meta={**meta, **S}, week=week)

    # Published history: packages 1-14 -------------------------------------------
    history = [
        ("reel", "The 5-minute client proposal", 33), ("linkedin_post", "Why I stopped hiring for content", 31),
        ("reel", "Before vs after: my content week", 29), ("x_post", "Agents are interns that never sleep", 27),
        ("reel", "POV: running a business without this", 24), ("newsletter", "What 9 drafts a week looks like", 22),
        ("reel", "I tried this software for 7 days", 19), ("linkedin_post", "The approval desk is the whole trick", 16),
        ("reel", "My business hit $10K/month with one tool", 13), ("x_post", "The loop that pays", 10),
        ("x_post", "My morning brief", 6), ("linkedin_post", "36 agents explained", 6),
        ("reel", "Stop writing captions", 5), ("reel", "1 person, 24-person output", 5),
    ]
    channels_for = {"reel": ["instagram", "tiktok", "youtube", "linkedin", "x"], "linkedin_post": ["linkedin"],
                    "x_post": ["x"], "newsletter": ["email"]}
    for kind, title, days in history:
        chans = channels_for[kind]
        pid = store.insert("packages", title=title, kind=kind, draft_ids=[], asset_ids=[], channels=chans,
                           captions={"instagram": f"{title}. Comment LOOP for the map."}, status="published",
                           approved_by="you", approved_via="slack_button", approved_at=_at(days, 9),
                           created_at=_at(days + 1))
        store.update("packages", pid, code=f"p{pid}")
        for ch in chans:
            post_id = store.insert("posts", package_id=pid, channel=ch, external_id=f"SAMPLE-{pid}-{ch}",
                                   url=None, status="posted", posted_at=_at(days, 11, 30), meta=S)
            base = {"instagram": 9000, "tiktok": 12000, "youtube": 5000, "linkedin": 2500, "x": 3000, "email": 800}[ch]
            boost = 20 if pid == 14 else (3 if pid == 9 else 1)
            views = int(base * boost * rnd.uniform(0.6, 1.4))
            store.insert("metrics", post_id=post_id, captured_at=iso(), views=views, likes=int(views * 0.06),
                         comments=int(views * 0.004), shares=int(views * 0.006), saves=int(views * 0.009), raw=S)

    # Conversions: Reel #14 drives 14 calls and $18,500; 6 of those calls are today ----
    today_slots = [(10, 30), (11, 15), (12, 0), (13, 30), (15, 0), (16, 30)]
    for i in range(14):
        if i < 6:
            h, m = today_slots[i]
            scheduled = iso(datetime.combine(local_now().date(), time(h, m), tz()))
        else:
            scheduled = _at(rnd.randint(1, 4), rnd.choice([9, 10, 14, 15]), 0)
        store.insert("conversions", kind="booked_call", source="google_calendar", external_id=f"demo-call-{i}",
                     email=f"lead{i}@example.com", code="p14", channel=rnd.choice(["instagram", "tiktok", "youtube"]),
                     package_id=14, occurred_at=_at(rnd.uniform(0.5, 4.5), 20), scheduled_for=scheduled,
                     title="Discovery call", meta=S)
    for i, amount in enumerate([450000, 450000, 450000, 250000, 250000]):
        store.insert("conversions", kind="revenue", source="stripe", external_id=f"demo-sale-{i}",
                     email=f"lead{i}@example.com", code="p14", package_id=14, amount_cents=amount, currency="usd",
                     occurred_at=_at(rnd.uniform(0.2, 3.5), 16), meta=S)
    for pkg, calls, revenue in ((9, 4, [450000]), (5, 2, []), (3, 1, [250000])):
        for i in range(calls):
            store.insert("conversions", kind="booked_call", source="google_calendar", external_id=f"demo-c{pkg}-{i}",
                         code=f"p{pkg}", package_id=pkg, occurred_at=_at(30 - pkg * 1.5), title="Discovery call", meta=S)
        for i, amt in enumerate(revenue):
            store.insert("conversions", kind="revenue", source="stripe", external_id=f"demo-s{pkg}-{i}", code=f"p{pkg}",
                         package_id=pkg, amount_cents=amt, currency="usd", occurred_at=_at(28 - pkg), meta=S)

    # This week's drafts: 3 scripts, 5 LinkedIn posts, 1 newsletter -----------------------
    scripts = ["3 AI tools that replace a team", "I built a client proposal in 5 minutes", "Before vs after using this SaaS"]
    linkedin = ["The one-person marketing department", "Why my content calendar runs itself",
                "Human-in-the-loop is the feature", "What a 24-person team costs vs 36 agents", "The morning brief I read in 60s"]
    draft_ids = {}
    for t in scripts:
        draft_ids[t] = store.insert("drafts", kind="short_form_script", title=t, week=week, status="ready", meta=S,
                                    body=f"HOOK: {t}\nVO: Here's how one person ships a week of content before lunch.")
    for t in linkedin:
        draft_ids[t] = store.insert("drafts", kind="linkedin_post", title=t, week=week, status="ready", meta=S,
                                    body=f"{t}\n\nMost founders think content is a volume game...")
    draft_ids["nl"] = store.insert("drafts", kind="newsletter", title="3 AI wins from this week", week=week,
                                   status="ready", meta=S, body="Subject: 3 AI wins from this week\n\n1. ...")

    # Waiting on you: 3 packages at the approval desk --------------------------------------
    pending = [
        ("reel", "3 AI tools that replace a team", ["instagram", "tiktok", "youtube", "linkedin"],
         [draft_ids[scripts[0]]], {"instagram": "3 AI tools that replace a team ↓ Comment LOOP and I'll send you the stack.",
                                   "tiktok": "3 AI tools that replace a team #ai #automation",
                                   "youtube": {"title": "3 AI tools that replace a team", "description": "The stack I use. Comment LOOP."},
                                   "linkedin": "Three tools. One person. A team's worth of output."}, None),
        ("linkedin_post", "The one-person marketing department", ["linkedin"], [draft_ids[linkedin[0]]],
         {"linkedin": "I run marketing alone.\n\nNot because I can't hire. Because 36 agents do the work and I approve it."}, None),
        ("newsletter", "3 AI wins from this week", ["email"], [draft_ids["nl"]], {},
         {"subject": "3 AI wins from this week", "html": "<h1>3 AI wins from this week</h1><p>...</p>"}),
    ]
    for kind, title, chans, dids, caps, email in pending:
        pid = store.insert("packages", title=title, kind=kind, draft_ids=dids, asset_ids=[], channels=chans,
                           captions=caps, email=email, status="pending_approval", publish_at=None)
        store.update("packages", pid, code=f"p{pid}")
        for d in dids:
            store.update("drafts", d, status="in_review")

    # Next week's queue: 4 of them came back from the winners -------------------------------
    feedback = ["1 person vs a 24-person team: the real cost breakdown", "What 36 agents actually do all day",
                "The approval desk: why nothing goes live without me", "From reel to booked call: the attribution loop"]
    for t in feedback:
        store.insert("ideas", title=t, angle="Variation on Reel #14, the top 10% post", source="feedback",
                     score=92, week=nxt, parent_package_id=14, status="queued",
                     evidence=["Reel #14: 14 booked calls, $18,500"])
    for t, src, sc in (("Can AI actually run my content? (answering the #1 comment)", "question", 81),
                       ("Claude Code agents, explained in 45 seconds", "trend", 77),
                       ("How I stopped posting every day", "question", 70),
                       ("Higgsfield MCP: video from a prompt", "trend", 64)):
        store.insert("ideas", title=t, source=src, score=sc, week=nxt, status="queued", evidence=S)

    # Comments and keyword DMs ----------------------------------------------------------------
    comments = [
        ("jess.builds", "how do you set this up?? \U0001F525", None, "reply_drafted",
         "Comment LOOP and I'll send you the whole map \U0001F64C", None),
        ("ops.with.omar", "LOOP", "LOOP", "dm_sent", None, _at(0.6, 22)),
        ("sarah.scales", "LOOP please!", "LOOP", "dm_sent", None, _at(0.4, 23)),
        ("kev_agency", "loop \U0001F64F", "LOOP", "dm_sent", None, _at(1.2, 8)),
        ("maya.ops", "Can AI actually run my content?", None, "new", None, None),
        ("tradie.tom", "does this work for a service business or just SaaS?", None, "new", None, None),
    ]
    for i, (author, text, kw, status, reply, dm_at) in enumerate(comments):
        store.insert("comments", channel="instagram", external_id=f"demo-cm-{i}", post_external_id="SAMPLE-14-instagram",
                     author=author, text=text, keyword=kw, status=status, reply_text=reply,
                     dm_text="Here you go! The 36-agent architecture map: https://example.com/map?utm_content=p14" if dm_at else None,
                     dm_sent_at=dm_at, created_at=_at(1, 21), meta=S)

    for actor, action, ref in (("trend-spotter", "research.trends", "12 rising queries"),
                               ("notion-sync", "notion.sync", "9 drafts landed in Notion"),
                               ("voiceover-producer", "asset.add", "narration for draft 1"),
                               ("approval-desk", "approval.request", "package:15"),
                               ("keyword-dm-responder", "comment.keyword_dm", "3 DMs sent"),
                               ("feedback-looper", "idea.add", "+4 ideas added to next week")):
        store.log(actor, action, ref, sample=True)
    store.close()
    return {"database": str(path), "sample": True,
            "open": "python3 -m mkt --demo serve   (then http://localhost:8787)"}
