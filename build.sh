#!/bin/bash
# Sestaví balíčky TagForge do složky dist: tar.gz + DEB + RPM, s nástroji mingw a makensis i EXE pro Windows.
set -e
cd "$(dirname "$0")"
VER=$(python3 -c "import re;print(re.search(r'VERSION = \"([^\"]+)\"', open('tagforge_app/config.py').read()).group(1))")
DIST="$PWD/dist"; rm -rf "$DIST"; mkdir -p "$DIST"
echo "== TagForge $VER =="
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
mkdir "$TMP/tagforge-$VER"
cp -r tagforge.py tagforge_app data packaging tests README.md LICENSE build.sh build.bat install.sh uninstall.sh "$TMP/tagforge-$VER/"
find "$TMP" -name "__pycache__" -type d -prune -exec rm -rf {} +
tar -C "$TMP" --owner=0 --group=0 -czf "$DIST/tagforge-$VER.tar.gz" "tagforge-$VER"
echo "✔ tagforge-$VER.tar.gz"

if command -v dpkg-deb >/dev/null; then
  R="$TMP/deb"; mkdir -p "$R/DEBIAN"
  bash packaging/install-files.sh "$R"
  sed "s/@VERSION@/$VER/" packaging/debian/control.in > "$R/DEBIAN/control"
  install -m 0755 packaging/debian/postinst packaging/debian/prerm "$R/DEBIAN/"
  dpkg-deb --root-owner-group --build "$R" "$DIST/tagforge_${VER}_all.deb" >/dev/null
  echo "✔ DEB"
fi
if command -v rpmbuild >/dev/null; then
  RB="$TMP/rpmbuild"; mkdir -p "$RB"/{SOURCES,SPECS}
  cp "$DIST/tagforge-$VER.tar.gz" "$RB/SOURCES/"
  sed "s/^Version:.*/Version:        $VER/" packaging/tagforge.spec > "$RB/SPECS/tagforge.spec"
  rpmbuild --define "_topdir $RB" -bb "$RB/SPECS/tagforge.spec" >/dev/null
  cp "$RB"/RPMS/noarch/*.rpm "$DIST/"
  echo "✔ RPM"
fi
if command -v x86_64-w64-mingw32-gcc >/dev/null && command -v makensis >/dev/null; then
  python3 packaging/windows/build_exe.py "$DIST"
  echo "✔ EXE"
else
  echo "– EXE vynecháno. Fedora: sudo dnf install mingw64-gcc mingw32-nsis · Ubuntu: sudo apt install gcc-mingw-w64-x86-64 nsis"
fi
ls -1 "$DIST"
