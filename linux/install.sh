#!/usr/bin/env bash
# Installs Salah Widget for the current user:  ./install.sh
#   --no-start       do not open the widget when done
#   --no-autostart   do not start it with the computer
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APP="$DATA/salah-widget"
START=1
AUTOSTART=1
for arg in "$@"; do
  case "$arg" in
    --no-start) START=0 ;;
    --no-autostart) AUTOSTART=0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

say() { printf '\n\033[1;32m==>\033[0m %s\n' "$*"; }
fail() { printf '\n\033[1;31mخطأ:\033[0m %s\n' "$*" >&2; exit 1; }

has_qt() { "$1" -c 'from PyQt6 import QtWidgets' 2>/dev/null || "$1" -c 'from PySide6 import QtWidgets' 2>/dev/null; }

# A Python that already has Qt 6. The system one comes first: distribution packages belong to it.
find_python() {
  local p
  for p in "$APP/venv/bin/python" /usr/bin/python3 "$(command -v python3 || true)" \
    /usr/bin/python3.[0-9] /usr/bin/python3.[0-9][0-9]; do
    if [ -n "$p" ] && [ -x "$p" ] && has_qt "$p"; then
      echo "$p"
      return 0
    fi
  done
  return 1
}

install_qt_package() {
  local run=()
  if [ "$(id -u)" -ne 0 ]; then
    command -v sudo >/dev/null || return 1
    run=(sudo)
  fi
  if command -v apt-get >/dev/null; then
    "${run[@]}" apt-get update || true
    "${run[@]}" apt-get install -y python3-pyqt6 || return 1
    "${run[@]}" apt-get install -y libxcb-cursor0 || true
  elif command -v dnf >/dev/null; then
    "${run[@]}" dnf install -y python3-pyqt6 || return 1
    "${run[@]}" dnf install -y xcb-util-cursor || true
  elif command -v pacman >/dev/null; then
    "${run[@]}" pacman -S --needed --noconfirm python-pyqt6 xcb-util-cursor || return 1
  elif command -v zypper >/dev/null; then
    "${run[@]}" zypper --non-interactive install python3-PyQt6 || return 1
    "${run[@]}" zypper --non-interactive install libxcb-cursor0 || true
  else
    return 1
  fi
}

install_qt_pip() {
  "$1" -m venv "$APP/venv" || return 1
  "$APP/venv/bin/python" -m pip install --quiet --upgrade pip || true
  "$APP/venv/bin/python" -m pip install --quiet PySide6-Essentials
}

command -v python3 >/dev/null || fail "محتاج Python 3 الأول. ثبّته من مدير الحزم وشغّل الأمر تاني."
for file in salah_linux.py prayer_times.py updates.py adhan.py feedback.py salah-widget.svg salah_ui/app.py salah_ui/fonts/Cairo-Regular.ttf; do
  [ -s "$SRC/$file" ] || fail "الملف $file ناقص. نزّل ملف الـ zip من جديد وفك ضغطه كامل."
done

FIRST=1
[ -f "$APP/salah_linux.py" ] && FIRST=0
mkdir -p "$APP"

if ! PY="$(find_python)"; then
  say "تثبيت مكتبة الواجهة Qt 6 (ممكن يطلب كلمة سر الجهاز)"
  install_qt_package || echo "الحزمة مش متاحة في التوزيعة، هنزّلها من pip بدلًا منها."
  if ! PY="$(find_python)"; then
    install_qt_pip "$(command -v python3)" || fail "مقدرتش أثبّت Qt 6. جرّب تثبّت PyQt6 يدويًا وشغّل الأمر تاني."
    PY="$(find_python)" || fail "Qt 6 اتثبّت لكنه مش شغّال."
  fi
fi

say "نسخ البرنامج إلى $APP"
if [ -f "$APP/salah_linux.py" ]; then "$PY" "$APP/salah_linux.py" --quit || true; fi
if [ "$SRC" != "$APP" ]; then
  rm -rf "$APP/salah_ui"
  cp -r "$SRC/salah_ui" "$SRC/salah_linux.py" "$SRC/prayer_times.py" "$SRC/updates.py" "$SRC/adhan.py" "$SRC/feedback.py" "$SRC/salah-widget.svg" "$SRC/uninstall.sh" "$APP/"
fi
chmod +x "$APP/salah_linux.py" "$APP/uninstall.sh"
find "$APP/salah_ui" -name '__pycache__' -type d -prune -exec rm -rf {} +

say "إضافة الأيقونة لقائمة البرامج"
ICONS="$DATA/icons/hicolor/scalable/apps"
ENTRY="$DATA/applications/salah-widget.desktop"
mkdir -p "$ICONS" "$DATA/applications"
cp "$APP/salah-widget.svg" "$ICONS/salah-widget.svg"
"$PY" - "$APP" "$ENTRY" <<'PYTHON'
import sys
sys.path.insert(0, sys.argv[1])
from salah_ui.core import desktop_entry
with open(sys.argv[2], "w", encoding="utf-8") as f:
    f.write(desktop_entry())
PYTHON
chmod +x "$ENTRY"
command -v update-desktop-database >/dev/null && update-desktop-database "$DATA/applications" >/dev/null 2>&1 || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$DATA/icons/hicolor" >/dev/null 2>&1 || true

DESKTOP="$(command -v xdg-user-dir >/dev/null && xdg-user-dir DESKTOP || echo "$HOME/Desktop")"
if [ -d "$DESKTOP" ] && [ "$DESKTOP" != "$HOME" ]; then
  cp "$ENTRY" "$DESKTOP/salah-widget.desktop"
  chmod +x "$DESKTOP/salah-widget.desktop"
  # GNOME asks for this before it opens an icon from the desktop
  command -v gio >/dev/null && gio set "$DESKTOP/salah-widget.desktop" metadata::trusted true 2>/dev/null || true
fi

# An update leaves the choice made in the app's settings alone.
if [ "$FIRST" = 1 ] && [ "$AUTOSTART" = 1 ]; then
  "$PY" -c 'import sys; sys.path.insert(0, sys.argv[1]); from salah_ui.core import set_startup_enabled; set_startup_enabled(True)' "$APP"
  say "هيشتغل تلقائيًا مع بداية الجهاز (تقدر تقفلها من الإعدادات)"
fi

if [ "$START" = 1 ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
  nohup "$PY" "$APP/salah_linux.py" >/dev/null 2>&1 &
  disown
fi
say "تم! هتلاقي Salah Widget على سطح المكتب وفي قائمة البرامج."
