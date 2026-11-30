"""The terminal flow (with fake translation and posting) and the interface-translation tools."""

import contextlib
import importlib.util
import io
from pathlib import Path
from unittest import mock

from polypost import cli
from polypost.config import load_config
from polypost.translator import Translation
from tests.helpers import OfflineTestCase, make_photo

ROOT = Path(__file__).resolve().parent.parent


class CliTests(OfflineTestCase):
    def setUp(self):
        super().setUp()
        self.posted = []
        config = load_config()
        config.output_dir = self.tmp / "output"

        def fake_publisher(name):
            def publish(text, language, images=()):
                self.posted.append((name, text, language, len(images)))
                return f"https://{name}.example/post/1"
            return publish

        def fake_adapt(translator, text, network, language, source="en"):
            return Translation(f"[{language}] {text}", "FakeEngine")

        for patcher in (
            mock.patch.object(cli, "load_config", lambda: config),
            mock.patch.object(cli, "load_secrets", lambda: None),     # the real .env isn't read
            mock.patch.dict(cli.PUBLISHERS, {n: fake_publisher(n) for n in cli.PUBLISHERS}),
            mock.patch("polypost.translator.Translator.adapt", fake_adapt),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_cli(self, *args, answer="y"):
        output = io.StringIO()
        with mock.patch.object(cli, "ask", lambda question: answer), \
             contextlib.redirect_stdout(output):
            code = cli.main(list(args))
        return code, output.getvalue()

    def test_dry_run_posts_nothing(self):
        code, out = self.run_cli("Hello", "--only", "bluesky,vk", "--engine", "free", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(self.posted, [])
        self.assertIn("[ru] Hello", out)
        self.assertIn("translated with FakeEngine", out)
        self.assertFalse((self.tmp / "output").exists())

    def test_posts_and_saves_manual_texts(self):
        photo = make_photo(self.tmp)
        code, out = self.run_cli("Hello", "--only", "bluesky,mastodon,x,line",
                                 "--engine", "free", "-i", str(photo))
        self.assertEqual(code, 0)
        # Same language as the post (en): used as is, not translated.
        self.assertEqual(sorted(self.posted), [("bluesky", "Hello", "en", 1),
                                               ("mastodon", "Hello", "en", 1)])
        saved = list((self.tmp / "output").glob("*.txt"))
        self.assertEqual(len(saved), 1)
        text = saved[0].read_text(encoding="utf-8")
        self.assertIn("===== X (en) =====\nHello", text)
        self.assertIn("===== LINE (ja) =====\n[ja] Hello", text)
        self.assertIn(str(photo), text)

    def test_answering_no_cancels(self):
        code, out = self.run_cli("Hello", "--only", "bluesky", "--engine", "free", answer="n")
        self.assertEqual(code, 0)
        self.assertEqual(self.posted, [])
        self.assertIn("Cancelled", out)

    def test_too_long_for_an_automatic_network(self):
        code, out = self.run_cli("x" * 400, "--only", "bluesky", "--engine", "free")
        self.assertEqual(code, 1)
        self.assertEqual(self.posted, [])

    def test_unknown_network(self):
        code, out = self.run_cli("Hello", "--only", "myspace")
        self.assertEqual(code, 1)
        self.assertIn("myspace", out)


def load_i18n_tool():
    spec = importlib.util.spec_from_file_location("i18n_tool", ROOT / "tools" / "i18n.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class InterfaceTranslationTests(OfflineTestCase):
    def test_the_template_is_up_to_date(self):
        """po/polypost.pot must list every _() text (run: python3 tools/i18n.py extract)."""
        tool = load_i18n_tool()
        in_code = {(e["msgid"], e["plural"]) for e in tool.extract()}
        in_template = {(e["msgid"], e["plural"]) for e in tool.read_po(tool.TEMPLATE) if e["msgid"]}
        self.assertEqual(in_code, in_template)

    def test_a_translation_compiles_and_is_used(self):
        import gettext
        tool = load_i18n_tool()
        tool.PO_DIR, tool.LOCALE_DIR = self.tmp / "po", self.tmp / "locale"
        tool.PO_DIR.mkdir()
        (tool.PO_DIR / "xx.po").write_text(
            'msgid ""\nmsgstr "Content-Type: text/plain; charset=UTF-8\\n'
            'Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n\n'
            'msgid "Translate with"\nmsgstr "Traduire avec"\n\n'
            'msgid "{n} image"\nmsgid_plural "{n} images"\n'
            'msgstr[0] "{n} image"\nmsgstr[1] "{n} images (fr)"\n\n'
            'msgid "Hello {name}"\nmsgstr "Bonjour {nom}"\n',         # wrong placeholder
            encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            tool.cmd_compile()
        self.assertIn("Hello {name}", out.getvalue())                 # it warned and skipped it
        t = gettext.translation("polypost", tool.LOCALE_DIR, languages=["xx"])
        self.assertEqual(t.gettext("Translate with"), "Traduire avec")
        self.assertEqual(t.ngettext("{n} image", "{n} images", 3), "{n} images (fr)")
        self.assertEqual(t.gettext("Hello {name}"), "Hello {name}")   # English, not broken
