"""The app layer: Play links that keep their UTMs, the claims lint, and the Play Console import."""

from __future__ import annotations

import json
import urllib.parse

from helpers import DeptTestCase

from mkt import apps, publish, store, track, util
from mkt.config import CONFIG_DIR


def _referrer(url: str) -> dict:
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    return q["id"], dict(urllib.parse.parse_qsl(q["referrer"]))


class AppFilesTest(DeptTestCase):
    def test_both_apps_have_complete_claim_files(self):
        loaded = apps.load_all()
        self.assertEqual({"tabilog", "tabiplanner"}, set(loaded))
        for app in loaded.values():
            for key in ("package", "claims", "neverSay", "houseStyle", "personas"):
                self.assertIn(key, app, f"{app['id']} is missing {key}")
            for rule in app["neverSay"]:
                __import__("re").compile(rule["pattern"])

    def test_committed_business_config_points_at_the_apps(self):
        business = json.loads((CONFIG_DIR / "business.json").read_text())
        self.assertEqual(["tabiplanner", "tabilog"], business["apps"])
        self.assertFalse(business["channels"]["linkedin"])
        self.assertGreater(business["score_weights"]["install"], 0)


class PlayLinkTest(DeptTestCase):
    def test_utms_go_inside_the_referrer(self):
        pkg, ref = _referrer(apps.link_for("tabilog", "p42", "tiktok", campaign="2026-W49"))
        self.assertEqual("com.tabilog.app", pkg)
        self.assertEqual({"utm_source": "tiktok", "utm_medium": "social", "utm_campaign": "2026-W49",
                          "utm_content": "p42"}, ref)

    def test_tracked_link_is_play_aware(self):
        url = util.tracked_link("https://play.google.com/store/apps/details?id=com.tabiplanner.app", "p7", "youtube")
        pkg, ref = _referrer(url)
        self.assertEqual("com.tabiplanner.app", pkg)
        self.assertEqual("p7", ref["utm_content"])
        self.assertNotIn("utm_source=", urllib.parse.urlsplit(url).query.split("referrer=")[0])

    def test_other_links_keep_plain_utms(self):
        url = util.tracked_link("https://example.com/x", "p7", "youtube")
        self.assertIn("utm_content=p7", url)

    def test_caption_placeholder_fills_the_right_app(self):
        text = publish._fill("Get it: {play:tabilog}", "p9", "youtube")
        pkg, ref = _referrer(text.split("Get it: ")[1])
        self.assertEqual(("com.tabilog.app", "p9", "youtube"), (pkg, ref["utm_content"], ref["utm_source"]))


class LintTest(DeptTestCase):
    def test_flags_never_say_and_house_style(self):
        res = apps.lint("TabiPlanner — no ads, with AI that syncs in real time", "tabiplanner")
        rules = {p["rule"] for p in res["problems"]}
        self.assertFalse(res["ok"])
        self.assertIn("no-dashes", rules)
        self.assertIn("never-say:tabiplanner", rules)
        matches = {p["match"].lower() for p in res["problems"]}
        self.assertTrue({"no ads", "ai"} <= matches)

    def test_negated_exchange_rate_is_allowed(self):
        self.assertTrue(apps.lint("Costs as you paid them. No exchange rates.", "tabiplanner")["ok"])
        self.assertFalse(apps.lint("It converts currency for you.", "tabiplanner")["ok"])

    def test_emoji_only_on_screen(self):
        self.assertTrue(apps.lint("Your trip ✈", "tabilog")["ok"])
        self.assertFalse(apps.lint("Your trip ✈", "tabilog", on_screen=True)["ok"])

    def test_tabilog_traps(self):
        for bad in ("No trackers, ever.", "Syncs between phones.", "Now on iPhone"):
            self.assertFalse(apps.lint(bad, "tabilog")["ok"], bad)
        self.assertTrue(apps.lint("Three kids, three budgets, one receipt. Split it in one step.", "tabilog")["ok"])

    def test_unknown_app(self):
        with self.assertRaises(ValueError):
            apps.lint("x", "nope")


class PlayImportTest(DeptTestCase):
    business_overrides = {"score_weights": {"install": 40}}

    def _package(self, code):
        pid = store.insert("packages", title="t", kind="reel", code=code, status="published")
        store.insert("posts", package_id=pid, channel="youtube", status="posted", posted_at=util.iso())
        return pid

    def test_import_attributes_installs_and_is_idempotent(self):
        pid = self._package("p5")
        csv = ("Date,UTM source,UTM campaign,UTM content,Store listing visitors,Store listing acquisitions\n"
               "2026-12-01,youtube,2026-W49,p5,40,6\n"
               "2026-12-01,instagram,2026-W49,,20,3\n"
               "2026-12-02,youtube,2026-W49,p5,10,0\n").encode("utf-16")
        first = apps.import_play_csv(csv, "tabiplanner")
        self.assertEqual({"imported": 2, "attributed": 1, "skipped_rows": 0}, first)
        self.assertEqual(0, apps.import_play_csv(csv, "tabiplanner")["imported"])
        self.assertEqual(6, apps.installs_for_package(pid))
        row = next(r for r in track.report() if r["package_id"] == pid)
        self.assertEqual(6, row["installs"])
        self.assertGreaterEqual(row["score"], 240)

    def test_missing_installs_column_is_reported(self):
        res = apps.import_play_csv(b"Date,Visitors\n2026-12-01,4\n", "tabilog")
        self.assertEqual(0, res["imported"])
        self.assertIn("no installs column", res["error"])
