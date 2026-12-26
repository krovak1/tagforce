#!/bin/bash
# Nainstaluje soubory TagForge do DESTDIR (používají ho DEB, RPM i install.sh)
set -e
SRC="$(cd "$(dirname "$0")/.." && pwd)"
D="${1:-}"
install -d "$D/usr/share/tagforge" "$D/usr/bin"
cp -r "$SRC/tagforge_app" "$D/usr/share/tagforge/"
find "$D/usr/share/tagforge" -name "__pycache__" -type d -prune -exec rm -rf {} +
find "$D/usr/share/tagforge" -type d -exec chmod 755 {} + -o -type f -exec chmod 644 {} +
install -m 0755 "$SRC/tagforge.py" "$D/usr/share/tagforge/tagforge.py"
install -m 0755 "$SRC/data/tagforge.sh" "$D/usr/bin/tagforge"
install -Dm 0644 "$SRC/data/tagforge.desktop" "$D/usr/share/applications/tagforge.desktop"
install -Dm 0755 "$SRC/data/tagforge-dolphin.desktop" "$D/usr/share/kio/servicemenus/tagforge.desktop"
install -Dm 0644 "$SRC/data/tagforge.svg" "$D/usr/share/icons/hicolor/scalable/apps/tagforge.svg"
