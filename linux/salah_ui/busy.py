"""Does a film, a game or a presentation fill the screen right now?

Asked only at the moment of an alert. X11 answers through the window manager's properties.
Wayland does not let a program ask about other windows, so there the answer is always "no".
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os


def screen_is_busy() -> bool:
    if not os.environ.get("DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return False
    try:
        return _full_screen(ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6"))
    except (OSError, AttributeError):
        return False


_ON_ERROR = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
_ignore = _ON_ERROR(lambda *_: 0)  # the window may close between two questions


def _full_screen(x) -> bool:
    P, UL, L = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_long
    x.XOpenDisplay.argtypes, x.XOpenDisplay.restype = [ctypes.c_char_p], P
    x.XCloseDisplay.argtypes = x.XFree.argtypes = [P]
    x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = [P], UL
    x.XInternAtom.argtypes, x.XInternAtom.restype = [P, ctypes.c_char_p, ctypes.c_int], UL
    x.XSetErrorHandler.argtypes, x.XSetErrorHandler.restype = [P], P
    x.XGetWindowProperty.argtypes = [P, UL, UL, L, L, ctypes.c_int, UL, P, P, P, P, P]

    display = x.XOpenDisplay(None)
    if not display:
        return False
    before = x.XSetErrorHandler(ctypes.cast(_ignore, P))
    try:
        def values(window: int, name: bytes) -> list[int]:
            kind, size, count, rest, data = UL(), ctypes.c_int(), UL(), UL(), ctypes.POINTER(UL)()
            failed = x.XGetWindowProperty(
                display, window, x.XInternAtom(display, name, 0), 0, 64, 0, 0, ctypes.byref(kind),
                ctypes.byref(size), ctypes.byref(count), ctypes.byref(rest), ctypes.byref(data))
            if failed or not data:
                return []
            found = [data[i] for i in range(count.value)] if size.value == 32 else []
            x.XFree(ctypes.cast(data, P))
            return found

        active = values(x.XDefaultRootWindow(display), b"_NET_ACTIVE_WINDOW")
        return bool(active and active[0]) and x.XInternAtom(
            display, b"_NET_WM_STATE_FULLSCREEN", 0) in values(active[0], b"_NET_WM_STATE")
    finally:
        x.XSetErrorHandler(before)
        x.XCloseDisplay(display)
