"""LinkedIn Posts API (versioned /rest endpoints): text posts and native video posts."""

from __future__ import annotations

import os
import time
import urllib.parse

from .. import http
from ..config import env, need

API = "https://api.linkedin.com/rest"


def _h(extra=None) -> dict:
    token = need("LinkedIn", "LINKEDIN_ACCESS_TOKEN")
    return {"Authorization": f"Bearer {token}", "LinkedIn-Version": env("LINKEDIN_VERSION", "202606"),
            "X-Restli-Protocol-Version": "2.0.0", **(extra or {})}


def _author() -> str:
    _, urn = need("LinkedIn", "LINKEDIN_ACCESS_TOKEN", "LINKEDIN_AUTHOR_URN")
    return urn


def _post_body(text: str, media: dict | None = None) -> dict:
    body = {
        "author": _author(), "commentary": text[:3000], "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False,
    }
    if media:
        body["content"] = {"media": media}
    return body


def _create(body: dict) -> dict:
    resp = http.send("POST", f"{API}/posts", headers=_h(), json_body=body)
    urn = resp.header("x-restli-id") or resp.header("x-linkedin-id")
    return {"external_id": urn, "url": f"https://www.linkedin.com/feed/update/{urn}/" if urn else None}


def post_text(text: str) -> dict:
    return _create(_post_body(text))


def upload_video(path: str, timeout_s: int = 600) -> str:
    size = os.path.getsize(path)
    init = http.request("POST", f"{API}/videos", params={"action": "initializeUpload"}, headers=_h(), json_body={
        "initializeUploadRequest": {"owner": _author(), "fileSizeBytes": size,
                                    "uploadCaptions": False, "uploadThumbnail": False}})["value"]
    etags = []
    with open(path, "rb") as fh:
        blob = fh.read()
    for part in init["uploadInstructions"]:
        resp = http.send("PUT", part["uploadUrl"], data=blob[part["firstByte"]:part["lastByte"] + 1],
                         headers={"Content-Type": "application/octet-stream"}, timeout=900)
        etags.append(resp.header("etag"))
    http.request("POST", f"{API}/videos", params={"action": "finalizeUpload"}, headers=_h(), json_body={
        "finalizeUploadRequest": {"video": init["video"], "uploadToken": init.get("uploadToken", ""),
                                  "uploadedPartIds": etags}})
    urn = init["video"]
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        st = http.request("GET", f"{API}/videos/{urllib.parse.quote(urn, safe='')}", headers=_h())
        if st.get("status") == "AVAILABLE":
            return urn
        if st.get("status") in ("PROCESSING_FAILED",):
            raise RuntimeError(f"LinkedIn could not process the video: {st}")
        time.sleep(8)
    raise TimeoutError("LinkedIn is still processing the video; run publish again later")


def post_video(text: str, path: str, title: str = "") -> dict:
    urn = upload_video(path)
    return _create(_post_body(text, {"title": title[:200], "id": urn}))


def social_stats(post_urn: str) -> dict:
    r = http.request("GET", f"{API}/socialActions/{urllib.parse.quote(post_urn, safe='')}", headers=_h())
    return {"likes": (r.get("likesSummary") or {}).get("totalLikes", 0),
            "comments": (r.get("commentsSummary") or {}).get("aggregatedTotalComments", 0)}
