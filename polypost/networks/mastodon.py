"""Posting to Mastodon through its REST API.

Mastodon is decentralized: every server ("instance") has its own API. Your
account lives on floss.social, so all the calls go to that server.

Steps:
  1. POST /api/v2/media     each image is uploaded with its description (alt).
     Big images can be processed in the background: in that case the server
     answers 202 and we ask again until it's ready.
  2. POST /api/v1/statuses  we create the post ("status") with the media ids.

Mastodon detects links, hashtags and mentions on its own, so (unlike Bluesky)
there's nothing to mark by hand.
"""

import time
import uuid

import requests

from polypost.i18n import _
from polypost.config import secret
from polypost.images import ImageError, prepare
from polypost.networks.errors import PublishError

MAX_IMAGES = 4
MAX_IMAGE_BYTES = 8_000_000      # older servers reject images over 8 MB
MEDIA_WAIT_SECONDS = 60


def _server() -> str:
    server = secret("MASTODON_SERVER").strip().rstrip("/")
    if not server.startswith("http"):
        server = "https://" + server
    return server


def _error(r: requests.Response) -> str:
    try:
        return r.json().get("error", r.text)
    except ValueError:
        return r.text


def _upload_image(server: str, headers: dict, image) -> str:
    """Uploads one image and returns its media id once it's ready."""
    try:
        p = prepare(image.path, MAX_IMAGE_BYTES, max_side=2560)
    except ImageError as e:
        raise PublishError(str(e))
    extension = "png" if p.mime == "image/png" else "jpg"
    r = requests.post(f"{server}/api/v2/media", headers=headers,
                      files={"file": (f"image.{extension}", p.data, p.mime)},
                      data={"description": image.alt}, timeout=90)
    if r.status_code not in (200, 202):
        raise PublishError(_("Mastodon didn't accept the image {name}: {reason}").format(
            name=image.path.name, reason=_error(r)))
    media = r.json()

    # 202 = still processing. We check every second until it has a URL.
    deadline = time.monotonic() + MEDIA_WAIT_SECONDS
    while media.get("url") is None:
        if time.monotonic() > deadline:
            raise PublishError(_("Mastodon took too long to process {name}.").format(
                name=image.path.name))
        time.sleep(1)
        r = requests.get(f"{server}/api/v1/media/{media['id']}", headers=headers, timeout=30)
        if r.status_code not in (200, 206):
            raise PublishError(_("Mastodon couldn't process {name}: {reason}").format(
                name=image.path.name, reason=_error(r)))
        media = r.json()
    return media["id"]


def publish(text: str, language: str, images=()) -> str:
    if len(images) > MAX_IMAGES:
        raise PublishError(_("Mastodon allows at most {n} images.").format(n=MAX_IMAGES))
    server = _server()
    headers = {"Authorization": f"Bearer {secret('MASTODON_ACCESS_TOKEN')}"}

    try:
        media_ids = [_upload_image(server, headers, image) for image in images]

        # The Idempotency-Key tells the server "this is the same post": if the
        # request is accidentally sent twice, it's only published once.
        r = requests.post(
            f"{server}/api/v1/statuses",
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
            json={"status": text, "language": language,
                  "visibility": "public", "media_ids": media_ids},
            timeout=30,
        )
    except requests.RequestException:
        raise PublishError(_("Couldn't connect to Mastodon."))
    if r.status_code == 401:
        raise PublishError(_("Mastodon didn't accept the access token "
                             "(check MASTODON_ACCESS_TOKEN)."))
    if r.status_code != 200:
        raise PublishError(_("Mastodon rejected the post: {reason}").format(reason=_error(r)))
    return r.json()["url"]
