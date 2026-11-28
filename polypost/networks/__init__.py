"""One module per social network. Each exposes publish(text, language, images) -> post URL."""

from polypost.networks import bluesky, mastodon, telegram, vk
from polypost.networks.errors import PublishError

# Networks with automatic posting that are already implemented.
PUBLISHERS = {
    "bluesky": bluesky.publish,
    "telegram": telegram.publish,
    "mastodon": mastodon.publish,
    "vk": vk.publish,
}

# How many images each network accepts in a single post.
MAX_IMAGES = {
    "bluesky": bluesky.MAX_IMAGES,
    "telegram": telegram.MAX_IMAGES,
    "mastodon": mastodon.MAX_IMAGES,
    "vk": vk.MAX_IMAGES,
    "x": 4,
    "rednote": 18,
    "line": 20,
}

__all__ = ["PUBLISHERS", "MAX_IMAGES", "PublishError"]
