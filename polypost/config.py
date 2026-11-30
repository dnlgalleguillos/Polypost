"""Loading config.yaml (settings) and .env (secrets)."""

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

# Project root folder (the one that contains config.yaml and .env)
ROOT = Path(__file__).resolve().parent.parent

# Readable name of each language, so we can ask Claude without ambiguity.
LANGUAGES = {
    "es": "Spanish",
    "en": "English",
    "ru": "Russian",
    "zh": "Simplified Mandarin Chinese (简体中文)",
    "pt": "Portuguese",
    "fr": "French",
    "de": "German",
    "ja": "Japanese (日本語)",
}


class ConfigError(Exception):
    """A problem in config.yaml or .env that the user has to fix."""


@dataclass
class Network:
    name: str
    enabled: bool
    type: str        # "automatic" or "manual"
    language: str
    limit: int
    tone: str


@dataclass
class Config:
    model: str
    output_dir: Path
    networks: dict[str, Network]
    translator: str = "claude"   # translation engine: claude or free
    fallback: bool = True        # use the free engine if Claude fails
    keep: list[str] = field(default_factory=list)   # names that are never translated


def load_config(path: Path = ROOT / "config.yaml") -> Config:
    if not path.exists():
        raise ConfigError(f"Can't find {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if data.get("translator", "claude") not in ("claude", "free"):
        raise ConfigError("translator must be 'claude' or 'free' in config.yaml.")

    networks = {}
    for name, n in (data.get("networks") or {}).items():
        language = str(n.get("language", "en"))
        if language not in LANGUAGES:
            raise ConfigError(f"Unknown language '{language}' for network '{name}'. "
                              f"Use one of: {', '.join(LANGUAGES)}")
        kind = n.get("type", "automatic")
        if kind not in ("automatic", "manual"):
            raise ConfigError(f"Network '{name}': type must be 'automatic' or 'manual'.")
        networks[name] = Network(
            name=name,
            enabled=bool(n.get("enabled", False)),
            type=kind,
            language=language,
            limit=int(n.get("limit", 300)),
            tone=str(n.get("tone", "")).strip(),
        )

    return Config(
        model=data.get("model", "claude-opus-5-5"),
        output_dir=ROOT / data.get("output_dir", "output"),
        networks=networks,
        translator=str(data.get("translator", "claude")),
        fallback=bool(data.get("fallback", True)),
        keep=[str(w) for w in (data.get("keep") or [])],
    )


def load_secrets() -> None:
    """Reads the .env file and puts its values into environment variables."""
    load_dotenv(ROOT / ".env")


def secret(name: str) -> str:
    """Returns a value from .env, or explains clearly which one is missing."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is missing from the .env file (see .env.example and the README).")
    return value
