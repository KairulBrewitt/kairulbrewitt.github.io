"""Google: one OAuth refresh token covers Calendar (what's booked), Gmail (newsletter
drafts) and YouTube (Shorts upload, stats, comments). `python3 -m mkt auth google` makes it."""

from __future__ import annotations

import base64
import os
import urllib.parse
from email.message import EmailMessage

from .. import http
from ..config import env, need
from . import tokens

TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def access_token() -> str:
    client_id, secret, refresh = need("Google", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN")
    hit = tokens.cached("google")
    if hit:
        return hit
    r = http.request("POST", TOKEN_URL, form={
        "client_id": client_id, "client_secret": secret,
        "refresh_token": refresh, "grant_type": "refresh_token"})
    return tokens.store("google", r["access_token"], r.get("expires_in"))


def _h() -> dict:
    return {"Authorization": f"Bearer {access_token()}"}


# --- Calendar -------------------------------------------------------------

def calendar_events(time_min: str, time_max: str) -> list[dict]:
    cal = urllib.parse.quote(env("GOOGLE_CALENDAR_ID", "primary"), safe="")
    url = f"https://www.googleapis.com/calendar/v3/calendars/{cal}/events"
    items, page = [], None
    while True:
        r = http.request("GET", url, headers=_h(), params={
            "timeMin": time_min, "timeMax": time_max, "singleEvents": "true",
            "orderBy": "startTime", "maxResults": 250, "pageToken": page})
        items += r.get("items", [])
        page = r.get("nextPageToken")
        if not page:
            return items


# --- Gmail ----------------------------------------------------------------

def gmail_create_draft(to: str, subject: str, html: str, text: str = "") -> dict:
    msg = EmailMessage()
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text or "This newsletter is best viewed as HTML.")
    msg.add_alternative(html, subtype="html")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    r = http.request("POST", "https://gmail.googleapis.com/gmail/v1/users/me/drafts",
                     headers=_h(), json_body={"message": {"raw": raw}})
    return {"external_id": r.get("id"), "url": "https://mail.google.com/mail/u/0/#drafts"}


# --- YouTube --------------------------------------------------------------

YT = "https://www.googleapis.com/youtube/v3"


def youtube_upload(path: str, title: str, description: str, tags=None, privacy: str | None = None) -> dict:
    size = os.path.getsize(path)
    meta = {
        "snippet": {"title": title[:100], "description": description[:5000], "tags": tags or [], "categoryId": "22"},
        "status": {"privacyStatus": privacy or env("YOUTUBE_PRIVACY", "public"), "selfDeclaredMadeForKids": False},
    }
    start = http.send("POST", "https://www.googleapis.com/upload/youtube/v3/videos",
                      params={"uploadType": "resumable", "part": "snippet,status"},
                      headers={**_h(), "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)},
                      json_body=meta)
    location = start.header("location")
    if not location:
        raise http.HTTPError(start.status, "YouTube did not return an upload URL", "youtube upload")
    with open(path, "rb") as fh:
        video = http.request("PUT", location, headers={**_h(), "Content-Type": "video/mp4"}, data=fh.read(), timeout=900)
    vid = video["id"]
    return {"external_id": vid, "url": f"https://youtube.com/shorts/{vid}"}


def _yt_auth() -> tuple[dict, dict]:
    """Read-only calls use YOUTUBE_API_KEY when set, else the OAuth token."""
    key = env("YOUTUBE_API_KEY")
    return ({}, {"key": key}) if key else (_h(), {})


def youtube_stats(video_ids: list[str]) -> dict:
    out = {}
    headers, extra = _yt_auth()
    for i in range(0, len(video_ids), 50):
        r = http.request("GET", f"{YT}/videos", headers=headers,
                         params={"part": "statistics,snippet", "id": ",".join(video_ids[i:i + 50]), **extra})
        for item in r.get("items", []):
            out[item["id"]] = item
    return out


def youtube_my_channel_id() -> str:
    r = http.request("GET", f"{YT}/channels", headers=_h(), params={"part": "id", "mine": "true"})
    return r["items"][0]["id"]


def youtube_comments(channel_id: str, max_results: int = 100) -> list[dict]:
    r = http.request("GET", f"{YT}/commentThreads", headers=_h(), params={
        "part": "snippet", "allThreadsRelatedToChannelId": channel_id,
        "maxResults": min(max_results, 100), "order": "time", "textFormat": "plainText"})
    out = []
    for item in r.get("items", []):
        top = item["snippet"]["topLevelComment"]
        s = top["snippet"]
        out.append({"id": top["id"], "video_id": s.get("videoId") or item["snippet"].get("videoId"),
                    "author": s.get("authorDisplayName"), "author_id": (s.get("authorChannelId") or {}).get("value"),
                    "text": s.get("textOriginal") or s.get("textDisplay"), "created_at": s.get("publishedAt")})
    return out


def youtube_reply(parent_id: str, text: str) -> dict:
    return http.request("POST", f"{YT}/comments", headers=_h(), params={"part": "snippet"},
                        json_body={"snippet": {"parentId": parent_id, "textOriginal": text}})


def youtube_channel_recent(channel_id: str, limit: int = 10) -> list[dict]:
    """A competitor channel's latest uploads with stats. Costs ~3 quota units."""
    headers, extra = _yt_auth()
    ch = http.request("GET", f"{YT}/channels", headers=headers,
                      params={"part": "contentDetails,snippet", "id": channel_id, **extra})
    if not ch.get("items"):
        return []
    uploads = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    pl = http.request("GET", f"{YT}/playlistItems", headers=headers,
                      params={"part": "contentDetails", "playlistId": uploads, "maxResults": limit, **extra})
    ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
    stats = youtube_stats(ids) if ids else {}
    out = []
    for vid in ids:
        item = stats.get(vid)
        if item:
            out.append({"id": vid, "title": item["snippet"]["title"], "published_at": item["snippet"]["publishedAt"],
                        "channel": item["snippet"]["channelTitle"],
                        "views": int(item["statistics"].get("viewCount", 0)),
                        "likes": int(item["statistics"].get("likeCount", 0)),
                        "comments": int(item["statistics"].get("commentCount", 0))})
    return out
