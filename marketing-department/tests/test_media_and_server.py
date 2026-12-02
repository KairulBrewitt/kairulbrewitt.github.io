"""A real ffmpeg render end to end, and the dashboard server's access rules."""

import json
import os
import shutil
import subprocess
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from helpers import DeptTestCase

from mkt import config, content, create, publish, server, store


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg not installed")
class AssemblyTests(DeptTestCase):
    def test_clips_voiceover_captions_to_final_vertical_video(self):
        out = self.tmpdir / "out"
        with mock.patch.object(config, "OUT_DIR", out), mock.patch("mkt.util.OUT_DIR", out):
            d = content.draft_add("short_form_script", "Test", "VO: hi", meta={"narration": "One reel *booked* calls"})
            for i, (src, size) in enumerate((("testsrc", "1280x720"), ("smptebars", "720x1280"))):
                clip = self.tmpdir / f"clip{i}.mp4"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{src}=size={size}:rate=25:duration=2",
                                "-pix_fmt", "yuv420p", str(clip)], check=True)
                create.asset_add(d["id"], "video_clip", path=str(clip), provider="test", meta={"order": i})
            vo = self.tmpdir / "vo.mp3"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=330:duration=3",
                            "-af", "volume=0.6", str(vo)], check=True)
            create.asset_add(d["id"], "voiceover", path=str(vo), provider="test", meta={"duration": 3.0})
            ass = self.tmpdir / "c.ass"
            create.captions_ass([("One", 0, .4), ("reel", .4, .8), ("booked", .9, 1.4), ("calls", 1.4, 2.0)], ass, ["booked"])
            create.asset_add(d["id"], "captions", path=str(ass), provider="test")

            res = create.assemble(d["id"])
            info = res["probe"]
            self.assertEqual((info["width"], info["height"]), (1080, 1920))
            self.assertTrue(info["has_audio"])
            self.assertAlmostEqual(info["duration"], 3.0, delta=0.15)
            report = create.qa(d["id"])
            self.assertEqual(report["checks"]["height"], 1920)
            self.assertNotIn("no audio track", report["issues"])

            # a package around the real file: approving then re-rendering voids the approval
            pkg = publish.create_package({"title": "Test", "kind": "reel", "draft_ids": [d["id"]],
                                          "video_asset_id": res["asset"]["id"], "channels": ["instagram"],
                                          "captions": {"instagram": "Comment {keyword}"}})
            self.assertEqual(pkg["captions"]["instagram"], "Comment LOOP")
            publish.request_approval(pkg["id"])
            publish.decide(pkg["id"], "approve", "kai", "dashboard")
            with open(create.resolve(res["asset"]["path"]), "ab") as fh:
                fh.write(b"tamper")
            blocked = publish.publish_due()["blocked"]
            self.assertEqual(len(blocked), 1)


class ServerTests(DeptTestCase):
    def setUp(self):
        super().setUp()
        store.conn()
        self.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        d = content.draft_add("linkedin_post", "Post", "Body")
        self.pkg = publish.create_package({"title": "Post", "kind": "linkedin_post", "draft_ids": [d["id"]],
                                           "channels": ["linkedin"], "captions": {"linkedin": "hi"}})
        publish.request_approval(self.pkg["id"])

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def req(self, path, method="GET", headers=None, body=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method, headers=headers or {},
                                   data=body)
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_dashboard_and_state(self):
        status, html = self.req("/")
        self.assertEqual(status, 200)
        self.assertIn(server.TOKEN.encode(), html)
        status, body = self.req("/api/state")
        state = json.loads(body)
        self.assertEqual(state["approvals"][0]["id"], self.pkg["id"])
        self.assertEqual(len(state["agents"]), 36)

    def test_approve_needs_token(self):
        status, _ = self.req(f"/api/packages/{self.pkg['id']}/approve", "POST", body=b"{}")
        self.assertEqual(status, 403)
        status, body = self.req(f"/api/packages/{self.pkg['id']}/approve", "POST",
                                {"X-MKT-Token": server.TOKEN, "Content-Type": "application/json"}, b"{}")
        self.assertEqual(status, 200, body)
        self.assertEqual(store.get("packages", self.pkg["id"])["approved_via"], "dashboard")

    def test_forwarded_requests_are_refused_without_password(self):
        status, _ = self.req("/api/state", headers={"X-Forwarded-For": "1.2.3.4"})
        self.assertEqual(status, 403)
        status, _ = self.req("/api/state", headers={"Host": "evil.example.com"})
        self.assertEqual(status, 403)

    def test_password_protects_dashboard(self):
        self.set_env(DASHBOARD_PASSWORD="pw")
        self.assertEqual(self.req("/api/state")[0], 401)
        import base64
        auth = "Basic " + base64.b64encode(b"me:pw").decode()
        self.assertEqual(self.req("/api/state", headers={"Authorization": auth, "X-Forwarded-For": "1.2.3.4"})[0], 200)

    def test_media_cannot_escape_out_dir(self):
        self.assertEqual(self.req("/media/../.env")[0], 404)
        self.assertEqual(self.req("/media/%2e%2e/%2e%2e/etc/passwd")[0], 404)

    def test_slack_endpoint_rejects_unsigned(self):
        self.set_env(SLACK_SIGNING_SECRET="shh")
        status, _ = self.req("/slack/interactions", "POST", {"X-Slack-Signature": "v0=bad",
                                                             "X-Slack-Request-Timestamp": "1"}, b"payload=%7B%7D")
        self.assertEqual(status, 401)

    def test_refuses_public_bind_without_password(self):
        with self.assertRaises(PermissionError):
            server.serve("0.0.0.0", 0)


class CliTests(DeptTestCase):
    def test_exit_codes(self):
        import contextlib
        import io
        from mkt.cli import main
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.assertEqual(main(["--db", os.environ["MKT_DB"], "status"]), 0)
        d = content.draft_add("linkedin_post", "P", "B")
        pkg = publish.create_package({"title": "P", "kind": "linkedin_post", "draft_ids": [d["id"]],
                                      "channels": ["linkedin"], "captions": {"linkedin": "x"}})
        publish.request_approval(pkg["id"])
        with mock.patch("sys.stdin.isatty", return_value=False):
            self.assertEqual(main(["--db", os.environ["MKT_DB"], "approve", str(pkg["id"])]), 4)
        self.assertEqual(main(["--db", os.environ["MKT_DB"], "research", "trends"]), 0)  # no niche terms: skipped, not faked


if __name__ == "__main__":
    unittest.main()
