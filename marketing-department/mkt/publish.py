"""Phase 02b, Publish: packages, the human approval gate, and posting everywhere.

The gate is code, not a prompt. A package publishes only when:
  * a human approved it through Slack (button or reaction), the local dashboard,
    or an interactive terminal, and
  * nothing in it (captions, drafts, video file) changed since that approval.
Agents can build and submit packages; they cannot approve them.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys

from . import apps, create, store
from .config import NotConfigured, OUT_DIR, business, env
from .connectors import google, instagram, linkedin, slack, tiktok, x
from .util import iso, now, parse_iso, payment_link, tracked_link

CHANNELS = ["instagram", "tiktok", "youtube", "linkedin", "x", "email"]
KINDS = {"reel": "Reel", "linkedin_post": "LinkedIn post", "x_post": "Post", "newsletter": "Newsletter"}
VIDEO_CHANNELS = {"instagram", "tiktok", "youtube"}
HUMAN_VIA = {"slack_button", "slack_reaction", "slack_thread", "dashboard", "cli"}
APPROVE_REACTIONS = {"white_check_mark", "heavy_check_mark", "ballot_box_with_check"}
EDIT_REACTIONS = {"pencil2", "memo", "pencil"}


def label(pkg: dict) -> str:
    return f"{KINDS.get(pkg['kind'], 'Post')} #{pkg['id']}"


# --- packages ----------------------------------------------------------------

_PLAY_TOKEN = re.compile(r"\{play:([a-z0-9_-]+)\}")


def _fill(text: str, pkg_code: str, channel: str) -> str:
    b = business()
    text = _PLAY_TOKEN.sub(lambda m: apps.link_for(m.group(1), pkg_code, channel), text)
    return (text.replace("{link}", tracked_link(b["offer"]["booking_url"], pkg_code, channel))
                .replace("{pay_link}", payment_link(b["offer"]["payment_url"], pkg_code))
                .replace("{magnet_link}", tracked_link(b["lead_magnet"]["url"], pkg_code, channel))
                .replace("{keyword}", b["lead_magnet"]["keyword"]))


def create_package(spec: dict) -> dict:
    """spec: {title, kind, channels, draft_ids, video_asset_id?, thumbnail_asset_id?,
    captions: {channel: text | {title, description}}, email?: {subject, html, text}, publish_at?}"""
    kind = spec.get("kind", "reel")
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    channels = spec.get("channels") or []
    bad = [c for c in channels if c not in CHANNELS]
    if bad or not channels:
        raise ValueError(f"channels must be a non-empty subset of {', '.join(CHANNELS)}")
    asset_ids = [a for a in (spec.get("video_asset_id"), spec.get("thumbnail_asset_id")) if a]
    if kind == "reel":
        video = store.get("assets", spec.get("video_asset_id"))
        if not video or video["kind"] != "final_video":
            raise ValueError("a reel needs video_asset_id pointing at a final_video asset")
    if "email" in channels and not (spec.get("email") or {}).get("subject"):
        raise ValueError("the email channel needs email.subject and email.html")
    for did in spec.get("draft_ids") or []:
        if not store.get("drafts", did):
            raise ValueError(f"no draft {did}")
    pid = store.insert("packages", title=spec["title"], kind=kind, draft_ids=spec.get("draft_ids") or [],
                       asset_ids=asset_ids, channels=channels, captions={}, email=spec.get("email"),
                       publish_at=spec.get("publish_at"), status="building")
    code = f"p{pid}"
    captions = {}
    for ch, val in (spec.get("captions") or {}).items():
        if isinstance(val, dict):
            captions[ch] = {k: _fill(v, code, ch) if isinstance(v, str) else v for k, v in val.items()}
        else:
            captions[ch] = _fill(val, code, ch)
    email = spec.get("email")
    if email:
        email = {k: _fill(v, code, "email") if isinstance(v, str) else v for k, v in email.items()}
    store.update("packages", pid, code=code, captions=captions, email=email, status="ready")
    for did in spec.get("draft_ids") or []:
        store.update("drafts", did, status="in_review")
    store.log("agent", "package.create", f"package:{pid}", title=spec["title"], channels=channels)
    return store.get("packages", pid)


def update_package(package_id: int, spec: dict) -> dict:
    """Revise a package after a human asked for changes. It then goes back to approval."""
    pkg = store.get("packages", package_id)
    if not pkg:
        raise KeyError(f"no package {package_id}")
    if pkg["status"] not in ("changes_requested", "ready"):
        raise PermissionError(f"package {package_id} is {pkg['status']}; only packages with requested changes can be edited")
    fields = {}
    if "title" in spec:
        fields["title"] = spec["title"]
    if "channels" in spec:
        bad = [c for c in spec["channels"] if c not in CHANNELS]
        if bad or not spec["channels"]:
            raise ValueError(f"channels must be a non-empty subset of {', '.join(CHANNELS)}")
        fields["channels"] = spec["channels"]
    if "draft_ids" in spec:
        fields["draft_ids"] = spec["draft_ids"]
    if "captions" in spec:
        fields["captions"] = {ch: ({k: _fill(v, pkg["code"], ch) if isinstance(v, str) else v for k, v in val.items()}
                                   if isinstance(val, dict) else _fill(val, pkg["code"], ch))
                              for ch, val in spec["captions"].items()}
    if "email" in spec:
        fields["email"] = {k: _fill(v, pkg["code"], "email") if isinstance(v, str) else v for k, v in spec["email"].items()}
    if "video_asset_id" in spec or "thumbnail_asset_id" in spec:
        video = spec.get("video_asset_id", next((a for a in pkg["asset_ids"] if (store.get("assets", a) or {}).get("kind") == "final_video"), None))
        thumb = spec.get("thumbnail_asset_id", next((a for a in pkg["asset_ids"] if (store.get("assets", a) or {}).get("kind") in ("thumbnail", "image")), None))
        fields["asset_ids"] = [a for a in (video, thumb) if a]
    store.update("packages", package_id, status="ready", **fields)
    store.log("agent", "package.revise", f"package:{package_id}", fields=sorted(fields))
    return store.get("packages", package_id)


def packages(status: str | None = None, limit: int = 100) -> list[dict]:
    if status:
        return store.rows("SELECT * FROM packages WHERE status=? ORDER BY id DESC LIMIT ?", status, limit)
    return store.rows("SELECT * FROM packages ORDER BY id DESC LIMIT ?", limit)


def content_hash(pkg: dict) -> str:
    """Fingerprint of everything a human looked at. Any change voids the approval."""
    parts = {k: pkg.get(k) for k in ("title", "kind", "channels", "captions", "email")}
    parts["drafts"] = [(d["id"], d["body"]) for d in
                       (store.get("drafts", i) for i in pkg.get("draft_ids") or []) if d]
    files = []
    for aid in pkg.get("asset_ids") or []:
        a = store.get("assets", aid)
        if not a:
            continue
        p = create.resolve(a.get("path"))
        digest = None
        if p and p.exists():
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for block in iter(lambda: fh.read(1 << 20), b""):
                    h.update(block)
            digest = h.hexdigest()
        files.append((a["id"], a.get("url"), digest))
    parts["assets"] = files
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def summary(pkg: dict) -> str:
    bits = []
    if pkg["kind"] == "reel":
        bits.append("Video")
    elif pkg["kind"] == "newsletter":
        bits.append("Email")
    else:
        bits.append("Text post")
    if pkg.get("captions"):
        bits.append("captions")
    if any(store.one("SELECT 1 FROM assets WHERE draft_id=? AND kind='voiceover'", d) for d in pkg.get("draft_ids") or []):
        bits.append("voiceover")
    n = len(pkg.get("channels") or [])
    bits.append(f"{n} channel{'s' if n != 1 else ''}")
    return " · ".join(bits)


def _thumb_urls(pkg: dict) -> list[str]:
    urls = []
    for aid in pkg.get("asset_ids") or []:
        a = store.get("assets", aid)
        if a and a["kind"] in ("thumbnail", "image") and (a.get("url") or "").startswith("https://"):
            urls.append(a["url"])
    return urls


def request_approval(package_id: int) -> dict:
    pkg = store.get("packages", package_id)
    if not pkg:
        raise KeyError(f"no package {package_id}")
    if pkg["status"] not in ("ready", "changes_requested", "pending_approval"):
        raise ValueError(f"package {package_id} is {pkg['status']}; only ready or revised packages go to approval")
    store.update("packages", package_id, status="pending_approval", approved_by=None, approved_via=None,
                 approved_at=None, approved_hash=None)
    pkg = store.get("packages", package_id)
    result = {"package_id": package_id, "status": "pending_approval", "where": []}
    channel = env("SLACK_APPROVALS_CHANNEL")
    try:
        if not channel:
            raise NotConfigured("Slack approvals channel not set (SLACK_APPROVALS_CHANNEL)")
        msg = slack.post(channel, f"Draft #{pkg['id']} ready: {pkg['title']}",
                         slack.approval_blocks(pkg, summary(pkg), _thumb_urls(pkg)))
        store.update("packages", package_id, slack_channel=msg["channel"], slack_ts=msg["ts"])
        result["where"].append(f"slack {channel}")
    except NotConfigured as e:
        result["note"] = f"{e}. Approve it in the dashboard: python3 -m mkt serve"
    result["where"].append("dashboard")
    store.log("agent", "approval.request", f"package:{package_id}")
    return result


def decide(package_id: int, decision: str, approver: str, via: str, note: str = "") -> dict:
    if via not in HUMAN_VIA:
        raise PermissionError(f"approvals only come from a human channel ({', '.join(sorted(HUMAN_VIA))})")
    if not approver:
        raise PermissionError("an approval must name who approved it")
    pkg = store.get("packages", package_id)
    if not pkg:
        raise KeyError(f"no package {package_id}")
    if pkg["status"] != "pending_approval":
        raise ValueError(f"package {package_id} is {pkg['status']}, not waiting for approval")
    if decision == "approve":
        store.update("packages", package_id, status="approved", approved_by=approver, approved_via=via,
                     approved_at=iso(), approved_hash=content_hash(pkg))
        state = f":white_check_mark: Approved by {_who(approver, via)}. Publishing {_when(pkg)}."
    elif decision == "edit":
        notes = ((pkg.get("edit_notes") or "") + f"\n[{iso()}] {approver}: {note}").strip()
        store.update("packages", package_id, status="changes_requested", edit_notes=notes)
        for did in pkg.get("draft_ids") or []:
            store.update("drafts", did, status="needs_edit")
        state = f":pencil2: Edit requested by {_who(approver, via)}" + (f": {note}" if note else "")
    else:
        raise ValueError("decision is approve or edit")
    store.log(approver, f"approval.{decision}", f"package:{package_id}", via=via, note=note)
    pkg = store.get("packages", package_id)
    if pkg.get("slack_ts"):
        try:
            slack.update(pkg["slack_channel"], pkg["slack_ts"], state,
                         slack.approval_blocks(pkg, summary(pkg), _thumb_urls(pkg), state=state))
        except Exception:
            pass  # the decision stands even if the card can't be refreshed
    return pkg


def _who(approver: str, via: str) -> str:
    return f"<@{approver}>" if via.startswith("slack") else approver


def _when(pkg: dict) -> str:
    at = parse_iso(pkg.get("publish_at"))
    return f"at {at.isoformat(timespec='minutes')}" if at and at > now() else "on the next run"


def cli_approve(package_id: int, decision: str = "approve", note: str = "") -> dict:
    """Terminal approval. Refuses unless a person is at an interactive terminal."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise PermissionError("terminal approval needs an interactive terminal; agents cannot approve")
    pkg = store.get("packages", package_id)
    print(f"{label(pkg)}: {pkg['title']}\n{summary(pkg)}\nchannels: {', '.join(pkg['channels'])}")
    for ch, cap in (pkg.get("captions") or {}).items():
        print(f"\n--- {ch} ---\n{cap if isinstance(cap, str) else json.dumps(cap, indent=2)}")
    answer = input(f"\nType '{decision}' to confirm: ").strip().lower()
    if answer != decision:
        raise PermissionError("not confirmed")
    import getpass
    return decide(package_id, decision, getpass.getuser(), "cli", note)


def sync_approvals() -> dict:
    """Pick up ✅ reactions and thread replies on approval cards (for when Slack buttons can't reach you)."""
    rep = {"approved": [], "edits": [], "skipped": [], "errors": []}
    open_cards = store.rows("SELECT * FROM packages WHERE status IN ('pending_approval','changes_requested') "
                            "AND slack_ts IS NOT NULL")
    if not open_cards:
        return rep
    try:
        bot = slack.bot_user_id()
    except NotConfigured as e:
        rep["skipped"].append(str(e))
        return rep
    allowed = slack.approvers()

    def human(user):
        return user and user != bot and (not allowed or user in allowed)

    for pkg in open_cards:
        try:
            if pkg["status"] == "pending_approval":
                approver = next((u for r in slack.reactions(pkg["slack_channel"], pkg["slack_ts"])
                                 if r["name"] in APPROVE_REACTIONS for u in r.get("users", []) if human(u)), None)
                if approver:
                    decide(pkg["id"], "approve", approver, "slack_reaction")
                    rep["approved"].append(pkg["id"])
                    continue
            key = f"slack_last_reply:{pkg['id']}"
            last = store.kv_get(key, "0")
            notes = [m for m in slack.thread_replies(pkg["slack_channel"], pkg["slack_ts"])
                     if human(m.get("user")) and float(m["ts"]) > float(last) and not m.get("bot_id")]
            if not notes:
                continue
            store.kv_set(key, notes[-1]["ts"])
            text = "\n".join(m.get("text", "") for m in notes)
            if pkg["status"] == "pending_approval":
                decide(pkg["id"], "edit", notes[-1]["user"], "slack_thread", text)
            else:  # they tapped Edit earlier; this is the detail of what to change
                merged = ((pkg.get("edit_notes") or "") + f"\n[{iso()}] {notes[-1]['user']}: {text}").strip()
                store.update("packages", pkg["id"], edit_notes=merged)
                store.log(notes[-1]["user"], "approval.edit_detail", f"package:{pkg['id']}", via="slack_thread")
            rep["edits"].append(pkg["id"])
        except Exception as e:
            rep["errors"].append(f"package {pkg['id']}: {e}")
    return rep


def schedule(package_id: int, when: str) -> dict:
    dt = parse_iso(when)
    if not dt:
        raise ValueError("give an ISO time, e.g. 2026-12-03T11:30:00+11:00")
    store.update("packages", package_id, publish_at=iso(dt))
    return store.get("packages", package_id)


# --- publishing ----------------------------------------------------------------

def gate(pkg: dict) -> None:
    if pkg["status"] not in ("approved", "partially_published"):
        raise PermissionError(f"{label(pkg)} is {pkg['status']}; it needs a human approval first")
    if pkg.get("approved_via") not in HUMAN_VIA or not pkg.get("approved_by"):
        raise PermissionError(f"{label(pkg)} has no human approval on record")
    if pkg.get("approved_hash") != content_hash(pkg):
        store.update("packages", pkg["id"], status="pending_approval", approved_hash=None)
        store.log("mkt", "approval.voided", f"package:{pkg['id']}", reason="content changed after approval")
        raise PermissionError(f"{label(pkg)} changed after it was approved; it is back in the approval queue")


def _caption(pkg: dict, channel: str) -> str:
    cap = (pkg.get("captions") or {}).get(channel) or (pkg.get("captions") or {}).get("default") or pkg["title"]
    return cap if isinstance(cap, str) else cap.get("description") or cap.get("text") or pkg["title"]


def _video(pkg: dict) -> dict | None:
    for aid in pkg.get("asset_ids") or []:
        a = store.get("assets", aid)
        if a and a["kind"] == "final_video":
            return a
    return None


def _public_url(asset: dict) -> str | None:
    if (asset.get("url") or "").startswith("https://"):
        return asset["url"]
    base = env("MEDIA_PUBLIC_BASE_URL")
    path = create.resolve(asset.get("path"))
    if base and path:
        try:
            return base.rstrip("/") + "/" + str(path.resolve().relative_to(OUT_DIR.resolve())).replace("\\", "/")
        except ValueError:
            return None
    return None


def publish_channel(pkg: dict, channel: str) -> dict:
    video = _video(pkg)
    text = _caption(pkg, channel)
    if channel in VIDEO_CHANNELS and not video:
        raise ValueError(f"{channel} needs a video; {label(pkg)} has none")
    if channel == "instagram":
        url = _public_url(video)
        return instagram.publish_reel(text, video_url=url, path=None if url else str(create.local_file(video)))
    if channel == "tiktok":
        return tiktok.publish_video(str(create.local_file(video)), text)
    if channel == "youtube":
        cap = (pkg.get("captions") or {}).get("youtube")
        title = cap.get("title") if isinstance(cap, dict) and cap.get("title") else pkg["title"]
        if "#shorts" not in title.lower():
            title = f"{title[:90]} #Shorts"
        return google.youtube_upload(str(create.local_file(video)), title, text)
    if channel == "linkedin":
        if video:
            return linkedin.post_video(text, str(create.local_file(video)), pkg["title"])
        return linkedin.post_text(text)
    if channel == "x":
        if len(text) > 280 and env("X_LONG_POSTS") != "1":
            raise ValueError(f"X caption is {len(text)} characters (limit 280; set X_LONG_POSTS=1 for Premium)")
        media = [x.upload_video(str(create.local_file(video)))] if video else None
        return x.post(text, media)
    if channel == "email":
        email = pkg.get("email") or {}
        to = env("NEWSLETTER_TO") or env("GMAIL_ADDRESS")
        if not to:
            raise NotConfigured("set NEWSLETTER_TO (your list address or yourself) in .env")
        return google.gmail_create_draft(to, email["subject"], email.get("html", ""), email.get("text", ""))
    raise ValueError(f"unknown channel {channel}")


def publish_due(dry_run: bool = False, package_id: int | None = None) -> dict:
    rep = {"published": [], "failed": [], "skipped": [], "blocked": [], "waiting": []}
    if package_id:
        candidates = [store.get("packages", package_id)]
    else:
        candidates = store.rows("SELECT * FROM packages WHERE status IN ('approved','partially_published') ORDER BY id")
    for pkg in candidates:
        if not pkg:
            continue
        try:
            gate(pkg)
        except PermissionError as e:
            rep["blocked"].append({"package": pkg["id"], "reason": str(e)})
            continue
        at = parse_iso(pkg.get("publish_at"))
        if at and at > now():
            rep["waiting"].append({"package": pkg["id"], "publish_at": pkg["publish_at"]})
            continue
        done = 0
        for ch in pkg["channels"]:
            post_id, _ = store.insert_unique("posts", ("package_id", "channel"), package_id=pkg["id"],
                                             channel=ch, status="queued")
            post = store.get("posts", post_id)
            if post["status"] in ("posted", "skipped"):
                done += 1
                continue
            if dry_run:
                rep["published"].append({"package": pkg["id"], "channel": ch, "dry_run": True})
                continue
            try:
                result = publish_channel(pkg, ch)
                store.update("posts", post_id, status="posted", external_id=result.get("external_id"),
                             url=result.get("url"), posted_at=iso(), error=None, meta=result.get("meta"))
                store.log("mkt", "post.published", f"post:{post_id}", channel=ch, url=result.get("url"))
                rep["published"].append({"package": pkg["id"], "channel": ch, "url": result.get("url")})
                done += 1
            except NotConfigured as e:
                store.update("posts", post_id, status="skipped", error=str(e))
                rep["skipped"].append({"package": pkg["id"], "channel": ch, "reason": str(e)})
                done += 1
            except Exception as e:
                store.update("posts", post_id, status="failed", error=str(e)[:1000])
                store.log("mkt", "post.failed", f"post:{post_id}", channel=ch, error=str(e)[:300])
                rep["failed"].append({"package": pkg["id"], "channel": ch, "error": str(e)[:300]})
        if not dry_run:
            posted = store.scalar("SELECT COUNT(*) FROM posts WHERE package_id=? AND status='posted'", pkg["id"])
            status = "published" if done == len(pkg["channels"]) else ("partially_published" if posted else "approved")
            store.update("packages", pkg["id"], status=status)
            if status == "published":
                for did in pkg.get("draft_ids") or []:
                    store.update("drafts", did, status="published")
                for did in pkg.get("draft_ids") or []:
                    d = store.get("drafts", did)
                    if d and d.get("idea_id"):
                        store.update("ideas", d["idea_id"], status="used")
    return rep


def channel_board(package_id: int) -> list[dict]:
    """The 'Posts everywhere' view: every enabled channel and where this package stands on it."""
    pkg = store.get("packages", package_id)
    posts = {p["channel"]: p for p in store.rows("SELECT * FROM posts WHERE package_id=?", package_id)}
    return [{"channel": ch, "status": (posts.get(ch) or {}).get("status", "queued"),
             "url": (posts.get(ch) or {}).get("url")} for ch in pkg["channels"]]

