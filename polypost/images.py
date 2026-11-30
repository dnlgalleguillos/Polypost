"""Preparing images before uploading them to a network.

Each network has a maximum size per image (Bluesky: under 1 MB). Also, phone
photos usually carry EXIF metadata, which can include the GPS location where
they were taken. That's why every image is saved again from scratch here: it's
rotated according to the camera orientation, shrunk if needed, and all its
metadata is removed.
"""

import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from polypost.i18n import _

EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif")


@dataclass
class ImageFile:
    path: Path
    alt: str = ""     # alt text (a description for blind people)


@dataclass
class PreparedImage:
    data: bytes
    mime: str         # "image/jpeg" or "image/png"
    width: int
    height: int


class ImageError(Exception):
    pass


def check(path: Path) -> None:
    """Raises ImageError if the file isn't an image we can use."""
    try:
        with Image.open(path) as img:
            img.verify()
    except Exception:
        raise ImageError(_("{name} is not a valid image (JPG, PNG, WebP or GIF).").format(
            name=path.name))


def prepare(path: Path, max_bytes: int, max_side: int = 2000) -> PreparedImage:
    """Returns the image ready to upload: no metadata and under max_bytes."""
    try:
        img = Image.open(path)
        img.seek(0)                      # for an animated GIF, the first frame
        img = ImageOps.exif_transpose(img)
    except Exception:
        raise ImageError(_("Couldn't open {name}.").format(name=Path(path).name))

    transparent = img.mode in ("RGBA", "LA") or "transparency" in img.info
    side = max_side
    while side >= 400:
        copy = img.copy()
        copy.thumbnail((side, side))     # shrinks while keeping the proportions

        # With transparency we try PNG first, so we don't lose it.
        if transparent:
            buf = io.BytesIO()
            copy.convert("RGBA").save(buf, "PNG", optimize=True)
            if buf.tell() <= max_bytes:
                return PreparedImage(buf.getvalue(), "image/png", *copy.size)
            background = Image.new("RGB", copy.size, "white")
            background.paste(copy.convert("RGBA"), mask=copy.convert("RGBA").getchannel("A"))
            copy = background

        rgb = copy.convert("RGB")
        for quality in (90, 82, 74, 65):
            buf = io.BytesIO()
            rgb.save(buf, "JPEG", quality=quality, optimize=True)
            if buf.tell() <= max_bytes:
                return PreparedImage(buf.getvalue(), "image/jpeg", *rgb.size)
        side = int(side * 0.75)

    raise ImageError(_("Couldn't shrink {name} enough.").format(name=Path(path).name))
