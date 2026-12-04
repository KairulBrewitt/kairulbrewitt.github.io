"""`python3 -m mkt serve`: the dashboard and the Slack interactivity endpoint.

Local by default. Expose it (cloudflared, ngrok) only if you want Slack's
"Approve & publish" buttons to reach it; set DASHBOARD_PASSWORD first, because
the dashboard can approve posts. /slack/interactions is protected by Slack's
request signature, /media serves only rendered videos and images.
"""

from __future__ import annotations

import base64
import getpass
import hmac
import ipaddress
import json
import mimetypes
import re
import secrets
import threading
import urllib.parse
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import brief, content, engage, publish, store, track
from .config import AGENTS_DIR, OUT_DIR, business, env
from .connectors import slack
from .util import iso, now, week_label

DASHBOARD = Path(__file__).parent / "dashboard" / "index.html"
MEDIA_DIRS = ("video", "images", "thumbnails", "audio")
PHASES = ["Research", "Write", "Create", "Publish", "Track"]


# --- data for the dashboard ------------------------------------------------------

def agents() -> list[dict]:
    out = []
    for path in sorted(AGENTS_DIR.glob("*.md")):
        text = path.read_text()
        m = re.match(r"^---\n(.*?)\n---\n(.*)", text, re.S)
        if not m:
            continue
        meta = {}
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                v = v.strip()
                if v.startswith('"'):
                    try:
                        v = json.loads(v)
                    except ValueError:
                        v = v.strip('"')
                meta[k.strip()] = v
        phase = re.search(r"^Phase:\s*(\w+)", m.group(2), re.M)
        order = re.search(r"^Phase:.*?·\s*step\s*(\d+)", m.group(2), re.M | re.I)
        out.append({"name": meta.get("name", path.stem), "description": meta.get("description", ""),
                    "model": meta.get("model", "inherit"), "phase": phase.group(1) if phase else "Orchestrate",
                    "order": int(order.group(1)) if order else 99})
    rank = {p: i for i, p in enumerate(PHASES)}
    return sorted(out, key=lambda a: (rank.get(a["phase"], 9), a["order"], a["name"]))


def pipeline() -> dict:
    week = week_label()
    since7 = iso(now() - timedelta(days=7))
    q = store.scalar
    return {
        "week": week,
        "research": {"signals": q("SELECT COUNT(*) FROM research_items WHERE week=?", week) or 0,
                     "questions": q("SELECT COUNT(*) FROM research_items WHERE week=? AND kind='question'", week) or 0,
                     "trends": q("SELECT COUNT(*) FROM research_items WHERE week=? AND kind='trend'", week) or 0},
        "write": content.week_summary(week),
        "create": {"videos": q("SELECT COUNT(*) FROM assets WHERE kind='final_video' AND created_at>=?", since7) or 0,
                   "voiceovers": q("SELECT COUNT(*) FROM assets WHERE kind='voiceover' AND created_at>=?", since7) or 0,
                   "clips": q("SELECT COUNT(*) FROM assets WHERE kind IN ('video_clip','motion_graphic','broll') "
                              "AND created_at>=?", since7) or 0},
        "publish": {"pending": q("SELECT COUNT(*) FROM packages WHERE status='pending_approval'") or 0,
                    "approved": q("SELECT COUNT(*) FROM packages WHERE status='approved'") or 0,
                    "posted_7d": q("SELECT COUNT(*) FROM posts WHERE status='posted' AND posted_at>=?", since7) or 0},
        "track": {"calls_7d": q("SELECT COUNT(*) FROM conversions WHERE kind='booked_call' AND occurred_at>=?", since7) or 0,
                  "revenue_7d": q("SELECT COALESCE(SUM(amount_cents),0) FROM conversions WHERE kind='revenue' "
                                  "AND occurred_at>=?", since7) or 0,
                  "attributed": q("SELECT COUNT(*) FROM conversions WHERE package_id IS NOT NULL") or 0,
                  "total": q("SELECT COUNT(*) FROM conversions") or 0},
    }


def _media_url(asset: dict | None) -> str | None:
    if not asset:
        return None
    if (asset.get("url") or "").startswith("http"):
        return asset["url"]
    if asset.get("path"):
        from .create import resolve
        p = resolve(asset["path"])
        try:
            return "/media/" + str(p.resolve().relative_to(OUT_DIR.resolve())).replace("\\", "/")
        except ValueError:
            return None
    return None


def package_view(pkg: dict) -> dict:
    assets = [store.get("assets", a) for a in pkg.get("asset_ids") or []]
    video = next((a for a in assets if a and a["kind"] == "final_video"), None)
    thumbs = [a for a in assets if a and a["kind"] in ("thumbnail", "image")]
    return {"id": pkg["id"], "code": pkg["code"], "label": publish.label(pkg), "title": pkg["title"],
            "kind": pkg["kind"], "status": pkg["status"], "summary": publish.summary(pkg),
            "channels": pkg["channels"], "captions": pkg.get("captions") or {}, "email": pkg.get("email"),
            "publish_at": pkg.get("publish_at"), "approved_by": pkg.get("approved_by"),
            "approved_via": pkg.get("approved_via"), "edit_notes": pkg.get("edit_notes"),
            "video": _media_url(video), "thumbs": [_media_url(t) for t in thumbs],
            "board": publish.channel_board(pkg["id"])}


def state() -> dict:
    week = week_label()
    pending = [package_view(p) for s in ("pending_approval", "changes_requested") for p in publish.packages(s)]
    recent = [package_view(p) for p in store.rows(
        "SELECT * FROM packages WHERE status IN ('published','partially_published','approved') ORDER BY id DESC LIMIT 6")]
    research = {k: store.rows("SELECT id, kind, source, text, score, meta FROM research_items WHERE week=? AND kind=? "
                              "ORDER BY score DESC, id DESC LIMIT 6", week, k)
                for k in ("trend", "question", "keyword", "competitor", "news")}
    return {
        "demo": bool(store.kv_get("demo", False)),
        "business": business().get("business_name") or "",
        "keyword": business()["lead_magnet"]["keyword"],
        "generated_at": iso(),
        "pipeline": pipeline(),
        "brief": brief.build(),
        "approvals": pending,
        "recent": recent,
        "report": track.report()[:30],
        "winners": [w["package_id"] for w in track.winners()],
        "queue": content.ideas("queued", limit=40),
        "drafts": [{k: d[k] for k in ("id", "kind", "title", "status", "week", "notion_page_id")}
                   for d in content.drafts(week=week, limit=60) if d["kind"] != "research_brief"],
        "comments": {"pending": engage.pending(12),
                     "drafted": store.rows("SELECT * FROM comments WHERE status='reply_drafted' ORDER BY id DESC LIMIT 20"),
                     "dms_7d": store.scalar("SELECT COUNT(*) FROM comments WHERE dm_sent_at>=?",
                                            iso(now() - timedelta(days=7))) or 0},
        "research": research,
        "agents": agents(),
        "events": store.rows("SELECT * FROM events ORDER BY id DESC LIMIT 25"),
    }


# --- HTTP ------------------------------------------------------------------------------

TOKEN = secrets.token_urlsafe(24)


class Handler(BaseHTTPRequestHandler):
    server_version = "mkt"

    def log_message(self, fmt, *args):
        if env("MKT_HTTP_LOG"):
            super().log_message(fmt, *args)

    # helpers
    def _send(self, code: int, body: bytes, ctype: str = "application/json", extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj, default=str).encode())

    def _body(self) -> bytes:
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def _is_local(self) -> bool:
        try:
            loopback = ipaddress.ip_address(self.client_address[0]).is_loopback
        except ValueError:
            loopback = False
        forwarded = any(self.headers.get(h) for h in ("X-Forwarded-For", "Forwarded", "Cf-Connecting-Ip", "X-Real-Ip"))
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        return loopback and not forwarded and host in ("localhost", "127.0.0.1", "[::1]", "")

    def _dashboard_allowed(self) -> bool:
        password = env("DASHBOARD_PASSWORD")
        if password:
            auth = self.headers.get("Authorization") or ""
            if auth.startswith("Basic "):
                try:
                    _, _, given = base64.b64decode(auth[6:]).decode().partition(":")
                    return hmac.compare_digest(given, password)
                except Exception:
                    return False
            return False
        return self._is_local()

    def _deny(self):
        if env("DASHBOARD_PASSWORD"):
            self._send(401, b"Password required", "text/plain", {"WWW-Authenticate": 'Basic realm="mkt"'})
        else:
            self._send(403, b"The dashboard only answers on localhost unless DASHBOARD_PASSWORD is set.", "text/plain")

    # routes
    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/healthz":
            return self._json(200, {"ok": True})
        if path.startswith("/media/"):
            return self._media(path[len("/media/"):])
        if not self._dashboard_allowed():
            return self._deny()
        if path in ("/", "/index.html"):
            html = DASHBOARD.read_text().replace("__MKT_TOKEN__", TOKEN)
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        if path == "/api/state":
            return self._json(200, state())
        self._send(404, b"Not found", "text/plain")

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/slack/interactions":
            return self._slack()
        if not self._dashboard_allowed():
            return self._deny()
        if not hmac.compare_digest(self.headers.get("X-MKT-Token") or "", TOKEN):
            return self._json(403, {"error": "bad token"})
        body = json.loads(self._body() or b"{}")
        approver = env("DASHBOARD_APPROVER") or getpass.getuser()
        try:
            m = re.match(r"^/api/packages/(\d+)/(approve|edit)$", path)
            if m:
                pkg = publish.decide(int(m.group(1)), m.group(2), approver, "dashboard", body.get("note", ""))
                return self._json(200, package_view(pkg))
            if path == "/api/replies/approve":
                return self._json(200, engage.approve_replies(body.get("ids") or None, approver, "dashboard"))
        except (PermissionError, ValueError, KeyError) as e:
            return self._json(400, {"error": str(e)})
        self._json(404, {"error": "not found"})

    def _media(self, rel: str):
        rel = urllib.parse.unquote(rel)
        target = (OUT_DIR / rel).resolve()
        allowed = any(str(target).startswith(str((OUT_DIR / d).resolve()) + "/") for d in MEDIA_DIRS)
        if not allowed or not target.is_file():
            return self._send(404, b"Not found", "text/plain")
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self._send(200, target.read_bytes(), ctype)

    def _slack(self):
        raw = self._body()
        secret = env("SLACK_SIGNING_SECRET")
        if not secret or not slack.verify(secret, self.headers.get("X-Slack-Request-Timestamp", ""), raw,
                                          self.headers.get("X-Slack-Signature", "")):
            return self._send(401, b"bad signature", "text/plain")
        form = dict(urllib.parse.parse_qsl(raw.decode()))
        payload = json.loads(form.get("payload") or "{}")
        self._send(200, b"", "text/plain")  # Slack wants an answer within 3 seconds; work continues below
        threading.Thread(target=handle_slack_action, args=(payload,), daemon=True).start()


def handle_slack_action(payload: dict) -> None:
    user = (payload.get("user") or {}).get("id")
    allowed = slack.approvers()
    for action in payload.get("actions") or []:
        try:
            pkg_id = int(action.get("value"))
            if allowed and user not in allowed:
                pkg = store.get("packages", pkg_id)
                slack.post(pkg["slack_channel"], f"<@{user}> isn't on the approver list (SLACK_APPROVER_IDS).",
                           thread_ts=pkg["slack_ts"])
                continue
            if action.get("action_id") == "approve":
                publish.decide(pkg_id, "approve", user, "slack_button")
            elif action.get("action_id") == "edit":
                pkg = publish.decide(pkg_id, "edit", user, "slack_button", "(details to follow in thread)")
                slack.post(pkg["slack_channel"], "Reply in this thread with what to change, and the revision "
                           "agent will pick it up.", thread_ts=pkg["slack_ts"])
        except Exception as e:  # never crash the server on one bad click
            store.log("mkt", "slack.action_failed", str(action.get("value")), error=str(e)[:300])


def serve(host: str = "127.0.0.1", port: int = 8787) -> None:
    if host not in ("127.0.0.1", "localhost", "::1") and not env("DASHBOARD_PASSWORD"):
        raise PermissionError("set DASHBOARD_PASSWORD before binding the dashboard to a non-local address")
    store.conn()
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"Dashboard: http://{'localhost' if host in ('127.0.0.1', '::1') else host}:{port}  "
          f"(Slack interactivity URL: <public-url>/slack/interactions)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
