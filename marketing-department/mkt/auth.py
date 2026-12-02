"""`python3 -m mkt auth <provider>`: run the OAuth consent once, write the tokens to .env.

The redirect URI to register in each developer console is http://127.0.0.1:8765/callback
(override with --redirect-uri; any non-local redirect switches to paste-the-URL mode).
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import http
from .config import env, need, set_env
from .connectors import google, tokens

DEFAULT_REDIRECT = "http://127.0.0.1:8765/callback"

PROVIDERS = {
    "google": {"auth": "https://accounts.google.com/o/oauth2/v2/auth", "token": google.TOKEN_URL,
               "scopes": google.SCOPES, "id": "GOOGLE_CLIENT_ID", "secret": "GOOGLE_CLIENT_SECRET",
               "extra": {"access_type": "offline", "prompt": "consent"}},
    "linkedin": {"auth": "https://www.linkedin.com/oauth/v2/authorization",
                 "token": "https://www.linkedin.com/oauth/v2/accessToken",
                 "scopes": ["openid", "profile", "w_member_social"], "id": "LINKEDIN_CLIENT_ID",
                 "secret": "LINKEDIN_CLIENT_SECRET"},
    "x": {"auth": "https://x.com/i/oauth2/authorize", "token": "https://api.x.com/2/oauth2/token",
          "scopes": ["tweet.read", "tweet.write", "users.read", "media.write", "offline.access"],
          "id": "X_CLIENT_ID", "secret": None, "pkce": "S256"},
    "tiktok": {"auth": "https://www.tiktok.com/v2/auth/authorize/", "token": "https://open.tiktokapis.com/v2/oauth/token/",
               "scopes": ["user.info.basic", "video.publish", "video.upload", "video.list"], "sep": ",",
               "id": "TIKTOK_CLIENT_KEY", "id_param": "client_key", "secret": "TIKTOK_CLIENT_SECRET", "pkce": "hex"},
}


def _capture(redirect: str, expected_state: str, timeout: int = 300) -> dict:
    parsed = urllib.parse.urlsplit(redirect)
    result: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            if q.get("state") == expected_state:
                result.update(q)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h2>Connected. You can close this tab and go back to the terminal.</h2>")
            threading.Thread(target=self.server.shutdown, daemon=True).start()

        def log_message(self, *a):
            pass

    server = HTTPServer((parsed.hostname, parsed.port or 80), Handler)
    timer = threading.Timer(timeout, server.shutdown)
    timer.start()
    server.serve_forever()
    timer.cancel()
    return result


def run(provider: str, paste: bool = False, redirect: str | None = None) -> dict:
    p = PROVIDERS[provider]
    client_id = need(provider, p["id"])
    secret = env(p["secret"]) if p.get("secret") else env("X_CLIENT_SECRET") if provider == "x" else None
    if p.get("secret") and not secret:
        need(provider, p["secret"])
    redirect = redirect or env("OAUTH_REDIRECT_URI") or DEFAULT_REDIRECT
    local = urllib.parse.urlsplit(redirect).hostname in ("127.0.0.1", "localhost")
    state = secrets.token_urlsafe(16)
    verifier = secrets.token_urlsafe(64)
    params = {p.get("id_param", "client_id"): client_id, "redirect_uri": redirect, "response_type": "code",
              "scope": p.get("sep", " ").join(p["scopes"]), "state": state, **p.get("extra", {})}
    if p.get("pkce") == "S256":
        params["code_challenge"] = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        params["code_challenge_method"] = "S256"
    elif p.get("pkce") == "hex":  # TikTok's desktop PKCE uses a hex digest
        params["code_challenge"] = hashlib.sha256(verifier.encode()).hexdigest()
        params["code_challenge_method"] = "S256"
    url = p["auth"] + "?" + urllib.parse.urlencode(params)
    print(f"Open this URL and approve access:\n\n{url}\n")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    if paste or not local:
        pasted = input("Paste the full URL you were redirected to: ").strip()
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(pasted).query))
        if q.get("state") != state:
            raise RuntimeError("state mismatch; start again")
    else:
        print(f"Waiting for the redirect on {redirect} ...")
        q = _capture(redirect, state)
    if "code" not in q:
        raise RuntimeError(f"no authorization code came back: {q.get('error_description') or q.get('error') or 'timed out'}")

    form = {"code": q["code"], "grant_type": "authorization_code", "redirect_uri": redirect}
    headers = {}
    if provider == "tiktok":
        form.update(client_key=client_id, client_secret=secret, code_verifier=verifier)
    elif provider == "x":
        form.update(client_id=client_id, code_verifier=verifier)
        if secret:
            headers["Authorization"] = "Basic " + base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    else:
        form.update(client_id=client_id, client_secret=secret)
    tok = http.request("POST", p["token"], form=form, headers=headers)

    written = {}
    if provider == "google":
        written["GOOGLE_REFRESH_TOKEN"] = tok["refresh_token"]
        tokens.store("google", tok["access_token"], tok.get("expires_in"))
    elif provider == "linkedin":
        written["LINKEDIN_ACCESS_TOKEN"] = tok["access_token"]
        me = http.request("GET", "https://api.linkedin.com/v2/userinfo",
                          headers={"Authorization": f"Bearer {tok['access_token']}"})
        if me.get("sub") and not env("LINKEDIN_AUTHOR_URN"):
            written["LINKEDIN_AUTHOR_URN"] = f"urn:li:person:{me['sub']}"
    elif provider == "x":
        written["X_REFRESH_TOKEN"] = tok["refresh_token"]
        tokens.store("x", tok["access_token"], tok.get("expires_in"), tok.get("refresh_token"))
    elif provider == "tiktok":
        written["TIKTOK_REFRESH_TOKEN"] = tok["refresh_token"]
        tokens.store("tiktok", tok["access_token"], tok.get("expires_in"), tok.get("refresh_token"))
    set_env(written)
    return {"provider": provider, "wrote_to_env": sorted(written)}
