#!/usr/bin/env python3
"""Salah Widget for Linux: prayer times, adhkar, duas and Islamic occasions on the desktop.

Command line:
  --hidden   start in the tray without showing the widget
  --quit     close the copy that is running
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


def main() -> int:
    if "--locate" in sys.argv:
        from prayer_times import fetch_auto_location

        sys.stdout.write(json.dumps(fetch_auto_location(timeout=5.0)))
        return 0

    import adhan
    import feedback
    import updates
    from salah_ui.core import ASSET, app_command, log_msg

    if updates.helper(sys.argv, ASSET) or adhan.helper(sys.argv) or feedback.helper(sys.argv):
        return 0
    from salah_ui.single import tell_running_copy

    if tell_running_copy("quit" if "--quit" in sys.argv else "show") or "--quit" in sys.argv:
        return 0  # the running copy did what was asked
    # Wayland does not let an app choose where its window goes, which a desktop widget needs,
    # so XWayland is used when it is there. Set QT_QPA_PLATFORM yourself to override this.
    if os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY"):
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb;wayland")
    try:
        from salah_ui.app import RESTART, run_app

        code = run_app("--hidden" in sys.argv)
        if code == RESTART:  # an update was installed: continue as the new version
            command = app_command()
            os.execv(command[0], command)
        return code
    except ImportError as exc:
        sys.stderr.write(f"{exc}\n")
        log_msg(str(exc))
    except Exception:
        traceback.print_exc()
        log_msg(traceback.format_exc())
    return 1


if __name__ == "__main__":
    sys.exit(main())
