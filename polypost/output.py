"""Saving the texts for the manual networks (VK, X, RedNote, LINE VOOM) to a file."""

from datetime import datetime
from pathlib import Path

from polypost.i18n import _


def save_manual_texts(folder: Path, manual: list[tuple], images=()) -> Path:
    """manual is a list of (network, language, text). Returns the file path."""
    folder.mkdir(exist_ok=True)
    path = folder / f"{datetime.now():%Y-%m-%d_%H%M%S}.txt"
    with open(path, "w", encoding="utf-8") as f:
        if images:
            f.write(_("Images to attach by hand:") + "\n")
            for img in images:
                f.write(f"  - {img.path}" + (f"  (alt: {img.alt})" if img.alt else "") + "\n")
            f.write("\n")
        for network, language, text in manual:
            f.write(f"===== {network.name.upper()} ({language}) =====\n{text}\n\n")
    return path
