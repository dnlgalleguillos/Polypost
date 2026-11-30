"""Shared pieces for the tests.

The most important rule: tests never touch the internet and never post anything.
OfflineTestCase replaces requests.post and requests.get with a function that
fails, so a test can only talk to a network through a fake that it sets up itself.
"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

# Fake secrets: the real .env is never read by the tests.
FAKE_SECRETS = {
    "BLUESKY_HANDLE": "me.bsky.social",
    "BLUESKY_APP_PASSWORD": "fake-app-password",
    "TELEGRAM_BOT_TOKEN": "123:FAKE",
    "TELEGRAM_CHAT_ID": "@FakeChannel",
    "MASTODON_SERVER": "floss.social",
    "MASTODON_ACCESS_TOKEN": "FAKE-MASTODON-TOKEN",
    "VK_ACCESS_TOKEN": "vk1.FAKE",
    "ANTHROPIC_API_KEY": "",
}


def no_internet(*args, **kwargs):
    raise AssertionError("A test tried to use the internet")


class FakeResponse:
    """Looks like a requests.Response: status_code, text and json()."""

    def __init__(self, status_code=200, data=None):
        self.status_code = status_code
        self._data = data if data is not None else {}
        self.text = json.dumps(self._data)

    def json(self):
        return self._data


class OfflineTestCase(unittest.TestCase):
    def setUp(self):
        for patcher in (mock.patch("requests.post", no_internet),
                        mock.patch("requests.get", no_internet),
                        mock.patch.dict(os.environ, FAKE_SECRETS)):
            patcher.start()
            self.addCleanup(patcher.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)


def make_photo(folder: Path, name="photo.jpg", size=(1600, 1200), gps=True) -> Path:
    """A JPEG with EXIF metadata (camera model and GPS), like a phone photo."""
    img = Image.effect_noise(size, 80).convert("RGB")   # noise: hard to compress, so it's big
    exif = Image.Exif()
    exif[0x0110] = "Fake Phone"                          # camera model
    if gps:
        exif[0x8825] = {1: "S", 2: (33.0, 27.0, 0.0), 3: "W", 4: (70.0, 39.0, 0.0)}
    path = folder / name
    img.save(path, "JPEG", quality=95, exif=exif)
    return path


def make_png(folder: Path, name="logo.png", size=(300, 200)) -> Path:
    """A PNG with transparency."""
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    img.paste((28, 113, 216, 255), (50, 50, 250, 150))
    path = folder / name
    img.save(path, "PNG")
    return path
