"""Win32 plumbing: windows, acrylic, desktop pinning, dark menus, tray icon."""

from __future__ import annotations

import ctypes
from ctypes import POINTER, byref, c_int, c_ssize_t, c_void_p, sizeof, wintypes
import time

from .gfx import BlendFunction, Canvas, SRCCOPY, gdi32
from .ui import UI

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
uxtheme = ctypes.WinDLL("uxtheme")

H, U, L, W = wintypes.HWND, wintypes.UINT, wintypes.LPARAM, wintypes.WPARAM
LRESULT = c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, H, U, W, L)

WM_DESTROY, WM_PAINT, WM_CLOSE, WM_ERASEBKGND = 0x02, 0x0F, 0x10, 0x14
WM_SETTINGCHANGE, WM_TIMECHANGE = 0x1A, 0x1E
WM_SETCURSOR, WM_MOUSEACTIVATE, WM_DISPLAYCHANGE = 0x20, 0x21, 0x7E
WM_NCACTIVATE, WM_NCHITTEST, WM_KEYDOWN, WM_TIMER = 0x86, 0x84, 0x100, 0x113
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_LBUTTONDBLCLK = 0x200, 0x201, 0x202, 0x203
WM_RBUTTONUP, WM_CAPTURECHANGED, WM_MOUSELEAVE, WM_DPICHANGED = 0x205, 0x215, 0x2A3, 0x2E0
WM_POWERBROADCAST, WM_MOUSEWHEEL = 0x218, 0x20A
WM_TRAYICON, WM_APP_WAKE = 0x0401, 0x8001

WS_POPUP, WS_SYSMENU, WS_MINIMIZEBOX = 0x80000000, 0x00080000, 0x00020000
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x08, 0x80, 0x40000
WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x80000, 0x08000000
GWL_EXSTYLE, GWLP_HWNDPARENT = -20, -8
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x1, 0x2, 0x4, 0x10
SWP_FRAMECHANGED, SWP_NOOWNERZORDER = 0x20, 0x200
HWND_TOP, HWND_TOPMOST, HWND_NOTOPMOST = 0, -1, -2

# Shared with every earlier release, so old and new versions can find each other.
TRAY_CLASS_NAME = "SalahWidgetTrayClass_v1"
TRAY_TITLE = "SalahWidgetTray"
WINDOW_CLASS_NAME = "SalahWidgetWindow_v2"


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", U), ("style", U), ("lpfnWndProc", WNDPROC), ("cbClsExtra", c_int),
        ("cbWndExtra", c_int), ("hInstance", c_void_p), ("hIcon", c_void_p), ("hCursor", c_void_p),
        ("hbrBackground", c_void_p), ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", c_void_p),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("hWnd", H), ("uID", U), ("uFlags", U),
        ("uCallbackMessage", U), ("hIcon", c_void_p), ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256), ("uVersion", U), ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD), ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", c_void_p),
    ]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [
        ("hdc", c_void_p), ("fErase", wintypes.BOOL), ("rcPaint", wintypes.RECT),
        ("fRestore", wintypes.BOOL), ("fIncUpdate", wintypes.BOOL), ("rgbReserved", ctypes.c_byte * 32),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("hwndTrack", H), ("dwHoverTime", wintypes.DWORD)]


class _AccentPolicy(ctypes.Structure):
    _fields_ = [("state", c_int), ("flags", c_int), ("color", ctypes.c_uint32), ("anim", c_int)]


class _CompositionData(ctypes.Structure):
    _fields_ = [("attribute", c_int), ("data", c_void_p), ("size", ctypes.c_size_t)]


class _Margins(ctypes.Structure):
    _fields_ = [("l", c_int), ("r", c_int), ("t", c_int), ("b", c_int)]


def _sig(lib, name, args, res=wintypes.BOOL) -> None:
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, res


for _n, _a, _r in (
    ("DefWindowProcW", [H, U, W, L], LRESULT),
    ("PostMessageW", [H, U, W, L], wintypes.BOOL),
    ("FindWindowW", [wintypes.LPCWSTR, wintypes.LPCWSTR], H),
    ("FindWindowExW", [H, H, wintypes.LPCWSTR, wintypes.LPCWSTR], H),
    ("RegisterClassExW", [POINTER(WNDCLASSEXW)], wintypes.ATOM),
    ("CreateWindowExW", [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                         c_int, c_int, c_int, c_int, H, c_void_p, c_void_p, c_void_p], H),
    ("DestroyWindow", [H], wintypes.BOOL),
    ("PostQuitMessage", [c_int], None),
    ("GetMessageW", [POINTER(wintypes.MSG), H, U, U], c_int),
    ("TranslateMessage", [POINTER(wintypes.MSG)], wintypes.BOOL),
    ("DispatchMessageW", [POINTER(wintypes.MSG)], LRESULT),
    ("CreatePopupMenu", [], c_void_p),
    ("AppendMenuW", [c_void_p, U, ctypes.c_size_t, wintypes.LPCWSTR], wintypes.BOOL),
    ("TrackPopupMenu", [c_void_p, U, c_int, c_int, c_int, H, c_void_p], c_int),
    ("DestroyMenu", [c_void_p], wintypes.BOOL),
    ("SetForegroundWindow", [H], wintypes.BOOL),
    ("GetCursorPos", [POINTER(wintypes.POINT)], wintypes.BOOL),
    ("GetWindowLongPtrW", [H, c_int], c_ssize_t),
    ("SetWindowLongPtrW", [H, c_int, c_ssize_t], c_ssize_t),
    ("SetWindowPos", [H, c_void_p, c_int, c_int, c_int, c_int, U], wintypes.BOOL),
    ("ShowWindow", [H, c_int], wintypes.BOOL),
    ("GetWindowRect", [H, POINTER(wintypes.RECT)], wintypes.BOOL),
    ("InvalidateRect", [H, POINTER(wintypes.RECT), wintypes.BOOL], wintypes.BOOL),
    ("UpdateWindow", [H], wintypes.BOOL),
    ("BeginPaint", [H, POINTER(PAINTSTRUCT)], c_void_p),
    ("EndPaint", [H, POINTER(PAINTSTRUCT)], wintypes.BOOL),
    ("SetTimer", [H, ctypes.c_size_t, U, c_void_p], ctypes.c_size_t),
    ("KillTimer", [H, ctypes.c_size_t], wintypes.BOOL),
    ("SetCapture", [H], H),
    ("ReleaseCapture", [], wintypes.BOOL),
    ("LoadCursorW", [c_void_p, c_void_p], c_void_p),
    ("SetCursor", [c_void_p], c_void_p),
    ("LoadImageW", [c_void_p, wintypes.LPCWSTR, U, c_int, c_int, U], c_void_p),
    ("LoadIconW", [c_void_p, c_void_p], c_void_p),
    ("TrackMouseEvent", [POINTER(TRACKMOUSEEVENT)], wintypes.BOOL),
    ("MonitorFromPoint", [wintypes.POINT, wintypes.DWORD], c_void_p),
    ("GetMonitorInfoW", [c_void_p, POINTER(MONITORINFO)], wintypes.BOOL),
    ("UpdateLayeredWindow", [H, c_void_p, POINTER(wintypes.POINT), POINTER(wintypes.SIZE), c_void_p,
                             POINTER(wintypes.POINT), wintypes.DWORD, POINTER(BlendFunction),
                             wintypes.DWORD], wintypes.BOOL),
    ("SetLayeredWindowAttributes", [H, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD], wintypes.BOOL),
    ("RegisterWindowMessageW", [wintypes.LPCWSTR], U),
    ("GetWindowThreadProcessId", [H, POINTER(wintypes.DWORD)], wintypes.DWORD),
    ("GetKeyState", [c_int], ctypes.c_short),
    ("GetSystemMetrics", [c_int], c_int),
    ("IsDialogMessageW", [H, POINTER(wintypes.MSG)], wintypes.BOOL),
    ("SendMessageW", [H, U, c_void_p, L], LRESULT),
    ("SetFocus", [H], H),
    ("GetForegroundWindow", [], H),
    ("GetShellWindow", [], H),
    ("GetClassNameW", [H, wintypes.LPWSTR, c_int], c_int),
    ("IsZoomed", [H], wintypes.BOOL),
    ("MonitorFromWindow", [H, wintypes.DWORD], c_void_p),
    ("GetClientRect", [H, POINTER(wintypes.RECT)], wintypes.BOOL),
    ("FillRect", [c_void_p, POINTER(wintypes.RECT), c_void_p], c_int),
    ("AdjustWindowRectEx", [POINTER(wintypes.RECT), wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.BOOL),
    ("GetWindowTextLengthW", [H], c_int),
    ("GetWindowTextW", [H, wintypes.LPWSTR, c_int], c_int),
):
    _sig(user32, _n, _a, _r)

_sig(kernel32, "GetModuleHandleW", [wintypes.LPCWSTR], c_void_p)
_sig(kernel32, "OpenProcess", [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], c_void_p)
_sig(kernel32, "WaitForSingleObject", [c_void_p, wintypes.DWORD], wintypes.DWORD)
_sig(kernel32, "TerminateProcess", [c_void_p, U])
_sig(kernel32, "CloseHandle", [c_void_p])
_sig(kernel32, "CreateMutexW", [c_void_p, wintypes.BOOL, wintypes.LPCWSTR], c_void_p)
_sig(shell32, "Shell_NotifyIconW", [wintypes.DWORD, POINTER(NOTIFYICONDATAW)])
_sig(shell32, "SetCurrentProcessExplicitAppUserModelID", [wintypes.LPCWSTR], ctypes.c_long)
_sig(dwmapi, "DwmSetWindowAttribute", [H, wintypes.DWORD, c_void_p, wintypes.DWORD], ctypes.c_long)
_sig(dwmapi, "DwmExtendFrameIntoClientArea", [H, POINTER(_Margins)], ctypes.c_long)

_sig(shell32, "SHQueryUserNotificationState", [POINTER(c_int)], ctypes.c_long)
_sig(uxtheme, "SetWindowTheme", [H, wintypes.LPCWSTR, wintypes.LPCWSTR], ctypes.c_long)
_sig(gdi32, "CreateSolidBrush", [wintypes.DWORD], c_void_p)
_sig(gdi32, "SetTextColor", [c_void_p, wintypes.DWORD], wintypes.DWORD)
_sig(gdi32, "SetBkColor", [c_void_p, wintypes.DWORD], wintypes.DWORD)
_sig(gdi32, "CreateFontW", [c_int] * 5 + [wintypes.DWORD] * 8 + [wintypes.LPCWSTR], c_void_p)

HINSTANCE = kernel32.GetModuleHandleW(None)


# --------------------------------------------------------------------------- environment
def enable_high_dpi() -> None:
    """Per-monitor DPI awareness, so text stays sharp on every display."""
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [c_void_p]
        if user32.SetProcessDpiAwarenessContext(c_void_p(-4)):
            return
    except AttributeError:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        user32.SetProcessDPIAware()


def monitor_info(x: int, y: int, nearest: bool = True) -> tuple[wintypes.RECT, float] | None:
    """Return (work area, scale) of the monitor at a point, or None when off-screen."""
    mon = user32.MonitorFromPoint(wintypes.POINT(x, y), 2 if nearest else 0)
    if not mon:
        return None
    info = MONITORINFO(sizeof(MONITORINFO))
    user32.GetMonitorInfoW(mon, byref(info))
    dpi_x, dpi_y = U(96), U(96)
    try:
        ctypes.windll.shcore.GetDpiForMonitor(c_void_p(mon), 0, byref(dpi_x), byref(dpi_y))
    except (AttributeError, OSError):
        pass
    return info.rcWork, max(1.0, dpi_x.value / 96)


def set_menu_theme(dark: bool) -> None:
    """Ask Windows for dark (or light) native menus. Harmless if unsupported."""
    try:
        ux = ctypes.WinDLL("uxtheme")
        set_mode, flush = ux[135], ux[136]
        set_mode.argtypes, set_mode.restype = [c_int], c_int
        set_mode(2 if dark else 3)
        flush()
    except (AttributeError, OSError):
        pass


def find_desktop_owner_hwnd() -> int:
    """Find the desktop's SHELLDLL_DefView (or Progman) so the widget survives Win+D."""
    progman = user32.FindWindowW("Progman", None)
    if progman:
        defview = user32.FindWindowExW(progman, None, "SHELLDLL_DefView", None)
        if defview:
            return int(defview)
    worker = user32.FindWindowExW(None, None, "WorkerW", None)
    guard = 0
    while worker and guard < 60:
        defview = user32.FindWindowExW(worker, None, "SHELLDLL_DefView", None)
        if defview:
            return int(defview)
        worker = user32.FindWindowExW(None, worker, "WorkerW", None)
        guard += 1
    return int(progman or 0)


def running_instances() -> list[tuple[int, int]]:
    """(host window, process id) of every running copy, old releases included."""
    found, hwnd = [], None
    while True:
        hwnd = user32.FindWindowExW(None, hwnd, TRAY_CLASS_NAME, None)
        if not hwnd or len(found) > 20:
            return found
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, byref(pid))
        if pid.value != kernel32.GetCurrentProcessId():
            found.append((int(hwnd), pid.value))


def become_only_instance(timeout: float = 9.0) -> int:
    """Close older copies, then hold the app mutex. Returns its handle, or 0 on failure."""
    mutex = kernel32.CreateMutexW(None, False, "Local\\SalahDesktopWidget")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for hwnd, pid in running_instances():
            # SYNCHRONIZE | PROCESS_TERMINATE
            proc = kernel32.OpenProcess(0x00100001, False, pid)
            user32.PostMessageW(hwnd, WM_DESTROY, 0, 0)  # every release treats this as "quit"
            if proc:
                if kernel32.WaitForSingleObject(proc, 3000) == 0x102:  # still alive: it is hung
                    kernel32.TerminateProcess(proc, 0)
                    kernel32.WaitForSingleObject(proc, 1000)
                kernel32.CloseHandle(proc)
        if kernel32.WaitForSingleObject(mutex, 300) in (0, 0x80) and not running_instances():
            return mutex
    return 0


# --------------------------------------------------------------------------- windows
_windows: dict[int, "Window"] = {}
_creating: list["Window"] = []
_cursors: dict[int, int] = {}
on_error = lambda: None  # replaced by the app with its logger


def _dispatch(hwnd, msg, wparam, lparam):
    win = _windows.get(hwnd) or (_creating[-1] if _creating else None)
    if win is not None:
        try:
            result = win.on_message(hwnd, msg, wparam, lparam)
            if result is not None:
                return result
        except Exception:
            on_error()
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


_wndproc = WNDPROC(_dispatch)
_registered: set[str] = set()


def _register(name: str, icon: int = 0) -> None:
    if name in _registered:
        return
    wc = WNDCLASSEXW()
    wc.cbSize = sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = _wndproc
    wc.hInstance = HINSTANCE
    wc.hIcon = wc.hIconSm = icon or None
    wc.lpszClassName = name
    user32.RegisterClassExW(byref(wc))
    _registered.add(name)


def cursor(shape: int) -> None:
    if shape not in _cursors:
        _cursors[shape] = user32.LoadCursorW(None, c_void_p(shape))
    user32.SetCursor(_cursors[shape])


def _xy(lparam: int) -> tuple[int, int]:
    return ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short(lparam >> 16 & 0xFFFF).value


class Window:
    """Bare window; subclasses override on_message."""

    class_name = WINDOW_CLASS_NAME
    app_icon = 0

    def create(self, title: str, x: int, y: int, w: int, h: int, style: int, exstyle: int, owner: int = 0) -> int:
        _register(self.class_name, Window.app_icon)
        _creating.append(self)
        try:
            self.hwnd = int(user32.CreateWindowExW(exstyle, self.class_name, title, style, x, y, w, h,
                                                   owner or None, None, HINSTANCE, None) or 0)
        finally:
            _creating.pop()
        if self.hwnd:
            _windows[self.hwnd] = self
        return self.hwnd

    def destroy(self) -> None:
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)

    def on_message(self, hwnd, msg, wparam, lparam):
        return None

    def forget(self) -> None:
        _windows.pop(self.hwnd, None)
        self.hwnd = 0


class GlassWindow(Window):
    """Acrylic window with rounded corners whose content is an alpha Canvas."""

    drag_header = 0.0        # logical height of the strip that moves the window
    activatable = True
    ANIM_TIMER = 77

    def __init__(self, title: str, x: int, y: int, w: float, h: float, scale: float,
                 exstyle: int, style: int = WS_POPUP, owner: int = 0, dark: bool = True) -> None:
        self.w, self.h, self.scale = w, h, scale
        self.ui = UI()
        self.canvas = Canvas(w, h, scale)
        self._tracking = False
        if self.create(title, x, y, self.canvas.pw, self.canvas.ph, style, exstyle, owner):
            self._apply_glass(dark)

    def _apply_glass(self, dark: bool) -> None:
        def attr(key: int, value: int) -> None:
            v = ctypes.c_uint32(value)
            dwmapi.DwmSetWindowAttribute(self.hwnd, key, byref(v), 4)
        attr(33, 2)            # DWMWA_WINDOW_CORNER_PREFERENCE = round
        attr(34, 0xFFFFFFFE)   # DWMWA_BORDER_COLOR = none (the view draws its own hairline)
        attr(20, int(dark))    # DWMWA_USE_IMMERSIVE_DARK_MODE
        # Lets DWM honour the alpha channel of what we paint.
        dwmapi.DwmExtendFrameIntoClientArea(self.hwnd, byref(_Margins(-1, -1, -1, -1)))
        try:
            fn = user32.SetWindowCompositionAttribute
            fn.argtypes = [H, POINTER(_CompositionData)]
            policy = _AccentPolicy(4, 0, 0x01000000 | (0x101010 if dark else 0xF0F0F0), 0)  # acrylic blur
            fn(self.hwnd, byref(_CompositionData(19, ctypes.addressof(policy), sizeof(policy))))
        except AttributeError:
            pass

    # ---- drawing
    def draw(self) -> None:
        raise NotImplementedError

    def refresh(self) -> None:
        if not self.hwnd:
            return
        self.draw()
        self.canvas.flush()
        user32.InvalidateRect(self.hwnd, None, False)
        if self.ui.animating:
            user32.SetTimer(self.hwnd, self.ANIM_TIMER, 15, None)
        else:
            user32.KillTimer(self.hwnd, self.ANIM_TIMER)

    def _paint(self) -> None:
        ps = PAINTSTRUCT()
        dc = user32.BeginPaint(self.hwnd, byref(ps))
        r = ps.rcPaint
        gdi32.BitBlt(dc, r.left, r.top, r.right - r.left, r.bottom - r.top,
                     self.canvas.dc, r.left, r.top, SRCCOPY)
        user32.EndPaint(self.hwnd, byref(ps))

    def resize_canvas(self, w: float, h: float, scale: float) -> None:
        self.w, self.h, self.scale = w, h, scale
        self.canvas.close()
        self.canvas = Canvas(w, h, scale)

    def rect(self) -> wintypes.RECT:
        r = wintypes.RECT()
        user32.GetWindowRect(self.hwnd, byref(r))
        return r

    # ---- input
    def _pointer(self, x: float, y: float) -> None:
        region = self.ui.at(x, y)
        hot = region.id if region else None
        if hot != self.ui.hot or not self.ui.inside:
            self.ui.hot, self.ui.inside = hot, True
            self.refresh()

    def on_blank_press(self, x: int, y: int) -> None:
        """Left button pressed outside every region."""

    def on_drag_move(self) -> None: ...
    def on_drag_end(self) -> None: ...
    def on_context_menu(self) -> None: ...
    def on_dpi_changed(self, scale: float, suggested: wintypes.RECT) -> None: ...

    def on_closed(self) -> None:
        """The window is gone (closed by us, or taken down with the desktop)."""

    def on_message(self, hwnd, msg, wparam, lparam):
        if msg == WM_PAINT:
            self._paint()
            return 0
        if msg == WM_ERASEBKGND:
            return 1
        if msg == WM_TIMER and wparam == self.ANIM_TIMER:
            self.refresh()
            return 0
        if msg == WM_MOUSEMOVE:
            if not self._tracking:
                self._tracking = True
                user32.TrackMouseEvent(byref(TRACKMOUSEEVENT(sizeof(TRACKMOUSEEVENT), 2, hwnd, 0)))
            px, py = _xy(lparam)
            pressed = self.ui.get(self.ui.down)
            self.ui.pointer = (px / self.scale, py / self.scale)
            if pressed and pressed.drag:
                pressed.drag(px / self.scale)
            elif self.ui.down is None:
                self._pointer(px / self.scale, py / self.scale)
                if wparam & 1:
                    self.on_drag_move()
            return 0
        if msg == WM_MOUSELEAVE:
            self._tracking = False
            if self.ui.down is None:
                self.ui.hot, self.ui.inside = None, False
                self.refresh()
            return 0
        if msg in (WM_LBUTTONDOWN, WM_LBUTTONDBLCLK):
            px, py = _xy(lparam)
            self.ui.show_focus = False
            user32.SetCapture(hwnd)
            region = self.ui.at(px / self.scale, py / self.scale)
            if region is None:
                self.on_blank_press(px, py)
            else:
                self.ui.down = self.ui.focus = region.id
                self.ui.pointer = (px / self.scale, py / self.scale)
                if region.drag:
                    region.drag(px / self.scale)
                else:
                    self.refresh()
            return 0
        if msg == WM_LBUTTONUP:
            px, py = _xy(lparam)
            pressed, self.ui.down = self.ui.get(self.ui.down), None
            user32.ReleaseCapture()
            if pressed is None:
                self.on_drag_end()
            else:
                region = self.ui.at(px / self.scale, py / self.scale)
                if pressed.click and region and region.id == pressed.id:
                    pressed.click()
                if self.hwnd:
                    self.refresh()
            return 0
        if msg == WM_MOUSEWHEEL and self.ui.scroll_max > 0:
            self.ui.scroll_to(self.ui.scroll_target - ctypes.c_short(wparam >> 16 & 0xFFFF).value / 120 * 96)
            self.refresh()
            return 0
        if msg == WM_CAPTURECHANGED:
            self.ui.down = None
            return 0
        if msg == WM_RBUTTONUP:
            self.on_context_menu()
            return 0
        if msg == WM_SETCURSOR and (lparam & 0xFFFF) == 1:
            cursor(32649 if self.ui.hot else 32512)  # hand / arrow
            return 1
        if msg == WM_NCHITTEST and self.drag_header:
            sx, sy = _xy(lparam)
            r = self.rect()
            x, y = (sx - r.left) / self.scale, (sy - r.top) / self.scale
            if y < self.drag_header and self.ui.at(x, y) is None:
                return 2  # HTCAPTION: Windows moves the window for us
            return 1
        if msg == WM_MOUSEACTIVATE and not self.activatable:
            return 3  # MA_NOACTIVATE
        if msg == WM_KEYDOWN and self.activatable:
            return self._key(wparam)
        if msg == WM_DPICHANGED:
            self.on_dpi_changed(max(1.0, (wparam & 0xFFFF) / 96),
                                ctypes.cast(lparam, POINTER(wintypes.RECT)).contents)
            return 0
        if msg == WM_DESTROY:
            self.forget()
            self.canvas.close()
            self.on_closed()
            return 0
        return None

    def _key(self, vk: int):
        ui = self.ui
        focused = ui.get(ui.focus)
        if vk == 0x1B:
            self.destroy()
            return 0
        if vk == 0x09:
            ui.move_focus(-1 if user32.GetKeyState(0x10) < 0 else 1)
        elif vk in (0x0D, 0x20) and focused and focused.click:
            focused.click()
        elif vk in (0x25, 0x26, 0x27, 0x28):  # left/up go forward in a right-to-left layout
            forward = 1 if vk in (0x25, 0x26) else -1
            if focused and focused.step:
                focused.step(forward)
            elif ui.scroll_max > 0 and vk in (0x26, 0x28):
                ui.scroll_to(ui.scroll_target + (72 if vk == 0x28 else -72))
            else:
                ui.move_focus(1 if vk in (0x25, 0x28) else -1)
        elif ui.scroll_max > 0 and vk in (0x21, 0x22, 0x23, 0x24):  # PgUp, PgDn, End, Home
            ui.scroll_to({0x21: ui.scroll_target - ui.scroll_page * 0.85, 0x22: ui.scroll_target + ui.scroll_page * 0.85,
                          0x23: ui.scroll_max, 0x24: 0.0}[vk])
        else:
            return None
        if vk in (0x09, 0x25, 0x27):
            ui.reveal(ui.focus)
        self.refresh()
        return 0


class ToastWindow(Window):
    """Click-to-dismiss card that never takes focus and fades with its own shadow."""

    TIMER = 5
    FADE_IN, FADE_OUT = 0.24, 0.32

    def __init__(self, canvas: Canvas, x: int, y: int, seconds: float, on_closed, on_click=None) -> None:
        self.canvas, self.x, self.y = canvas, x, y
        self.seconds, self._on_closed, self._on_click = seconds, on_closed, on_click
        self.phase, self.t0 = "in", time.perf_counter()
        self.hovered = self._tracking = False
        self.alpha = 0.0
        canvas.flush()
        if self.create("", x, y, canvas.pw, canvas.ph, WS_POPUP,
                       WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE):
            self._present(0.0)
            user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
            user32.SetTimer(self.hwnd, self.TIMER, 15, None)

    def _present(self, alpha: float) -> None:
        self.alpha = alpha
        slide = round((1 - alpha) * 14 * self.canvas.scale)
        user32.UpdateLayeredWindow(
            self.hwnd, None, byref(wintypes.POINT(self.x, self.y + slide)),
            byref(wintypes.SIZE(self.canvas.pw, self.canvas.ph)), self.canvas.dc,
            byref(wintypes.POINT(0, 0)), 0, byref(BlendFunction(0, 0, round(alpha * 255), 1)), 2)

    def dismiss(self) -> None:
        if self.phase != "out" and self.hwnd:
            self.phase, self.t0, self._from = "out", time.perf_counter(), self.alpha
            user32.SetTimer(self.hwnd, self.TIMER, 15, None)

    def on_message(self, hwnd, msg, wparam, lparam):
        if msg == WM_TIMER:
            elapsed = time.perf_counter() - self.t0
            if self.phase == "in":
                t = min(1.0, elapsed / self.FADE_IN)
                self._present(1 - (1 - t) ** 3)
                if t >= 1:
                    self.phase = "hold"
                    user32.SetTimer(hwnd, self.TIMER, round(self.seconds * 1000), None)
            elif self.phase == "hold":
                if self.hovered:  # being read: look again shortly
                    user32.SetTimer(hwnd, self.TIMER, 1200, None)
                else:
                    self.dismiss()
            else:
                t = min(1.0, elapsed / self.FADE_OUT)
                self._present(self._from * (1 - t) ** 2)
                if t >= 1:
                    self.destroy()
            return 0
        if msg == WM_MOUSEMOVE:
            self.hovered = True
            if not self._tracking:
                self._tracking = True
                user32.TrackMouseEvent(byref(TRACKMOUSEEVENT(sizeof(TRACKMOUSEEVENT), 2, hwnd, 0)))
            return 0
        if msg == WM_MOUSELEAVE:
            self.hovered = self._tracking = False
            return 0
        if msg == WM_LBUTTONUP:
            action, self._on_click = self._on_click, None
            self.dismiss()
            if action:
                action()
            return 0
        if msg == WM_MOUSEACTIVATE:
            return 3
        if msg == WM_SETCURSOR:
            cursor(32649)
            return 1
        if msg == WM_DESTROY:
            self.forget()
            self.canvas.close()
            self._on_closed(self)
            return 0
        return None


# --------------------------------------------------------------------------- menu and tray
def popup_menu(owner: int, items: list[tuple | None]) -> str | None:
    """Show a native right-to-left menu. Items are (command, label, checked) or None."""
    menu = user32.CreatePopupMenu()
    commands: dict[int, str] = {}
    for i, item in enumerate(items, start=1):
        if item is None:
            user32.AppendMenuW(menu, 0x800, 0, None)
        else:
            commands[i] = item[0]
            user32.AppendMenuW(menu, 0x8 if item[2] else 0x0, i, item[1])
    pt = wintypes.POINT()
    user32.GetCursorPos(byref(pt))
    user32.SetForegroundWindow(owner)
    # NONOTIFY | RETURNCMD | RIGHTBUTTON | LAYOUTRTL
    chosen = user32.TrackPopupMenu(menu, 0x80 | 0x100 | 0x2 | 0x8000, pt.x, pt.y, 0, owner, None)
    user32.PostMessageW(owner, 0, 0, 0)
    user32.DestroyMenu(menu)
    return commands.get(chosen)


class TrayIcon:
    def __init__(self, hwnd: int, icon: int, tip: str) -> None:
        self.hwnd, self.icon, self.tip = hwnd, icon, tip

    def _data(self, flags: int) -> NOTIFYICONDATAW:
        d = NOTIFYICONDATAW()
        d.cbSize, d.hWnd, d.uID, d.uFlags = sizeof(d), self.hwnd, 1, flags
        d.uCallbackMessage, d.hIcon, d.szTip = WM_TRAYICON, self.icon, self.tip[:127]
        return d

    def add(self) -> bool:
        return bool(shell32.Shell_NotifyIconW(0, byref(self._data(0x7))))

    def set_tip(self, tip: str) -> None:
        if tip != self.tip:
            self.tip = tip
            shell32.Shell_NotifyIconW(1, byref(self._data(0x4)))

    def balloon(self, title: str, message: str) -> None:
        d = self._data(0x10)
        d.szInfoTitle, d.szInfo, d.dwInfoFlags = title[:63], message[:255], 0x1 | 0x10
        shell32.Shell_NotifyIconW(1, byref(d))

    def remove(self) -> None:
        shell32.Shell_NotifyIconW(2, byref(self._data(0)))


def screen_is_busy() -> bool:
    """A film, a game or a presentation fills the screen.

    Windows has a ready answer for this, but it also says "busy" for any see-through overlay that
    covers the screen, and a wrong "yes" would silence the adhan. So only its clear cases count
    (a game that owns the screen, presentation mode); otherwise the window in front is measured.
    """
    state = c_int()
    if shell32.SHQueryUserNotificationState(byref(state)) == 0 and state.value in (3, 4):
        return True
    hwnd, area, screen = user32.GetForegroundWindow(), wintypes.RECT(), MONITORINFO(cbSize=sizeof(MONITORINFO))
    if not hwnd or hwnd == user32.GetShellWindow() or not user32.GetWindowRect(hwnd, byref(area)):
        return False
    name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, name, 64)
    if name.value in ("Progman", "WorkerW", "XamlExplorerHostIslandWindow"):  # the desktop, Alt+Tab
        return False
    if user32.IsZoomed(hwnd) and user32.GetWindowLongPtrW(hwnd, -16) & 0xC00000:
        return False  # only maximized, with a taskbar that hides itself
    user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), byref(screen))
    full = screen.rcMonitor
    return (area.left <= full.left and area.top <= full.top
            and area.right >= full.right and area.bottom >= full.bottom)


class TextInput(Window):
    """A small window with a native text field, so every keyboard and paste works as usual."""

    class_name = "SalahWidgetInput"
    open_hwnd = 0
    SAVE, CANCEL, EDIT = 1, 2, 3

    def __init__(self, title, text, save, cancel, work, scale, theme, done, closed) -> None:
        self.done, self.closed = done, closed
        px = lambda n: round(n * scale)
        swap = lambda argb: (argb & 0xFF) << 16 | argb & 0xFF00 | argb >> 16 & 0xFF  # to COLORREF
        self.ink, self.back, self.field = swap(theme.text), swap(theme.bg2), swap(theme.bg)
        self.brush, self.field_brush = gdi32.CreateSolidBrush(self.back), gdi32.CreateSolidBrush(self.field)
        self.font = gdi32.CreateFontW(-px(18), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
        self.small = gdi32.CreateFontW(-px(14), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
        style, ex = 0x00C80000 | 0x80000000, 0x00400000 | WS_EX_TOPMOST  # caption, system menu; right-to-left
        frame = wintypes.RECT(0, 0, px(460), px(236))
        user32.AdjustWindowRectEx(byref(frame), style, False, ex)
        w, h = frame.right - frame.left, frame.bottom - frame.top
        self.create(title, (work.left + work.right - w) // 2, (work.top + work.bottom - h) // 2, w, h, style, ex)
        dark = c_int(1 if theme.dark else 0)
        dwmapi.DwmSetWindowAttribute(self.hwnd, 20, byref(dark), 4)
        dwmapi.DwmSetWindowAttribute(self.hwnd, 35, byref(c_int(self.back)), 4)  # Windows 11: the title bar too

        def child(kind, label, id, x, y, cw, ch, extra, font, exstyle=0) -> int:
            hwnd = user32.CreateWindowExW(exstyle, kind, label, 0x50010000 | extra, px(x), px(y), px(cw), px(ch),
                                          self.hwnd, c_void_p(id), HINSTANCE, None)
            user32.SendMessageW(hwnd, 0x30, font, 1)
            if theme.dark:
                uxtheme.SetWindowTheme(hwnd, "DarkMode_Explorer", None)
            return hwnd

        # multi-line, Enter starts a new line, scrolls by itself; the parent mirrors the coordinates
        self.edit = child("EDIT", text, self.EDIT, 18, 18, 424, 146, 0x00201044, self.font, 0x00002000)
        child("BUTTON", save, self.SAVE, 18, 182, 130, 36, 1, self.small)
        child("BUTTON", cancel, self.CANCEL, 158, 182, 110, 36, 0, self.small)
        user32.SendMessageW(self.edit, 0xC5, 2000, 0)
        user32.SendMessageW(self.edit, 0xB1, len(text), len(text))
        TextInput.open_hwnd = self.hwnd
        user32.ShowWindow(self.hwnd, 5)
        user32.SetForegroundWindow(self.hwnd)
        user32.SetFocus(self.edit)

    def text(self) -> str:
        n = user32.GetWindowTextLengthW(self.edit)
        buffer = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(self.edit, buffer, n + 1)
        return buffer.value

    def on_message(self, hwnd, msg, wparam, lparam):
        if msg == 0x111 and wparam & 0xFFFF in (self.SAVE, self.CANCEL):  # WM_COMMAND
            text = self.text() if wparam & 0xFFFF == self.SAVE else None
            self.destroy()
            if text is not None:
                self.done(text)
            return 0
        if msg in (0x133, 0x135):  # the colours of the text field and of what surrounds a button
            field = msg == 0x133
            gdi32.SetTextColor(wparam, self.ink)
            gdi32.SetBkColor(wparam, self.field if field else self.back)
            return self.field_brush if field else self.brush
        if msg == WM_ERASEBKGND:
            area = wintypes.RECT()
            user32.GetClientRect(hwnd, byref(area))
            user32.FillRect(wparam, byref(area), self.brush)
            return 1
        if msg == WM_DESTROY:
            TextInput.open_hwnd = 0
            self.forget()
            for thing in (self.brush, self.field_brush, self.font, self.small):
                gdi32.DeleteObject(thing)
            self.closed(self)
            return 0
        return None


def load_icon(path: str, size: int = 0) -> int:
    size = size or user32.GetSystemMetrics(49)  # SM_CXSMICON, already DPI-scaled
    return int(user32.LoadImageW(None, path, 1, size, size, 0x10)
               or user32.LoadIconW(None, c_void_p(32512)) or 0)


def message_loop() -> None:
    msg = wintypes.MSG()
    while user32.GetMessageW(byref(msg), None, 0, 0) > 0:
        if TextInput.open_hwnd and user32.IsDialogMessageW(TextInput.open_hwnd, byref(msg)):
            continue  # Tab, Esc and the arrows inside the little input window
        user32.TranslateMessage(byref(msg))
        user32.DispatchMessageW(byref(msg))
