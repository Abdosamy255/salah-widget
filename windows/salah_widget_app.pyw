"""Salah Widget - a light Windows 11 desktop widget for Islamic prayer times.

Pure Python standard library: the interface is drawn with GDI+ on native Win32
windows (see salah_ui/), so there is no browser engine and no GUI toolkit.

Command line:
  --hidden   start in the tray without showing the widget
  --locate   print the detected location as JSON and exit (used internally)
  --check-update, --download-update   see updates.py (used internally)
  --fetch-adhan   see adhan.py (used internally)
  --send-feedback   see feedback.py (used internally)
"""

from __future__ import annotations

import json
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from prayer_times import fetch_auto_location
import adhan
import feedback
import updates
from salah_ui.core import (  # noqa: F401 - part of this module's public helpers
    ASSET,
    DATA_DIR,
    ensure_tray_icon,
    is_startup_enabled,
    load_settings,
    log_msg,
    save_settings,
    set_startup_enabled,
)


def main() -> None:
    if "--locate" in sys.argv:
        sys.stdout.write(json.dumps(fetch_auto_location(timeout=5.0)))
        return
    if updates.helper(sys.argv, ASSET) or adhan.helper(sys.argv) or feedback.helper(sys.argv):
        return
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        from salah_ui import win
        from salah_ui.app import run_app

        win.enable_high_dpi()
        win.shell32.SetCurrentProcessExplicitAppUserModelID("SalahWidget.Desktop")
        if not win.become_only_instance():
            log_msg("Another copy is still running; exiting")
            return
        run_app("--hidden" in sys.argv)
    except Exception:
        log_msg(traceback.format_exc())


if __name__ == "__main__":
    main()
