"""Slack: the approval desk (#content-approvals) and where the morning brief lands."""

from __future__ import annotations

import hashlib
import hmac
import time

from .. import http
from ..config import env, need

API = "https://slack.com/api/"


def _token() -> str:
    return need("Slack", "SLACK_BOT_TOKEN")


def call(method: str, json_body: dict | None = None, **form) -> dict:
    headers = {"Authorization": f"Bearer {_token()}"}
    if json_body is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
        r = http.request("POST", API + method, headers=headers, json_body=json_body)
    else:
        r = http.request("POST", API + method, headers=headers, form=form)
    if not r.get("ok"):
        raise RuntimeError(f"Slack {method}: {r.get('error')}")
    return r


def post(channel: str, text: str, blocks: list | None = None, thread_ts: str | None = None) -> dict:
    body = {"channel": channel, "text": text, "unfurl_links": False}
    if blocks:
        body["blocks"] = blocks
    if thread_ts:
        body["thread_ts"] = thread_ts
    return call("chat.postMessage", json_body=body)


def update(channel: str, ts: str, text: str, blocks: list | None = None) -> dict:
    return call("chat.update", json_body={"channel": channel, "ts": ts, "text": text, "blocks": blocks or []})


def reactions(channel: str, ts: str) -> list[dict]:
    r = call("reactions.get", channel=channel, timestamp=ts, full="true")
    return (r.get("message") or {}).get("reactions", [])


def thread_replies(channel: str, ts: str) -> list[dict]:
    r = call("conversations.replies", channel=channel, ts=ts, limit="100")
    return [m for m in r.get("messages", []) if m.get("ts") != ts]


def bot_user_id() -> str:
    return call("auth.test").get("user_id", "")


def approvers() -> set[str]:
    return {x.strip() for x in (env("SLACK_APPROVER_IDS") or "").split(",") if x.strip()}


def verify(signing_secret: str, timestamp: str, body: bytes, signature: str, tolerance: int = 300) -> bool:
    """Slack request signing: v0=HMAC_SHA256(secret, 'v0:{ts}:{body}')."""
    try:
        if abs(time.time() - int(timestamp)) > tolerance:
            return False
    except (TypeError, ValueError):
        return False
    base = b"v0:" + timestamp.encode() + b":" + body
    expected = "v0=" + hmac.new(signing_secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def approval_blocks(pkg: dict, summary: str, thumbs: list[str] | None = None, state: str | None = None) -> list:
    """The card from the video: 'Draft #12 ready: "..."' + thumbnails + Approve & publish / Edit."""
    blocks = [
        {"type": "section", "text": {"type": "mrkdwn",
                                     "text": f"*Draft #{pkg['id']} ready:* “{pkg['title']}”"}},
    ]
    for url in (thumbs or [])[:4]:
        blocks.append({"type": "image", "image_url": url, "alt_text": pkg["title"][:150]})
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": summary}]})
    captions = pkg.get("captions") or {}
    preview = next((v if isinstance(v, str) else v.get("description", "") for v in captions.values()), "")
    if preview:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "> " + preview[:600].replace("\n", "\n> ")}})
    if state:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": state}]})
    else:
        blocks.append({"type": "actions", "block_id": f"pkg_{pkg['id']}", "elements": [
            {"type": "button", "style": "primary", "action_id": "approve", "value": str(pkg["id"]),
             "text": {"type": "plain_text", "text": "Approve & publish"}},
            {"type": "button", "action_id": "edit", "value": str(pkg["id"]),
             "text": {"type": "plain_text", "text": "Edit"}},
        ]})
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text":
                       "No buttons? React :white_check_mark: to approve, or reply in thread with the edit you want."}]})
    return blocks
