"""The running application: windows, timers, alerts and user actions."""

from __future__ import annotations

import ctypes
from ctypes import byref, c_void_p, wintypes
from datetime import datetime, timedelta
import json
import math
import threading
import time
import traceback
from types import SimpleNamespace

from prayer_times import (
    CITIES, calculate_prayer_times, format_time_12h_ar,
    get_next_prayer,
    get_upcoming_occasions, gregorian_to_hijri_ar,
)

import adhan
from feedback import Sender
from updates import SITE_URL, VERSION, Updater

from . import views, win
from .core import (
    ADHAN_DIR, Player, adhan_path, alert_sounds, pick_sound_file,
    FROZEN, NEW_EXE, clean_after_update, replace_running_exe,
    ICON_PATH, STARTUP_LABEL, adhkar_day, app_command,
    compute_prayer_progress, copy_text_to_clipboard, ensure_tray_icon,
    is_evening_period, is_startup_enabled, load_adhkar_progress, load_settings, log_msg, play_gentle_chime,
    repair_startup, save_settings, set_startup_enabled,
)
from .gfx import Canvas
from .habits import HABIT_ACTIONS, PRAYER_CARDS, Habits
from .theme import get_theme

TICK_TIMER, DHIKR_TIMER, REPIN_TIMER, MOVE_TIMER, SAVE_TIMER, COPY_TIMER, RESET_TIMER, NEXT_TIMER, UPDATE_TIMER, \
    DUA_TIMER, TASBIH_TIMER, KHATMA_TIMER = range(1, 13)
TIMERS = {"next": NEXT_TIMER, "reset": RESET_TIMER, "dua": DUA_TIMER, "tasbih": TASBIH_TIMER, "khatma": KHATMA_TIMER}
LOCATED, UPDATE_CHANGED, SOUND_CHANGED, FEEDBACK_CHANGED = 0, 1, 2, 3  # what a WM_APP_WAKE from a worker thread is about
UPDATE_FIRST, UPDATE_EVERY, UPDATE_OFFLINE = 25_000, 12 * 3_600_000, 10 * 60_000  # milliseconds


class WidgetWindow(win.GlassWindow):
    activatable = False

    def __init__(self, app: "App") -> None:
        self.app = app
        self._base = None
        self._base_key = None
        self._press = None
        self._moved = False
        self._morph = None
        h = views.widget_height(app.settings)
        x, y, scale = app.initial_position(h)
        topmost = bool(app.settings["always_on_top"])
        super().__init__(
            "مواقيت الصلاة", x, y, views.WIDGET_W, h, scale,
            win.WS_EX_TOOLWINDOW | win.WS_EX_NOACTIVATE | (win.WS_EX_TOPMOST if topmost else 0),
            dark=app.theme.dark)
        self.pin(not topmost)

    def pin(self, to_desktop: bool) -> None:
        """Desktop-owned windows stay visible after Win+D and below open apps."""
        owner = win.find_desktop_owner_hwnd() if to_desktop else 0
        win.user32.SetWindowLongPtrW(self.hwnd, win.GWLP_HWNDPARENT, owner)
        if to_desktop and not owner:  # Explorer is not ready yet (early logon)
            win.user32.SetTimer(self.app.host.hwnd, REPIN_TIMER, 3000, None)

    # ---- drawing: a cached base plus the small part that changes every second
    def _model(self):
        a = self.app
        return SimpleNamespace(
            theme=a.theme, glass=a.settings["glass"], compact=bool(a.settings["compact"]),
            now=a.now, today=a.schedule, next=a.next, progress=a.progress, city=str(a.settings["city"]),
            date_line=a.date_line, occasion=a.occasion_text, adhkar_evening=a.adhkar_evening,
            adhkar_done=a.adhkar_done(a.adhkar_evening), update=a.updater.label, meal=a.meal,
            **a.widget_extras(), act=a)

    def _key(self):
        a = self.app
        return (a.now.date(), a.next.prayer_time, sum(t <= a.now for t in a.schedule.values()),
                a.adhkar_evening, a.adhkar_done(a.adhkar_evening), a.updater.label, a.meal, a.date_line, a.widget_state())

    def draw(self) -> None:
        if self._morph:
            return
        m = self._model()
        if self._base is None or self._base.pw != self.canvas.pw or self._base.ph != self.canvas.ph:
            self._base = Canvas(self.w, self.h, self.scale)
        views.draw_widget(self._base, self.ui, m)
        self._base_key = self._key()
        self.canvas.copy_from(self._base, 0, 0, self.w, self.h)
        views.draw_widget_dynamic(self.canvas, m)

    def tick(self) -> None:
        if self._morph:
            return
        if self._base is None or self._key() != self._base_key:
            self.refresh()
            return
        m = self._model()
        x, y, w, h = views.dynamic_rect(m.compact)
        self.canvas.copy_from(self._base, x, y, w, h)
        views.draw_widget_dynamic(self.canvas, m)
        self.canvas.flush()
        s = self.scale
        win.user32.InvalidateRect(self.hwnd, byref(wintypes.RECT(
            int(x * s), int(y * s), math.ceil((x + w) * s), math.ceil((y + h) * s))), False)

    # ---- full <-> compact: the height glides while the two layouts cross-fade
    def morph(self) -> None:
        new_h = views.widget_height(self.app.settings)
        if new_h == self.h:
            return
        old = Canvas(self.w, max(self.h, new_h), self.scale)
        old.clear(0)
        win.gdi32.BitBlt(old.dc, 0, 0, self.canvas.pw, self.canvas.ph, self.canvas.dc, 0, 0, win.SRCCOPY)
        from_h, self.h = self.h, new_h
        self._base = Canvas(self.w, new_h, self.scale)
        m = self._model()
        views.draw_widget(self._base, self.ui, m)
        target = Canvas(self.w, max(from_h, new_h), self.scale)
        target.clear(0)
        win.gdi32.BitBlt(target.dc, 0, 0, self._base.pw, self._base.ph, self._base.dc, 0, 0, win.SRCCOPY)
        views.draw_widget_dynamic(target, m)
        target.flush()
        self.canvas.close()
        self.canvas = Canvas(self.w, max(from_h, new_h), self.scale)
        self._morph = (time.perf_counter(), from_h, new_h, old, target)
        self._morph_step()
        win.user32.SetTimer(self.hwnd, MOVE_TIMER, 15, None)

    def _morph_step(self) -> None:
        t0, from_h, new_h, old, target = self._morph
        t = min(1.0, (time.perf_counter() - t0) / 0.24)
        e = 1 - (1 - t) ** 3
        self.canvas.copy_from(old, 0, 0, self.w, max(from_h, new_h))
        self.canvas.mix_from(target, e)
        h = round((from_h + (new_h - from_h) * e) * self.scale)
        win.user32.SetWindowPos(self.hwnd, None, 0, 0, round(self.w * self.scale), h,
                                win.SWP_NOMOVE | win.SWP_NOZORDER | win.SWP_NOACTIVATE)
        win.user32.InvalidateRect(self.hwnd, None, False)
        win.user32.UpdateWindow(self.hwnd)
        if t >= 1:
            win.user32.KillTimer(self.hwnd, MOVE_TIMER)
            self._morph = None
            old.close()
            target.close()
            self.resize_canvas(self.w, new_h, self.scale)
            self._base = None
            self.refresh()

    # ---- fade the whole window in or out
    def fade(self, show: bool) -> None:
        u = win.user32
        ex = u.GetWindowLongPtrW(self.hwnd, win.GWL_EXSTYLE)
        u.SetWindowLongPtrW(self.hwnd, win.GWL_EXSTYLE, ex | win.WS_EX_LAYERED)
        u.SetLayeredWindowAttributes(self.hwnd, 0, 0 if show else 255, 2)
        if show:
            u.ShowWindow(self.hwnd, 4)
            u.SetWindowPos(self.hwnd, c_void_p(win.HWND_TOP), 0, 0, 0, 0,
                           win.SWP_NOMOVE | win.SWP_NOSIZE | win.SWP_NOACTIVATE | win.SWP_NOOWNERZORDER)
            u.UpdateWindow(self.hwnd)
        start = time.perf_counter()
        while True:
            t = min(1.0, (time.perf_counter() - start) / 0.16)
            u.SetLayeredWindowAttributes(self.hwnd, 0, round(255 * (t if show else 1 - t)), 2)
            if t >= 1:
                break
            time.sleep(0.012)
        if not show:
            u.ShowWindow(self.hwnd, 0)
        u.SetWindowLongPtrW(self.hwnd, win.GWL_EXSTYLE, ex)
        if show:
            u.InvalidateRect(self.hwnd, None, False)

    # ---- moving
    def on_blank_press(self, x: int, y: int) -> None:
        r = self.rect()
        pt = wintypes.POINT()
        win.user32.GetCursorPos(byref(pt))
        self._press = None if self.app.settings["locked"] else (pt.x - r.left, pt.y - r.top, pt.x, pt.y)
        self._moved = False

    def on_drag_move(self) -> None:
        if not self._press:
            return
        pt = wintypes.POINT()
        win.user32.GetCursorPos(byref(pt))
        dx, dy, sx, sy = self._press
        if not self._moved and abs(pt.x - sx) + abs(pt.y - sy) < 4:
            return
        self._moved = True
        win.user32.SetWindowPos(self.hwnd, None, pt.x - dx, pt.y - dy, 0, 0,
                                win.SWP_NOSIZE | win.SWP_NOZORDER | win.SWP_NOACTIVATE)

    def on_drag_end(self) -> None:
        if self._press and self._moved:
            r = self.rect()
            self.app.settings["pos_x"], self.app.settings["pos_y"] = r.left, r.top
            save_settings(self.app.settings)
        self._press = None

    def on_context_menu(self) -> None:
        self.app.show_menu()

    def on_dpi_changed(self, scale, suggested) -> None:
        scale = self.app.widget_scale(self.app.current_monitor()[0], scale, self.h)
        if self._morph or scale == self.scale:
            return
        self.resize_canvas(self.w, self.h, scale)
        win.user32.SetWindowPos(self.hwnd, None, suggested.left, suggested.top, self.canvas.pw, self.canvas.ph,
                                win.SWP_NOZORDER | win.SWP_NOACTIVATE)
        self.refresh()

    def apply_size(self) -> None:
        area, monitor = self.app.current_monitor()
        r = self.rect()
        self.resize_canvas(self.w, self.h, self.app.widget_scale(area, monitor, self.h))
        w, h = self.canvas.pw, self.canvas.ph
        x = r.left if r.left + r.right < area.left + area.right else r.right - w
        x, y = max(area.left, min(x, area.right - w)), max(area.top, min(r.top, area.bottom - h))
        win.user32.SetWindowPos(self.hwnd, None, x, y, w, h, win.SWP_NOZORDER | win.SWP_NOACTIVATE)
        self.app.settings["pos_x"], self.app.settings["pos_y"] = x, y

    def on_message(self, hwnd, msg, wparam, lparam):
        if msg == win.WM_MOUSEWHEEL and wparam & 0x8:  # with Ctrl held
            up = ctypes.c_short(wparam >> 16 & 0xFFFF).value > 0
            self.app.set_size(float(self.app.settings["widget_size"]) + (0.05 if up else -0.05))
            return 0
        if msg == win.WM_TIMER and wparam == MOVE_TIMER and self._morph:
            self._morph_step()
            return 0
        return super().on_message(hwnd, msg, wparam, lparam)

    def on_closed(self) -> None:
        self._base = None
        self.app.widget_lost()


class Dialog(win.GlassWindow):
    """Settings and occasions: movable by the header, closable with Esc."""

    drag_header = 56.0

    def __init__(self, app: "App", title: str, w: float, h: float, view, tab: int = 0) -> None:
        self.app, self.view = app, view
        self.tab = tab
        work, scale = app.current_monitor()
        scale = min(scale, (work.bottom - work.top) * 0.97 / h)
        pw, ph = round(w * scale), round(h * scale)
        x = (work.left + work.right - pw) // 2
        other = app.settings_win or app.occasions_win or app.duas_win or app.adhkar_win or app.track_win or app.feedback_win
        if other:  # sit beside the window that is already open
            r = other.rect()
            gap = round(16 * scale)
            x = r.left - gap - pw if r.left - gap - pw >= work.left else min(r.right + gap, work.right - pw)
        super().__init__(title, x, (work.top + work.bottom - ph) // 2,
                         w, h, scale, win.WS_EX_APPWINDOW, win.WS_POPUP | win.WS_SYSMENU | win.WS_MINIMIZEBOX,
                         dark=app.theme.dark)
        self.refresh()
        win.user32.ShowWindow(self.hwnd, 5)
        self.bring_to_front()

    def bring_to_front(self) -> None:
        win.user32.ShowWindow(self.hwnd, 9)
        win.user32.SetForegroundWindow(self.hwnd)

    def draw(self) -> None:
        self.view(self.canvas, self.ui, self.app.dialog_model(self))

    def on_dpi_changed(self, scale, suggested) -> None:
        pass  # keeps the size that was fitted to the screen it opened on

    def on_closed(self) -> None:
        self.app.dialog_closed(self)


class Host(win.Window):
    """Invisible window that receives tray, timer and system messages."""

    class_name = win.TRAY_CLASS_NAME

    def __init__(self, app: "App") -> None:
        self.app = app
        self.taskbar_created = win.user32.RegisterWindowMessageW("TaskbarCreated")
        self.create(win.TRAY_TITLE, 0, 0, 0, 0, 0, 0)

    def on_message(self, hwnd, msg, wparam, lparam):
        app = self.app
        if msg == win.WM_TRAYICON:
            if lparam == win.WM_RBUTTONUP:
                app.show_menu()
            elif lparam == win.WM_LBUTTONUP:
                app.toggle_show()
            return 0
        if msg == win.WM_TIMER:
            if wparam == TICK_TIMER:
                app.tick()
            elif wparam == DHIKR_TIMER:
                app.show_dhikr(automatic=True)
            elif wparam == SAVE_TIMER:
                win.user32.KillTimer(hwnd, SAVE_TIMER)
                save_settings(app.settings)
            elif wparam == REPIN_TIMER:
                win.user32.KillTimer(hwnd, REPIN_TIMER)
                app.restore_widget()
            elif wparam == COPY_TIMER:
                win.user32.KillTimer(hwnd, COPY_TIMER)
                app.copied_dua = ""
                if app.duas_win:
                    app.duas_win.refresh()
            elif wparam == RESET_TIMER:
                app.disarm_reset()
            elif wparam == NEXT_TIMER:
                app.step_adhkar_page(1)
            elif wparam == DUA_TIMER:
                app.stop_timer("dua")
                app.disarm_dua()
            elif wparam == TASBIH_TIMER:
                app.disarm_tasbih()
            elif wparam == KHATMA_TIMER:
                app.disarm_khatma()
            elif wparam == UPDATE_TIMER:
                app.check_update()
            return 0
        if msg == win.WM_APP_WAKE:
            {LOCATED: app.location_result, UPDATE_CHANGED: app.update_changed,
             SOUND_CHANGED: app.sound_changed, FEEDBACK_CHANGED: app.feedback_changed}[wparam]()
            return 0
        if msg == self.taskbar_created:  # Explorer restarted and took our icon with it
            app.tray.add()
            win.user32.SetTimer(hwnd, REPIN_TIMER, 1500, None)
            return 0
        if msg in (win.WM_TIMECHANGE, win.WM_POWERBROADCAST):
            app.tick()
            return None
        if msg == win.WM_DISPLAYCHANGE:
            app.keep_on_screen()
            return None
        if msg in (win.WM_DESTROY, win.WM_CLOSE):
            app.quit()
            return 0
        return None


class App(Habits):
    def __init__(self, start_hidden: bool = False) -> None:
        self.settings = load_settings()
        self.theme = get_theme(self.settings["theme"])
        self.notified: set[str] = set()
        self.widget = None
        self.settings_win = None
        self.occasions_win = None
        self.duas_win = None
        self.adhkar_win = None
        self.track_win = None
        self.feedback_win = None
        self.input_win = None
        self.init_habits()
        self.toast = None
        self.toast_kind = ""
        self.quitting = False
        self.detecting = False
        self.loc_ok = False
        self.loc_note = "آخر موقع محفوظ" if self.settings["auto_location"] else "اختيار يدوي"
        self._loc_result = None
        self._day = None
        self.visible = not start_hidden

        win.set_menu_theme(self.theme.dark)
        try:
            ensure_tray_icon(ICON_PATH)
        except OSError:
            log_msg("Could not create the icon file")
        win.Window.app_icon = win.load_icon(ICON_PATH, 32)
        self.host = Host(self)
        self.tray = win.TrayIcon(self.host.hwnd, win.load_icon(ICON_PATH), "مواقيت الصلاة")
        if not self.tray.add():  # the taskbar is not up yet; TaskbarCreated adds it later
            log_msg("The tray icon could not be added")
        repair_startup()
        clean_after_update()
        host = self.host.hwnd
        self.updater = Updater(app_command(), NEW_EXE,
                               lambda: win.user32.PostMessageW(host, win.WM_APP_WAKE, UPDATE_CHANGED, 0), log_msg)
        news = lambda: win.user32.PostMessageW(host, win.WM_APP_WAKE, SOUND_CHANGED, 0)
        self.player = Player(news, log_msg)
        self.library = adhan.Library(app_command(), ADHAN_DIR, news, log_msg)
        self.sender = Sender(app_command(), VERSION,
                             lambda: win.user32.PostMessageW(host, win.WM_APP_WAKE, FEEDBACK_CHANGED, 0), log_msg)
        self._asked_for_update = False    # the user is waiting for an answer to a check
        self.compute()
        self.make_widget()
        self.schedule_dhikr()
        self.tick()
        if self.settings["auto_location"]:
            self.detect()
        self.greet_after_update()
        win.user32.SetTimer(self.host.hwnd, UPDATE_TIMER, UPDATE_FIRST, None)

    # ---- prayer state
    def compute(self) -> None:
        s = self.settings
        self.now = datetime.now()
        args = dict(asr_hanafi=bool(s["asr_hanafi"]), minute_offset=int(s["minute_offset"]))
        self.today, self.next = get_next_prayer(self.now, s["lat"], s["lng"], **args)
        self.progress = compute_prayer_progress(
            self.now, self.today, self.next.key, self.next.prayer_time, s["lat"], s["lng"], *args.values())
        # After Isha the list moves on to tomorrow, the day of the next prayer.
        day = self.next.prayer_time.date()
        self.schedule = self.today if day == self.now.date() else calculate_prayer_times(day, s["lat"], s["lng"], **args)
        if self._day != self.now.date():
            self._day = self.now.date()
            shift = int(s["hijri_shift"])
            self.date_line = views.date_line(self.now, gregorian_to_hijri_ar(self._day + timedelta(days=shift)))
            self.occasions = get_upcoming_occasions(self._day, shift)
            self.new_day()
            prefix = self._day.isoformat()
            self.notified = {e for e in self.notified if e.startswith(prefix)}
        self.adhkar_evening = is_evening_period(self.now, self.today["Fajr"], self.today["Asr"])
        day = adhkar_day(self.now, self.today["Fajr"])
        if day != self._adhkar_day:  # first run, or a new day began at Fajr
            self._adhkar_day = day
            self.adhkar_counts_morning, self.adhkar_counts_evening = load_adhkar_progress(s["adhkar_progress"], day)
            self.load_day()
            if self.adhkar_win:
                self.adhkar_win.refresh()
        self.compute_habits()

    def tick(self) -> None:
        self.compute()
        self.check_alerts()
        self.check_habits()
        self.tray.set_tip(f"{self.next.arabic_name} {format_time_12h_ar(self.next.prayer_time)} - {self.settings['city']}")
        if self.widget and self.visible:
            self.widget.tick()
            delay = 1000 - datetime.now().microsecond // 1000 + 4  # stay on the second boundary
        else:
            delay = 4000  # nothing to draw; still well inside every alert window
        win.user32.SetTimer(self.host.hwnd, TICK_TIMER, delay, None)

    # ---- toasts
    def prayer_toast(self, title: str, body: str, key: str, kind: str, trial: bool = False) -> None:
        sounds, quiet = [], not trial and self.quiet()
        if not quiet and (key != "Fajr" or self.settings["adhan_fajr"] or trial):
            sounds = alert_sounds(self.settings, self.library, key, kind)
        if sounds:
            self.player.play(sounds, float(self.settings["adhan_volume"]))
        elif self.settings["alert_sound"] and not quiet:
            play_gentle_chime()
        if kind == "adhan" and adhan_path(self.settings, self.library) in sounds:
            shown = self.show_toast("adhan", title, body, key, 900.0, self.stop_sound)  # until the adhan ends
        else:
            shown = self.show_toast("prayer", title, body, key, 12.0)
        if not shown:
            self.tray.balloon(title, body)
        if self.settings_win:
            self.settings_win.refresh()

    def test_prayer(self) -> None:
        self.prayer_toast(f"حان الآن وقت صلاة {self.next.arabic_name}", "هكذا يظهر التنبيه عند دخول الوقت",
                          self.next.key, "adhan", trial=True)

    # ---- sounds
    def ask_for_sound_file(self) -> str:
        return pick_sound_file(self.settings_win.hwnd if self.settings_win else 0)

    def choose_voice(self, voice: str) -> None:
        """A click on a voice in the settings: choose it and let it be heard."""
        self.player.stop()
        if voice == adhan.OWN:
            path = self.ask_for_sound_file()
            if not path:
                return
            self.settings["adhan_file"] = path
        self.put("adhan_voice", voice)
        if voice in adhan.VOICES and not self.library.have(voice):
            self.library.get(voice)  # it is played when it arrives, see sound_changed
            self.refresh_all()
        elif voice:
            self.play([adhan_path(self.settings, self.library)])

    def play(self, sounds: list[str]) -> None:
        self.player.play(sounds, float(self.settings["adhan_volume"]))
        self.sound_changed()

    def stop_sound(self) -> None:
        self.player.stop()
        self.sound_changed()

    def sound_changed(self) -> None:
        """A sound started or ended, or a voice that is being fetched made progress."""
        voice, self.library.arrived = self.library.arrived, ""
        if voice and voice == self.settings["adhan_voice"] and self.settings_win:
            self.play([self.library.path(voice)])
            return
        if not self.player.playing and self.toast and self.toast_kind == "adhan":
            self.toast.dismiss()
        if self.settings_win:
            self.settings_win.refresh()

    def open_sound_settings(self) -> None:
        self.open_settings()
        self.settings_win.tab = views.SOUND_TAB
        self.settings_win.refresh()

    def copy_dua(self, rid: str, body: str) -> None:
        if copy_text_to_clipboard(body):
            self.copied_dua = rid
            if self.duas_win:
                self.duas_win.refresh()
            win.user32.SetTimer(self.host.hwnd, COPY_TIMER, 1600, None)

    def schedule_dhikr(self) -> None:
        win.user32.KillTimer(self.host.hwnd, DHIKR_TIMER)
        if self.settings["dhikr_enabled"]:
            minutes = int(self.settings["dhikr_interval_min"])
            win.user32.SetTimer(self.host.hwnd, DHIKR_TIMER, minutes * 60_000, None)

    def show_toast(self, kind: str, title: str, body: str, icon: str, seconds: float, on_click=None) -> bool:
        if self.toast:
            self.toast.destroy()
        work, scale = win.monitor_info(0, 0)
        probe = Canvas(1, 1, scale)
        pad = views.TOAST_PAD
        height = views.toast_layout(probe, kind, body)[3]
        probe.close()
        canvas = Canvas(views.TOAST_W + 2 * pad, height + 2 * pad, scale)
        views.draw_toast(canvas, self.theme, kind, title, body, icon)
        toast = win.ToastWindow(canvas, work.right - canvas.pw + round(2 * scale),
                                work.bottom - canvas.ph + round(2 * scale), seconds, self.toast_closed, on_click)
        if not toast.hwnd:
            return False
        self.toast, self.toast_kind = toast, kind
        return True

    def toast_closed(self, toast) -> None:
        if self.toast is toast:
            self.toast = None

    # ---- the widget window
    def initial_position(self, h: float) -> tuple[int, int, float]:
        x, y = self.settings["pos_x"], self.settings["pos_y"]
        if isinstance(x, int) and isinstance(y, int):
            found = win.monitor_info(x + 60, y + 30, nearest=False)
            if found:
                area, scale = found[0], self.widget_scale(*found, h)  # keep the whole card inside the screen
                return (max(area.left, min(x, area.right - round(views.WIDGET_W * scale))),
                        max(area.top, min(y, area.bottom - round(h * scale))), scale)
        work, scale = win.monitor_info(0, 0)
        scale = self.widget_scale(work, scale, h)
        return work.right - round((views.WIDGET_W + 24) * scale), work.top + round(24 * scale), scale

    def widget_scale(self, area, monitor: float, h: float) -> float:
        """Canvas scale of the widget: the monitor's, times the size the user chose, if that fits."""
        return min(monitor * float(self.settings["widget_size"]), (area.bottom - area.top) / h)

    def make_widget(self) -> None:
        self.widget = WidgetWindow(self)
        self.widget.refresh()
        if self.visible:
            self.widget.fade(True)

    def widget_lost(self) -> None:
        self.widget = None
        if not self.quitting:  # the desktop window that owned it went away
            win.user32.SetTimer(self.host.hwnd, REPIN_TIMER, 2500, None)

    def restore_widget(self) -> None:
        if self.widget is None:
            self.make_widget()
        elif not self.settings["always_on_top"]:
            self.widget.pin(True)

    def keep_on_screen(self) -> None:
        if not self.widget:
            return
        r = self.widget.rect()
        if win.monitor_info(r.left + 60, r.top + 30, nearest=False) is None:
            x, y, _ = self.initial_position(self.widget.h)
            win.user32.SetWindowPos(self.widget.hwnd, None, x, y, 0, 0,
                                    win.SWP_NOSIZE | win.SWP_NOZORDER | win.SWP_NOACTIVATE)

    def current_monitor(self):
        if self.widget:
            r = self.widget.rect()
            return win.monitor_info((r.left + r.right) // 2, (r.top + r.bottom) // 2)
        return win.monitor_info(0, 0)

    def hide(self) -> None:
        self.visible = False
        if self.widget:
            self.widget.ui.hot, self.widget.ui.inside = None, False
            self.widget.fade(False)

    def toggle_show(self) -> None:
        if self.visible:
            self.hide()
            return
        self.visible = True
        self.tick()
        if self.widget:
            self.widget.refresh()
            self.widget.fade(True)

    # ---- settings: every change applies and is saved at once
    def refresh_all(self) -> None:
        for w in (self.widget, self.settings_win, self.occasions_win, self.duas_win, self.adhkar_win, self.track_win,
                  self.feedback_win):
            if w:
                w.refresh()

    def put(self, key: str, value: object) -> None:
        self.settings[key] = value
        win.user32.SetTimer(self.host.hwnd, SAVE_TIMER, 400, None)  # one write per burst of changes
        if key == "theme":
            self.theme = get_theme(value)
            win.set_menu_theme(self.theme.dark)
        if key in ("dhikr_enabled", "dhikr_interval_min"):
            self.schedule_dhikr()
        if key == "check_updates":
            win.user32.SetTimer(self.host.hwnd, UPDATE_TIMER, 1000, None)
        self.habit_setting_changed(key)
        self.compute()
        self.refresh_all()

    def toggle(self, key: str) -> None:
        self.put(key, not self.settings[key])

    def set_glass(self, value: float) -> None:
        self.put("glass", round(value, 2))

    def set_size(self, value: float) -> None:
        """Resize the widget; its top stays, and the side nearest to the edge of the screen."""
        value = round(max(views.SIZE_MIN, min(views.SIZE_MAX, value)) * 20) / 20  # steps of 5%
        if value == self.settings["widget_size"] or (self.widget and self.widget._morph):
            return
        self.settings["widget_size"] = value
        if self.widget:
            self.widget.apply_size()
        self.put("widget_size", value)

    def set_city(self, name: str) -> None:
        self.settings["lat"], self.settings["lng"] = CITIES[name]
        self.settings["auto_location"] = False  # otherwise the next start would undo the choice
        self.loc_note, self.loc_ok = "اختيار يدوي", False
        self.put("city", name)

    def toggle_compact(self) -> None:
        if self.widget and self.widget._morph:
            return
        self.settings["compact"] = not self.settings["compact"]
        save_settings(self.settings)
        if self.widget:
            self.widget.ui.hot = None
            if self.visible:
                self.widget.morph()
            else:
                self.widget.destroy()
                self.make_widget()
        if self.settings_win:
            self.settings_win.refresh()

    def toggle_topmost(self) -> None:
        on = not self.settings["always_on_top"]
        if self.widget:
            self.widget.pin(not on)
            win.user32.SetWindowPos(
                self.widget.hwnd, c_void_p(win.HWND_TOPMOST if on else win.HWND_NOTOPMOST), 0, 0, 0, 0,
                win.SWP_NOMOVE | win.SWP_NOSIZE | win.SWP_NOACTIVATE)
        self.put("always_on_top", on)

    def toggle_startup(self) -> None:
        set_startup_enabled(not is_startup_enabled())
        self.refresh_all()

    # ---- location: a short-lived helper process keeps the network stack out of memory
    def detect(self) -> None:
        if self.detecting:
            return
        self.detecting, self.loc_ok, self.loc_note = True, False, "جارٍ تحديد الموقع…"
        host = self.host.hwnd

        def _worker() -> None:
            result = None
            try:
                import subprocess
                out = subprocess.run(app_command() + ["--locate"], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     timeout=20, creationflags=0x08000000).stdout
                result = json.loads(out or b"null")
            except Exception:
                log_msg(traceback.format_exc())
            self._loc_result = result
            win.user32.PostMessageW(host, win.WM_APP_WAKE, LOCATED, 0)

        threading.Thread(target=_worker, daemon=True).start()
        if self.settings_win:
            self.settings_win.refresh()

    def location_result(self) -> None:
        self.detecting = False
        if self._loc_result:
            city, lat, lng = self._loc_result
            self.settings.update(city=city, lat=lat, lng=lng)
            self.loc_note, self.loc_ok = "تم التحديد تلقائيًا", True
            log_msg(f"Auto-detected location: {city} ({lat}, {lng})")
            self.put("city", city)
        else:
            self.loc_note = "تعذّر التحديد، مستمرون على آخر موقع"
            self.refresh_all()

    # ---- updates (updates.py has the details)
    def check_update(self) -> None:
        """Timer: look for a newer release, unless the user turned this off."""
        if self.settings["check_updates"]:
            self.updater.check()
        win.user32.SetTimer(self.host.hwnd, UPDATE_TIMER, UPDATE_EVERY, None)

    def ask_for_update(self) -> None:
        """Menu: install the update that is known, or look for one and say what was found."""
        if self.updater.info:
            self.start_update()
        else:
            self._asked_for_update = True
            self.updater.check()

    def start_update(self) -> None:
        if not FROZEN:  # running from the source code: there is no program file to replace
            win.shell32.ShellExecuteW(None, "open", SITE_URL, None, None, 1)
        else:
            self.updater.download()
            self.update_changed()

    def update_changed(self) -> None:
        up = self.updater
        if self.widget and self.visible:
            self.widget.tick()
        if up.state == "ready":
            try:
                replace_running_exe()
                up.state = "installing"
            except OSError as exc:
                log_msg(f"Update: {exc!r}")
                up.state, up.failed = "idle", True
                self.widget and self.widget.tick()
        if up.state != "idle":
            return
        if up.failed:
            up.failed = False
            self.show_toast("notice", "تعذّر تثبيت التحديث", "اضغط هنا لتنزيله من الموقع", "down", 14.0,
                            lambda: win.shell32.ShellExecuteW(None, "open", SITE_URL, None, None, 1))
        elif not up.online:
            win.user32.SetTimer(self.host.hwnd, UPDATE_TIMER, UPDATE_OFFLINE, None)  # try again soon
            if self._asked_for_update:
                self.show_toast("notice", "تعذّر الاتصال", "اتأكد من الإنترنت وجرّب مرة أخرى", "down", 8.0)
        elif self.toast and self.toast_kind in PRAYER_CARDS and not self._asked_for_update:
            win.user32.SetTimer(self.host.hwnd, UPDATE_TIMER, 60_000, None)  # never cover a prayer alert
        elif up.info and (self._asked_for_update or self.settings["update_seen"] != up.version):
            self.settings["update_seen"] = up.version  # the card comes once, the button stays
            save_settings(self.settings)
            self.show_toast("notice", f"تحديث جديد متاح ({up.version})", "اضغط هنا وهيتحدّث البرنامج في ثواني",
                            "down", 20.0, self.start_update)
        elif self._asked_for_update:
            self.show_toast("notice", "أنت على آخر إصدار", f"الإصدار {VERSION}", "check", 8.0)
        self._asked_for_update = False

    def greet_after_update(self) -> None:
        before, self.settings["last_version"] = self.settings["last_version"], VERSION
        if before != VERSION:
            if not self.settings["adhan_offered"]:  # new in 1.3: say once that it is there
                self.settings["adhan_offered"] = True
                self.show_toast("notice", "تم تحديث البرنامج" if before else "أهلًا بك",
                                "جديد: الأذان بصوت المؤذن. اضغط هنا لتختار", "bell", 20.0, self.open_sound_settings)
            elif before:
                self.show_toast("notice", f"تم التحديث إلى {VERSION}",
                                "جديد: اكتب لنا أي مشكلة أو اقتراح من داخل البرنامج. اضغط هنا",
                                "pencil", 20.0, self.open_feedback)
            save_settings(self.settings)

    # ---- what habits.py needs from this system
    def start_timer(self, name: str, ms: int) -> None:
        win.user32.SetTimer(self.host.hwnd, TIMERS[name], ms, None)

    def stop_timer(self, name: str) -> None:
        win.user32.KillTimer(self.host.hwnd, TIMERS[name])

    def save_soon(self) -> None:
        win.user32.SetTimer(self.host.hwnd, SAVE_TIMER, 400, None)

    def is_busy(self) -> bool:
        return win.screen_is_busy()

    def open_url(self, url: str) -> None:
        win.shell32.ShellExecuteW(None, "open", url, None, None, 1)

    def remake_widget(self) -> None:
        self.widget.destroy()
        self.make_widget()

    def ask_text(self, title: str, text: str, done) -> None:
        if self.input_win:
            self.input_win.destroy()
        work, scale = self.current_monitor()

        def closed(box) -> None:
            if self.input_win is box:
                self.input_win = None

        self.input_win = win.TextInput(title, text, "حفظ", "إلغاء", work, scale, self.theme, done, closed)

    # ---- dialogs and menu
    def dialog_model(self, dialog):
        def _set_tab(i: int) -> None:
            dialog.tab = i
            self.tab_chosen(dialog)

        act = SimpleNamespace(
            close=dialog.destroy, set_tab=_set_tab,
            **{n: getattr(self, n) for n in (
                "put", "toggle", "set_city", "set_glass", "set_size", "detect", "test_prayer", *HABIT_ACTIONS,
                "toggle_compact", "toggle_topmost", "toggle_startup", "choose_voice", "stop_sound")})
        return SimpleNamespace(
            theme=self.theme, glass=self.settings["glass"], settings=self.settings, tab=dialog.tab,
            city=str(self.settings["city"]), loc_note=self.loc_note, loc_ok=self.loc_ok,
            library=self.library, playing=self.player.playing,
            detecting=self.detecting, startup=is_startup_enabled(), occasions=self.occasions,
            **self.model_extras(), act=act)

    def open_settings(self) -> None:
        if self.settings_win:
            self.settings_win.bring_to_front()
        else:
            self.settings_win = Dialog(self, "إعدادات مواقيت الصلاة", views.SETTINGS_W, views.SETTINGS_H,
                                       views.draw_settings)

    def open_occasions(self) -> None:
        if self.occasions_win:
            self.occasions_win.bring_to_front()
        else:
            self.occasions_win = Dialog(self, "المناسبات الإسلامية", views.OCCASIONS_W, views.OCCASIONS_H,
                                        views.draw_occasions)

    def open_duas(self) -> None:
        if self.duas_win:
            self.duas_win.bring_to_front()
        else:
            self.duas_win = Dialog(self, "الأدعية المختارة", views.DUAS_W, views.DUAS_H,
                                   views.draw_duas)

    def open_adhkar(self) -> None:
        if self.adhkar_win:
            self.adhkar_win.bring_to_front()
        else:
            self.adhkar_win = Dialog(self, "الأذكار", views.ADHKAR_W, views.ADHKAR_H,
                                     views.draw_adhkar, tab=int(self.adhkar_evening))
            self.show_first_unfinished()

    def open_track(self, tab: int = 0) -> None:
        if self.track_win:
            self.track_win.tab = tab
            self.track_win.refresh()
            self.track_win.bring_to_front()
        else:
            self.track_win = Dialog(self, "صلواتي ووردي", views.TRACK_W, views.TRACK_H, views.draw_track, tab=tab)

    def open_feedback(self) -> None:
        if self.feedback_win:
            self.feedback_win.bring_to_front()
        else:
            self.feedback_win = Dialog(self, "مشكلة أو اقتراح", views.FEEDBACK_W, views.FEEDBACK_H, views.draw_feedback)

    def dialog_closed(self, dialog) -> None:
        if self.settings_win is dialog:
            self.settings_win = None
        if self.occasions_win is dialog:
            self.occasions_win = None
        if self.duas_win is dialog:
            self.duas_win = None
        if self.adhkar_win is dialog:
            self.adhkar_win = None
        if self.track_win is dialog:
            self.track_win = None
        if self.feedback_win is dialog:
            self.feedback_win = None

    def show_menu(self) -> None:
        s = self.settings
        command = win.popup_menu(self.host.hwnd, ([("stop_sound", "إيقاف الصوت", False), None] if self.player.playing else []) + [
            ("toggle_show", "إخفاء الويدجت" if self.visible else "إظهار الويدجت", False),
            ("open_track", "صلواتي ووردي", False),
            ("open_adhkar", "الأذكار", False),
            ("open_duas", "الأدعية المختارة", False),
            ("add_dua", "أضف دعاءً من عندك", False),
            ("open_occasions", "المناسبات الإسلامية", False),
            ("show_dhikr", "اعرض ذكرًا أو دعاءً الآن", False),
            ("open_settings", "الإعدادات", False),
            None,
            ("toggle_compact", "الوضع المصغّر", s["compact"]),
            ("toggle_topmost", "فوق كل النوافذ", s["always_on_top"]),
            ("toggle_lock", "قفل المكان", s["locked"]),
            ("toggle_startup", STARTUP_LABEL, is_startup_enabled()),
            None,
            ("open_feedback", "مشكلة أو اقتراح", False),
            ("ask_for_update", f"تحديث إلى {self.updater.version}" if self.updater.info else "ابحث عن تحديث", False),
            ("quit", "إغلاق البرنامج", False),
        ])
        if command:
            getattr(self, command)()

    def toggle_lock(self) -> None:
        self.toggle("locked")

    def quit(self) -> None:
        if self.quitting:
            return
        self.quitting = True
        self.player.stop()
        save_settings(self.settings)
        self.tray.remove()
        for w in (self.toast, self.input_win, self.settings_win, self.occasions_win, self.duas_win, self.adhkar_win, self.track_win,
                  self.feedback_win, self.widget):
            if w:
                w.destroy()
        win.user32.PostQuitMessage(0)


def run_app(start_hidden: bool) -> None:
    win.on_error = lambda: log_msg(traceback.format_exc())
    app = App(start_hidden)
    win.message_loop()
    app.quit()
