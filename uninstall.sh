#!/bin/bash
[ "$(id -u)" -eq 0 ] || { echo "Spusťte jako root"; exit 1; }
rm -rf /usr/share/tagforge /usr/bin/tagforge /usr/share/applications/tagforge.desktop \
       /usr/share/kio/servicemenus/tagforge.desktop /usr/share/icons/hicolor/scalable/apps/tagforge.svg
echo "Odinstalováno."
