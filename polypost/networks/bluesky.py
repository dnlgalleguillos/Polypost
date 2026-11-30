"""Posting to Bluesky through its API (the AT Protocol).

Steps:
  1. createSession: with your handle and App Password we get a temporary token.
  2. uploadBlob:    each image is uploaded as a "blob" (if there are any).
  3. createRecord:  we create a record of type "post" in your repository.

Bluesky doesn't detect links or hashtags on its own: they have to be marked as
"facets", saying at which position (in UTF-8 bytes) each one starts and ends.
"""

import re
from datetime import datetime, timezone

import requests

from polypost.i18n import _
from polypost.config import secret
from polypost.images import ImageError, prepare
from polypost.networks.errors import PublishError

SERVER = "https://bsky.social/xrpc"
MAX_IMAGES = 4
MAX_IMAGE_BYTES = 950_000   # Bluesky rejects images of 1 MB or more

RE_URL = re.compile(r"https?://[^\s<>\"']+[^\s<>\"'.,;:!?)\]]")
RE_HASHTAG = re.compile(r"(?:^|\s)(#[^\d\s#][^\s#]*)")


def _byte_range(text: str, start: int, end: int) -> dict:
    """Converts character positions into UTF-8 byte positions."""
    return {
        "byteStart": len(text[:start].encode("utf-8")),
        "byteEnd": len(text[:end].encode("utf-8")),
    }


def find_facets(text: str) -> list[dict]:
    facets = []
    for m in RE_URL.finditer(text):
        facets.append({
            "index": _byte_range(text, m.start(), m.end()),
            "features": [{"$type": "app.bsky.richtext.facet#link", "uri": m.group()}],
        })
    for m in RE_HASHTAG.finditer(text):
        tag = m.group(1).rstrip(".,;:!?")
        start = m.start(1)
        facets.append({
            "index": _byte_range(text, start, start + len(tag)),
            "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": tag[1:]}],
        })
    return facets


def _upload_images(session: dict, images) -> dict:
    """Uploads each image as a "blob" and returns the post's "embed" block."""
    headers = {"Authorization": f"Bearer {session['accessJwt']}"}
    items = []
    for image in images:
        try:
            p = prepare(image.path, MAX_IMAGE_BYTES)
        except ImageError as e:
            raise PublishError(str(e))
        r = requests.post(f"{SERVER}/com.atproto.repo.uploadBlob",
                          headers={**headers, "Content-Type": p.mime},
                          data=p.data, timeout=60)
        if r.status_code != 200:
            raise PublishError(_("Bluesky didn't accept the image {name}: {reason}").format(
                name=image.path.name, reason=r.text))
        items.append({
            "alt": image.alt,
            "image": r.json()["blob"],
            "aspectRatio": {"width": p.width, "height": p.height},
        })
    return {"$type": "app.bsky.embed.images", "images": items}


def publish(text: str, language: str, images=()) -> str:
    if len(images) > MAX_IMAGES:
        raise PublishError(_("Bluesky allows at most {n} images.").format(n=MAX_IMAGES))
    handle = secret("BLUESKY_HANDLE").lstrip("@")
    password = secret("BLUESKY_APP_PASSWORD")

    # 1. Log in
    try:
        r = requests.post(f"{SERVER}/com.atproto.server.createSession",
                          json={"identifier": handle, "password": password}, timeout=30)
    except requests.RequestException:
        raise PublishError(_("Couldn't connect to Bluesky."))
    if r.status_code != 200:
        raise PublishError(_("Bluesky didn't accept the login: {reason}").format(reason=r.text))
    session = r.json()

    # 2. Upload the images (if any)
    try:
        embed = _upload_images(session, images) if images else None
    except requests.RequestException:
        raise PublishError(_("The connection dropped while uploading images to Bluesky."))

    # 3. Create the post
    record = {
        "$type": "app.bsky.feed.post",
        "text": text,
        "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "langs": [language],
    }
    facets = find_facets(text)
    if facets:
        record["facets"] = facets
    if embed:
        record["embed"] = embed

    try:
        r = requests.post(
            f"{SERVER}/com.atproto.repo.createRecord",
            headers={"Authorization": f"Bearer {session['accessJwt']}"},
            json={"repo": session["did"], "collection": "app.bsky.feed.post", "record": record},
            timeout=30,
        )
    except requests.RequestException:
        raise PublishError(_("The connection to Bluesky dropped while posting."))
    if r.status_code != 200:
        raise PublishError(_("Bluesky rejected the post: {reason}").format(reason=r.text))

    # The response has a "uri" like at://did/app.bsky.feed.post/ID; we build the web link.
    post_id = r.json()["uri"].rsplit("/", 1)[-1]
    return f"https://bsky.app/profile/{session['handle']}/post/{post_id}"
