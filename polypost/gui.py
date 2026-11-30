"""Polypost's desktop app (GTK4 + libadwaita, GNOME's native style).

Key idea for understanding this file: the interface is drawn on a single thread.
If we waited for Claude or Bluesky on that thread, the window would freeze. So
slow tasks run on another thread (in_background) and, when they finish, they
hand their result back to the interface with GLib.idle_add.
"""

import io
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import gi
from PIL import Image, ImageOps

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from polypost.config import ConfigError, load_config, load_secrets, secret  # noqa: E402
from polypost.i18n import N_, _, ngettext  # noqa: E402
from polypost.images import EXTENSIONS, ImageError, ImageFile, check  # noqa: E402
from polypost.networks import MAX_IMAGES, PUBLISHERS, PublishError  # noqa: E402
from polypost.output import save_manual_texts  # noqa: E402
from polypost.translator import ENGINES, TranslationError, Translator  # noqa: E402

APP_ID = "io.github.dnlgalleguillos.Polypost"
MAX_TOTAL_IMAGES = 10

NETWORK_NAMES = {"bluesky": "Bluesky", "telegram": "Telegram", "mastodon": "Mastodon",
                 "vk": "VK", "x": "X", "rednote": "RedNote",
                 "line": "LINE VOOM"}
# N_() marks them for translation; language_name() shows them in your language.
LANGUAGE_NAMES = {"es": N_("Spanish"), "en": N_("English"), "ru": N_("Russian"),
                  "zh": N_("Simplified Chinese"), "pt": N_("Portuguese"), "fr": N_("French"),
                  "de": N_("German"), "ja": N_("Japanese")}


def in_background(work, on_done):
    """Runs work() on another thread; then on_done(result, error) on the interface thread."""
    def thread():
        try:
            result, error = work(), None
        except Exception as e:  # the error is shown in the window
            result, error = None, e
        GLib.idle_add(on_done, result, error)
    threading.Thread(target=thread, daemon=True).start()


def escape(text: str) -> str:
    return GLib.markup_escape_text(str(text))


def network_name(name: str) -> str:
    return NETWORK_NAMES.get(name, name)


def language_name(code: str) -> str:
    return _(LANGUAGE_NAMES[code]) if code in LANGUAGE_NAMES else code


def image_count_text(n: int) -> str:
    return ngettext("{n} image", "{n} images", n).format(n=n)


def max_images_text(network) -> str:
    """"Bluesky (max. 4)" """
    return _("{network} (max. {n})").format(network=network_name(network.name),
                                            n=MAX_IMAGES[network.name])


def thumbnail(path: Path, side: int = 280) -> Gdk.Texture:
    """Creates a small version of the image to display.

    Loading the original photo (sometimes 12 megapixels or more) just to show a
    little square would use a lot of memory. We also rotate it according to its EXIF.
    """
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        img.thumbnail((side, side))
        buf = io.BytesIO()
        img.convert("RGBA").save(buf, "PNG")
    return Gdk.Texture.new_from_bytes(GLib.Bytes.new(buf.getvalue()))


class ImageThumbnail(Gtk.Box):
    """One attached image: preview, remove button and its alt text."""

    def __init__(self, path: Path, on_remove):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.path = path

        picture = Gtk.Picture(paintable=thumbnail(path))
        picture.set_content_fit(Gtk.ContentFit.COVER)
        picture.set_size_request(120, 120)
        picture.set_overflow(Gtk.Overflow.HIDDEN)
        picture.add_css_class("card")

        remove = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=_("Remove image"),
                            halign=Gtk.Align.END, valign=Gtk.Align.START,
                            margin_top=6, margin_end=6, css_classes=["circular", "osd"])
        remove.connect("clicked", lambda _b: on_remove(self))
        overlay = Gtk.Overlay(child=picture)
        overlay.add_overlay(remove)
        self.append(overlay)

        self.alt = Gtk.Entry(placeholder_text=_("Description (alt)"), max_width_chars=14,
                             tooltip_text=_("Alt text: describe the image for people "
                                            "who use a screen reader"))
        self.append(self.alt)

    def as_image(self) -> ImageFile:
        return ImageFile(self.path, self.alt.get_text().strip())


class PreviewCard(Gtk.Box):
    """The preview for one network: editable text, counter and status."""

    def __init__(self, network, language: str, text: str, image_count: int, original=False,
                 engine: str = "", note: str = ""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                         margin_top=12, margin_bottom=12, margin_start=12, margin_end=12)
        self.network, self.language = network, language
        self.posted = False

        # Header: network name and character counter
        header = Gtk.Box(spacing=8)
        title = Gtk.Label(xalign=0, hexpand=True)
        title.set_markup(f"<b>{escape(network_name(network.name))}</b>")
        self.counter = Gtk.Label(css_classes=["caption", "numeric"])
        header.append(title)
        header.append(self.counter)
        self.append(header)

        parts = [language_name(language)]
        if original:
            parts.append(_("your original text, not translated"))
        elif engine:
            parts.append(_("translated with {engine}").format(engine=engine))
        if network.type == "automatic":
            parts.append(_("posted automatically"))
            if image_count:
                parts.append(image_count_text(image_count))
        else:
            parts.append(_("copy and paste by hand"))
            if image_count:
                parts.append(_("attach the images by hand"))
        self.append(Gtk.Label(label=" · ".join(parts), xalign=0, wrap=True,
                              css_classes=["caption", "dim-label"]))
        if note:   # e.g. Claude failed and the free translator was used
            self.append(Gtk.Label(label=f"ⓘ {note}", xalign=0, wrap=True,
                                  css_classes=["caption", "warning"]))

        # Translated text: editable, in case you want to tweak it before posting
        self.buffer = Gtk.TextBuffer(text=text)
        self.buffer.connect("changed", lambda *_args: self.update_counter())
        view = Gtk.TextView(buffer=self.buffer, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                            top_margin=8, bottom_margin=8, left_margin=8, right_margin=8)
        self.append(Gtk.Frame(child=view))

        # Warning when it goes over the limit
        self.warning = Gtk.Label(xalign=0, wrap=True, visible=False, css_classes=["error"])
        self.append(self.warning)

        # Footer: status (link to the post or error) and copy button for manual networks
        footer = Gtk.Box(spacing=8)
        self.status = Gtk.Label(xalign=0, hexpand=True, wrap=True, use_markup=True)
        footer.append(self.status)
        if network.type == "manual":
            copy = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text=_("Copy text"),
                              css_classes=["flat"])
            copy.connect("clicked", self.copy)
            footer.append(copy)
        self.append(footer)

        self.update_counter()

    @property
    def text(self) -> str:
        start, end = self.buffer.get_bounds()
        return self.buffer.get_text(start, end, False).strip()

    def over_limit(self) -> bool:
        return len(self.text) > self.network.limit

    def update_counter(self):
        n = len(self.text)
        self.counter.set_label(f"{n} / {self.network.limit}")
        if self.over_limit():
            self.counter.add_css_class("error")
            over = n - self.network.limit
            self.warning.set_label("⚠ " + ngettext(
                "{n} character over the limit. Shorten it before posting.",
                "{n} characters over the limit. Shorten it before posting.", over).format(n=over))
            self.warning.set_visible(True)
        else:
            self.counter.remove_css_class("error")
            self.warning.set_visible(False)

    def copy(self, _button):
        self.get_clipboard().set(self.text)
        self.get_root().show_toast(
            _("{network} text copied").format(network=network_name(self.network.name)))


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Polypost", default_width=760, default_height=920)
        self.config = None
        self.switches = {}       # network name -> Adw.SwitchRow
        self.cards = []
        self.thumbnails = []     # attached ImageThumbnail widgets

        self.toasts = Adw.ToastOverlay()
        self.set_content(self.toasts)
        toolbar = Adw.ToolbarView()
        self.toasts.set_child(toolbar)

        header = Adw.HeaderBar()
        self.spinner = Adw.Spinner(visible=False)
        header.pack_end(self.spinner)
        toolbar.add_top_bar(header)
        self.banner = Adw.Banner()
        toolbar.add_top_bar(self.banner)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24,
                      margin_top=24, margin_bottom=24, margin_start=18, margin_end=18)
        toolbar.set_content(Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
            child=Adw.Clamp(maximum_size=700, child=box)))

        # ── 1. The post ──
        post_group = Adw.PreferencesGroup(title=_("Your post"),
                                          description=_("Write it in any language"))
        self.post_counter = Gtk.Label(css_classes=["caption", "numeric"])
        post_group.set_header_suffix(self.post_counter)
        self.post_buffer = Gtk.TextBuffer()
        self.post_buffer.connect("changed", self.update_warnings)
        post_view = Gtk.TextView(buffer=self.post_buffer, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                 top_margin=10, bottom_margin=10, left_margin=10,
                                 right_margin=10, height_request=150)
        post_group.add(Gtk.Frame(child=post_view))
        self.post_warning = Gtk.Label(xalign=0, wrap=True, visible=False, margin_top=8,
                                      css_classes=["warning"])
        post_group.add(self.post_warning)
        box.append(post_group)

        # ── 2. Images ──
        image_group = Adw.PreferencesGroup(
            title=_("Images"),
            description=_("Optional. You can drag them here. Their metadata (such as GPS "
                          "location) is removed before uploading."))
        add_button = Gtk.Button(css_classes=["flat"], valign=Gtk.Align.CENTER,
                                child=Adw.ButtonContent(icon_name="insert-image-symbolic",
                                                        label=_("Add")))
        add_button.connect("clicked", self.choose_images)
        image_group.set_header_suffix(add_button)
        self.image_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE,
                                     max_children_per_line=5, min_children_per_line=3,
                                     row_spacing=12, column_spacing=12, homogeneous=True,
                                     visible=False)
        image_group.add(self.image_box)
        box.append(image_group)

        drop_target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop_target.connect("drop", self.images_dropped)
        image_group.add_controller(drop_target)

        # ── 3. Networks and language ──
        self.network_group = Adw.PreferencesGroup(title=_("Networks"))
        box.append(self.network_group)

        options = Adw.PreferencesGroup(title=_("Language"))
        self.engines = list(ENGINES)                  # claude, free
        self.engine_combo = Adw.ComboRow(
            title=_("Translate with"),
            model=Gtk.StringList.new([_(label) for label in ENGINES.values()]))
        self.engine_combo.connect("notify::selected", self.update_engine)
        options.add(self.engine_combo)
        self.fallback = Adw.SwitchRow(title=_("If Claude fails, use the free translator"),
                                      subtitle=_("For example, when your Claude API account "
                                                 "has no credit"))
        options.add(self.fallback)
        self.codes = list(LANGUAGE_NAMES)             # es, en, ru, zh...
        self.languages = [None] + self.codes
        self.language_combo = Adw.ComboRow(
            title=_("Translation language"),
            model=Gtk.StringList.new([_("Each network's default")]
                                     + [language_name(c) for c in self.codes]))
        options.add(self.language_combo)

        # The free translators need to know the post's language. It's also used by the
        # option to save money: if the post is already in a network's language, it isn't translated.
        self.post_language_combo = Adw.ComboRow(
            title=_("Language your post is written in"),
            model=Gtk.StringList.new([language_name(c) for c in self.codes]))
        self.post_language_combo.set_selected(self.codes.index("en"))
        self.post_language_combo.connect("notify::selected", self.update_no_translate)
        self.no_translate = Adw.SwitchRow(title=_("Don't translate if already in that language"))
        self.no_translate.connect("notify::active", self.update_no_translate)
        options.add(self.post_language_combo)
        options.add(self.no_translate)
        box.append(options)

        self.translate_button = Gtk.Button(label=_("Translate and preview"),
                                           halign=Gtk.Align.CENTER,
                                           css_classes=["pill", "suggested-action"])
        self.translate_button.connect("clicked", self.translate)
        box.append(self.translate_button)

        # ── 4. Preview (hidden until we translate) ──
        self.preview_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                                       visible=False)
        self.preview_section.append(Gtk.Label(label=_("Preview"), xalign=0,
                                              css_classes=["title-4"]))
        self.preview_section.append(Gtk.Label(
            label=_("You can edit any text before posting."),
            xalign=0, css_classes=["dim-label"]))
        self.card_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.preview_section.append(self.card_list)
        self.post_button = Gtk.Button(label=_("Post"), halign=Gtk.Align.CENTER,
                                      css_classes=["pill", "suggested-action"])
        self.post_button.connect("clicked", self.confirm_post)
        self.preview_section.append(self.post_button)
        box.append(self.preview_section)

        self.load_configuration()
        self.update_warnings()
        self.update_no_translate()

    # ── Configuration ──────────────────────────────────────────
    def load_configuration(self):
        try:
            self.config = load_config()
            load_secrets()
        except ConfigError as e:
            self.show_banner(str(e))
            self.translate_button.set_sensitive(False)
            return

        for name, network in self.config.networks.items():
            row = Adw.SwitchRow(title=network_name(name))
            language = language_name(network.language)
            if network.type == "automatic" and name not in PUBLISHERS:
                row.set_subtitle(f"{language} · " + _("coming soon"))
                row.set_sensitive(False)
            else:
                mode = (_("automatic") if network.type == "automatic"
                        else _("manual (copy and paste)"))
                limit = _("up to {n} characters").format(n=network.limit)
                row.set_subtitle(f"{language} · {mode} · {limit}")
                row.set_active(network.enabled)
                row.connect("notify::active", self.update_warnings)
                self.switches[name] = row
            self.network_group.add(row)

        self.engine_combo.set_selected(self.engines.index(self.config.translator))
        self.fallback.set_active(self.config.fallback)
        self.update_engine()
        if self.config.translator == "claude" and not self.config.fallback:
            try:
                secret("ANTHROPIC_API_KEY")
            except ConfigError as e:
                self.show_banner(str(e))

    # ── Interface helpers ──────────────────────────────────────
    def show_banner(self, text):
        self.banner.set_title(escape(text))
        self.banner.set_revealed(True)

    def show_toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=escape(text), timeout=4))

    def show_error(self, title, message):
        dialog = Adw.AlertDialog(heading=title, body=str(message))
        dialog.add_response("close", _("Close"))
        dialog.present(self)

    def busy(self, yes: bool):
        self.spinner.set_visible(yes)
        self.translate_button.set_sensitive(not yes)
        self.post_button.set_sensitive(not yes)

    def post_text(self) -> str:
        start, end = self.post_buffer.get_bounds()
        return self.post_buffer.get_text(start, end, False).strip()

    def chosen_networks(self):
        if not self.config:
            return []
        return [self.config.networks[n] for n, row in self.switches.items() if row.get_active()]

    def images(self) -> list[ImageFile]:
        return [t.as_image() for t in self.thumbnails]

    # ── Live counter and warnings ──────────────────────────────
    def update_warnings(self, *_args):
        n = len(self.post_text())
        networks = self.chosen_networks()
        warnings = []

        if networks:
            shortest = min(networks, key=lambda net: net.limit)
            self.post_counter.set_label(_("{n} / {limit} characters").format(
                n=n, limit=shortest.limit))
            self.post_counter.set_tooltip_text(_("Limits: {list}").format(
                list=", ".join(f"{network_name(net.name)} {net.limit}" for net in networks)))
            over = [net for net in networks if n > net.limit]
            if over:
                detail = ", ".join(f"{network_name(net.name)} ({net.limit})" for net in over)
                warnings.append(_("Your text is over the limit for {networks}. Claude will try "
                                  "to shorten it when translating (the free translator "
                                  "won't); check the preview.").format(networks=detail))
        else:
            self.post_counter.set_label(ngettext("{n} character", "{n} characters", n).format(n=n))
            over = []

        if over:
            self.post_counter.add_css_class("warning")
        else:
            self.post_counter.remove_css_class("warning")

        image_count = len(self.thumbnails)
        too_many = [net for net in networks
                    if net.type == "automatic" and image_count > MAX_IMAGES.get(net.name, 4)]
        if too_many:
            detail = ", ".join(max_images_text(net) for net in too_many)
            warnings.append(_("Too many images for {networks}. Remove some before posting.")
                            .format(networks=detail))

        self.post_warning.set_label("\n".join(f"⚠ {w}" for w in warnings))
        self.post_warning.set_visible(bool(warnings))

    # ── Images ─────────────────────────────────────────────────
    def choose_images(self, _button):
        image_filter = Gtk.FileFilter(name=_("Images (JPG, PNG, WebP, GIF)"))
        for mime in ("image/jpeg", "image/png", "image/webp", "image/gif"):
            image_filter.add_mime_type(mime)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(image_filter)
        dialog = Gtk.FileDialog(title=_("Choose images"), filters=filters,
                                default_filter=image_filter)
        dialog.open_multiple(self, None, self.images_chosen)

    def images_chosen(self, dialog, result):
        try:
            files = dialog.open_multiple_finish(result)
        except GLib.Error:
            return  # the user cancelled
        for i in range(files.get_n_items()):
            self.add_image(files.get_item(i))

    def images_dropped(self, _target, file_list, _x, _y):
        for file in file_list.get_files():
            self.add_image(file)
        return True

    def add_image(self, file: Gio.File):
        path_text = file.get_path()
        if not path_text:
            self.show_toast(_("Only local files can be attached"))
            return
        path = Path(path_text)
        if path.suffix.lower() not in EXTENSIONS:
            self.show_toast(_("{name}: unsupported format (use JPG, PNG, WebP or GIF)").format(
                name=path.name))
            return
        if any(t.path == path for t in self.thumbnails):
            return
        if len(self.thumbnails) >= MAX_TOTAL_IMAGES:
            self.show_toast(ngettext("Maximum {n} image", "Maximum {n} images", MAX_TOTAL_IMAGES)
                            .format(n=MAX_TOTAL_IMAGES))
            return
        try:
            check(path)
        except ImageError as e:
            self.show_toast(str(e))
            return
        thumb = ImageThumbnail(path, self.remove_image)
        self.thumbnails.append(thumb)
        self.image_box.append(thumb)
        self.image_box.set_visible(True)
        self.update_warnings()

    def remove_image(self, thumb):
        self.thumbnails.remove(thumb)
        self.image_box.remove(thumb)
        self.image_box.set_visible(bool(self.thumbnails))
        self.update_warnings()

    # ── "Don't translate" option ───────────────────────────────
    def source_language(self):
        """The language the post is written in."""
        return self.codes[self.post_language_combo.get_selected()]

    def post_language(self):
        """The post's language if the "don't translate" option is on; otherwise None."""
        if not self.no_translate.get_active():
            return None
        return self.source_language()

    def engine(self):
        return self.engines[self.engine_combo.get_selected()]

    def update_engine(self, *_args):
        self.fallback.set_visible(self.engine() == "claude")
        self.update_no_translate()

    def update_no_translate(self, *_args):
        name = language_name(self.source_language())
        free = self.engine() == "free"
        # The free translators never "translate" a text into its own language.
        self.no_translate.set_sensitive(not free)
        if free:
            self.no_translate.set_subtitle(_("With the free translator, networks in {language} "
                                             "always use your text as is").format(language=name))
        elif self.no_translate.get_active():
            self.no_translate.set_subtitle(_("Networks in {language} will use your text as is, "
                                             "without calling Claude (free)").format(language=name))
        else:
            self.no_translate.set_subtitle(_("Claude adapts the text for every network"))

    # ── Step 1: translate ──────────────────────────────────────
    def translate(self, _button):
        text = self.post_text()
        networks = self.chosen_networks()
        forced_language = self.languages[self.language_combo.get_selected()]
        engine, fallback, source = self.engine(), self.fallback.get_active(), self.source_language()
        # Networks in this language use the text as is (always, with the free translator).
        post_language = source if engine == "free" else self.post_language()
        if not text:
            self.show_toast(_("Write your post first"))
            return
        if not networks:
            self.show_toast(_("Choose at least one network"))
            return

        # For each network: (network, language, does it need translating?)
        plan = []
        for network in networks:
            language = forced_language or network.language
            plan.append((network, language, language != post_language))

        needs_translation = any(t for _n, _l, t in plan)
        if needs_translation and engine == "claude" and not fallback:
            try:
                secret("ANTHROPIC_API_KEY")
            except ConfigError as e:
                self.show_error(_("Claude API key missing"), e)
                return

        model, keep = self.config.model, self.config.keep

        def work():
            translator = (Translator(engine, model, fallback, keep)
                          if needs_translation else None)

            def one(step):
                network, language, translate = step
                if not translate:
                    return (network, language, text, True, "", "")   # your text as is
                result = translator.adapt(text, network, language, source)
                return (network, language, result.text, False, result.engine, result.note)

            # We translate every network at once, so we don't wait for one after another.
            with ThreadPoolExecutor(max_workers=len(plan)) as pool:
                return list(pool.map(one, plan))

        self.busy(True)
        self.translate_button.set_label(_("Translating…") if needs_translation else _("Preparing…"))
        in_background(work, self.translation_done)

    def translation_done(self, translations, error):
        self.busy(False)
        self.translate_button.set_label(_("Translate again"))
        if error:
            self.show_error(_("Couldn't translate"), error)
            return
        while (child := self.card_list.get_first_child()):
            self.card_list.remove(child)
        self.cards = []
        for network, language, text, original, engine, note in translations:
            card = PreviewCard(network, language, text, len(self.thumbnails), original,
                               engine, note)
            self.card_list.append(Gtk.Frame(child=card, css_classes=["view"]))
            self.cards.append(card)
        if any(t[5] for t in translations):
            self.show_toast(_("Claude didn't work, so the free translator was used"))

        any_automatic = any(c.network.type == "automatic" for c in self.cards)
        self.post_button.set_label(_("Post") if any_automatic else _("Save texts"))
        self.preview_section.set_visible(True)

    # ── Step 2: confirm and post ───────────────────────────────
    def confirm_post(self, _button):
        # Networks that were already posted successfully aren't sent again.
        automatic = [c for c in self.cards if c.network.type == "automatic" and not c.posted]
        manual = [c for c in self.cards if c.network.type == "manual" and not c.posted]
        image_count = len(self.thumbnails)

        too_long = [network_name(c.network.name) for c in automatic if c.over_limit()]
        if too_long:
            self.show_error(_("Text too long"),
                            _("Shorten it before posting to: {networks}.").format(
                                networks=", ".join(too_long)))
            return
        too_many = [max_images_text(c.network)
                    for c in automatic if image_count > MAX_IMAGES.get(c.network.name, 4)]
        if too_many:
            self.show_error(_("Too many images"), _("Remove images for: {networks}.").format(
                networks=", ".join(too_many)))
            return

        parts = []
        if automatic:
            names = ", ".join(network_name(c.network.name) for c in automatic)
            if image_count:
                parts.append(ngettext("It will be posted with {n} image to: {networks}.",
                                      "It will be posted with {n} images to: {networks}.",
                                      image_count).format(n=image_count, networks=names))
            else:
                parts.append(_("It will be posted to: {networks}.").format(networks=names))
        if manual:
            parts.append(_("Texts will be saved for: {networks}.").format(
                networks=", ".join(network_name(c.network.name) for c in manual)))
        no_alt = sum(1 for t in self.thumbnails if not t.alt.get_text().strip())
        if automatic and no_alt:
            parts.append("\n" + ngettext("{n} image without a description (alt).",
                                          "{n} images without a description (alt).",
                                          no_alt).format(n=no_alt))
        dialog = Adw.AlertDialog(heading=_("Post now?") if automatic else _("Save the texts?"),
                                 body="\n".join(parts))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("yes", _("Post") if automatic else _("Save"))
        dialog.set_response_appearance("yes", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("cancel")
        dialog.connect("response", lambda _d, r: r == "yes" and self.post(automatic, manual))
        dialog.present(self)

    def post(self, automatic, manual):
        # We copy everything now, on the interface thread (GTK isn't touched from other threads).
        automatic_jobs = [(c, c.text) for c in automatic]
        manual_data = [(c.network, c.language, c.text) for c in manual]
        images = self.images()
        folder = self.config.output_dir

        def work():
            results = []
            for card, text in automatic_jobs:
                try:
                    url = PUBLISHERS[card.network.name](text, card.language, images)
                    results.append((card, url, None))
                except (ConfigError, PublishError) as e:
                    results.append((card, None, e))
            path = save_manual_texts(folder, manual_data, images) if manual_data else None
            return results, path

        self.busy(True)
        in_background(work, self.post_done)

    def post_done(self, result, error):
        self.busy(False)
        if error:
            self.show_error(_("Unexpected error"), error)
            return
        results, path = result
        failures = 0
        for card, url, err in results:
            if err:
                failures += 1
                card.status.set_markup(f'<span foreground="#e01b24">✖ {escape(err)}</span>')
            else:
                card.posted = True
                card.status.set_markup(f'✔ <a href="{escape(url)}">{escape(_("View post"))}</a>')
        if path:
            for c in self.cards:
                if c.network.type == "manual":
                    c.posted = True
                    c.status.set_markup(escape(_("Saved to {path}")).format(
                        path=f"<tt>{escape(str(path))}</tt>"))

        if failures:
            self.show_toast(ngettext("{n} network failed; check the messages in red",
                                     "{n} networks failed; check the messages in red",
                                     failures).format(n=failures))
        else:
            self.show_toast(_("Done!"))
            # Avoids posting the same thing twice by accident.
            self.post_button.set_sensitive(False)


class Application(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_activate(self):
        window = self.props.active_window or Window(self)
        window.present()


def main() -> int:
    return Application().run(None)


if __name__ == "__main__":
    raise SystemExit(main())
