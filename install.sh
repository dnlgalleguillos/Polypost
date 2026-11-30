#!/usr/bin/env bash
# Installs Polypost for your user (no sudo):
#   1. creates the virtual environment and installs the libraries
#   2. adds Polypost to the GNOME applications menu
# To remove it from the menu:  ./install.sh --uninstall
set -euo pipefail

DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
APP_ID="io.github.dnlgalleguillos.Polypost"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f "$APPS/$APP_ID.desktop" "$ICONS/$APP_ID.svg"
    echo "Polypost removed from the menu. (The project and your .env are still in $DIR)"
    exit 0
fi

# Check that GTK4 and libadwaita are available on the system
if ! python3 -c "import gi; gi.require_version('Gtk','4.0'); gi.require_version('Adw','1')" 2>/dev/null; then
    echo "The graphical libraries are missing. Install them with:"
    echo "  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1"
    exit 1
fi

# --system-site-packages lets the venv use the PyGObject (GTK) installed by Debian
echo "→ Setting up the virtual environment…"
python3 -m venv --system-site-packages "$DIR/.venv"
"$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"

echo "→ Compiling the interface translations…"
"$DIR/.venv/bin/python" "$DIR/tools/i18n.py" compile >/dev/null

echo "→ Adding Polypost to the GNOME menu…"
mkdir -p "$APPS" "$ICONS"
cp "$DIR/data/$APP_ID.svg" "$ICONS/"
cat > "$APPS/$APP_ID.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Polypost
Comment=Post to several social networks in several languages
Comment[es]=Publica en varias redes sociales en varios idiomas
Exec="$DIR/polypost-gui.sh"
Icon=$APP_ID
Terminal=false
Categories=Network;
Keywords=bluesky;telegram;mastodon;social;translate;
StartupNotify=true
EOF
update-desktop-database "$APPS" 2>/dev/null || true

[[ -f "$DIR/.env" ]] || echo "⚠  You don't have a .env yet: cp .env.example .env  (and fill it in)"
echo "✔ Done. Search for \"Polypost\" in Activities."
