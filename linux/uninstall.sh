#!/usr/bin/env bash
# Removes Salah Widget of the current user:  ./uninstall.sh
#   --purge   also delete the settings and the adhkar progress
set -euo pipefail

main() {
  local data="${XDG_DATA_HOME:-$HOME/.local/share}" config="${XDG_CONFIG_HOME:-$HOME/.config}"
  local app="$data/salah-widget" python desktop
  python="$app/venv/bin/python"
  [ -x "$python" ] || python="$(command -v python3 || true)"
  if [ -n "$python" ] && [ -f "$app/salah_linux.py" ]; then
    "$python" "$app/salah_linux.py" --quit || true
  fi
  desktop="$(command -v xdg-user-dir >/dev/null && xdg-user-dir DESKTOP || echo "$HOME/Desktop")"
  rm -rf "$app" "$data/salah-widget-adhan"
  rm -f "$data/applications/salah-widget.desktop" "$data/icons/hicolor/scalable/apps/salah-widget.svg" \
    "$config/autostart/salah-widget.desktop" "$desktop/salah-widget.desktop"
  if [ "${1:-}" = "--purge" ]; then
    rm -rf "$config/salah-widget"
    echo "تم حذف Salah Widget مع الإعدادات."
  else
    echo "تم حذف Salah Widget. إعداداتك باقية في $config/salah-widget (احذفها بـ --purge)."
  fi
}

main "$@"; exit
