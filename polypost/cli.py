"""Polypost's command-line interface."""

import argparse
import sys
from pathlib import Path

from polypost.config import LANGUAGES, ConfigError, load_config, load_secrets, secret
from polypost.i18n import _, ngettext
from polypost.images import ImageError, ImageFile, check
from polypost.networks import MAX_IMAGES, PUBLISHERS, PublishError
from polypost.output import save_manual_texts
from polypost.translator import ENGINES, TranslationError, Translator

LINE = "─" * 60


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="polypost",
        description=_("Write a post once and publish it, translated, to several networks."),
    )
    p.add_argument("text", nargs="?", metavar="TEXT",
                   help=_("Text of the post (if omitted, you'll be asked for it)"))
    p.add_argument("-f", "--file", metavar="FILE",
                   help=_("Read the text of the post from a file"))
    p.add_argument("--language", choices=sorted(LANGUAGES),
                   help=_("Force this language on every network (e.g. en)"))
    p.add_argument("--only", metavar="NETWORKS",
                   help=_("Only these networks, comma-separated (e.g. bluesky,telegram)"))
    p.add_argument("--engine", choices=list(ENGINES),
                   help=_("Translation engine: claude (adapts the tone, paid) or free "
                          "(Google Translate / MyMemory). Default: the one in config.yaml"))
    p.add_argument("--no-fallback", action="store_true",
                   help=_("If Claude fails, stop instead of using the free translator"))
    p.add_argument("--source", choices=sorted(LANGUAGES), metavar="LANG",
                   help=_("Language your post is written in (needed by the free translator; "
                          "default: the --no-translate language, or en)"))
    p.add_argument("--no-translate", choices=sorted(LANGUAGES), metavar="LANG",
                   help=_("Your post is already in this language: networks in that language "
                          "use it as is, without calling Claude (e.g. --no-translate en)"))
    p.add_argument("-i", "--image", action="append", default=[], metavar="PATH",
                   help=_("Attach an image (repeat for several)"))
    p.add_argument("--dry-run", action="store_true",
                   help=_("Translate and show the preview without posting anything"))
    return p.parse_args(argv)


def load_images(paths) -> list[ImageFile]:
    images = []
    for p in paths:
        path = Path(p).expanduser().resolve()
        if not path.exists():
            raise ConfigError(_("Image not found: {path}").format(path=p))
        try:
            check(path)
        except ImageError as e:
            raise ConfigError(str(e))
        images.append(ImageFile(path))
    return images


def check_image_count(networks, images):
    for network in networks:
        maximum = MAX_IMAGES.get(network.name, 4)
        if network.type == "automatic" and len(images) > maximum:
            raise ConfigError(_("{network} allows at most {n} images.").format(
                network=network.name, n=maximum))


def get_text(args) -> str:
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            return f.read().strip()
    if args.text:
        return args.text.strip()
    print(_("Write your post. When you're done, press Enter and then Ctrl+D:"))
    return sys.stdin.read().strip()


def ask(question: str) -> str:
    """Asks the user something on the keyboard.

    We read from /dev/tty (the terminal) and not from standard input, because if
    the post was typed in with Ctrl+D, standard input is already closed.
    """
    try:
        with open("/dev/tty", encoding="utf-8") as tty:
            print(question, end="", flush=True)
            return tty.readline()
    except OSError:
        return input(question)


def choose_networks(config, only):
    if only:
        names = [n.strip().lower() for n in only.split(",") if n.strip()]
        unknown = [n for n in names if n not in config.networks]
        if unknown:
            raise ConfigError(_("Unknown network(s): {unknown}. Available: {available}").format(
                unknown=", ".join(unknown), available=", ".join(config.networks)))
    else:
        names = [n for n, net in config.networks.items() if net.enabled]

    networks = []
    for n in names:
        network = config.networks[n]
        if network.type == "automatic" and n not in PUBLISHERS:
            print("⚠  " + _("{network}: not implemented yet; skipping.").format(network=n))
            continue
        networks.append(network)
    if not networks:
        raise ConfigError(_("No network selected."))
    return networks


def show_preview(translations):
    print(f"\n{LINE}\n " + _("PREVIEW") + f"\n{LINE}")
    for network, language, text in translations:
        label = _("manual") if network.type == "manual" else _("automatic")
        warning = "  ⚠ " + _("OVER THE LIMIT") if len(text) > network.limit else ""
        details = _("{language} · {mode} · {n}/{limit} characters").format(
            language=language, mode=label, n=len(text), limit=network.limit)
        print(f"\n▶ {network.name.upper()}  [{details}]{warning}\n")
        print(text)
    print(f"\n{LINE}")


def save_manual(config, manual, images):
    path = save_manual_texts(config.output_dir, manual, images)
    print("\n📋 " + _("Texts to copy by hand (saved to {path}):").format(path=path))
    for network, language, text in manual:
        print(f"\n===== {network.name.upper()} ({language}) =====\n{text}")


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        config = load_config()
        load_secrets()
        networks = choose_networks(config, args.only)
        engine = args.engine or config.translator
        fallback = config.fallback and not args.no_fallback
        source = args.source or args.no_translate or "en"
        # Networks in this language use the text as is (always, with the free translator).
        same_language = source if engine == "free" else args.no_translate
        needs_translation = any((args.language or n.language) != same_language
                                for n in networks)
        if needs_translation and engine == "claude" and not fallback:
            secret("ANTHROPIC_API_KEY")  # check early that it exists
        images = load_images(args.image)
        check_image_count(networks, images)

        text = get_text(args)
        if not text:
            print(_("The post is empty; nothing to do."))
            return 1
        shortest = min(networks, key=lambda n: n.limit)
        print(_("Your post: {n} characters (lowest limit: {network}, {limit}).").format(
            n=len(text), network=shortest.name, limit=shortest.limit))
        for network in networks:
            if len(text) > network.limit:
                print("⚠  " + _("Over the {network} limit ({limit}); Claude will try to "
                                "shorten it (the free translator won't).").format(
                    network=network.name, limit=network.limit))

        # 1. Translate for each network
        translator = (Translator(engine, config.model, fallback, config.keep)
                      if needs_translation else None)
        translations = []
        for network in networks:
            language = args.language or network.language
            if language == same_language:
                print(_("{network} ({language}): using your text as is, not translated.").format(
                    network=network.name, language=language))
                translations.append((network, language, text))
                continue
            print(_("Translating for {network} ({language})…").format(
                network=network.name, language=language))
            result = translator.adapt(text, network, language, source)
            if result.note:
                print(f"⚠  {result.note}")
            print("   " + _("translated with {engine}").format(engine=result.engine))
            translations.append((network, language, result.text))
    except (ConfigError, TranslationError, OSError) as e:
        print(f"✖ {e}")
        return 1

    # 2. Preview and confirmation
    show_preview(translations)
    if images:
        print("🖼  " + ngettext("{n} image: {names}", "{n} images: {names}", len(images)).format(
            n=len(images), names=", ".join(i.path.name for i in images)))
    too_long = [n.name for n, _l, t in translations if n.type == "automatic" and len(t) > n.limit]
    if too_long and not args.dry_run:
        print("✖ " + _("The text is over the limit for: {networks}. "
                       "Shorten the post and try again.").format(networks=", ".join(too_long)))
        return 1
    if args.dry_run:
        print(_("Dry run: nothing was posted or saved."))
        return 0
    answer = ask(_("Post / save all of this? [y/N]: ")).strip().lower()
    # Translators: the short and long "yes" answers to the question above, separated by "|".
    yes = {"y", "yes", *_("y|yes").lower().split("|")}
    if answer not in yes:
        print(_("Cancelled. Nothing was posted."))
        return 0

    # 3. Post to the automatic networks
    failures = 0
    for network, language, text in translations:
        if network.type != "automatic":
            continue
        try:
            url = PUBLISHERS[network.name](text, language, images)
            print(f"✔ {network.name}: {url}")
        except (ConfigError, PublishError) as e:
            failures += 1
            print(f"✖ {network.name}: {e}")

    # 4. Save and show the manual ones
    manual = [t for t in translations if t[0].type == "manual"]
    if manual:
        save_manual(config, manual, images)

    return 1 if failures else 0
