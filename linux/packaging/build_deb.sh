#!/usr/bin/env bash
# Builds dist/SalahWidget-Linux.deb for Ubuntu, Mint, Debian and their relatives.
# Needs only dpkg-deb, which those systems already have.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$(dirname "$HERE")"
VERSION="$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' "$SRC/updates.py")"
ROOT="$(mktemp -d)"
trap 'rm -rf "$ROOT"' EXIT
chmod 755 "$ROOT"

install -d "$ROOT/DEBIAN" "$ROOT/usr/bin" "$ROOT/usr/share/salah-widget/salah_ui/fonts" \
  "$ROOT/usr/share/salah-widget/salah_ui/sounds" \
  "$ROOT/usr/share/doc/salah-widget"
install -m 644 "$SRC"/salah_linux.py "$SRC"/prayer_times.py "$SRC"/updates.py "$SRC"/adhan.py "$SRC"/feedback.py "$SRC"/salah-widget.svg "$ROOT/usr/share/salah-widget/"
install -m 644 "$SRC"/salah_ui/*.py "$ROOT/usr/share/salah-widget/salah_ui/"
install -m 644 "$SRC"/salah_ui/fonts/* "$ROOT/usr/share/salah-widget/salah_ui/fonts/"
install -m 644 "$SRC"/salah_ui/sounds/* "$ROOT/usr/share/salah-widget/salah_ui/sounds/"
install -Dm 644 "$HERE/salah-widget.desktop" "$ROOT/usr/share/applications/salah-widget.desktop"
install -Dm 644 "$SRC/salah-widget.svg" "$ROOT/usr/share/icons/hicolor/scalable/apps/salah-widget.svg"
install -Dm 644 "$HERE/io.github.Abdosamy255.SalahWidget.metainfo.xml" \
  "$ROOT/usr/share/metainfo/io.github.Abdosamy255.SalahWidget.metainfo.xml"
cat "$SRC/salah_ui/fonts/OFL-Cairo.txt" "$SRC/salah_ui/fonts/OFL-Amiri.txt" > "$ROOT/usr/share/doc/salah-widget/copyright"
chmod 644 "$ROOT/usr/share/doc/salah-widget/copyright"

cat > "$ROOT/usr/bin/salah-widget" <<'SH'
#!/bin/sh
exec /usr/bin/python3 /usr/share/salah-widget/salah_linux.py "$@"
SH
chmod 755 "$ROOT/usr/bin/salah-widget"

cat > "$ROOT/DEBIAN/control" <<CONTROL
Package: salah-widget
Version: $VERSION
Architecture: all
Maintainer: Abdelrhman Samy <191348529+Abdosamy255@users.noreply.github.com>
Section: utils
Priority: optional
Installed-Size: $(du -sk "$ROOT/usr" | cut -f1)
Depends: python3 (>= 3.9), python3-pyqt6
Recommends: pulseaudio-utils | pipewire-bin | alsa-utils, mpg123, libnotify-bin
Homepage: https://salah-widget.vercel.app/
Description: Islamic prayer times, adhkar and duas on the desktop
 A light desktop widget with the prayer times of your city, a countdown to the
 next prayer, morning and evening adhkar with counters, selected duas and the
 coming Islamic occasions.
CONTROL

cat > "$ROOT/DEBIAN/postinst" <<'SH'
#!/bin/sh
set -e
if [ "$1" = configure ] && command -v py3compile >/dev/null; then
  py3compile /usr/share/salah-widget /usr/share/salah-widget/salah_ui || true
fi
SH
cat > "$ROOT/DEBIAN/prerm" <<'SH'
#!/bin/sh
set -e
if [ "$1" = remove ] && command -v pkill >/dev/null; then
  pkill -f '^/usr/bin/python3 /usr/share/salah-widget/salah_linux.py' || true
fi
rm -rf /usr/share/salah-widget/__pycache__ /usr/share/salah-widget/salah_ui/__pycache__
SH
chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/prerm"

mkdir -p "$SRC/dist"
# xz: older Debian releases cannot open the zstd packages that Ubuntu makes by default
dpkg-deb --root-owner-group -Zxz --build "$ROOT" "$SRC/dist/SalahWidget-Linux.deb"
