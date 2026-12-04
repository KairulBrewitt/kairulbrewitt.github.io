import hashlib
import hmac
import re
import time
import unittest
from datetime import timedelta
from unittest import mock

from helpers import DeptTestCase

from mkt import brief, content, create, engage, publish, store, track, util
from mkt.config import AGENTS_DIR
from mkt.connectors import slack

BUSINESS = {
    "business_name": "Test Studio",
    "offer": {"booking_url": "https://cal.example.com/discovery", "payment_url": "https://buy.stripe.com/abc"},
    "lead_magnet": {"keyword": "LOOP", "name": "The map", "url": "https://example.com/map"},
}


def _approve_ready(pkg_id, approver="kai"):
    publish.request_approval(pkg_id)
    return publish.decide(pkg_id, "approve", approver, "dashboard")


class UtilTests(DeptTestCase):
    business_overrides = BUSINESS

    def test_tracked_link_carries_post_code(self):
        link = util.tracked_link("https://cal.example.com/d?ref=x", "p14", "instagram", campaign="2026-W49")
        self.assertIn("ref=x", link)
        self.assertIn("utm_content=p14", link)
        self.assertIn("utm_source=instagram", link)
        self.assertEqual(util.utm_from_text(f"booked via {link} today")["utm_content"], "p14")

    def test_payment_link_uses_client_reference_id(self):
        self.assertEqual(util.payment_link("https://buy.stripe.com/abc", "p3"), "https://buy.stripe.com/abc?client_reference_id=p3")

    def test_parse_iso_variants(self):
        self.assertEqual(util.iso(util.parse_iso("2026-01-02T03:04:05+0000")), "2026-01-02T03:04:05Z")
        self.assertEqual(util.iso(util.parse_iso("2026-01-02T03:04:05Z")), "2026-01-02T03:04:05Z")
        self.assertEqual(util.iso(util.parse_iso(1767323045)), util.iso(util.parse_iso(1767323045000)))
        self.assertIsNone(util.parse_iso(""))

    def test_env_parser_ignores_inline_comments(self):
        from mkt.config import _parse_env
        parsed = _parse_env("A=\nB=   # only for buttons\nC=PUBLIC # note\nD='x # kept'\nexport E=1\nF=https://x.com/#frag\n# G=1")
        self.assertEqual(parsed, {"A": "", "B": "", "C": "PUBLIC", "D": "x # kept", "E": "1", "F": "https://x.com/#frag"})

    def test_is_question(self):
        self.assertTrue(util.is_question("how do you set this up"))
        self.assertTrue(util.is_question("price?"))
        self.assertFalse(util.is_question("love this 🔥"))


class ContentTests(DeptTestCase):
    business_overrides = BUSINESS

    def test_feedback_ideas_go_to_next_week_and_research_ideas_to_this_week(self):
        a = content.idea_add("From a winner", source="feedback", parent_package_id=1)
        b = content.idea_add("From a trend", source="trend")
        self.assertEqual(a["week"], util.next_week_label())
        self.assertEqual(b["week"], util.week_label())

    def test_drafts_cannot_be_marked_approved_by_an_agent(self):
        d = content.draft_add("linkedin_post", "Hello", "body")
        with self.assertRaises(PermissionError):
            content.draft_update(d["id"], status="approved")

    def test_draft_kind_is_validated(self):
        with self.assertRaises(ValueError):
            content.draft_add("tweetstorm", "x", "y")

    def test_week_summary_counts_ready_drafts(self):
        for _ in range(3):
            content.draft_add("short_form_script", "s", "b", status="ready")
        for _ in range(5):
            content.draft_add("linkedin_post", "l", "b", status="ready")
        content.draft_add("newsletter", "n", "b", status="ready")
        content.draft_add("linkedin_post", "not yet", "b")
        self.assertEqual(content.week_summary()["ready"], 9)


class GateTests(DeptTestCase):
    """Nothing goes live without a human, and nothing changes after they approve."""
    business_overrides = BUSINESS

    def _package(self, text="Read this {link}"):
        d = content.draft_add("linkedin_post", "Post", "Body")
        return publish.create_package({"title": "Post", "kind": "linkedin_post", "draft_ids": [d["id"]],
                                       "channels": ["linkedin"], "captions": {"linkedin": text}}), d

    def test_placeholders_become_tracked_links(self):
        pkg, _ = self._package()
        self.assertEqual(pkg["code"], f"p{pkg['id']}")
        self.assertIn(f"utm_content=p{pkg['id']}", pkg["captions"]["linkedin"])
        self.assertIn("utm_source=linkedin", pkg["captions"]["linkedin"])

    def test_unapproved_package_never_publishes(self):
        pkg, _ = self._package()
        publish.request_approval(pkg["id"])
        rep = publish.publish_due()
        self.assertEqual(rep["published"], [])
        self.assertEqual(rep["blocked"], [])  # pending packages aren't even candidates
        rep = publish.publish_due(package_id=pkg["id"])
        self.assertEqual(len(rep["blocked"]), 1)

    def test_agents_cannot_approve(self):
        pkg, _ = self._package()
        publish.request_approval(pkg["id"])
        for via in ("agent", "cli_agent", "", "api"):
            with self.assertRaises(PermissionError):
                publish.decide(pkg["id"], "approve", "claude", via)
        with self.assertRaises(PermissionError):
            publish.decide(pkg["id"], "approve", "", "dashboard")

    def test_terminal_approval_requires_a_tty(self):
        pkg, _ = self._package()
        publish.request_approval(pkg["id"])
        with mock.patch("sys.stdin.isatty", return_value=False):
            with self.assertRaises(PermissionError):
                publish.cli_approve(pkg["id"])

    def test_request_approval_without_slack_points_to_dashboard(self):
        pkg, _ = self._package()
        res = publish.request_approval(pkg["id"])
        self.assertEqual(res["status"], "pending_approval")
        self.assertIn("dashboard", res["note"])

    def test_approved_package_publishes_and_unconnected_channels_are_skipped(self):
        pkg, d = self._package()
        _approve_ready(pkg["id"])
        rep = publish.publish_due()
        self.assertEqual(rep["skipped"][0]["channel"], "linkedin")
        self.assertIn("LINKEDIN_ACCESS_TOKEN", rep["skipped"][0]["reason"])
        self.assertEqual(store.get("packages", pkg["id"])["status"], "published")

    def test_edit_after_approval_voids_it(self):
        pkg, d = self._package()
        _approve_ready(pkg["id"])
        store.update("drafts", d["id"], body="Sneaky change after approval")
        rep = publish.publish_due()
        self.assertIn("changed after it was approved", rep["blocked"][0]["reason"])
        self.assertEqual(store.get("packages", pkg["id"])["status"], "pending_approval")

    def test_scheduled_package_waits(self):
        pkg, _ = self._package()
        _approve_ready(pkg["id"])
        publish.schedule(pkg["id"], util.iso(util.now() + timedelta(hours=3)))
        rep = publish.publish_due()
        self.assertEqual(len(rep["waiting"]), 1)

    def test_publishing_calls_linkedin_with_the_tracked_caption(self):
        self.set_env(LINKEDIN_ACCESS_TOKEN="tok", LINKEDIN_AUTHOR_URN="urn:li:person:abc")
        self.fake.add("POST", "api.linkedin.com/rest/posts", status=201, headers={"x-restli-id": "urn:li:share:9"})
        pkg, _ = self._package()
        _approve_ready(pkg["id"])
        rep = publish.publish_due()
        self.assertEqual(rep["published"][0]["url"], "https://www.linkedin.com/feed/update/urn:li:share:9/")
        body = self.fake.json_body(self.fake.find("/rest/posts")[0])
        self.assertIn(f"utm_content=p{pkg['id']}", body["commentary"])
        self.assertEqual(body["author"], "urn:li:person:abc")

    def test_edit_request_then_revision_goes_back_to_approval(self):
        pkg, d = self._package()
        publish.request_approval(pkg["id"])
        publish.decide(pkg["id"], "edit", "kai", "dashboard", "shorter please")
        self.assertEqual(store.get("drafts", d["id"])["status"], "needs_edit")
        revised = publish.update_package(pkg["id"], {"captions": {"linkedin": "Shorter {link}"}})
        self.assertEqual(revised["status"], "ready")
        self.assertIn("utm_content", revised["captions"]["linkedin"])
        publish.request_approval(pkg["id"])
        self.assertEqual(store.get("packages", pkg["id"])["status"], "pending_approval")

    def test_approved_packages_cannot_be_edited(self):
        pkg, _ = self._package()
        _approve_ready(pkg["id"])
        with self.assertRaises(PermissionError):
            publish.update_package(pkg["id"], {"title": "new"})

    def test_reel_requires_a_final_video(self):
        with self.assertRaises(ValueError):
            publish.create_package({"title": "r", "kind": "reel", "channels": ["instagram"], "captions": {}})


class SlackApprovalTests(DeptTestCase):
    business_overrides = BUSINESS
    env_vars = {"SLACK_BOT_TOKEN": "xoxb-test", "SLACK_APPROVALS_CHANNEL": "C1", "SLACK_APPROVER_IDS": "UKAI"}

    def setUp(self):
        super().setUp()
        self.fake.add("POST", "chat.postMessage", {"ok": True, "channel": "C1", "ts": "100.1"})
        self.fake.add("POST", "chat.update", {"ok": True})
        self.fake.add("POST", "auth.test", {"ok": True, "user_id": "UBOT"})
        d = content.draft_add("linkedin_post", "Post", "Body")
        self.pkg = publish.create_package({"title": "Post", "kind": "linkedin_post", "draft_ids": [d["id"]],
                                           "channels": ["linkedin"], "captions": {"linkedin": "hi"}})
        publish.request_approval(self.pkg["id"])

    def test_card_has_approve_and_edit_buttons(self):
        body = self.fake.json_body(self.fake.find("chat.postMessage")[0])
        actions = [b for b in body["blocks"] if b["type"] == "actions"][0]["elements"]
        self.assertEqual([a["action_id"] for a in actions], ["approve", "edit"])
        self.assertIn(f"Draft #{self.pkg['id']} ready", body["blocks"][0]["text"]["text"])

    def test_bot_reactions_do_not_count(self):
        self.fake.add("POST", "reactions.get", {"ok": True, "message": {"reactions": [
            {"name": "white_check_mark", "users": ["UBOT"]}]}})
        self.fake.add("POST", "conversations.replies", {"ok": True, "messages": []})
        rep = publish.sync_approvals()
        self.assertEqual(rep["approved"], [])
        self.assertEqual(store.get("packages", self.pkg["id"])["status"], "pending_approval")

    def test_approver_reaction_approves(self):
        self.fake.add("POST", "reactions.get", {"ok": True, "message": {"reactions": [
            {"name": "white_check_mark", "users": ["USTRANGER", "UKAI"]}]}})
        publish.sync_approvals()
        p = store.get("packages", self.pkg["id"])
        self.assertEqual((p["status"], p["approved_by"], p["approved_via"]), ("approved", "UKAI", "slack_reaction"))

    def test_thread_reply_requests_edit(self):
        self.fake.add("POST", "reactions.get", {"ok": True, "message": {"reactions": []}})
        self.fake.add("POST", "conversations.replies", {"ok": True, "messages": [
            {"ts": "100.1", "user": "UBOT", "text": "card"}, {"ts": "101.0", "user": "UKAI", "text": "make it punchier"}]})
        publish.sync_approvals()
        p = store.get("packages", self.pkg["id"])
        self.assertEqual(p["status"], "changes_requested")
        self.assertIn("make it punchier", p["edit_notes"])

    def test_edit_button_then_thread_detail_is_captured(self):
        from mkt.server import handle_slack_action
        handle_slack_action({"user": {"id": "UKAI"}, "actions": [{"action_id": "edit", "value": str(self.pkg["id"])}]})
        self.assertEqual(store.get("packages", self.pkg["id"])["status"], "changes_requested")
        self.fake.add("POST", "conversations.replies", {"ok": True, "messages": [
            {"ts": "100.1", "user": "UBOT", "text": "card"},
            {"ts": "100.2", "user": "UBOT", "bot_id": "B1", "text": "Reply in this thread..."},
            {"ts": "102.0", "user": "UKAI", "text": "swap the hook for the $18,500 one"}]})
        publish.sync_approvals()
        p = store.get("packages", self.pkg["id"])
        self.assertEqual(p["status"], "changes_requested")
        self.assertIn("swap the hook", p["edit_notes"])
        publish.sync_approvals()  # same reply isn't appended twice
        self.assertEqual(store.get("packages", self.pkg["id"])["edit_notes"].count("swap the hook"), 1)

    def test_button_from_non_approver_is_refused(self):
        from mkt.server import handle_slack_action
        handle_slack_action({"user": {"id": "USTRANGER"}, "actions": [{"action_id": "approve", "value": str(self.pkg["id"])}]})
        self.assertEqual(store.get("packages", self.pkg["id"])["status"], "pending_approval")
        handle_slack_action({"user": {"id": "UKAI"}, "actions": [{"action_id": "approve", "value": str(self.pkg["id"])}]})
        self.assertEqual(store.get("packages", self.pkg["id"])["approved_via"], "slack_button")

    def test_signature_verification(self):
        secret, ts, body = "shh", str(int(time.time())), b"payload=%7B%7D"
        sig = "v0=" + hmac.new(secret.encode(), b"v0:" + ts.encode() + b":" + body, hashlib.sha256).hexdigest()
        self.assertTrue(slack.verify(secret, ts, body, sig))
        self.assertFalse(slack.verify(secret, ts, body + b"x", sig))
        self.assertFalse(slack.verify("other", ts, body, sig))
        old = str(int(time.time()) - 3600)
        old_sig = "v0=" + hmac.new(secret.encode(), b"v0:" + old.encode() + b":" + body, hashlib.sha256).hexdigest()
        self.assertFalse(slack.verify(secret, old, body, old_sig))


class AttributionTests(DeptTestCase):
    business_overrides = BUSINESS

    def _published(self, title):
        pid = store.insert("packages", title=title, kind="reel", channels=["instagram", "tiktok"], captions={},
                           status="published", draft_ids=[], asset_ids=[])
        store.update("packages", pid, code=f"p{pid}")
        for ch in ("instagram", "tiktok"):
            post = store.insert("posts", package_id=pid, channel=ch, external_id=f"{pid}{ch}", status="posted",
                                posted_at=util.iso(util.now() - timedelta(days=5)))
            store.insert("metrics", post_id=post, captured_at=util.iso(), views=1000, saves=10)
        return pid

    def test_code_email_and_hubspot_attribution(self):
        a, b = self._published("A"), self._published("B")
        store.insert("conversions", kind="booked_call", source="google_calendar", external_id="c1",
                     email="x@y.com", code=f"p{a}", channel="tiktok", occurred_at=util.iso())
        store.insert("conversions", kind="revenue", source="stripe", external_id="s1", email="x@y.com",
                     amount_cents=450000, currency="usd", occurred_at=util.iso())
        store.insert("conversions", kind="booked_call", source="google_calendar", external_id="c2",
                     email="new@lead.com", occurred_at=util.iso())
        store.insert("conversions", kind="booked_call", source="google_calendar", external_id="c3",
                     email="nobody@lead.com", occurred_at=util.iso())
        self.set_env(HUBSPOT_TOKEN="pat")

        def contact(method, url, headers, body):
            email = __import__("json").loads(body)["filterGroups"][0]["filters"][0]["value"]
            if email == "new@lead.com":
                return {"results": [{"properties": {"email": email,
                        "hs_analytics_first_url": f"https://site.com/?utm_source=instagram&utm_content=p{b}"}}]}
            return {"results": []}
        self.fake.add("POST", "/crm/v3/objects/contacts/search", contact)
        rep = track.attribute()
        self.assertEqual((rep["attributed"], rep["unattributed"]), (3, 1))
        sale = store.one("SELECT * FROM conversions WHERE external_id='s1'")
        self.assertEqual((sale["package_id"], sale["channel"]), (a, "tiktok"))  # inherited from the same email's call
        tiktok_post = store.one("SELECT id FROM posts WHERE package_id=? AND channel='tiktok'", a)["id"]
        self.assertEqual(sale["post_id"], tiktok_post)
        self.assertEqual(store.one("SELECT package_id FROM conversions WHERE external_id='c2'")["package_id"], b)

        report = {r["package_id"]: r for r in track.report()}
        self.assertEqual(report[a]["booked_calls"], 1)
        self.assertEqual(report[a]["revenue_cents"], 450000)
        self.assertEqual(track.winners()[0]["package_id"], a)

    def test_stripe_and_calendar_sync(self):
        self.set_env(STRIPE_API_KEY="rk_test", GOOGLE_CLIENT_ID="id", GOOGLE_CLIENT_SECRET="s", GOOGLE_REFRESH_TOKEN="r")
        self.fake.add("POST", "oauth2.googleapis.com/token", {"access_token": "at", "expires_in": 3600})
        self.fake.add("GET", "api.stripe.com/v1/checkout/sessions", {"has_more": False, "data": [
            {"id": "cs_1", "amount_total": 250000, "currency": "usd", "client_reference_id": "p7",
             "customer_details": {"email": "A@B.com"}, "created": 1767000000, "payment_status": "paid", "metadata": {}},
            {"id": "cs_2", "amount_total": 100, "payment_status": "unpaid", "created": 1767000000}]})
        start = util.iso(util.now() + timedelta(hours=2))
        self.fake.add("GET", "/calendar/v3/calendars/primary/events", {"items": [
            {"id": "ev1", "summary": "Discovery call with Sam", "status": "confirmed", "created": util.iso(),
             "start": {"dateTime": start}, "description": "Booked from https://x.com/?utm_source=instagram&utm_content=p7",
             "attendees": [{"email": "me@me.com", "self": True}, {"email": "Sam@Lead.com"}]},
            {"id": "ev2", "summary": "Dentist", "status": "confirmed", "start": {"dateTime": start}}]})
        rep = track.sync_conversions()
        self.assertEqual(rep["added"], 2, rep)
        call = store.one("SELECT * FROM conversions WHERE source='google_calendar'")
        self.assertEqual((call["email"], call["code"], call["channel"]), ("sam@lead.com", "p7", "instagram"))
        sale = store.one("SELECT * FROM conversions WHERE source='stripe'")
        self.assertEqual((sale["code"], sale["email"], sale["amount_cents"]), ("p7", "a@b.com", 250000))
        self.assertEqual(track.sync_conversions()["added"], 0)  # idempotent


class BriefTests(DeptTestCase):
    business_overrides = BUSINESS

    def test_brief_lines(self):
        pid = store.insert("packages", title="1 person, 24-person output", kind="reel", channels=["instagram"],
                           status="published", draft_ids=[], asset_ids=[])
        store.update("packages", pid, code=f"p{pid}")
        today = util.local_now().replace(hour=10, minute=30, second=0, microsecond=0)
        for i in range(3):
            store.insert("conversions", kind="booked_call", source="t", external_id=f"c{i}", package_id=pid,
                         occurred_at=util.iso(), scheduled_for=util.iso(today + timedelta(minutes=45 * i)))
        store.insert("conversions", kind="revenue", source="t", external_id="s", package_id=pid, amount_cents=1850000,
                     currency="usd", occurred_at=util.iso())
        for _ in range(3):
            store.insert("packages", title="p", kind="linkedin_post", channels=["linkedin"], status="pending_approval",
                         draft_ids=[], asset_ids=[])
        b = brief.build()
        self.assertEqual(b["what_worked"]["line"], f"Reel #{pid} → 3 booked calls · $18,500")
        self.assertEqual(b["whats_booked"]["line"], "3 calls today · first at 10:30")
        self.assertEqual(b["whats_next"]["line"], "Approve 3 drafts in the dashboard · 2 min")
        md = brief.markdown(b, "Numbers in hooks won.")
        self.assertIn("1 page · everything else runs itself", md)


class EngageTests(DeptTestCase):
    business_overrides = BUSINESS
    env_vars = {"INSTAGRAM_ACCESS_TOKEN": "t", "INSTAGRAM_USER_ID": "17841"}

    def test_keyword_matching(self):
        self.assertTrue(engage.has_keyword("LOOP"))
        self.assertTrue(engage.has_keyword("loop please!!"))
        self.assertTrue(engage.has_keyword("🔥LOOP🔥"))
        self.assertFalse(engage.has_keyword("loophole"))
        self.assertFalse(engage.has_keyword("in the loopback"))

    def test_sync_then_dm_once(self):
        now = util.iso()
        self.fake.add("GET", "/17841/media", {"data": [{"id": "M1", "timestamp": now}]})
        self.fake.add("GET", "/M1/comments", {"data": [
            {"id": "C1", "text": "LOOP", "username": "ana", "timestamp": now},
            {"id": "C2", "text": "how much does it cost?", "username": "ben", "timestamp": now}]})
        self.fake.add("POST", "/17841/messages", {"recipient_id": "1", "message_id": "m"})
        rep = engage.sync_comments()
        self.assertEqual(rep["added"], 2)
        preview = engage.send_keyword_dms(dry_run=True)
        self.assertEqual(len(preview["sent"]), 1)
        self.assertIn("utm_medium=dm", preview["sent"][0]["text"])
        self.assertIn("Here you go, ana!", preview["sent"][0]["text"])
        engage.send_keyword_dms()
        engage.send_keyword_dms()
        dms = self.fake.find("/17841/messages")
        self.assertEqual(len(dms), 1)
        self.assertEqual(self.fake.json_body(dms[0])["recipient"], {"comment_id": "C1"})

    def test_replies_wait_for_approval(self):
        cid = store.insert("comments", channel="instagram", external_id="C9", text="how?", status="new")
        engage.reply(cid, "Comment LOOP and I'll send it")
        self.assertEqual(store.get("comments", cid)["status"], "reply_drafted")
        self.assertEqual(self.fake.calls, [])
        with self.assertRaises(PermissionError):
            engage.approve_replies(None, "claude", "agent")
        self.fake.add("POST", "/C9/replies", {"id": "r1"})
        engage.approve_replies(None, "kai", "dashboard")
        self.assertEqual(store.get("comments", cid)["status"], "replied")


class CaptionTests(DeptTestCase):
    def test_alignment_to_words_and_ass(self):
        from mkt.connectors.elevenlabs import words_from_alignment
        text = "One reel, booked revenue."
        al = {"characters": list(text), "character_start_times_seconds": [i * 0.1 for i in range(len(text))],
              "character_end_times_seconds": [i * 0.1 + 0.1 for i in range(len(text))]}
        words = words_from_alignment(al)
        self.assertEqual([w[0] for w in words], ["One", "reel,", "booked", "revenue."])
        path = self.tmpdir / "c.ass"
        create.captions_ass(words, path, ["booked"])
        ass = path.read_text()
        self.assertIn("PlayResY: 1920", ass)
        self.assertIn("{\\c&H0000B4F5&}booked", ass)
        dialogues = [line for line in ass.splitlines() if line.startswith("Dialogue")]
        self.assertEqual(len(dialogues), 2)  # "One reel," | "booked revenue."

    def test_narration_strips_markers(self):
        spoken, emphasis = create.narration_parts({"meta": {"narration": "One reel. *$18,500* in *booked revenue*."}})
        self.assertEqual(spoken, "One reel. $18,500 in booked revenue.")
        self.assertEqual(emphasis, ["$18,500", "booked", "revenue"])


class AgentDefinitionTests(unittest.TestCase):
    def test_forty_three_agents_with_valid_frontmatter(self):
        files = sorted(AGENTS_DIR.glob("*.md"))
        self.assertEqual(len(files), 43)
        phases = {}
        for f in files:
            text = f.read_text()
            m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
            self.assertIsNotNone(m, f.name)
            fm = dict(line.split(": ", 1) for line in m.group(1).splitlines())
            self.assertEqual(fm["name"], f.stem)
            self.assertIn(fm["model"], ("inherit", "sonnet", "haiku", "opus"))
            self.assertTrue(fm["description"].startswith('"') and len(fm["description"]) > 60)
            phase = re.search(r"^Phase: (\w+) · step (\d+)", text, re.M)
            self.assertIsNotNone(phase, f.name)
            phases.setdefault(phase.group(1), []).append(int(phase.group(2)))
            self.assertNotIn("mkt approve", text.replace("Never run `mkt approve`", ""), f.name)
        self.assertEqual({k: len(v) for k, v in phases.items()},
                         {"Research": 8, "Write": 10, "Create": 10, "Publish": 9, "Track": 6})
        for steps in phases.values():
            self.assertEqual(sorted(steps), list(range(1, len(steps) + 1)))

    def test_every_mkt_command_in_agents_exists(self):
        from mkt.cli import build_parser
        parser = build_parser()
        sub = next(a for a in parser._actions if a.dest == "command")
        for f in AGENTS_DIR.glob("*.md"):
            for cmd in re.findall(r"python3 -m mkt ([a-z-]+)", f.read_text()):
                self.assertIn(cmd, sub.choices, f"{f.name} uses unknown command {cmd}")


if __name__ == "__main__":
    unittest.main()
