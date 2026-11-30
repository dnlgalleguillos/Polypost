"""Posting to a Telegram channel through a bot.

The bot must be an administrator of the channel, with permission to post.
- Text only:         sendMessage
- One image:         sendPhoto (the text goes as the "caption")
- 2 to 10 images:    sendMediaGroup (an album; the text goes on the first one)

A caption can be at most 1024 characters. If the text is longer, the images are
sent first and then the text as a separate message.
"""

import json

import requests

from polypost.i18n import _
from polypost.config import secret
from polypost.images import ImageError, prepare
from polypost.networks.errors import PublishError

MAX_IMAGES = 10
MAX_IMAGE_BYTES = 5_000_000
MAX_CAPTION = 1024


def _call(token: str, method: str, **kwargs) -> dict:
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/{method}", timeout=90, **kwargs)
        data = r.json()
    except (requests.RequestException, ValueError):
        # We don't show the original exception: its text would include the URL with the token.
        raise PublishError(_("Couldn't connect to Telegram."))
    if not data.get("ok"):
        raise PublishError(_("Telegram rejected the message: {reason}").format(
            reason=data.get("description")))
    return data["result"]


def _link(message: dict) -> str:
    channel_username = message["chat"].get("username")
    if channel_username:
        return f"https://t.me/{channel_username}/{message['message_id']}"
    return f"(private channel, message {message['message_id']})"


def publish(text: str, language: str, images=()) -> str:
    if len(images) > MAX_IMAGES:
        raise PublishError(_("Telegram allows at most {n} images per album.").format(n=MAX_IMAGES))
    token = secret("TELEGRAM_BOT_TOKEN")
    channel = secret("TELEGRAM_CHAT_ID")

    if not images:
        return _link(_call(token, "sendMessage", json={"chat_id": channel, "text": text}))

    files = {}
    for i, image in enumerate(images):
        try:
            p = prepare(image.path, MAX_IMAGE_BYTES, max_side=2560)
        except ImageError as e:
            raise PublishError(str(e))
        extension = "png" if p.mime == "image/png" else "jpg"
        files[f"photo{i}"] = (f"image{i}.{extension}", p.data, p.mime)

    caption = text if len(text) <= MAX_CAPTION else ""

    if len(files) == 1:
        first = _call(token, "sendPhoto",
                      data={"chat_id": channel, "caption": caption},
                      files={"photo": files["photo0"]})
    else:
        album = [{"type": "photo", "media": f"attach://{name}"} for name in files]
        if caption:
            album[0]["caption"] = caption
        first = _call(token, "sendMediaGroup",
                      data={"chat_id": channel, "media": json.dumps(album)},
                      files=files)[0]

    if not caption:  # text too long for a caption: it goes in a separate message
        _call(token, "sendMessage", json={"chat_id": channel, "text": text})
    return _link(first)
