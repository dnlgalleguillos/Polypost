"""Translation: protecting links and names, the free engine and the fallback.

Claude, Google Translate and MyMemory are replaced by fakes: nothing is sent.
"""

from unittest import mock

from polypost.config import Network
from polypost.translator import (ClaudeTranslator, FreeTranslator, Translation,
                                 TranslationError, Translator, chunks, protect, restore)
from tests.helpers import OfflineTestCase

BLUESKY = Network("bluesky", True, "automatic", "en", 300, "")
VK = Network("vk", False, "manual", "ru", 4000, "")


def fake_translation(text, source, target):
    """Pretends to translate: marks the text, and would also mangle any name it saw."""
    return f"[{target}] " + text.replace("Polypost", "Полипост")


class ProtectTests(OfflineTestCase):
    def test_links_mentions_hashtags_and_names_survive(self):
        text = ("Try Polypost on GNOME: https://example.org/a?b=1, "
                "by @dnl@floss.social and @me.bsky.social #FLOSS")
        safe, saved = protect(text, keep=["Polypost", "GNOME"])
        for original in ("Polypost", "GNOME", "https://example.org/a?b=1",
                         "@dnl@floss.social", "@me.bsky.social", "#FLOSS"):
            self.assertNotIn(original, safe)
            self.assertIn(original, saved)
        self.assertIn("XZQ0", safe)
        self.assertEqual(restore(safe, saved), text)

    def test_the_comma_after_a_link_is_not_part_of_it(self):
        _safe, saved = protect("See https://example.org, then rest.")
        self.assertEqual(saved, ["https://example.org"])

    def test_restore_with_ten_or_more_codes(self):
        # The words must differ from the codes' numbers, or a bug could go unnoticed.
        words = "one two three four five six seven eight nine ten eleven twelve".split()
        text = " ".join(f"#{word}" for word in words)
        safe, saved = protect(text)
        self.assertEqual(restore(safe, saved), text)

    def test_chunks_cut_at_sentence_ends(self):
        text = "First sentence. " * 60
        pieces = chunks(text, 450)
        self.assertEqual("".join(pieces), text)
        self.assertTrue(all(len(p) <= 450 for p in pieces))
        self.assertTrue(all(p.endswith(".") for p in pieces[:-1]))

    def test_a_very_long_sentence_is_still_split(self):
        pieces = chunks("x" * 1000, 450)
        self.assertEqual([len(p) for p in pieces], [450, 450, 100])


class FreeTranslatorTests(OfflineTestCase):
    def test_same_language_is_not_translated(self):
        free = FreeTranslator()
        with mock.patch.object(free, "_google") as google:
            result = free.adapt("Hello", BLUESKY, "en", "en")
        google.assert_not_called()
        self.assertEqual((result.text, result.engine), ("Hello", ""))

    def test_google_first_and_names_are_kept(self):
        free = FreeTranslator()
        with mock.patch.object(free, "_google", side_effect=fake_translation):
            result = free.adapt("Polypost is out #FLOSS", VK, "ru", "en", keep=["Polypost"])
        self.assertEqual(result.engine, "Google Translate")
        self.assertEqual(result.text, "[ru] Polypost is out #FLOSS")

    def test_mymemory_when_google_fails(self):
        free = FreeTranslator()
        with mock.patch.object(free, "_google", side_effect=OSError("blocked")), \
             mock.patch.object(free, "_mymemory", side_effect=fake_translation):
            result = free.adapt("Hello", VK, "ru", "en")
        self.assertEqual((result.text, result.engine), ("[ru] Hello", "MyMemory"))

    def test_both_failing_explains_both(self):
        free = FreeTranslator()
        with mock.patch.object(free, "_google", side_effect=OSError("blocked")), \
             mock.patch.object(free, "_mymemory", side_effect=OSError("quota")):
            with self.assertRaisesRegex(TranslationError, "Google Translate.*MyMemory"):
                free.adapt("Hello", VK, "ru", "en")

    def test_mymemory_errors_are_not_used_as_the_translation(self):
        free = FreeTranslator()
        warning = "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY."
        with mock.patch("polypost.translator.MyMemoryTranslator") as service:
            service.return_value.translate.return_value = warning
            with self.assertRaisesRegex(TranslationError, "MyMemory"):
                free._mymemory("Hello", "en", "ru")

    def test_mymemory_keeps_line_breaks_between_pieces(self):
        free = FreeTranslator()
        text = ("Line one.\n" * 50) + "End."
        with mock.patch("polypost.translator.MyMemoryTranslator") as service:
            service.return_value.translate.side_effect = lambda piece: piece.strip().upper()
            result = free._mymemory(text, "en", "ru")
        self.assertEqual(result, text.upper())


class FallbackTests(OfflineTestCase):
    def test_free_engine_never_calls_claude(self):
        translator = Translator("free")
        with mock.patch("polypost.translator.ClaudeTranslator") as claude, \
             mock.patch.object(translator.free, "_google", side_effect=fake_translation):
            translator.adapt("Hi", VK, "ru", "en")
        claude.assert_not_called()

    def test_claude_is_used_when_it_works(self):
        translator = Translator("claude")
        with mock.patch.object(ClaudeTranslator, "__init__", return_value=None), \
             mock.patch.object(ClaudeTranslator, "adapt",
                               return_value=Translation("Привет", "Claude")):
            result = translator.adapt("Hi", VK, "ru", "en")
        self.assertEqual((result.text, result.engine, result.note), ("Привет", "Claude", ""))

    def test_claude_failing_falls_back_once(self):
        translator = Translator("claude", fallback=True)
        no_credit = TranslationError("Your Claude API account has no credit. Add credit.")
        with mock.patch.object(ClaudeTranslator, "__init__", side_effect=no_credit) as start, \
             mock.patch.object(translator.free, "_google", side_effect=fake_translation):
            first = translator.adapt("Hi", VK, "ru", "en")
            second = translator.adapt("Hi", VK, "ja", "en")
        self.assertEqual(start.call_count, 1)        # Claude isn't retried for every network
        self.assertEqual(first.text, "[ru] Hi")
        self.assertEqual(second.text, "[ja] Hi")
        self.assertIn("no credit", first.note)
        self.assertNotIn("Add credit", first.note)   # only the first sentence

    def test_claude_failing_on_the_same_language_keeps_the_text(self):
        translator = Translator("claude", fallback=True)
        with mock.patch.object(ClaudeTranslator, "__init__",
                               side_effect=TranslationError("No key.")):
            result = translator.adapt("Hello", BLUESKY, "en", "en")
        self.assertEqual(result.text, "Hello")
        self.assertIn("as is", result.note)

    def test_without_fallback_the_error_is_shown(self):
        translator = Translator("claude", fallback=False)
        with mock.patch.object(ClaudeTranslator, "__init__",
                               side_effect=TranslationError("No key.")):
            with self.assertRaisesRegex(TranslationError, "No key"):
                translator.adapt("Hi", VK, "ru", "en")

    def test_unknown_engine(self):
        with self.assertRaises(TranslationError):
            Translator("deepl")
