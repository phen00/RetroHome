#!/usr/bin/env bash
# Installs RetroHome on a Steam Deck (or any Linux PC) and adds it to the application menu.
# Run in Desktop Mode: right-click this file > Run In Konsole (or: bash install-steamdeck.sh)
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/Applications/RetroHome"

echo "Installing RetroHome to $DEST ..."
mkdir -p "$HOME/Applications"
if [ "$SRC" != "$DEST" ]; then
    rm -rf "$DEST"
    cp -r "$SRC" "$DEST"
fi
chmod +x "$DEST/RetroHome"

ICON_DIR="$HOME/.local/share/icons/hicolor/512x512/apps"
mkdir -p "$ICON_DIR" "$HOME/.local/share/applications"
cp "$DEST/retrohome.png" "$ICON_DIR/retrohome.png"

cat > "$HOME/.local/share/applications/retrohome.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=RetroHome
Comment=Console-style home screen for your emulated games
Exec="$DEST/RetroHome"
Path=$DEST
Icon=retrohome
Terminal=false
Categories=Game;Emulator;
EOF
update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true

echo
echo "Installed!  RetroHome is in your application menu (Games)."
# SteamOS's own "Add to Steam" (what the right-click menu uses)
if command -v steamos-add-to-steam >/dev/null 2>&1 && \
        steamos-add-to-steam "$HOME/.local/share/applications/retrohome.desktop" >/dev/null 2>&1; then
    cat <<EOF

It's being added to your Steam library too. Go back to Game Mode and look for it under
Library > Non-Steam. If it isn't there, add it by hand:
EOF
else
    echo
    echo "To use it in Game Mode:"
fi
cat <<EOF
  1. Open the Steam app (still in Desktop Mode).
  2. Games > Add a Non-Steam Game to My Library...
  3. Tick "RetroHome" and click "Add Selected Programs".

If the controls don't work in Game Mode, set the controller layout to "Gamepad".

EOF
