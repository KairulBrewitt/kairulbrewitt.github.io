"""X API v2 with an OAuth 2.0 user token: posts, chunked video upload, public metrics."""

from __future__ import annotations

import base64
import os
import time

from .. import http
from ..config import NotConfigured, env
from . import tokens

API = "https://api.x.com/2"


def access_token() -> str:
    hit = tokens.cached("x")
    if hit:
        return hit
    client_id = env("X_CLIENT_ID")
    refresh = tokens.refresh_token("x", env("X_REFRESH_TOKEN"))
    if not (client_id and refresh):
        static = env("X_ACCESS_TOKEN")
        if static:
            return static
        raise NotConfigured("X is not connected (run `python3 -m mkt auth x`)")
    headers = {}
    secret = env("X_CLIENT_SECRET")
    if secret:
        headers["Authorization"] = "Basic " + base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    r = http.request("POST", f"{API}/oauth2/token", headers=headers, form={
        "grant_type": "refresh_token", "refresh_token": refresh, "client_id": client_id})
    return tokens.store("x", r["access_token"], r.get("expires_in"), r.get("refresh_token"))


def _h() -> dict:
    return {"Authorization": f"Bearer {access_token()}"}


def post(text: str, media_ids: list[str] | None = None) -> dict:
    body = {"text": text}
    if media_ids:
        body["media"] = {"media_ids": media_ids}
    r = http.request("POST", f"{API}/tweets", headers=_h(), json_body=body)
    tid = r["data"]["id"]
    return {"external_id": tid, "url": f"https://x.com/i/web/status/{tid}"}


def upload_video(path: str, timeout_s: int = 600) -> str:
    size = os.path.getsize(path)
    init = http.request("POST", f"{API}/media/upload/initialize", headers=_h(), json_body={
        "media_type": "video/mp4", "total_bytes": size, "media_category": "tweet_video"})
    media_id = init["data"]["id"]
    chunk = 4 * 1024 * 1024
    with open(path, "rb") as fh:
        index = 0
        while True:
            piece = fh.read(chunk)
            if not piece:
                break
            http.request("POST", f"{API}/media/upload/{media_id}/append", headers=_h(),
                         form={"segment_index": str(index)}, files={"media": ("chunk.mp4", piece, "video/mp4")},
                         timeout=300)
            index += 1
    fin = http.request("POST", f"{API}/media/upload/{media_id}/finalize", headers=_h())
    info = (fin.get("data") or {}).get("processing_info")
    deadline = time.time() + timeout_s
    while info and info.get("state") in ("pending", "in_progress"):
        if time.time() > deadline:
            raise TimeoutError("X is still processing the video; run publish again later")
        time.sleep(info.get("check_after_secs", 5))
        st = http.request("GET", f"{API}/media/upload", headers=_h(), params={"media_id": media_id, "command": "STATUS"})
        info = (st.get("data") or {}).get("processing_info")
    if info and info.get("state") == "failed":
        raise RuntimeError(f"X could not process the video: {info.get('error')}")
    return media_id


def metrics(tweet_ids: list[str]) -> dict:
    r = http.request("GET", f"{API}/tweets", headers=_h(),
                     params={"ids": ",".join(tweet_ids[:100]), "tweet.fields": "public_metrics"})
    return {t["id"]: t.get("public_metrics", {}) for t in r.get("data", [])}
