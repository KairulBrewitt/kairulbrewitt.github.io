"""Shared test plumbing: a throwaway database, test business settings, and a fake HTTP layer."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from mkt import config, http, store
from mkt.connectors import tokens


class FakeHTTP:
    """Route (method, url substring) -> response. Records every call for assertions."""

    def __init__(self):
        self.routes = []
        self.calls = []

    def add(self, method, fragment, body=None, status=200, headers=None, times=None):
        self.routes.append({"method": method, "fragment": fragment, "body": body, "status": status,
                            "headers": headers or {}, "times": times})
        return self

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": headers, "body": body})
        for r in self.routes:
            if r["method"] == method and r["fragment"] in url and r["times"] != 0:
                if r["times"]:
                    r["times"] -= 1
                payload = r["body"](method, url, headers, body) if callable(r["body"]) else r["body"]
                if isinstance(payload, (dict, list)):
                    payload = json.dumps(payload).encode()
                elif isinstance(payload, str):
                    payload = payload.encode()
                return r["status"], {k.lower(): v for k, v in r["headers"].items()}, payload or b""
        raise AssertionError(f"unexpected request {method} {url}")

    def find(self, fragment, method=None):
        return [c for c in self.calls if fragment in c["url"] and (method is None or c["method"] == method)]

    @staticmethod
    def json_body(call):
        return json.loads(call["body"])


class DeptTestCase(unittest.TestCase):
    """Each test gets its own database, token cache and business settings, and no real network."""

    business_overrides: dict = {}
    env_vars: dict = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmpdir = Path(self.tmp.name)
        self._saved_env = {}
        base_env = {"MKT_DB": str(self.tmpdir / "test.db")}
        # blank out every credential so a developer's own .env can't leak into tests
        for key in list(os.environ):
            if key.endswith(("_TOKEN", "_KEY", "_SECRET", "_ID", "_CHANNEL", "_URN", "_IDS", "_DB")) or key.startswith(
                    ("SLACK_", "NOTION_", "INSTAGRAM_", "TIKTOK_", "GOOGLE_", "LINKEDIN_", "X_", "STRIPE_", "HUBSPOT_",
                     "ELEVENLABS_", "SERPAPI", "NEWSLETTER", "MEDIA_PUBLIC", "DASHBOARD_", "BOOKED_")):
                base_env.setdefault(key, "")
        for key, val in {**base_env, **self.env_vars}.items():
            self._saved_env[key] = os.environ.get(key)
            os.environ[key] = val
        config._env_loaded = True  # never read the developer's real .env during tests
        store.close()
        self._token_path = tokens.PATH
        tokens.PATH = self.tmpdir / "tokens.json"
        config._business = config._merge(config.DEFAULTS, self.business_overrides)
        self.fake = FakeHTTP()
        http.TRANSPORT = self.fake

    def tearDown(self):
        http.TRANSPORT = None
        store.close()
        tokens.PATH = self._token_path
        config._business = None
        for key, val in self._saved_env.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
        self.tmp.cleanup()

    def set_env(self, **kw):
        for key, val in kw.items():
            self._saved_env.setdefault(key, os.environ.get(key))
            os.environ[key] = val
