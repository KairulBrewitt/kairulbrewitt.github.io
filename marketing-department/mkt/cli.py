"""`python3 -m mkt <command>`: the interface every agent (and you) uses. Output is JSON."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from .config import CONFIG_DIR, DATA_DIR, ROOT, NotConfigured
from .util import emit


def _body(args) -> str:
    if getattr(args, "body_file", None):
        return Path(args.body_file).read_text()
    if getattr(args, "body", None) == "-":
        return sys.stdin.read()
    return getattr(args, "body", None) or ""


def _json_arg(value):
    if value is None:
        return None
    if isinstance(value, str) and value.startswith("@"):
        return json.loads(Path(value[1:]).read_text())
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def _ids(text: str | None) -> list[int]:
    return [int(x) for x in (text or "").split(",") if x.strip()]


# --- commands ------------------------------------------------------------------

def cmd_init(args):
    for folder in (DATA_DIR, ROOT / "out", ROOT / "work"):
        folder.mkdir(parents=True, exist_ok=True)
    made = []
    for example, target in (("business.example.json", "business.json"), ("brand-voice.example.md", "brand-voice.md")):
        if not (CONFIG_DIR / target).exists():
            shutil.copy(CONFIG_DIR / example, CONFIG_DIR / target)
            made.append(f"config/{target}")
    if not (ROOT / ".env").exists():
        shutil.copy(ROOT / ".env.example", ROOT / ".env")
        os.chmod(ROOT / ".env", 0o600)
        made.append(".env")
    from . import store
    store.conn()
    emit({"created": made, "database": str(store.db_path()),
          "next": ["fill config/business.json and config/brand-voice.md",
                   "add keys to .env (see README), then: python3 -m mkt doctor"]})


SERVICES = [
    ("Slack approval desk", ["SLACK_BOT_TOKEN", "SLACK_APPROVALS_CHANNEL"], "approval-desk, morning-brief"),
    ("Slack buttons", ["SLACK_SIGNING_SECRET"], "approval-desk (button clicks need `mkt serve` on a public URL)"),
    ("Notion", ["NOTION_TOKEN", "NOTION_DRAFTS_DB", "NOTION_QUEUE_DB"], "notion-sync, feedback-looper"),
    ("ElevenLabs", ["ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID"], "voiceover-producer"),
    ("Instagram", ["INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_USER_ID"], "distributor, buyer-question-miner, community-manager"),
    ("TikTok", ["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"], "distributor"),
    ("Google (YouTube, Calendar, Gmail)", ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN"],
     "distributor, email-sender, lead-attributor"),
    ("LinkedIn", ["LINKEDIN_ACCESS_TOKEN", "LINKEDIN_AUTHOR_URN"], "distributor"),
    ("X", ["X_CLIENT_ID", "X_REFRESH_TOKEN"], "distributor"),
    ("Stripe", ["STRIPE_API_KEY"], "revenue-attributor"),
    ("HubSpot", ["HUBSPOT_TOKEN"], "lead-attributor, audience-insights"),
    ("Google Trends via SerpApi (optional)", ["SERPAPI_KEY"], "trend-spotter"),
    ("Public media URL for Instagram (optional)", ["MEDIA_PUBLIC_BASE_URL"], "distributor"),
]


def cmd_doctor(args):
    from .config import business, env
    rows = []
    for name, keys, used_by in SERVICES:
        missing = [k for k in keys if not env(k)]
        rows.append({"service": name, "connected": not missing, "missing": missing, "used_by": used_by})
    b = business()
    config_gaps = [k for k, ok in (("niche_terms", b["niche_terms"]), ("offer.booking_url", b["offer"]["booking_url"]),
                                    ("lead_magnet.url", b["lead_magnet"]["url"]), ("business_name", b["business_name"])) if not ok]
    tools = {"ffmpeg": bool(shutil.which("ffmpeg")), "ffprobe": bool(shutil.which("ffprobe")),
             "claude": bool(shutil.which("claude"))}
    emit({"services": rows, "config_gaps": config_gaps, "tools": tools,
          "higgsfield": "MCP server in .mcp.json; authorise it once inside Claude Code with /mcp"})


def cmd_serve(args):
    from .server import serve
    serve(args.host, args.port)


def cmd_demo(args):
    from . import demo
    emit(demo.seed())
    if args.serve:
        from .server import serve
        serve(args.host, args.port)


def cmd_auth(args):
    from . import auth
    emit(auth.run(args.provider, paste=args.paste, redirect=args.redirect_uri))


def cmd_research(args):
    from . import research
    if args.action == "list":
        emit(research.items(args.kind, args.days, args.limit))
        return
    fn = {"trends": lambda: research.trends(args.terms or None),
          "questions": lambda: research.questions(args.days),
          "keywords": lambda: research.keywords(args.terms or None),
          "news": research.news, "competitors": research.competitors,
          "crm": lambda: research.crm(args.days), "all": lambda: research.run_all(args.days)}[args.action]
    emit(fn())


def cmd_ideas(args):
    from . import content
    if args.action == "add":
        emit(content.idea_add(args.title, args.angle or "", args.source, _json_arg(args.evidence), args.score,
                              args.week, args.parent_package))
    elif args.action == "list":
        emit(content.ideas(args.status, args.week, args.limit))
    elif args.action == "update":
        emit(content.idea_update(args.id, status=args.status, score=args.score, title=args.title, angle=args.angle))


def cmd_drafts(args):
    from . import content, store
    if args.action == "add":
        emit(content.draft_add(args.kind, args.title, _body(args), args.idea, _json_arg(args.meta), args.status, args.week))
    elif args.action == "list":
        emit([{k: v for k, v in d.items() if k != "body" or args.full} for d in
              content.drafts(args.kind, args.status, args.week, args.limit)])
    elif args.action == "show":
        emit(store.get("drafts", args.id))
    elif args.action == "update":
        body = _body(args) if (args.body or args.body_file) else None
        emit(content.draft_update(args.id, body=body, title=args.title, status=args.status, meta=_json_arg(args.meta)))
    elif args.action == "summary":
        emit(content.week_summary(args.week))


def cmd_notion(args):
    from . import content
    from .config import set_env
    if args.action == "setup":
        ids = content.notion_setup(args.parent)
        set_env(ids)
        emit({"created": ids, "wrote_to_env": sorted(ids)})
    else:
        emit(content.notion_sync(args.scope))


def cmd_assets(args):
    from . import create
    if args.action == "add":
        emit(create.asset_add(args.draft, args.kind, args.path, args.url, args.provider, _json_arg(args.meta)))
    else:
        emit(create.assets(args.draft, args.kind))


def cmd_voice(args):
    from . import create
    from .connectors import elevenlabs
    if args.action == "list":
        emit(elevenlabs.voices())
    else:
        emit(create.voiceover(args.draft, args.voice, args.text))


def cmd_video(args):
    from . import create
    if args.action == "assemble":
        emit(create.assemble(args.draft, args.music, args.max_seconds))
    elif args.action == "probe":
        emit(create.probe(args.path))
    elif args.action == "qa":
        emit(create.qa(args.draft))


def cmd_packages(args):
    from . import publish, store
    if args.action == "create":
        emit(publish.create_package(_json_arg(args.spec)))
    elif args.action == "list":
        emit([{**p, "label": publish.label(p), "summary": publish.summary(p)} for p in publish.packages(args.status, args.limit)])
    elif args.action == "show":
        p = store.get("packages", args.id)
        emit({**p, "label": publish.label(p), "summary": publish.summary(p), "board": publish.channel_board(args.id)})
    elif args.action == "update":
        emit(publish.update_package(args.id, _json_arg(args.spec)))
    elif args.action == "schedule":
        emit(publish.schedule(args.id, args.at))
    elif args.action == "board":
        emit(publish.channel_board(args.id))


def cmd_approvals(args):
    from . import publish
    if args.action == "request":
        emit(publish.request_approval(args.id))
    elif args.action == "sync":
        emit(publish.sync_approvals())
    elif args.action == "pending":
        emit([{**p, "label": publish.label(p), "summary": publish.summary(p)}
              for status in ("pending_approval", "changes_requested") for p in publish.packages(status)])


def cmd_approve(args):
    from . import publish
    emit(publish.cli_approve(args.id, "edit" if args.edit else "approve", args.note or ""))


def cmd_publish(args):
    from . import publish
    emit(publish.publish_due(dry_run=args.dry_run, package_id=args.package))


def cmd_comments(args):
    from . import engage
    if args.action == "sync":
        emit(engage.sync_comments(args.days))
    elif args.action == "pending":
        emit(engage.pending(args.limit))
    elif args.action == "reply":
        emit(engage.reply(args.id, args.text))
    elif args.action == "ignore":
        engage.ignore(args.id)
        emit({"ignored": args.id})
    elif args.action == "dms":
        emit(engage.send_keyword_dms(dry_run=args.dry_run))
    elif args.action == "approve-replies":
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise PermissionError("approving replies needs an interactive terminal; agents cannot approve")
        import getpass
        emit(engage.approve_replies(_ids(args.ids) or None, getpass.getuser(), "cli"))


def cmd_track(args):
    from . import track
    fn = {"sync": track.sync_all, "metrics": track.sync_metrics, "conversions": lambda: track.sync_conversions(args.days),
          "attribute": track.attribute, "report": lambda: track.report(args.days),
          "winners": lambda: track.winners(args.top)}[args.action]
    emit(fn())


def cmd_apps(args):
    from . import apps
    if args.action == "list":
        emit([{"id": k, "name": a.get("name"), "package": a.get("package"), "claims": len(a.get("claims", []))}
              for k, a in apps.load_all().items()])
    elif args.action == "show":
        emit(apps.get(args.app))
    elif args.action == "claims":
        emit(apps.claims(args.app, args.tier))
    elif args.action == "link":
        emit({"url": apps.link_for(args.app, args.code, args.channel or "instagram", args.medium, args.campaign)})
    elif args.action == "lint":
        text = Path(args.file).read_text() if args.file else (args.text or sys.stdin.read())
        result = apps.lint(text, args.app, on_screen=args.on_screen)
        emit(result)
        if not result["ok"]:
            sys.exit(2)
    elif args.action == "import-play":
        emit(apps.import_play_csv(Path(args.file).read_bytes(), args.app))


def cmd_brief(args):
    from . import brief
    b = brief.build()
    if args.json:
        emit(b)
    else:
        print(brief.markdown(b, args.note or ""))
    if args.send:
        emit(brief.send(b, args.note or ""))


def cmd_agents(args):
    from .server import agents
    emit(agents())


def cmd_status(args):
    from .server import pipeline
    emit(pipeline())


def cmd_log(args):
    from . import store
    emit(store.rows("SELECT * FROM events ORDER BY id DESC LIMIT ?", args.limit))


# --- parser ----------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mkt", description="The one-person marketing department.")
    p.add_argument("--demo", action="store_true", help="use the sample database (data/demo.db)")
    p.add_argument("--db", help="database path (default data/mkt.db)")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create config, .env and the database").set_defaults(fn=cmd_init)
    d = sub.add_parser("doctor", help="what's connected, what's missing")
    d.set_defaults(fn=cmd_doctor)

    s = sub.add_parser("serve", help="dashboard + Slack approval endpoint")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8787)
    s.set_defaults(fn=cmd_serve)

    s = sub.add_parser("demo", help="fill data/demo.db with clearly-labelled SAMPLE data")
    s.add_argument("--serve", action="store_true")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8787)
    s.set_defaults(fn=cmd_demo)

    s = sub.add_parser("auth", help="OAuth consent for google | linkedin | x | tiktok")
    s.add_argument("provider", choices=["google", "linkedin", "x", "tiktok"])
    s.add_argument("--paste", action="store_true", help="paste the redirect URL instead of catching it locally")
    s.add_argument("--redirect-uri")
    s.set_defaults(fn=cmd_auth)

    s = sub.add_parser("research", help="pull raw signals")
    s.add_argument("action", choices=["trends", "questions", "keywords", "news", "competitors", "crm", "all", "list"])
    s.add_argument("--terms", nargs="*")
    s.add_argument("--kind")
    s.add_argument("--days", type=int, default=14)
    s.add_argument("--limit", type=int, default=200)
    s.set_defaults(fn=cmd_research)

    s = sub.add_parser("ideas", help="the content queue")
    s.add_argument("action", choices=["add", "list", "update"])
    s.add_argument("id", nargs="?", type=int)
    s.add_argument("--title")
    s.add_argument("--angle")
    s.add_argument("--source", default="manual")
    s.add_argument("--evidence", help="JSON list/object, or @file.json")
    s.add_argument("--score", type=float)
    s.add_argument("--week")
    s.add_argument("--status")
    s.add_argument("--parent-package", type=int)
    s.add_argument("--limit", type=int, default=100)
    s.set_defaults(fn=cmd_ideas)

    s = sub.add_parser("drafts", help="scripts, posts, newsletters")
    s.add_argument("action", choices=["add", "list", "show", "update", "summary"])
    s.add_argument("id", nargs="?", type=int)
    s.add_argument("--kind")
    s.add_argument("--title")
    s.add_argument("--body", help="text, or - for stdin")
    s.add_argument("--body-file")
    s.add_argument("--idea", type=int)
    s.add_argument("--meta", help="JSON object, or @file.json")
    s.add_argument("--status")
    s.add_argument("--week")
    s.add_argument("--full", action="store_true", help="include bodies in list output")
    s.add_argument("--limit", type=int, default=200)
    s.set_defaults(fn=cmd_drafts)

    s = sub.add_parser("notion", help="mirror drafts and the queue into Notion")
    s.add_argument("action", choices=["setup", "sync"])
    s.add_argument("--parent", help="Notion page id to create the databases under")
    s.add_argument("--scope", choices=["all", "drafts", "queue"], default="all")
    s.set_defaults(fn=cmd_notion)

    s = sub.add_parser("assets", help="clips, voiceovers, thumbnails, final videos")
    s.add_argument("action", choices=["add", "list"])
    s.add_argument("--draft", type=int)
    s.add_argument("--kind")
    s.add_argument("--path")
    s.add_argument("--url")
    s.add_argument("--provider")
    s.add_argument("--meta", help='JSON, e.g. {"order": 1, "seconds": 4}')
    s.set_defaults(fn=cmd_assets)

    s = sub.add_parser("voice", help="ElevenLabs narration")
    s.add_argument("action", choices=["list", "narrate"])
    s.add_argument("--draft", type=int)
    s.add_argument("--voice")
    s.add_argument("--text")
    s.set_defaults(fn=cmd_voice)

    s = sub.add_parser("video", help="assemble and check the final cut")
    s.add_argument("action", choices=["assemble", "probe", "qa"])
    s.add_argument("--draft", type=int)
    s.add_argument("--music", type=int, help="asset id of a music bed")
    s.add_argument("--max-seconds", type=float)
    s.add_argument("--path")
    s.set_defaults(fn=cmd_video)

    s = sub.add_parser("packages", help="what goes to the approval desk")
    s.add_argument("action", choices=["create", "update", "list", "show", "schedule", "board"])
    s.add_argument("id", nargs="?", type=int)
    s.add_argument("--spec", help="JSON spec or @file.json")
    s.add_argument("--status")
    s.add_argument("--at", help="ISO time to publish")
    s.add_argument("--limit", type=int, default=100)
    s.set_defaults(fn=cmd_packages)

    s = sub.add_parser("approvals", help="send to Slack, pick up decisions")
    s.add_argument("action", choices=["request", "sync", "pending"])
    s.add_argument("id", nargs="?", type=int)
    s.set_defaults(fn=cmd_approvals)

    s = sub.add_parser("approve", help="approve from your own terminal (people only)")
    s.add_argument("id", type=int)
    s.add_argument("--edit", action="store_true", help="request changes instead")
    s.add_argument("--note")
    s.set_defaults(fn=cmd_approve)

    s = sub.add_parser("publish", help="post approved packages that are due")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--package", type=int)
    s.set_defaults(fn=cmd_publish)

    s = sub.add_parser("comments", help="comments, replies, keyword DMs")
    s.add_argument("action", choices=["sync", "pending", "reply", "ignore", "dms", "approve-replies"])
    s.add_argument("id", nargs="?", type=int)
    s.add_argument("--text")
    s.add_argument("--ids")
    s.add_argument("--days", type=int, default=7)
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_comments)

    s = sub.add_parser("track", help="metrics, conversions, attribution, winners")
    s.add_argument("action", choices=["sync", "metrics", "conversions", "attribute", "report", "winners"])
    s.add_argument("--days", type=int)
    s.add_argument("--top", type=float)
    s.set_defaults(fn=cmd_track)

    s = sub.add_parser("apps", help="the apps being marketed: claims, Play links, claims lint, installs import")
    s.add_argument("action", choices=["list", "show", "claims", "link", "lint", "import-play"])
    s.add_argument("--app", help="tabilog | tabiplanner (any id in config/apps/)")
    s.add_argument("--tier", choices=["free", "pro"])
    s.add_argument("--code", help="package code for utm_content")
    s.add_argument("--channel", help="utm_source, e.g. instagram")
    s.add_argument("--medium", default="social")
    s.add_argument("--campaign")
    s.add_argument("--file", help="text file to lint, or the Play Console CSV to import")
    s.add_argument("--text")
    s.add_argument("--on-screen", action="store_true", help="also ban emoji (on-screen text, captions)")
    s.set_defaults(fn=cmd_apps)

    s = sub.add_parser("brief", help="the morning brief")
    s.add_argument("--send", action="store_true", help="post it to Slack")
    s.add_argument("--note", help="one extra line from the morning-brief agent")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_brief)

    sub.add_parser("agents", help="list the agents").set_defaults(fn=cmd_agents)
    sub.add_parser("status", help="pipeline counts").set_defaults(fn=cmd_status)
    s = sub.add_parser("log", help="recent events")
    s.add_argument("--limit", type=int, default=30)
    s.set_defaults(fn=cmd_log)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.db:
        os.environ["MKT_DB"] = args.db
    elif args.demo or args.command == "demo":
        os.environ["MKT_DB"] = str(DATA_DIR / "demo.db")
    if args.command == "track" and args.days is None and args.action == "conversions":
        args.days = 30
    try:
        args.fn(args)
        return 0
    except NotConfigured as e:
        emit({"error": "not_configured", "detail": str(e)})
        return 3
    except PermissionError as e:
        emit({"error": "not_allowed", "detail": str(e)})
        return 4
    except (KeyError, ValueError, FileNotFoundError) as e:
        emit({"error": "bad_input", "detail": str(e).strip("'\"")})
        return 2
    except Exception as e:  # surface API failures as JSON so agents can read them
        emit({"error": type(e).__name__, "detail": str(e)[:2000]})
        return 1
