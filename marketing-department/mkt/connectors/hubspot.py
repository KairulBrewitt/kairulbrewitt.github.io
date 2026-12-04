"""HubSpot CRM: contact lookups for attribution (first-touch UTMs), booked meetings,
and sales-call notes for audience research."""

from __future__ import annotations

from .. import http
from ..config import env, need
from ..util import utm_from_text

API = "https://api.hubapi.com"
CONTACT_PROPS = ["email", "firstname", "lastname", "hs_analytics_first_url", "hs_analytics_last_url",
                 "hs_analytics_source", "hs_analytics_source_data_1", "hs_analytics_source_data_2"]


def _h() -> dict:
    return {"Authorization": f"Bearer {need('HubSpot', 'HUBSPOT_TOKEN')}"}


def _props() -> list[str]:
    extra = env("HUBSPOT_UTM_CONTENT_PROPERTY")
    return CONTACT_PROPS + ([extra] if extra else [])


def contact_by_email(email: str) -> dict | None:
    r = http.request("POST", f"{API}/crm/v3/objects/contacts/search", headers=_h(), json_body={
        "filterGroups": [{"filters": [{"propertyName": "email", "operator": "EQ", "value": email}]}],
        "properties": _props(), "limit": 1})
    results = r.get("results") or []
    return results[0]["properties"] if results else None


def utm_for(props: dict) -> dict:
    """utm_* for a contact: a dedicated property wins, then first-touch URL, then last-touch URL."""
    extra = env("HUBSPOT_UTM_CONTENT_PROPERTY")
    if extra and props.get(extra):
        return {"utm_content": props[extra]}
    return utm_from_text(props.get("hs_analytics_first_url")) or utm_from_text(props.get("hs_analytics_last_url"))


def _search(obj: str, since_ms: int, props: list[str], date_prop: str = "hs_createdate") -> list[dict]:
    out, after = [], None
    while True:
        body = {"filterGroups": [{"filters": [{"propertyName": date_prop, "operator": "GTE", "value": str(since_ms)}]}],
                "properties": props, "limit": 100,
                "sorts": [{"propertyName": date_prop, "direction": "DESCENDING"}]}
        if after:
            body["after"] = after
        r = http.request("POST", f"{API}/crm/v3/objects/{obj}/search", headers=_h(), json_body=body)
        out += r.get("results", [])
        after = ((r.get("paging") or {}).get("next") or {}).get("after")
        if not after or len(out) >= 1000:
            return out


def meetings_since(since_ms: int) -> list[dict]:
    meetings = _search("meetings", since_ms, ["hs_meeting_title", "hs_meeting_start_time", "hs_createdate"])
    out = []
    for m in meetings:
        assoc = http.request("GET", f"{API}/crm/v4/objects/meetings/{m['id']}/associations/contacts", headers=_h())
        email = None
        for a in assoc.get("results", [])[:1]:
            c = http.request("GET", f"{API}/crm/v3/objects/contacts/{a['toObjectId']}", headers=_h(),
                             params={"properties": ",".join(_props())})
            email = c.get("properties", {}).get("email")
        p = m.get("properties", {})
        out.append({"id": m["id"], "title": p.get("hs_meeting_title"), "start": p.get("hs_meeting_start_time"),
                    "created": p.get("hs_createdate"), "email": email})
    return out


def notes_since(since_ms: int) -> list[dict]:
    notes = _search("notes", since_ms, ["hs_note_body", "hs_timestamp"], date_prop="hs_timestamp")
    return [{"id": n["id"], "text": n.get("properties", {}).get("hs_note_body") or "",
             "created": n.get("properties", {}).get("hs_timestamp")} for n in notes]
