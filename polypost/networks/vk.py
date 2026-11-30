"""Posting to your VK (VKontakte) wall through the VK API.

Every call is a "method" at https://api.vk.com/method/<name>, with the access
token and the API version sent as parameters.

Steps:
  1. users.get                 who owns the token (your numeric user id).
  2. For each image (if any):
     photos.getWallUploadServer  VK gives us a one-time upload address,
     (upload the file there)     which answers with "server", "photo" and "hash",
     photos.saveWallPhoto        and with those VK saves the photo.
  3. wall.post                 the post, with the photos as "attachments".

Posting to a wall needs a *user* token with the "wall" and "photos" rights.
The README explains how to get it. VK doesn't support alt text on photos.
"""

import requests

from polypost.i18n import N_, _
from polypost.config import secret
from polypost.images import ImageError, prepare
from polypost.networks.errors import PublishError

API = "https://api.vk.com/method"
VERSION = "5.199"
MAX_IMAGES = 10
MAX_IMAGE_BYTES = 10_000_000

# VK error codes that deserve a clearer explanation.
FRIENDLY_ERRORS = {
    5: N_("VK didn't accept the access token: it's wrong or expired. "
          "Get a new one (see the README)."),
    15: N_("The VK token doesn't have permission for this. "
           "It needs the \"wall\" and \"photos\" rights."),
    214: N_("VK doesn't allow posting on that wall."),
    1051: N_("This kind of VK token (VK ID, starting with vk2.) can't post. "
             "You need a classic user token (see the README)."),
}


def _call(token: str, method: str, **params):
    try:
        # The token goes in the request body (not the URL), so it never ends up in error messages.
        r = requests.post(f"{API}/{method}",
                          data={**params, "access_token": token, "v": VERSION}, timeout=60)
        data = r.json()
    except (requests.RequestException, ValueError):
        raise PublishError(_("Couldn't connect to VK."))
    if "error" in data:
        code = data["error"].get("error_code")
        if code in FRIENDLY_ERRORS:
            raise PublishError(_(FRIENDLY_ERRORS[code]))
        raise PublishError(_("VK rejected the request ({method}, error {code}): {reason}").format(
            method=method, code=code, reason=data["error"].get("error_msg")))
    return data["response"]


def _upload_image(token: str, image) -> str:
    """Uploads one image and returns its attachment id ("photo<owner>_<id>")."""
    try:
        p = prepare(image.path, MAX_IMAGE_BYTES, max_side=2560)
    except ImageError as e:
        raise PublishError(str(e))
    upload_url = _call(token, "photos.getWallUploadServer")["upload_url"]
    extension = "png" if p.mime == "image/png" else "jpg"
    try:
        r = requests.post(upload_url, files={"photo": (f"image.{extension}", p.data, p.mime)},
                          timeout=90)
        uploaded = r.json()
    except (requests.RequestException, ValueError):
        raise PublishError(_("The connection dropped while uploading {name} to VK.").format(
            name=image.path.name))
    if not uploaded.get("photo") or uploaded["photo"] == "[]":
        raise PublishError(_("VK didn't accept the image {name}.").format(name=image.path.name))
    saved = _call(token, "photos.saveWallPhoto", server=uploaded["server"],
                  photo=uploaded["photo"], hash=uploaded["hash"])[0]
    return f"photo{saved['owner_id']}_{saved['id']}"


def publish(text: str, language: str, images=()) -> str:
    if len(images) > MAX_IMAGES:
        raise PublishError(_("VK allows at most {n} images per post.").format(n=MAX_IMAGES))
    token = secret("VK_ACCESS_TOKEN")

    owner_id = _call(token, "users.get")[0]["id"]
    attachments = [_upload_image(token, image) for image in images]

    params = {"owner_id": owner_id, "message": text}
    if attachments:
        params["attachments"] = ",".join(attachments)
    post_id = _call(token, "wall.post", **params)["post_id"]
    return f"https://vk.com/wall{owner_id}_{post_id}"
