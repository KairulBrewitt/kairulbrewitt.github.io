"""TikTok Content Posting API: direct post (or send to the TikTok inbox as a draft),
status polling, and video stats.

Unaudited TikTok apps can only post as private (SELF_ONLY); TIKTOK_MODE=inbox
sends the video to your TikTok app to finish and post by hand instead.
"""

from __future__ import annotations

import math
import os
import time

from .. import http
from ..config import NotConfigured, env, need
from . import tokens

API = "https://open.tiktokapis.com"


def access_token() -> str:
    key, secret = need("TikTok", "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET")
    hit = tokens.cached("tiktok")
    if hit:
        return hit
    refresh = tokens.refresh_token("tiktok", env("TIKTOK_REFRESH_TOKEN"))
    if not refresh:
        raise NotConfigured("TikTok is not connected (run `python3 -m mkt auth tiktok`)")
    r = http.request("POST", f"{API}/v2/oauth/token/", form={
        "client_key": key, "client_secret": secret, "grant_type": "refresh_token", "refresh_token": refresh})
    return tokens.store("tiktok", r["access_token"], r.get("expires_in"), r.get("refresh_token"))


def _call(path: str, body: dict, params=None) -> dict:
    r = http.request("POST", f"{API}{path}", params=params, json_body=body, headers={
        "Authorization": f"Bearer {access_token()}", "Content-Type": "application/json; charset=UTF-8"})
    err = (r.get("error") or {}) if isinstance(r, dict) else {}
    if err.get("code") not in (None, "ok"):
        raise RuntimeError(f"TikTok {path}: {err.get('code')} {err.get('message')}")
    return r.get("data") or {}


def creator_info() -> dict:
    return _call("/v2/post/publish/creator_info/query/", {})


def _chunks(size: int) -> tuple[int, int]:
    """TikTok wants 5-64 MB chunks; anything under 64 MB goes up whole.
    The last chunk absorbs the remainder, so the count rounds down."""
    if size <= 64 * 1024 * 1024:
        return size, 1
    chunk = 10 * 1024 * 1024
    return chunk, max(1, math.floor(size / chunk))


def publish_video(path: str, caption: str, timeout_s: int = 900) -> dict:
    size = os.path.getsize(path)
    chunk, count = _chunks(size)
    source = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}
    if env("TIKTOK_MODE", "direct") == "inbox":
        data = _call("/v2/post/publish/inbox/video/init/", {"source_info": source})
        username = None
    else:
        info = creator_info()
        options = info.get("privacy_level_options") or ["SELF_ONLY"]
        wanted = env("TIKTOK_PRIVACY", "PUBLIC_TO_EVERYONE")
        privacy = wanted if wanted in options else options[0]
        username = info.get("creator_username")
        data = _call("/v2/post/publish/video/init/", {
            "post_info": {"title": caption[:2200], "privacy_level": privacy, "disable_duet": False,
                          "disable_comment": False, "disable_stitch": False, "video_cover_timestamp_ms": 1000},
            "source_info": source})
    publish_id, upload_url = data["publish_id"], data["upload_url"]
    with open(path, "rb") as fh:
        blob = fh.read()
    for i in range(count):
        start = i * chunk
        end = size - 1 if i == count - 1 else start + chunk - 1
        http.request("PUT", upload_url, data=blob[start:end + 1], timeout=900, headers={
            "Content-Type": "video/mp4", "Content-Length": str(end - start + 1),
            "Content-Range": f"bytes {start}-{end}/{size}"})
    deadline = time.time() + timeout_s
    while True:
        st = _call("/v2/post/publish/status/fetch/", {"publish_id": publish_id})
        status = st.get("status")
        if status in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
            ids = st.get("publicaly_available_post_id") or st.get("publicly_available_post_id") or []
            vid = str(ids[0]) if ids else publish_id
            url = f"https://www.tiktok.com/@{username}/video/{vid}" if ids and username else None
            return {"external_id": vid, "url": url, "meta": {"publish_id": publish_id, "status": status}}
        if status == "FAILED":
            raise RuntimeError(f"TikTok rejected the upload: {st.get('fail_reason')}")
        if time.time() > deadline:
            raise TimeoutError("TikTok is still processing; run publish again later")
        time.sleep(8)


def video_stats(video_ids: list[str]) -> dict:
    data = _call("/v2/video/query/", {"filters": {"video_ids": video_ids[:20]}},
                 params={"fields": "id,view_count,like_count,comment_count,share_count"})
    return {v["id"]: v for v in data.get("videos", [])}
