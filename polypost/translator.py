"""Translating and adapting a post with the Claude API."""

import anthropic

from polypost.config import LANGUAGES, Network

INSTRUCTIONS = """You adapt social media posts for one specific platform and language.

Rules:
- Write the post in {language}, sounding like a native speaker on {platform}, not like a translation.
- Style for this platform: {tone}
- Keep the meaning, links (URLs exactly as written), @mentions and emojis of the original.
- Hard limit: {limit} characters, counting spaces, links and emojis. Stay well under it.
- If the original is already in {language}, keep it, only adjusting the style for the platform.
- Reply with the final post text only: no quotes, no explanations, no notes."""


class TranslationError(Exception):
    pass


class Translator:
    def __init__(self, model: str):
        # Anthropic() reads the key from the ANTHROPIC_API_KEY variable (which comes from .env).
        self.client = anthropic.Anthropic()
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
                raise TranslationError(
                    "Your Claude API account has no credit. Add credit at "
                    "platform.claude.com → Settings → Billing, or turn on "
                    "\"Don't translate if already in that language\".")
            raise TranslationError(f"Claude rejected the request: {e.message}")
        except anthropic.AuthenticationError:
            raise TranslationError("The ANTHROPIC_API_KEY in the .env file is not valid.")
        except anthropic.RateLimitError:
            raise TranslationError("Too many requests to Claude; wait a minute and try again.")
        except anthropic.APIConnectionError:
            raise TranslationError("Can't reach the Claude API. Are you online?")
        except anthropic.APIStatusError as e:
            raise TranslationError(f"Claude API error ({e.status_code}): {e.message}")

        if response.stop_reason == "refusal":
            raise TranslationError("Claude declined to translate this text.")
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        if not text:
            raise TranslationError("Claude returned an empty response.")
        return text

    def adapt(self, text: str, network: Network, language: str) -> str:
        system = INSTRUCTIONS.format(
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
        return result
