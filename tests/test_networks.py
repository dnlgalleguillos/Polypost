"""Posting to each network, against fake servers (nothing is really posted)."""

import json
from unittest import mock

from polypost.images import ImageFile
from polypost.networks import MAX_IMAGES, PUBLISHERS, PublishError, bluesky, mastodon, telegram, vk
from tests.helpers import FakeResponse, OfflineTestCase, make_photo, make_png


class NetworkTestCase(OfflineTestCase):
    def setUp(self):
        super().setUp()
        self.images = [ImageFile(make_photo(self.tmp), "A photo"),
                       ImageFile(make_png(self.tmp), "A logo")]
        self.calls = []        # (url, arguments) of every request, in order

    def fake(self, answer):
        """Replaces requests.post with answer(url, **arguments), recording every call."""
        def post(url, **kwargs):
            self.calls.append((url, kwargs))
            return answer(url, **kwargs)
        patcher = mock.patch("requests.post", post)
        patcher.start()
        self.addCleanup(patcher.stop)


class RegistryTests(OfflineTestCase):
    def test_automatic_networks_and_image_limits(self):
        self.assertEqual(set(PUBLISHERS), {"bluesky", "telegram", "mastodon", "vk"})
        for name in ("bluesky", "telegram", "mastodon", "vk", "x", "rednote", "line"):
            self.assertGreater(MAX_IMAGES[name], 0)


class BlueskyTests(NetworkTestCase):
    def answer(self, url, **kwargs):
        method = url.rsplit(".", 1)[-1]
        return FakeResponse(200, {
            "createSession": {"accessJwt": "jwt", "did": "did:plc:me", "handle": "me.bsky.social"},
            "uploadBlob": {"blob": {"ref": "blob"}},
            "createRecord": {"uri": "at://did:plc:me/app.bsky.feed.post/abc"},
        }[method])

    def test_post_with_images(self):
        self.fake(self.answer)
        url = bluesky.publish("Hi #FLOSS https://example.org", "en", self.images)
        self.assertEqual(url, "https://bsky.app/profile/me.bsky.social/post/abc")
        methods = [u.rsplit(".", 1)[-1] for u, _kw in self.calls]
        self.assertEqual(methods, ["createSession", "uploadBlob", "uploadBlob", "createRecord"])
        for _url, kwargs in self.calls[1:3]:
            self.assertLess(len(kwargs["data"]), 1_000_000)     # under Bluesky's 1 MB
        record = self.calls[-1][1]["json"]["record"]
        self.assertEqual(record["langs"], ["en"])
        self.assertEqual([i["alt"] for i in record["embed"]["images"]], ["A photo", "A logo"])

    def test_links_and_hashtags_are_marked_in_bytes(self):
        text = "Café ☕ #FLOSS https://example.org."
        facets = bluesky.find_facets(text)
        encoded = text.encode("utf-8")
        found = {f["features"][0]["$type"].rsplit("#", 1)[-1]:
                 encoded[f["index"]["byteStart"]:f["index"]["byteEnd"]].decode()
                 for f in facets}
        self.assertEqual(found, {"tag": "#FLOSS", "link": "https://example.org"})

    def test_too_many_images(self):
        with self.assertRaises(PublishError):
            bluesky.publish("x", "en", self.images * 3)

    def test_wrong_password(self):
        self.fake(lambda url, **kw: FakeResponse(401, {"error": "AuthenticationRequired"}))
        with self.assertRaisesRegex(PublishError, "login"):
            bluesky.publish("x", "en")


class TelegramTests(NetworkTestCase):
    def answer(self, url, **kwargs):
        message = {"message_id": 7, "chat": {"username": "FakeChannel"}}
        result = [message] if url.endswith("sendMediaGroup") else message
        return FakeResponse(200, {"ok": True, "result": result})

    def test_text_only(self):
        self.fake(self.answer)
        self.assertEqual(telegram.publish("Hi", "en"), "https://t.me/FakeChannel/7")
        self.assertTrue(self.calls[0][0].endswith("/sendMessage"))

    def test_album_with_caption(self):
        self.fake(self.answer)
        telegram.publish("Hi", "en", self.images)
        self.assertEqual(len(self.calls), 1)
        album = json.loads(self.calls[0][1]["data"]["media"])
        self.assertEqual(len(album), 2)
        self.assertEqual(album[0]["caption"], "Hi")

    def test_long_text_goes_in_a_separate_message(self):
        self.fake(self.answer)
        telegram.publish("x" * 2000, "en", self.images[:1])
        self.assertEqual([u.rsplit("/", 1)[-1] for u, _kw in self.calls],
                         ["sendPhoto", "sendMessage"])

    def test_errors_never_show_the_token(self):
        self.fake(lambda url, **kw: FakeResponse(200, {"ok": False, "description": "Forbidden"}))
        with self.assertRaises(PublishError) as error:
            telegram.publish("Hi", "en")
        self.assertIn("Forbidden", str(error.exception))
        self.assertNotIn("123:FAKE", str(error.exception))


class MastodonTests(NetworkTestCase):
    def test_post_with_images_waits_for_processing(self):
        def answer(url, **kwargs):
            if url.endswith("/api/v2/media"):
                return FakeResponse(202, {"id": str(len(self.calls)), "url": None})
            return FakeResponse(200, {"url": "https://floss.social/@me/1"})
        self.fake(answer)
        polls = []

        def get(url, **kwargs):
            polls.append(url)
            return FakeResponse(200, {"id": url.rsplit("/", 1)[-1], "url": "https://img"})

        with mock.patch("requests.get", get), mock.patch("time.sleep"):
            url = mastodon.publish("Hello #FLOSS", "en", self.images)
        self.assertEqual(url, "https://floss.social/@me/1")
        self.assertEqual(len(polls), 2)
        uploads = [kw["data"]["description"] for u, kw in self.calls if "media" in u]
        self.assertEqual(uploads, ["A photo", "A logo"])
        status_url, status = self.calls[-1]
        self.assertEqual(status_url, "https://floss.social/api/v1/statuses")
        self.assertEqual(status["json"]["media_ids"], ["1", "2"])
        self.assertEqual(status["json"]["language"], "en")
        self.assertEqual(status["headers"]["Authorization"], "Bearer FAKE-MASTODON-TOKEN")
        self.assertTrue(status["headers"]["Idempotency-Key"])

    def test_invalid_token(self):
        self.fake(lambda url, **kw: FakeResponse(401, {"error": "The access token is invalid"}))
        with self.assertRaisesRegex(PublishError, "MASTODON_ACCESS_TOKEN"):
            mastodon.publish("x", "en")


class VKTests(NetworkTestCase):
    def answer(self, url, data=None, files=None, **kwargs):
        if url.startswith("https://upload"):
            return FakeResponse(200, {"server": 1, "photo": '[{"p":1}]', "hash": "h"})
        method = url.rsplit("/", 1)[-1]
        return FakeResponse(200, {"response": {
            "users.get": [{"id": 777}],
            "photos.getWallUploadServer": {"upload_url": "https://upload.vk/x"},
            "photos.saveWallPhoto": [{"owner_id": 777, "id": len(self.calls)}],
            "wall.post": {"post_id": 55},
        }[method]})

    def test_post_with_photos(self):
        self.fake(self.answer)
        self.assertEqual(vk.publish("Привет", "ru", self.images), "https://vk.com/wall777_55")
        wall = self.calls[-1][1]["data"]
        self.assertEqual(wall["owner_id"], 777)
        self.assertEqual(len(wall["attachments"].split(",")), 2)
        # The token goes in the body of every API call, never in the address.
        for url, kwargs in self.calls:
            self.assertNotIn("vk1.FAKE", url)
            if "api.vk.com" in url:
                self.assertEqual(kwargs["data"]["access_token"], "vk1.FAKE")

    def test_errors_are_explained_without_the_token(self):
        for code, words in ((5, "expired"), (1051, "vk2"), (99, "error 99")):
            with self.subTest(code=code):
                with mock.patch("requests.post", lambda u, **k: FakeResponse(
                        200, {"error": {"error_code": code, "error_msg": "boom"}})):
                    with self.assertRaisesRegex(PublishError, words) as error:
                        vk.publish("x", "ru")
                self.assertNotIn("vk1.FAKE", str(error.exception))
