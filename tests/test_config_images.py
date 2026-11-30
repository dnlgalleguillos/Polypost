"""config.yaml loading and image preparation."""

import io

from PIL import Image

from polypost.config import LANGUAGES, ConfigError, load_config, secret
from polypost.images import ImageError, check, prepare
from tests.helpers import OfflineTestCase, make_photo, make_png


class ConfigTests(OfflineTestCase):
    def write(self, text: str):
        path = self.tmp / "config.yaml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_the_project_config_loads(self):
        config = load_config()
        self.assertIn(config.translator, ("claude", "free"))
        self.assertTrue(config.networks)
        for network in config.networks.values():
            self.assertIn(network.language, LANGUAGES)
            self.assertIn(network.type, ("automatic", "manual"))
            self.assertGreater(network.limit, 0)

    def test_defaults(self):
        config = load_config(self.write("networks:\n  bluesky: {enabled: true}\n"))
        self.assertEqual(config.translator, "claude")
        self.assertTrue(config.fallback)
        self.assertEqual(config.keep, [])
        bluesky = config.networks["bluesky"]
        self.assertEqual((bluesky.type, bluesky.language, bluesky.limit),
                         ("automatic", "en", 300))

    def test_reads_translator_fallback_and_keep(self):
        config = load_config(self.write(
            "translator: free\nfallback: false\nkeep: [Polypost, GNOME]\nnetworks: {}\n"))
        self.assertEqual((config.translator, config.fallback, config.keep),
                         ("free", False, ["Polypost", "GNOME"]))

    def test_bad_values_are_explained(self):
        bad = ["translator: deepl\n",
               "networks:\n  vk: {language: xx}\n",
               "networks:\n  vk: {type: sometimes}\n"]
        for text in bad:
            with self.subTest(text=text), self.assertRaises(ConfigError):
                load_config(self.write(text))

    def test_missing_file(self):
        with self.assertRaises(ConfigError):
            load_config(self.tmp / "nope.yaml")

    def test_missing_secret_names_the_variable(self):
        with self.assertRaisesRegex(ConfigError, "ANTHROPIC_API_KEY"):
            secret("ANTHROPIC_API_KEY")     # empty in the fake secrets


class ImageTests(OfflineTestCase):
    def test_metadata_is_removed(self):
        photo = make_photo(self.tmp)
        with Image.open(photo) as original:
            self.assertTrue(original.getexif())               # it had GPS and camera
        prepared = prepare(photo, 950_000)
        with Image.open(io.BytesIO(prepared.data)) as result:
            self.assertFalse(result.getexif())

    def test_shrinks_under_the_size_limit(self):
        photo = make_photo(self.tmp, size=(3000, 2000))
        self.assertGreater(photo.stat().st_size, 950_000)
        prepared = prepare(photo, 950_000)
        self.assertLessEqual(len(prepared.data), 950_000)
        self.assertEqual(prepared.mime, "image/jpeg")
        # The proportions are kept (3:2).
        self.assertAlmostEqual(prepared.width / prepared.height, 1.5, places=1)

    def test_transparent_png_stays_png(self):
        prepared = prepare(make_png(self.tmp), 950_000)
        self.assertEqual(prepared.mime, "image/png")

    def test_a_fake_image_is_rejected(self):
        fake = self.tmp / "fake.jpg"
        fake.write_text("this is not a photo")
        with self.assertRaisesRegex(ImageError, "fake.jpg"):
            check(fake)
