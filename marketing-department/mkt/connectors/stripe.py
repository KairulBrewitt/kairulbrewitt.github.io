"""Stripe: paid Checkout Sessions are the revenue side of attribution.

Payment Links accept ?client_reference_id=<post code>, which lands on the session,
so a sale traces straight back to the post that sent the buyer.
"""

from __future__ import annotations

from .. import http
from ..config import need

API = "https://api.stripe.com/v1"


def paid_sessions(since_ts: int) -> list[dict]:
    key = need("Stripe", "STRIPE_API_KEY")
    headers = {"Authorization": f"Bearer {key}"}
    out, after = [], None
    while True:
        params = {"limit": 100, "created[gte]": since_ts, "status": "complete"}
        if after:
            params["starting_after"] = after
        r = http.request("GET", f"{API}/checkout/sessions", headers=headers, params=params)
        for s in r.get("data", []):
            if s.get("payment_status") not in ("paid", "no_payment_required"):
                continue
            meta = s.get("metadata") or {}
            out.append({
                "id": s["id"], "amount_cents": s.get("amount_total") or 0, "currency": s.get("currency") or "usd",
                "email": (s.get("customer_details") or {}).get("email"),
                "code": s.get("client_reference_id") or meta.get("utm_content") or meta.get("post"),
                "created": s.get("created"), "metadata": meta,
            })
        if not r.get("has_more") or not r.get("data"):
            return out
        after = r["data"][-1]["id"]
