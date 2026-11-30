"""Translating Polypost's own interface (buttons, labels, messages) with gettext.

This is not about translating your posts (that's translator.py). It's about the
fixed texts of the app, which a person translates once:

- In the code, every visible text is wrapped in _():   _("Translate with")
  Texts with a number use ngettext(), so each language can use its own plural forms.
- tools/i18n.py collects those texts into po/polypost.pot, and each language has
  its own file with the translations: po/es.po for Spanish.
- tools/i18n.py compile turns each .po into locale/<lang>/LC_MESSAGES/polypost.mo,
  which is what the app reads.

At startup we pick the language: POLYPOST_LANGUAGE in .env if you set it (for
example "es"), otherwise your system's language. If a text has no translation,
the English original is shown, so a missing translation never breaks anything.
"""

import gettext
import os
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
LOCALE_DIR = ROOT / "locale"
DOMAIN = "polypost"


def _chosen_languages():
    """The language set in .env (or the environment), or None to follow the system."""
    choice = (os.environ.get("POLYPOST_LANGUAGE")
              or dotenv_values(ROOT / ".env").get("POLYPOST_LANGUAGE") or "").strip()
    if not choice or choice == "auto":
        return None       # gettext then looks at LANGUAGE, LC_ALL, LC_MESSAGES and LANG
    return [choice]


_translation = gettext.translation(DOMAIN, LOCALE_DIR, languages=_chosen_languages(),
                                   fallback=True)
_ = _translation.gettext
ngettext = _translation.ngettext


def N_(text: str) -> str:
    """Marks a text to be translated later (for example in a constant); returns it unchanged."""
    return text


__all__ = ["_", "ngettext", "N_"]
