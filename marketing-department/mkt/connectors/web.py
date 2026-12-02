"""Public research sources: Google Trends, search autocomplete, RSS/Atom feeds.

Google Trends has no open official API. Order of preference:
  1. SerpApi's google_trends engine when SERPAPI_KEY is set (reliable),
  2. the endpoints trends.google.com itself calls (free, but rate-limited),
  3. the public "trending now" RSS feed, filtered to your niche terms.
"""

from __future__ import annotations

import http.cookiejar
import json
import re
import urllib.request
import xml.etree.ElementTree as ET

from .. import http as h
from ..config import env

TRENDS = "https://trends.google.com"


def _strip_xssi(text: str) -> dict:
    return json.loads(text[text.index("{"):])


def _trends_opener():
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    h.send("GET", f"{TRENDS}/trends/?geo=US", opener=opener, retries=1)  # sets the NID cookie Trends expects
    return opener


def rising_queries(term: str, geo: str = "US", timeframe: str = "now 7-d") -> list[dict]:
    """[{query, value}] where value is % growth (or 'Breakout')."""
    key = env("SERPAPI_KEY")
    if key:
        r = h.request("GET", "https://serpapi.com/search.json", params={
            "engine": "google_trends", "q": term, "geo": geo, "date": timeframe,
            "data_type": "RELATED_QUERIES", "api_key": key})
        rising = (r.get("related_queries") or {}).get("rising") or []
        return [{"query": x["query"], "value": x.get("extracted_value") or x.get("value")} for x in rising]
    opener = _trends_opener()
    req = {"comparisonItem": [{"keyword": term, "geo": geo, "time": timeframe}], "category": 0, "property": ""}
    explore = h.send("GET", f"{TRENDS}/trends/api/explore", opener=opener,
                     params={"hl": "en-US", "tz": "0", "req": json.dumps(req)})
    widgets = _strip_xssi(explore.content.decode())["widgets"]
    related = next((w for w in widgets if w.get("id") == "RELATED_QUERIES"), None)
    if not related:
        return []
    data = h.send("GET", f"{TRENDS}/trends/api/widgetdata/relatedsearches", opener=opener, params={
        "hl": "en-US", "tz": "0", "req": json.dumps(related["request"]), "token": related["token"]})
    lists = _strip_xssi(data.content.decode())["default"]["rankedList"]
    rising = lists[1]["rankedKeyword"] if len(lists) > 1 else []
    return [{"query": x["query"], "value": x.get("formattedValue") or x.get("value")} for x in rising]


def trending_now(geo: str = "US") -> list[dict]:
    text = h.request("GET", f"{TRENDS}/trending/rss", params={"geo": geo})
    root = ET.fromstring(text.encode() if isinstance(text, str) else text)
    ns = {"ht": "https://trends.google.com/trending/rss"}
    out = []
    for item in root.iter("item"):
        out.append({"query": item.findtext("title"), "traffic": item.findtext("ht:approx_traffic", namespaces=ns),
                    "news": [n.findtext("ht:news_item_title", namespaces=ns) for n in item.findall("ht:news_item", ns)]})
    return out


QUESTION_PREFIXES = ["how to", "how do i", "why", "what is", "is", "can", "best", "vs"]


def autocomplete(seed: str, youtube: bool = False) -> list[str]:
    params = {"client": "firefox", "q": seed}
    if youtube:
        params["ds"] = "yt"
    r = h.request("GET", "https://suggestqueries.google.com/complete/search", params=params)
    if isinstance(r, str):
        r = json.loads(r)
    return list(r[1]) if isinstance(r, list) and len(r) > 1 else []


def question_suggestions(seed: str) -> list[str]:
    seen, out = set(), []
    for prefix in QUESTION_PREFIXES:
        query = f"{seed} {prefix}" if prefix == "vs" else f"{prefix} {seed}"
        for s in autocomplete(query) + autocomplete(query, youtube=True):
            if s.lower() not in seen:
                seen.add(s.lower())
                out.append(s)
    return out


def feed(url: str, limit: int = 20) -> list[dict]:
    raw = h.send("GET", url).content
    root = ET.fromstring(raw)
    items = []
    for item in root.iter():
        tag = item.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        get = {c.tag.split("}")[-1]: c for c in item}
        link = get.get("link")
        href = (link.get("href") or link.text) if link is not None else None
        summary = next((get[k] for k in ("description", "summary", "content") if k in get), None)
        published = next((get[k] for k in ("pubDate", "published", "updated") if k in get), None)
        items.append({
            "title": (get["title"].text or "").strip() if "title" in get else "",
            "url": href,
            "published": published.text if published is not None else None,
            "summary": re.sub(r"<[^>]+>", "", (summary.text or "") if summary is not None else "")[:400],
        })
        if len(items) >= limit:
            break
    return items
