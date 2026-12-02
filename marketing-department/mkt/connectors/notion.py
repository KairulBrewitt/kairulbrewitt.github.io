"""Notion: drafts and the content queue live in two Notion databases.

`python3 -m mkt notion setup --parent <page-id>` creates both with the right columns.
"""

from __future__ import annotations

import re

from .. import http
from ..config import env, need

API = "https://api.notion.com/v1"


def _h() -> dict:
    token = need("Notion", "NOTION_TOKEN")
    return {"Authorization": f"Bearer {token}", "Notion-Version": env("NOTION_VERSION", "2022-06-28")}


def _sel(*names):
    return {"select": {"options": [{"name": n} for n in names]}}


DRAFTS_SCHEMA = {
    "Name": {"title": {}},
    "Type": _sel("Short-form script", "LinkedIn post", "Newsletter", "Caption set", "Hook set", "X post", "Shot list"),
    "Status": _sel("Draft", "Ready", "In review", "Approved", "Published", "Needs edit"),
    "Week": {"rich_text": {}},
    "mkt ID": {"number": {}},
}
QUEUE_SCHEMA = {
    "Name": {"title": {}},
    "Angle": {"rich_text": {}},
    "Source": _sel("Trend", "Buyer question", "Keyword", "Competitor", "News", "CRM", "Feedback loop", "Manual"),
    "Score": {"number": {}},
    "Week": {"rich_text": {}},
    "Status": _sel("Queued", "In production", "Used", "Dropped"),
    "mkt ID": {"number": {}},
}


def create_database(parent_page_id: str, title: str, schema: dict) -> str:
    r = http.request("POST", f"{API}/databases", headers=_h(), json_body={
        "parent": {"type": "page_id", "page_id": parent_page_id},
        "title": [{"type": "text", "text": {"content": title}}], "properties": schema})
    return r["id"]


def _rt(text: str) -> list:
    text = text or ""
    return [{"type": "text", "text": {"content": text[i:i + 2000]}} for i in range(0, len(text), 2000)] or []


def blocks(body: str) -> list:
    """Markdown-ish text to Notion blocks: #/##/### headings, - bullets, paragraphs."""
    out = []
    for line in (body or "").splitlines():
        if not line.strip():
            continue
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            kind = f"heading_{len(m.group(1))}"
            out.append({"object": "block", "type": kind, kind: {"rich_text": _rt(m.group(2))}})
        elif re.match(r"^\s*[-*•]\s+", line):
            out.append({"object": "block", "type": "bulleted_list_item",
                        "bulleted_list_item": {"rich_text": _rt(re.sub(r"^\s*[-*•]\s+", "", line))}})
        else:
            out.append({"object": "block", "type": "paragraph", "paragraph": {"rich_text": _rt(line)}})
    return out


def create_page(database_id: str, props: dict, body: str = "") -> dict:
    children = blocks(body)
    r = http.request("POST", f"{API}/pages", headers=_h(), json_body={
        "parent": {"database_id": database_id}, "properties": props, "children": children[:100]})
    for i in range(100, len(children), 100):
        http.request("PATCH", f"{API}/blocks/{r['id']}/children", headers=_h(), json_body={"children": children[i:i + 100]})
    return {"id": r["id"], "url": r.get("url")}


def update_page(page_id: str, props: dict) -> None:
    http.request("PATCH", f"{API}/pages/{page_id}", headers=_h(), json_body={"properties": props})


def title(text):
    return {"title": _rt(text[:2000])}


def rich(text):
    return {"rich_text": _rt(text or "")}


def select(name):
    return {"select": {"name": name}}


def number(n):
    return {"number": n}
