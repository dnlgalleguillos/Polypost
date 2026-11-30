# Polypost

Write a post **once** (in Spanish or English) and Polypost translates it into
each network's language: with **Claude**, which also adapts the tone to each
platform, or with a **free translator** (Google Translate / MyMemory). It shows
you a preview, asks for confirmation and publishes it.

It's a **GNOME desktop app** (GTK4 + libadwaita, the same style as GNOME's own
apps), and it can also be used from the terminal.

| Network  | Account                         | Language | Mode       | Status         |
|----------|---------------------------------|----------|------------|----------------|
| Bluesky  | @danielgalleguillos.bsky.social | English  | automatic  | ✅ ready        |
| Telegram | t.me/DanielGalleguillosCruz (bot) | English | automatic | ✅ ready        |
| Mastodon | floss.social/@dnlgalleguillos   | English  | automatic  | ✅ ready        |
| VK       | vk.com/danielgalleguillos       | Russian  | manual     | ✅ ready        |
| X        | @dnlgalleguillos                | English  | manual     | ✅ ready        |
| RedNote  | [rednote ID 42978834425](https://www.rednote.com/user/profile/6786fce6000000000801c198) | Chinese | manual | ✅ ready |
| LINE VOOM | [@429wlagh](https://line.me/R/ti/p/@429wlagh) | Japanese | manual | ✅ ready |

## Screenshots

| Write your post and add images | Choose networks and languages | Preview, post and copy |
|:---:|:---:|:---:|
| ![Writing a post with two images and their alt text](docs/screenshots/compose.png) | ![Network switches and language options](docs/screenshots/networks.png) | ![Posted to Mastodon; Russian text for VK and Japanese for LINE VOOM ready to copy](docs/screenshots/results.png) |

On the right: the English networks were posted with the original text, while
VK (Russian) and LINE VOOM (Japanese) got their translations ready to copy.
The screenshots were made with demo content: nothing was posted.

---

## 1. Installation (Debian + GNOME)

You need Python 3 and GNOME's graphical libraries (on Debian with GNOME they're
usually already installed):

```bash
sudo apt install python3 python3-venv python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

Then, from the project folder:

```bash
./install.sh
```

This script:

1. Creates the `.venv/` virtual environment and installs the libraries.
2. Adds **Polypost** to the GNOME applications menu (with its icon), for your
   user and without `sudo`. It copies two files: the launcher
   `~/.local/share/applications/io.github.dnlgalleguillos.Polypost.desktop`
   and the icon in `~/.local/share/icons/`.

To remove it from the menu: `./install.sh --uninstall`.

> If you move the project folder, run `./install.sh` again, because the
> launcher points to the current path.

### What is a virtual environment (venv)?

It's a folder (`.venv/`) with its own copy of Python and its own libraries.
That way Polypost's libraries don't get mixed up with the system's (in fact,
Debian won't let you install with `pip` outside a venv).

It's created with `--system-site-packages`. GTK's Python library (PyGObject)
is hard to install with `pip` because it has to be compiled. With that option,
the venv uses the one Debian already installed (`python3-gi`).

`requirements.txt` lists what gets installed inside the venv:

- `anthropic` – the official SDK for talking to Claude
- `requests` – for making HTTP requests to the networks
- `python-dotenv` – for reading the `.env` file
- `PyYAML` – for reading `config.yaml`
- `Pillow` – for preparing images (shrinking them and removing their metadata)
- `deep-translator` – for the free translators (Google Translate and MyMemory)

> If you'd rather "activate" the environment: `source .venv/bin/activate`. Then
> you can type `python` and `pip` on their own. To leave: `deactivate`.

---

## 2. Setting up the secrets (`.env`)

Keys **never** go in the code. They go in a `.env` file, which is listed in
`.gitignore` so it's never uploaded to a repository.

```bash
cp .env.example .env
chmod 600 .env          # only your user can read it
```

Open **`.env`** (not `.env.example`!) with your editor and fill in the values
following the sections below. The name starts with a dot, so it's a **hidden
file**: in Files (Nautilus) or in a file dialog, press **Ctrl+H** to see it.

Write each value right after the `=`, with no spaces or quotes.

### 2.1 Claude API key (`ANTHROPIC_API_KEY`)

Optional: you only need it to translate with Claude. The free translator works
without any key (see [Translation engines](#translation-engines)).

1. Go to <https://platform.claude.com> and sign in.
2. In **Settings → Billing**, add credit. The API is paid per use and is billed
   **separately** from a Claude.ai subscription. Translating a post costs cents.
3. Go to **Settings → API Keys → Create Key** and name it `Polypost`.
4. Copy the key. **It's only shown once.**
5. Paste it in `.env`: `ANTHROPIC_API_KEY=...`

### 2.2 Bluesky (`BLUESKY_HANDLE` and `BLUESKY_APP_PASSWORD`)

Bluesky uses **App Passwords**: special passwords just for programs, which you
can revoke at any time without changing your real password.

1. Go to <https://bsky.app> → **Settings**.
2. **Privacy and security → App Passwords**.
3. **Add App Password**, name: `Polypost`. Don't tick direct message access
   (it's not needed).
4. Copy the password (format `xxxx-xxxx-xxxx-xxxx`).
5. In `.env`:
   ```
   BLUESKY_HANDLE=danielgalleguillos.bsky.social
   BLUESKY_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
   ```

### 2.3 Telegram (`TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`)

On Telegram, programs post through a **bot**, and that bot has to be an
administrator of your channel.

**Create the bot:**

1. In Telegram, open a chat with **@BotFather** (the official bot, with the
   blue verified badge).
2. Send `/newbot`.
3. It asks for a display name (e.g. `Polypost Daniel`) and a username that ends
   in `bot` (e.g. `polypost_daniel_bot`).
4. BotFather replies with a **token** like `123456789:AAH…`. That's
   `TELEGRAM_BOT_TOKEN`. Whoever has the token controls the bot: don't share it,
   and cover it before sharing any screenshot. If it leaks, send `/revoke` to
   BotFather to get a new one.

**Give it permission in the channel:**

1. Open the bot's chat (the `t.me/...` link BotFather gave you) and press
   **Start**.
2. Open your channel → click the channel name → **⋮** → **Manage channel** →
   **Administrators** → **Add Administrator**.
3. Search for the bot's username (e.g. `polypost_daniel_bot`) and select it.
4. Leave **only** **Post messages** turned on (inside "Manage messages") and
   turn everything else off. Click **Save**.

**In `.env`:**

```
TELEGRAM_BOT_TOKEN=123456789:AAH...
TELEGRAM_CHAT_ID=@DanielGalleguillosCruz
```

`TELEGRAM_CHAT_ID` is the channel's **public username** (the one in its
`t.me/...` link), not its display name. The channel has to be public for this
to work.

### 2.4 Mastodon (`MASTODON_SERVER` and `MASTODON_ACCESS_TOKEN`)

Mastodon is made of many independent servers. Yours is **floss.social**, so the
token is created there.

1. Go to <https://floss.social> and sign in.
2. **Preferences** (the ⚙ gear) → **Development** → **New application**.
3. Application name: `Polypost`. Leave the Redirect URI as it is.
4. In **Scopes**, untick everything (`read`, `write`, `follow`…) and tick
   **only** `write:statuses` and `write:media`. That way the token can post and
   upload images, but can't read your messages or change your account.
5. Click **Submit**, open the new application and copy **Your access token**.
6. In `.env`:
   ```
   MASTODON_SERVER=https://floss.social
   MASTODON_ACCESS_TOKEN=the-token-you-copied
   ```
7. In `config.yaml`, set `enabled: true` under `mastodon` so its switch starts
   turned on.

If it ever leaks, open the same application and click **Regenerate**.

### 2.5 VK (optional: `VK_ACCESS_TOKEN`)

VK is set up as a **manual** network: Polypost writes the Russian text and you
paste it on your wall with the images. You need **no token** for that, so you
can skip this section.

Polypost can also post to VK by itself (`polypost/networks/vk.py`). To try it,
set `type: automatic` under `vk` in `config.yaml` and get a token as follows.

To post on your own wall, VK needs a **user token** with the `wall` and
`photos` rights. VK has been changing its developer platform (now called
**VK ID**), so this part may look a little different from what's described here.

> ⚠️ Tokens from the new VK ID login (they start with `vk2.`) **can't post**:
> VK answers with error 1051. You need a classic token (it starts with `vk1.`).

**Create the application:**

1. Go to <https://dev.vk.com> (VK for developers), sign in with your VK account
   and open **My apps** (it may send you to the VK ID developer page).
2. Create a new application of type **Web** or **Standalone**, named `Polypost`.
3. Copy its **App ID** (a number, e.g. `51234567`). It isn't secret.

**Get the token:** open this address in your browser, replacing `APP_ID` with
your number:

```
https://oauth.vk.com/authorize?client_id=APP_ID&display=page&redirect_uri=https://oauth.vk.com/blank.html&scope=wall,photos,offline&response_type=token&v=5.199
```

- VK asks whether you allow the app to access your wall and photos. Accept.
- `offline` means the token doesn't expire after 24 hours.
- You land on a blank page. Its address looks like
  `https://oauth.vk.com/blank.html#access_token=vk1.a.XXXX&expires_in=0&user_id=...`.
  Copy **only** the part between `access_token=` and the next `&`.

**In `.env`:**

```
VK_ACCESS_TOKEN=vk1.a.XXXX
```

Then set `type: automatic` and `enabled: true` under `vk` in `config.yaml`.

This token gives access to your wall: never share it, and close that browser tab
(the token is in its address). If it leaks, go to VK → **Settings → Security →
Sign out of all sessions**.

If VK says the app can't get the `wall` right, the application needs approval
from VK: write to VK developer support explaining that it's a personal tool for
posting on your own wall.

### 2.6 Manual networks (VK, X, RedNote, LINE VOOM)

They need no keys: Polypost only writes the translated text, and you paste it
yourself. LINE VOOM is manual because LINE has no public API for VOOM posts
(its Messaging API only sends chat messages to your followers). Paste the text
in VOOM Studio: <https://voom-studio.line.biz/account/@429wlagh/posts/voom>.

---

## 3. Settings (`config.yaml`)

Settings that **aren't** secrets go here. For each network:

- `enabled`: whether it's used by default (the starting state of its switch).
- `type`: `automatic` (posted for you) or `manual` (only the text is generated).
- `language`: default language (`en`, `ru`, `zh`, `ja`, `es`…).
- `limit`: the network's maximum number of characters. If Claude goes over, it's
  asked once to shorten it; if it's still over, the preview warns you.
- `tone`: style instructions for Claude. Change them as you like.

General settings:

- `translator`: the translation engine used by default, `claude` or `free`.
- `fallback`: `true` to use the free translator automatically when Claude fails
  (for example, when your Claude API account has no credit).
- `model`: the Claude model used for translations.
- `keep`: names that are never translated, like `[Polypost, GNOME, Debian]`.
  Add your project or brand names here.
- `output_dir`: the folder where the manual networks' texts are saved.

### Translation engines

| | Claude (`claude`) | Free (`free`) |
|---|---|---|
| Cost | a few cents per post | free, no key needed |
| Adapts the tone to each network (`tone`) | ✅ | ❌ literal translation |
| Shortens the text if it's over the limit | ✅ | ❌ the preview warns you, and you edit it |
| Links, @mentions and #hashtags | kept | kept (they're protected before translating) |
| Where your text goes | Anthropic | Google, or MyMemory |

The free engine is the same idea as the [Dialect](https://apps.gnome.org/Dialect/)
app: it sends your text to a public translation website through the
`deep-translator` library. It tries **Google Translate** first. Google sometimes
blocks programs that use it without its paid API; when that happens, Polypost
switches to **MyMemory** on its own. MyMemory allows about 5,000 free characters
per day, which is plenty for a few posts.

Before translating, links, @mentions and #hashtags are swapped for codes like
`XZQ0`, which translators leave alone, and then put back. That way `#FLOSS`
stays `#FLOSS` in Russian or Japanese.
The same happens with the names in `keep` (otherwise a translator may turn
"Polypost" into "полипост").

**Fallback:** with `fallback: true`, if Claude fails (no credit, missing key,
no connection…), Polypost uses the free engine and tells you so on each card.

### Interface language

The app's own texts (buttons, labels, messages) are in **English**. The code is
ready for translations of the interface (see "Translating the interface" in
section 6), but none are included, so Polypost is in English on every system.
This is separate from the languages your posts are translated into, which are
set per network above.

---

## 4. Using the app

Open **Activities**, search for **Polypost** and open it (or run
`./polypost-gui.sh`).

1. **Your post**: write it in the top box. The counter shows
   `characters / limit`, using the lowest limit of the chosen networks. Hover
   over it to see each network's limit. If you go over, the counter changes
   color and a warning lists the affected networks.
2. **Images (optional)**: click **Add** or drag images onto that section. JPG,
   PNG, WebP and GIF are supported.
   - Write a description in each image's **Description (alt)** field: screen
     readers read it aloud for blind people. It's optional, but highly
     recommended. Bluesky and Mastodon use it; Telegram and VK don't support it.
   - Click an image's ✕ to remove it.
   - Before uploading, Polypost **shrinks** them if they're very large and
     **removes their metadata**. Phone photos can carry the GPS location where
     they were taken.
   - How many each network accepts: Bluesky 4, Mastodon 4, Telegram 10 (as an
     album). If you
     add more than a chosen network accepts, you get a warning.
3. **Networks**: choose them with the switches. The ones that aren't built yet
   are greyed out ("coming soon"). The starting values come from `config.yaml`.
4. **Language**:
   - **Translate with**: Claude or the free translator (see
     [Translation engines](#translation-engines)). The starting value comes from
     `config.yaml`.
   - **If Claude fails, use the free translator**: only shown with Claude. On
     by default.
   - **Translation language**: leave "Each network's default" or force one for
     all of them.
   - **Language your post is written in**: the free translator needs it.
   - **Don't translate if already in that language**: networks in the same
     language as your post use your text as is, **without calling Claude** (it
     costs nothing). For example: if you write in English, Bluesky, Mastodon and
     Telegram post your exact text, and only VK, RedNote and LINE VOOM get
     translated. With the free translator this always happens.
5. Click **Translate and preview**. A card appears for each network with the
   translated text and a `characters / limit` counter. If it's over the limit, it
   turns red and tells you by how many characters.
   - Each card says who translated it (Claude, Google Translate or MyMemory).
     If Claude failed and the free translator was used, the card explains why.
   - **You can edit any text** before posting. The counter updates as you type.
   - Manual networks (VK, X, RedNote, LINE VOOM) have a **Copy text** button. You attach their
     images by hand; the list is saved next to the text.
6. Click **Post**. If any text is over its limit, it won't let you post until
   you shorten it. The app asks for confirmation and then shows a **View post**
   link on each card, or the error in red.
   - If a network fails, clicking **Post** again **only retries the one that
     failed**: the same thing is never posted twice.
   - Texts for manual networks are saved in the `output/` folder.

If a key is missing from `.env`, the app warns you with a banner at the top
(e.g. "ANTHROPIC_API_KEY is missing from the .env file").

## 5. Using it from the terminal (optional)

```bash
./polypost.sh "Just shipped a new version of my project 🎉 https://example.org"
```

If you leave out the text, it asks you for it (you can type several lines;
finish with Enter and then **Ctrl+D**). You can also read it from a file:

```bash
./polypost.sh --file draft.txt
```

Options:

| Option                     | What it does                                           |
|----------------------------|--------------------------------------------------------|
| `--dry-run`                | Translates and shows the preview, **without posting**  |
| `--only bluesky,telegram`  | Uses only those networks                               |
| `--language es`            | Forces that language on every network                  |
| `--image photo.jpg`        | Attaches an image (repeat it for several)              |
| `--engine free`            | Translates with the free translator instead of Claude  |
| `--no-fallback`            | If Claude fails, stops instead of using the free translator |
| `--source es`              | Your post is written in Spanish (the free translator needs it; default `en`) |
| `--no-translate en`        | Your post is already in English: it isn't translated for English networks |
| `--help`                   | Shows the help                                         |

You'll always see the preview and have to answer `y` (yes) to post.

**Tip to get started:** try `--dry-run` first, then post to a single network:
`./polypost.sh --only telegram "Test"`.

### Shortcut to use it from any folder

```bash
mkdir -p ~/.local/bin
ln -s "$PWD/polypost.sh" ~/.local/bin/polypost
```

On Debian, `~/.local/bin` is added to the `PATH` the next time you log in.
After that, just type `polypost "my post"`.

---

## 6. How the code is organized

```
polypost/
├── gui.py          # the desktop app (GTK4 + libadwaita)
├── cli.py          # the terminal version
├── config.py       # reads config.yaml and .env
├── translator.py   # translates: Claude, or free (Google / MyMemory)
├── output.py       # saves the manual networks' texts
├── images.py       # shrinks images and removes their metadata
├── i18n.py         # translates the interface itself (gettext)
└── networks/
    ├── bluesky.py  # logs in, uploads images and creates the post
    ├── mastodon.py # uploads images (with alt) and creates the status
    ├── telegram.py # sends text, a photo or an album to the channel with the bot
    └── vk.py       # uploads photos and posts on your wall
po/
└── polypost.pot    # template with every interface text (generated)
tools/i18n.py       # extract / update / compile the translations
tests/              # automatic tests (run: ./run-tests.sh)
locale/             # compiled translations (.mo), created by install.sh
```

The app and the terminal share everything else (translator, networks,
settings): only the way it's displayed changes. Each network is a module with a
`publish(text, language, images)` function that returns the post's link. To add
a new network, you create its module and register it in `networks/__init__.py`.
It will then show up in both the app and the terminal.

There's one important idea in `gui.py`: the window is drawn on a single thread.
If that thread sat waiting for Claude or Bluesky, the window would freeze. That's
why slow tasks run on another thread (`in_background`).

### Translating the interface (gettext)

Every text you see in the app or the terminal is written in English in the
code, wrapped in `_()` (or `ngettext()` when it has a number, so each language
can use its own plurals):

```python
row.set_title(_("Translate with"))
```

At startup, `polypost/i18n.py` looks for that text in
`locale/<language>/LC_MESSAGES/polypost.mo` and shows the translation, or the
English original if there's none (today there are no translations, so it's
always English). The `.mo` files are compiled from the `.po` files in `po/`,
which are plain text:

```
msgid "Translate with"
msgstr "Traduire avec"
```

You don't need GNU gettext installed; `tools/i18n.py` does its job:

| Command | What it does |
|---|---|
| `python3 tools/i18n.py update` | After changing texts in the code: updates `po/polypost.pot` and adds the new texts to every `.po` (keeps the translations already done) |
| `python3 tools/i18n.py compile` | Turns every `.po` into a `.mo` (run it after editing a `.po`) |

To **add a language**, for example Portuguese: `cp po/polypost.pot po/pt.po`,
fill in the `msgstr` lines (in a text editor, **Poedit** or GNOME's
**Translation Editor**, both in Debian), set `Language: pt` in its header and
run `compile`. To see it, add `POLYPOST_LANGUAGE=pt` to `.env` (or use a
system in that language). Keep the `{names}` in braces exactly as they are: `compile`
skips any translation where they don't match.

### Tests

The `tests/` folder checks Polypost automatically: config loading, image
cleaning (metadata, size), link/name protection when translating, the fallback
from Claude to the free translator, every network, the terminal flow and the
interface-translation tools. Run them all with:

```bash
./run-tests.sh
```

It takes a few seconds and ends with `OK`, or shows which test failed and why.
**Tests never use the internet and never post anything**: every network,
Claude and the free translators are replaced by fakes, and the real `.env`
isn't read. Run them after every change to the code. `./run-tests.sh -v`
shows each test's name.

---

## 7. Common problems

- **Polypost doesn't show up in Activities** → log out and back in, or run
  `./install.sh` again.
- **The app won't open** → run `./polypost-gui.sh` in a terminal to see the
  error.
- **"X is missing from the .env file"** → you haven't filled in that value in
  `.env`. Check you edited `.env` and not `.env.example`.
- **Bluesky: `AuthenticationRequired` / `Invalid identifier or password`** →
  check the handle and that you're using the App Password, not your normal one.
- **Telegram: `chat not found`** → check `TELEGRAM_CHAT_ID`: it must be the
  channel's public `@username` (with `@`), and the channel must be public.
- **Telegram: `Unauthorized`** → the token is wrong or was revoked; copy the
  current one from BotFather (`/mybots` → your bot → **API Token**).
- **Telegram: `need administrator rights`** → the bot isn't a channel admin or
  doesn't have the "Post messages" permission.
- **Mastodon: "didn't accept the access token"** → check `MASTODON_ACCESS_TOKEN`
  and that `MASTODON_SERVER` is your server (`https://floss.social`).
- **Mastodon: `This action is outside the authorized scopes`** → the
  application is missing `write:statuses` or `write:media`. Edit it, tick them
  and copy the regenerated token.
- **VK: error 1051** → it's a VK ID token (`vk2.`): get a classic one (`vk1.`)
  as in section 2.5.
- **VK: error 5** → the token is wrong or expired; get a new one.
- **VK: error 15 or 214** → the token doesn't have the `wall`/`photos` rights.
- **Claude: "Your Claude API account has no credit"** → the API is paid
  separately from Claude.ai: add credit at platform.claude.com → Settings →
  Billing. Meanwhile, use the free translator (with `fallback: true` it's
  used automatically).
- **"The free translators didn't work"** → Google may be blocking automatic
  requests from your connection, and MyMemory may have reached its daily limit
  (about 5,000 characters). Wait a while (MyMemory resets every day) or use
  Claude.
- **Claude: "The ANTHROPIC_API_KEY in the .env file is not valid"** → check the
  key at platform.claude.com.

---

## 8. License

Polypost is free software: you can redistribute it and/or modify it under the
terms of the **GNU General Public License, version 3 or (at your option) any
later version** (GPL-3.0-or-later). See the [`LICENSE`](LICENSE) file.

In short: anyone can use, study, share and change it, but if they distribute a
modified version, it has to stay under the GPL with its source code available.
