"""Instagram Graph API: publish Reels, read comments and DMs, reply, private-reply
(the "Comment LOOP and I'll send it" DM), and pull insights.

Works with either login flavour:
  Facebook Login  -> META_GRAPH_HOST=https://graph.facebook.com (default)
  Instagram Login -> META_GRAPH_HOST=https://graph.instagram.com
"""

from __future__ import annotations

import os
import time

from .. import http
from ..config import env, need


def _base() -> str:
    return f"{env('META_GRAPH_HOST', 'https://graph.facebook.com').rstrip('/')}/{env('META_GRAPH_VERSION', 'v23.0')}"


def _creds() -> tuple[str, str]:
    return need("Instagram", "INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_USER_ID")


def _get(path: str, **params):
    token, _ = _creds()
    return http.request("GET", f"{_base()}/{path}", params={**params, "access_token": token})


def _post(path: str, **form):
    token, _ = _creds()
    return http.request("POST", f"{_base()}/{path}", form={**form, "access_token": token})


def publish_reel(caption: str, video_url: str | None = None, path: str | None = None,
                 share_to_feed: bool = True, cover_url: str | None = None, timeout_s: int = 900) -> dict:
    token, user = _creds()
    fields = {"media_type": "REELS", "caption": caption[:2200], "share_to_feed": str(share_to_feed).lower()}
    if cover_url:
        fields["cover_url"] = cover_url
    if video_url:
        container = _post(f"{user}/media", video_url=video_url, **fields)
    elif path:
        container = _post(f"{user}/media", upload_type="resumable", **fields)
        size = os.path.getsize(path)
        upload_uri = container.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{env('META_GRAPH_VERSION', 'v23.0')}/{container['id']}"
        with open(path, "rb") as fh:
            http.request("POST", upload_uri, data=fh.read(), timeout=900, headers={
                "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    else:
        raise ValueError("publish_reel needs video_url or path")
    cid = container["id"]
    deadline = time.time() + timeout_s
    while True:
        status = _get(cid, fields="status_code,status")
        code = status.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the video: {status.get('status')}")
        if time.time() > deadline:
            raise TimeoutError("Instagram is still processing the video; run publish again later")
        time.sleep(10)
    media = _post(f"{user}/media_publish", creation_id=cid)
    info = _get(media["id"], fields="permalink")
    return {"external_id": media["id"], "url": info.get("permalink")}


def recent_media(limit: int = 25) -> list[dict]:
    _, user = _creds()
    return _get(f"{user}/media", fields="id,caption,timestamp,permalink,media_product_type", limit=limit).get("data", [])


def comments(media_id: str, limit: int = 50) -> list[dict]:
    return _get(f"{media_id}/comments", fields="id,text,username,timestamp,from", limit=limit).get("data", [])


def reply(comment_id: str, text: str) -> dict:
    return _post(f"{comment_id}/replies", message=text)


def private_reply(comment_id: str, text: str) -> dict:
    """DM the commenter. Allowed once per comment, within 7 days of it."""
    token, user = _creds()
    sender = env("INSTAGRAM_MESSAGING_ID", user)
    return http.request("POST", f"{_base()}/{sender}/messages", params={"access_token": token},
                        json_body={"recipient": {"comment_id": comment_id}, "message": {"text": text}})


def conversations(limit: int = 25) -> list[dict]:
    """Recent DM threads (needs instagram_manage_messages)."""
    _, user = _creds()
    owner = env("INSTAGRAM_MESSAGING_ID", user)
    r = _get(f"{owner}/conversations", platform="instagram", limit=limit,
             fields="id,updated_time,messages.limit(10){id,message,from,created_time}")
    out = []
    for conv in r.get("data", []):
        for msg in (conv.get("messages") or {}).get("data", []):
            sender = msg.get("from") or {}
            if str(sender.get("id")) in (str(user), str(owner)):
                continue  # our own messages
            out.append({"id": msg["id"], "text": msg.get("message", ""), "author": sender.get("username"),
                        "author_id": sender.get("id"), "created_at": msg.get("created_time")})
    return out


METRICS = ["views", "reach", "likes", "comments", "shares", "saved"]


def insights(media_id: str) -> dict:
    r = _get(f"{media_id}/insights", metric=",".join(METRICS))
    out = {}
    for item in r.get("data", []):
        values = item.get("values") or [{}]
        out[item["name"]] = item.get("total_value", {}).get("value", values[0].get("value", 0))
    return {"views": out.get("views", 0), "likes": out.get("likes", 0), "comments": out.get("comments", 0),
            "shares": out.get("shares", 0), "saves": out.get("saved", 0), "raw": out}
