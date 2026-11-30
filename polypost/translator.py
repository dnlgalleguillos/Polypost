"""Translating a post for each network.

There are two engines:

- "claude": the Claude API. It doesn't just translate: it adapts the tone to
  each platform (the "tone" in config.yaml) and shortens the text if it goes
  over the limit. It's paid (a few cents per post).
- "free": free web translators through the deep-translator library, the same
  kind of services the Dialect app uses. First Google Translate; if Google is
  busy or blocks us, MyMemory. They translate literally: no tone, no shortening.

With fallback on, if Claude fails (no credit, no key, no connection…) the free
engine is used instead, and the result says so.

Every engine returns a Translation: the text plus which engine made it.
"""

import re
import threading
from dataclasses import dataclass

import anthropic
from deep_translator import GoogleTranslator, MyMemoryTranslator
from deep_translator.exceptions import BaseError as DeepTranslatorError

from polypost.i18n import N_, _
from polypost.config import LANGUAGES, Network

ENGINES = {
    "claude": N_("Claude (paid)"),          # shown with _() in the app
    "free": N_("Free"),                     # Google Translate, or MyMemory
}

INSTRUCTIONS = """You adapt social media posts for one specific platform and language.

Rules:
- Write the post in {language}, sounding like a native speaker on {platform}, not like a translation.
- Style for this platform: {tone}
- Keep the meaning, links (URLs exactly as written), @mentions and emojis of the original.
- Never translate or transliterate these names: {keep}.
- Hard limit: {limit} characters, counting spaces, links and emojis. Stay well under it.
- If the original is already in {language}, keep it, only adjusting the style for the platform.
- Reply with the final post text only: no quotes, no explanations, no notes."""


class TranslationError(Exception):
    pass


@dataclass
class Translation:
    text: str
    engine: str          # who translated it: "Claude", "Google Translate" or "MyMemory"
    note: str = ""       # e.g. why Claude wasn't used


# ── Claude ─────────────────────────────────────────────────────

class ClaudeTranslator:
    name = "Claude"

    def __init__(self, model: str):
        try:
            # Anthropic() reads the key from the ANTHROPIC_API_KEY variable (which comes from .env).
            self.client = anthropic.Anthropic()
        except anthropic.AnthropicError:
            raise TranslationError(_("ANTHROPIC_API_KEY is missing from the .env file."))
        self.model = model

    def _ask(self, messages: list, system: str) -> str:
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=4000,
                system=system,
                messages=messages,
                # "medium" is enough to translate short posts and is cheaper than "high".
                output_config={"effort": "medium"},
                # If a safety filter wrongly rejected the text, the API
                # automatically retries with another suitable model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.BadRequestError as e:
            if "credit balance" in str(e.message).lower():
                raise TranslationError(_(
                    "Your Claude API account has no credit. Add credit at "
                    "platform.claude.com → Settings → Billing, or use the free translator."))
            raise TranslationError(_("Claude rejected the request: {reason}").format(reason=e.message))
        except anthropic.AuthenticationError:
            raise TranslationError(_("The ANTHROPIC_API_KEY in the .env file is not valid."))
        except anthropic.RateLimitError:
            raise TranslationError(_("Too many requests to Claude; wait a minute and try again."))
        except anthropic.APIConnectionError:
            raise TranslationError(_("Can't reach the Claude API. Are you online?"))
        except anthropic.APIStatusError as e:
            raise TranslationError(_("Claude API error ({code}): {reason}").format(
                code=e.status_code, reason=e.message))

        if response.stop_reason == "refusal":
            raise TranslationError(_("Claude declined to translate this text."))
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        if not text:
            raise TranslationError(_("Claude returned an empty response."))
        return text

    def adapt(self, text: str, network: Network, language: str, source: str,
              keep=()) -> Translation:
        system = INSTRUCTIONS.format(
            keep=", ".join(keep) or "(none)",
            language=LANGUAGES[language],
            platform=network.name.capitalize(),
            tone=network.tone or "natural",
            limit=network.limit,
        )
        messages = [{"role": "user", "content": text}]
        result = self._ask(messages, system)

        # If it went over the limit, we ask once more for a shorter version.
        if len(result) > network.limit:
            messages += [
                {"role": "assistant", "content": result},
                {"role": "user", "content": (
                    f"That is {len(result)} characters; the limit is {network.limit}. "
                    "Shorten it, keeping the key message and any links."
                )},
            ]
            result = self._ask(messages, system)
        return Translation(result, self.name)


# ── Free web translators ───────────────────────────────────────

# Links, @mentions (also @user@server on Mastodon) and #hashtags must not be
# translated. Before translating we swap each one for a code like XZQ0, which
# translators leave alone, and afterwards we put the originals back.
PROTECTED = re.compile(
    r"https?://[^\s<>\"']+[^\s<>\"'.,;:!?)\]]"     # link, without the punctuation after it
    r"|@\w+(?:\.\w+)*(?:@[\w-]+(?:\.[\w-]+)+)?"    # @user or @user@server.social
    r"|#\w+")                                      # #hashtag (letters of any alphabet)
PLACEHOLDER = "XZQ{}"

# Language codes each service expects (they differ a little from ours).
GOOGLE_CODES = {"zh": "zh-CN"}
MYMEMORY_CODES = {"es": "es-ES", "en": "en-GB", "ru": "ru-RU", "zh": "zh-CN",
                  "pt": "pt-PT", "fr": "fr-FR", "de": "de-DE", "ja": "ja-JP"}
MYMEMORY_MAX = 450       # MyMemory accepts under 500 characters per request


def protect(text: str, keep=()) -> tuple[str, list[str]]:
    """Swaps links, mentions, hashtags and the `keep` words for codes (XZQ0, XZQ1…)."""
    pattern = PROTECTED
    if keep:
        # Longest first, so "GNOME Shell" wins over "GNOME".
        words = "|".join(re.escape(w) for w in sorted(keep, key=len, reverse=True))
        pattern = re.compile(PROTECTED.pattern + rf"|\b(?:{words})\b")
    saved = []

    def swap(match):
        saved.append(match.group())
        return PLACEHOLDER.format(len(saved) - 1)
    return pattern.sub(swap, text), saved


def restore(text: str, saved: list[str]) -> str:
    # Backwards, so XZQ1 doesn't match the start of XZQ12.
    for i in reversed(range(len(saved))):
        text = text.replace(PLACEHOLDER.format(i), saved[i])
    return text


def chunks(text: str, size: int) -> list[str]:
    """Splits the text into pieces of at most `size` characters, at line or sentence ends."""
    pieces, current = [], ""
    for part in re.split(r"(?<=[\n.!?。！？])", text):
        if current and len(current) + len(part) > size:
            pieces.append(current)
            current = ""
        while len(part) > size:              # a single very long sentence
            pieces.append(part[:size])
            part = part[size:]
        current += part
    if current:
        pieces.append(current)
    return pieces


class FreeTranslator:
    name = "free"

    def _google(self, text: str, source: str, target: str) -> str:
        g = GoogleTranslator(source=GOOGLE_CODES.get(source, source),
                             target=GOOGLE_CODES.get(target, target))
        return "".join(g.translate(piece) or "" for piece in chunks(text, 4500))

    def _mymemory(self, text: str, source: str, target: str) -> str:
        m = MyMemoryTranslator(source=MYMEMORY_CODES[source], target=MYMEMORY_CODES[target])
        result = []
        for piece in chunks(text, MYMEMORY_MAX):
            if not piece.strip():
                result.append(piece)
                continue
            out = m.translate(piece) or ""
            # MyMemory returns its errors as if they were the translation, in capitals.
            if "MYMEMORY WARNING" in out or ("INVALID" in out and out.isupper()):
                raise TranslationError(f"MyMemory: {out.capitalize()}")
            # It drops the line breaks at the edges of each piece; we keep them.
            lead = piece[:len(piece) - len(piece.lstrip())]
            trail = piece[len(piece.rstrip()):]
            result.append(lead + out.strip() + trail)
        return "".join(result)

    def adapt(self, text: str, network: Network, language: str, source: str,
              keep=()) -> Translation:
        if language == source:
            return Translation(text, "")
        safe, saved = protect(text, keep)
        errors = []
        for name, service in (("Google Translate", self._google), ("MyMemory", self._mymemory)):
            try:
                return Translation(restore(service(safe, source, language).strip(), saved), name)
            except (DeepTranslatorError, TranslationError, OSError) as e:
                errors.append(f"{name}: {getattr(e, 'message', None) or e}")
            except Exception as e:   # these libraries can fail in odd ways (pages change)
                errors.append(f"{name}: {type(e).__name__}")
        raise TranslationError(_("The free translators didn't work.") + " " + " · ".join(errors))


# ── What the app and the terminal use ──────────────────────────

class Translator:
    """Translates with the chosen engine; with fallback, uses the free one if Claude fails."""

    def __init__(self, engine: str = "claude", model: str = "claude-opus-5-5",
                 fallback: bool = True, keep=()):
        if engine not in ENGINES:
            raise TranslationError(_("Unknown translation engine '{engine}'. "
                                     "Use one of: {engines}").format(
                engine=engine, engines=", ".join(ENGINES)))
        self.engine, self.model, self.fallback = engine, model, fallback
        self.keep = list(keep)         # names that are never translated (config.yaml: keep)
        self.free = FreeTranslator()
        self._claude = None
        self._claude_error = None      # once Claude fails, we don't try it again for every network
        self._lock = threading.Lock()  # several networks are translated at the same time

    def _get_claude(self) -> ClaudeTranslator:
        with self._lock:
            if self._claude_error:
                raise TranslationError(self._claude_error)
            if self._claude is None:
                self._claude = ClaudeTranslator(self.model)
            return self._claude

    def adapt(self, text: str, network: Network, language: str, source: str = "en") -> Translation:
        if self.engine == "free":
            return self.free.adapt(text, network, language, source, self.keep)
        try:
            return self._get_claude().adapt(text, network, language, source, self.keep)
        except TranslationError as e:
            if not self.fallback:
                raise
            with self._lock:
                self._claude_error = self._claude_error or str(e)
            reason = str(e).split(". ")[0].rstrip(".")   # first sentence is enough here
            if language == source:
                return Translation(text, "", _("Claude failed ({reason}): your text is used as is")
                                   .format(reason=reason))
            result = self.free.adapt(text, network, language, source, self.keep)
            result.note = _("Claude failed ({reason}): translated with the free translator").format(
                reason=reason)
            return result
