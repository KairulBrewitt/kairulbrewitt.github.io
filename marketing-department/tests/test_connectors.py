"""Request shapes for each outside service, checked against a fake HTTP layer."""

import base64
import json
import unittest
from unittest import mock

from helpers import DeptTestCase

from mkt import config
from mkt.connectors import elevenlabs, google, instagram, notion, stripe, tiktok, tokens, web, x


class InstagramTests(DeptTestCase):
    env_vars = {"INSTAGRAM_ACCESS_TOKEN": "IGT", "INSTAGRAM_USER_ID": "17841"}

    def test_publish_reel_from_url(self):
        self.fake.add("POST", "/17841/media_publish", {"id": "MEDIA9"})
        self.fake.add("POST", "/17841/media", {"id": "CONT1"})
        self.fake.add("GET", "/CONT1", {"status_code": "FINISHED"})
        self.fake.add("GET", "/MEDIA9", {"permalink": "https://instagram.com/reel/abc"})
        res = instagram.publish_reel("Caption", video_url="https://cdn.example.com/v.mp4")
        self.assertEqual(res, {"external_id": "MEDIA9", "url": "https://instagram.com/reel/abc"})
        create = self.fake.find("/17841/media", "POST")[0]["body"].decode()
        self.assertIn("media_type=REELS", create)
        self.assertIn("video_url=https", create)

    def test_publish_reel_resumable_upload(self):
        path = self.tmpdir / "v.mp4"
        path.write_bytes(b"0" * 1000)
        self.fake.add("POST", "/17841/media_publish", {"id": "M2"})
        self.fake.add("POST", "/17841/media", {"id": "C2", "uri": "https://rupload.facebook.com/ig-api-upload/v23.0/C2"})
        self.fake.add("POST", "rupload.facebook.com", {"success": True})
        self.fake.add("GET", "/C2", {"status_code": "FINISHED"})
        self.fake.add("GET", "/M2", {"permalink": "p"})
        instagram.publish_reel("c", path=str(path))
        up = self.fake.find("rupload")[0]
        self.assertEqual(up["headers"]["file_size"], "1000")
        self.assertEqual(up["headers"]["Authorization"], "OAuth IGT")

    def test_insights_mapping(self):
        self.fake.add("GET", "/M1/insights", {"data": [
            {"name": "views", "values": [{"value": 1200}]}, {"name": "saved", "values": [{"value": 30}]},
            {"name": "shares", "total_value": {"value": 7}}]})
        m = instagram.insights("M1")
        self.assertEqual((m["views"], m["saves"], m["shares"]), (1200, 30, 7))


class TikTokTests(DeptTestCase):
    env_vars = {"TIKTOK_CLIENT_KEY": "ck", "TIKTOK_CLIENT_SECRET": "cs", "TIKTOK_REFRESH_TOKEN": "rt"}

    def test_direct_post_flow_and_refresh_rotation(self):
        path = self.tmpdir / "v.mp4"
        path.write_bytes(b"1" * 2048)
        self.fake.add("POST", "/v2/oauth/token/", {"access_token": "AT", "expires_in": 86400, "refresh_token": "RT2"})
        self.fake.add("POST", "creator_info/query", {"data": {"privacy_level_options": ["SELF_ONLY", "PUBLIC_TO_EVERYONE"],
                                                              "creator_username": "me"}, "error": {"code": "ok"}})
        self.fake.add("POST", "/v2/post/publish/video/init/", {"data": {"publish_id": "PUB", "upload_url": "https://up.tiktok/x"},
                                                              "error": {"code": "ok"}})
        self.fake.add("PUT", "up.tiktok", "")
        self.fake.add("POST", "status/fetch", {"data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [7300]},
                                               "error": {"code": "ok"}})
        res = tiktok.publish_video(str(path), "caption #ai")
        self.assertEqual(res["url"], "https://www.tiktok.com/@me/video/7300")
        init = self.fake.json_body(self.fake.find("/video/init/")[0])
        self.assertEqual(init["post_info"]["privacy_level"], "PUBLIC_TO_EVERYONE")
        self.assertEqual(init["source_info"], {"source": "FILE_UPLOAD", "video_size": 2048, "chunk_size": 2048,
                                               "total_chunk_count": 1})
        self.assertEqual(self.fake.find("up.tiktok")[0]["headers"]["Content-Range"], "bytes 0-2047/2048")
        self.assertEqual(tokens.refresh_token("tiktok", None), "RT2")

    def test_chunking_rule(self):
        mb = 1024 * 1024
        self.assertEqual(tiktok._chunks(30 * mb), (30 * mb, 1))
        self.assertEqual(tiktok._chunks(105 * mb), (10 * mb, 10))  # remainder rides on the last chunk


class XTests(DeptTestCase):
    env_vars = {"X_CLIENT_ID": "cid", "X_REFRESH_TOKEN": "r1"}

    def test_post_with_video(self):
        path = self.tmpdir / "v.mp4"
        path.write_bytes(b"2" * 10)
        self.fake.add("POST", "/2/oauth2/token", {"access_token": "XAT", "expires_in": 7200, "refresh_token": "r2"})
        self.fake.add("POST", "/2/media/upload/initialize", {"data": {"id": "MID"}})
        self.fake.add("POST", "/2/media/upload/MID/append", {})
        self.fake.add("POST", "/2/media/upload/MID/finalize", {"data": {"id": "MID"}})
        self.fake.add("POST", "/2/tweets", {"data": {"id": "T1"}})
        media = x.upload_video(str(path))
        res = x.post("hello", [media])
        self.assertEqual(res["url"], "https://x.com/i/web/status/T1")
        self.assertEqual(self.fake.json_body(self.fake.find("/2/tweets")[0]), {"text": "hello", "media": {"media_ids": ["MID"]}})
        self.assertEqual(self.fake.find("/2/tweets")[0]["headers"]["Authorization"], "Bearer XAT")
        self.assertIn(b'name="segment_index"', self.fake.find("/append")[0]["body"])


class GoogleTests(DeptTestCase):
    env_vars = {"GOOGLE_CLIENT_ID": "g", "GOOGLE_CLIENT_SECRET": "s", "GOOGLE_REFRESH_TOKEN": "r"}

    def test_token_is_cached(self):
        self.fake.add("POST", "oauth2.googleapis.com/token", {"access_token": "GAT", "expires_in": 3600})
        self.assertEqual(google.access_token(), "GAT")
        self.assertEqual(google.access_token(), "GAT")
        self.assertEqual(len(self.fake.find("oauth2.googleapis.com")), 1)

    def test_youtube_resumable_upload(self):
        path = self.tmpdir / "v.mp4"
        path.write_bytes(b"3" * 99)
        self.fake.add("POST", "oauth2.googleapis.com/token", {"access_token": "GAT", "expires_in": 3600})
        self.fake.add("POST", "/upload/youtube/v3/videos", "", headers={"Location": "https://upload.example/session1"})
        self.fake.add("PUT", "upload.example/session1", {"id": "YT1"})
        res = google.youtube_upload(str(path), "Title #Shorts", "desc")
        self.assertEqual(res["url"], "https://youtube.com/shorts/YT1")
        meta = self.fake.json_body(self.fake.find("/upload/youtube/v3/videos")[0])
        self.assertEqual(meta["status"]["selfDeclaredMadeForKids"], False)

    def test_gmail_draft_is_mime(self):
        self.fake.add("POST", "oauth2.googleapis.com/token", {"access_token": "GAT", "expires_in": 3600})
        self.fake.add("POST", "/gmail/v1/users/me/drafts", {"id": "D1"})
        google.gmail_create_draft("me@x.com", "3 AI wins", "<h1>Hi</h1>")
        raw = self.fake.json_body(self.fake.find("/drafts")[0])["message"]["raw"]
        mime = base64.urlsafe_b64decode(raw).decode()
        self.assertIn("Subject: 3 AI wins", mime)
        self.assertIn("text/html", mime)


class NotionTests(DeptTestCase):
    env_vars = {"NOTION_TOKEN": "secret_x", "NOTION_DRAFTS_DB": "db1", "NOTION_QUEUE_DB": "db2"}

    def test_sync_creates_pages_once(self):
        from mkt import content, store
        d = content.draft_add("linkedin_post", "Hello", "# Heading\n- bullet\nParagraph", status="ready")
        content.idea_add("Idea", source="feedback", evidence=["Reel #14: 14 calls"])
        self.fake.add("POST", "/v1/pages", lambda *a: {"id": "PAGE", "url": "https://notion.so/PAGE"})
        self.fake.add("PATCH", "/v1/pages/", {})
        rep = content.notion_sync()
        self.assertEqual(rep["created"], 2, rep)
        first = self.fake.json_body(self.fake.find("/v1/pages", "POST")[0])
        self.assertEqual([b["type"] for b in first["children"]], ["heading_1", "bulleted_list_item", "paragraph"])
        self.assertEqual(self.fake.find("/v1/pages", "POST")[0]["headers"]["Notion-Version"], "2022-06-28")
        self.assertEqual(store.get("drafts", d["id"])["notion_page_id"], "PAGE")
        rep = content.notion_sync()
        self.assertEqual((rep["created"], rep["updated"]), (0, 2))


class MiscTests(DeptTestCase):
    def test_stripe_pagination(self):
        self.set_env(STRIPE_API_KEY="rk")
        pages = iter([{"has_more": True, "data": [{"id": "cs_a", "payment_status": "paid", "amount_total": 1}]},
                      {"has_more": False, "data": [{"id": "cs_b", "payment_status": "paid", "amount_total": 2}]}])
        self.fake.add("GET", "/v1/checkout/sessions", lambda *a: next(pages))
        self.assertEqual([s["id"] for s in stripe.paid_sessions(0)], ["cs_a", "cs_b"])
        self.assertIn("starting_after=cs_a", self.fake.calls[1]["url"])

    def test_elevenlabs_tts(self):
        self.set_env(ELEVENLABS_API_KEY="el", ELEVENLABS_VOICE_ID="v1")
        self.fake.add("POST", "/text-to-speech/v1/with-timestamps", {
            "audio_base64": base64.b64encode(b"ID3audio").decode(),
            "alignment": {"characters": list("Hi yo"), "character_start_times_seconds": [0, .1, .2, .3, .4],
                          "character_end_times_seconds": [.1, .2, .3, .4, .5]}})
        audio, words = elevenlabs.tts("Hi yo")
        self.assertEqual(audio, b"ID3audio")
        self.assertEqual(words, [("Hi", 0, .2), ("yo", .3, .5)])
        self.assertEqual(self.fake.calls[0]["headers"]["xi-api-key"], "el")

    def test_not_configured_names_the_keys(self):
        with self.assertRaises(config.NotConfigured) as cm:
            instagram.recent_media()
        self.assertIn("INSTAGRAM_ACCESS_TOKEN", str(cm.exception))
        self.assertEqual(self.fake.calls, [])

    def test_trends_free_endpoints(self):
        explore = ")]}'\n" + json.dumps({"widgets": [{"id": "RELATED_QUERIES", "token": "TOK", "request": {"r": 1}}]})
        related = ")]}',\n" + json.dumps({"default": {"rankedList": [
            {"rankedKeyword": [{"query": "top one", "value": 100}]},
            {"rankedKeyword": [{"query": "claude code agents", "value": 5000, "formattedValue": "Breakout"}]}]}})
        self.fake.add("GET", "trends.google.com/trends/?geo", "")
        self.fake.add("GET", "/trends/api/explore", explore)
        self.fake.add("GET", "/trends/api/widgetdata/relatedsearches", related)
        self.assertEqual(web.rising_queries("claude code"), [{"query": "claude code agents", "value": "Breakout"}])
        self.assertIn("token=TOK", self.fake.find("relatedsearches")[0]["url"])

    def test_feeds_rss_and_atom(self):
        rss = "<rss><channel><item><title>A</title><link>https://a</link><pubDate>Mon</pubDate><description>&lt;b&gt;x&lt;/b&gt;</description></item></channel></rss>"
        atom = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>B</title><link href="https://b"/>'
                "<updated>2026</updated><summary>y</summary></entry></feed>")
        self.fake.add("GET", "rss.example", rss).add("GET", "atom.example", atom)
        self.assertEqual(web.feed("https://rss.example")[0], {"title": "A", "url": "https://a", "published": "Mon", "summary": "x"})
        self.assertEqual(web.feed("https://atom.example")[0]["url"], "https://b")

    def test_retry_on_429(self):
        self.set_env(STRIPE_API_KEY="rk")
        self.fake.add("GET", "/v1/checkout/sessions", "slow down", status=429, headers={"Retry-After": "0.01"}, times=1)
        self.fake.add("GET", "/v1/checkout/sessions", {"has_more": False, "data": []})
        with mock.patch("time.sleep"):
            self.assertEqual(stripe.paid_sessions(0), [])
        self.assertEqual(len(self.fake.calls), 2)


if __name__ == "__main__":
    unittest.main()
