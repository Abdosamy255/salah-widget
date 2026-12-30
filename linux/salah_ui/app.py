"""The running application: windows, tray, timers, alerts and user actions."""

from __future__ import annotations

from datetime import datetime
import json
import os
import random
import signal
import subprocess
import sys
import threading
import time
import traceback
from types import SimpleNamespace

from prayer_times import (
    CITIES, OBLIGATORY_PRAYERS, PRAYER_LABELS_AR, calculate_prayer_times, format_time_12h_ar,
    get_next_prayer, get_upcoming_occasions, gregorian_to_hijri_ar,
)

import adhan
from updates import SITE_URL, VERSION, Updater

from . import views
from .core import (
    ADHAN_DIR, Player, adhan_path, alert_sounds,
    HOME_INSTALL, UPDATE_PATH, install_update,
    DUAS_CATEGORIES, EVENING_ADHKAR, MORNING_ADHKAR, PACKAGED, SETTINGS_PATH, STARTUP_LABEL, adhkar_day, app_command,
    compute_prayer_progress, dump_adhkar_progress, finished_count, is_evening_period, is_startup_enabled,
    load_adhkar_progress, load_settings, log_msg, play_gentle_chime, reading_seconds, reminder_pool,
    save_settings, send_system_notification, set_startup_enabled,
)
from .gfx import Canvas, engine
from .qt import QtCore, QtGui, QtWidgets, Signal
from .single import Listener
from .theme import get_theme
from .ui import UI

Qt = QtCore.Qt
Window = Qt.WindowType
Key = Qt.Key
RESTART = 75  # exit code that asks salah_linux.py to start the app again
PRAYER_CARDS = ("prayer", "adhan")  # nothing else may cover these
UPDATE_FIRST, UPDATE_EVERY, UPDATE_OFFLINE = 25_000, 12 * 3_600_000, 10 * 60_000  # milliseconds
CARD = Window.FramelessWindowHint | Window.NoDropShadowWindowHint


def on_gnome() -> bool:
    return "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


def widget_layer(on_top: bool):
    """The window flag that decides where the widget sits among other windows."""
    if on_top:
        return Window.WindowStaysOnTopHint
    # GNOME shows the desktop icons in a see-through window over the whole screen. A window that
    # stays at the bottom lies under it there: still visible, but every click goes to the icons.
    # As an ordinary window the widget lies above the icons, and other windows still cover it.
    if on_gnome():
        return Window.Widget
    return Window.WindowStaysOnBottomHint


def _timer(owner, callback, single: bool = True) -> QtCore.QTimer:
    timer = QtCore.QTimer(owner)
    timer.setSingleShot(single)
    timer.setTimerType(Qt.TimerType.PreciseTimer)
    timer.timeout.connect(callback)
    return timer


class GlassWindow(QtWidgets.QWidget):
    """Frameless translucent window whose content is a Canvas."""

    drag_header = 0.0  # logical height of the strip that moves the window
    fit = 1.0          # size on the screen compared to the size the view was designed for

    def __init__(self, app: "App", title: str, w: float, h: float, flags) -> None:
        super().__init__(None, flags | CARD)
        self.app, self.w, self.h = app, w, h
        self.ui = UI()
        self.setWindowTitle(title)
        self.setWindowIcon(app.icon)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMouseTracking(True)
        self.setFixedSize(round(w * self.fit), round(h * self.fit))
        self.canvas = Canvas(w, h, self.devicePixelRatioF() * self.fit)
        self._anim = _timer(self, self.refresh)
        self._grab: QtCore.QPoint | None = None   # pointer offset while the window is dragged
        self._pressed_at = QtCore.QPoint()
        self._moved = False

    # ---- drawing
    def draw(self) -> None:
        raise NotImplementedError

    def fit_canvas(self) -> None:
        """A new canvas when the size or the display scale changed."""
        scale = self.devicePixelRatioF() * self.fit
        if (self.canvas.w, self.canvas.h, self.canvas.scale) != (self.w, self.h, scale):
            self.canvas.close()
            self.canvas = Canvas(self.w, self.h, scale)

    def refresh(self) -> None:
        self.fit_canvas()
        self.draw()
        self.update()
        if self.ui.animating:
            self._anim.start(15)
        else:
            self._anim.stop()

    def paintEvent(self, _event) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        painter.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)
        brush = QtGui.QBrush(self.canvas.img)
        k = self.fit / self.canvas.scale
        brush.setTransform(QtGui.QTransform.fromScale(k, k))
        painter.setBrush(brush)  # the picture fills a rounded card, so its corners are smooth
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QtCore.QRectF(self.rect()), views.RADIUS * self.fit, views.RADIUS * self.fit)
        painter.end()

    # ---- mouse
    def event(self, e) -> bool:
        if self.fit != 1.0 and e.type() in (QtCore.QEvent.Type.MouseMove, QtCore.QEvent.Type.MouseButtonPress,
                                            QtCore.QEvent.Type.MouseButtonDblClick,
                                            QtCore.QEvent.Type.MouseButtonRelease):
            p = e.position() / self.fit
            kind = QtCore.QEvent.Type(e.type())  # a plain number in PyQt 6.2
            e = QtGui.QMouseEvent(kind, p, e.globalPosition(), e.button(), e.buttons(), e.modifiers())
        return super().event(e)

    def _hover(self, x: float, y: float) -> None:
        region = self.ui.at(x, y)
        hot = region.id if region else None
        self.setCursor(Qt.CursorShape.PointingHandCursor if hot else Qt.CursorShape.ArrowCursor)
        if hot != self.ui.hot or not self.ui.inside:
            self.ui.hot, self.ui.inside = hot, True
            self.refresh()

    def may_drag(self, y: float) -> bool:
        return y < self.drag_header

    def mouseMoveEvent(self, event) -> None:
        x, y = event.position().x(), event.position().y()
        pressed = self.ui.get(self.ui.down)
        self.ui.pointer = (x, y)
        if pressed:
            if pressed.drag:
                pressed.drag(x)
        elif self._grab is not None:
            at = event.globalPosition().toPoint()
            if not self._moved and (at - self._pressed_at).manhattanLength() < 4:
                return
            if not self._moved and QtGui.QGuiApplication.platformName().startswith("wayland"):
                self._grab = None
                self.windowHandle().startSystemMove()
                return
            self._moved = True
            self.move(at - self._grab)
        else:
            self._hover(x, y)

    def leaveEvent(self, _event) -> None:
        if self.ui.down is None and self.ui.inside:
            self.ui.hot, self.ui.inside = None, False
            self.refresh()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        x, y = event.position().x(), event.position().y()
        self.ui.show_focus = False
        region = self.ui.at(x, y)
        if region is None:
            if self.may_drag(y):
                self._pressed_at = event.globalPosition().toPoint()
                self._grab, self._moved = self._pressed_at - self.pos(), False
            return
        self.ui.down = self.ui.focus = region.id
        self.ui.pointer = (x, y)
        if region.drag:
            region.drag(x)
        else:
            self.refresh()

    mouseDoubleClickEvent = mousePressEvent  # quick taps on a counter must all count

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._grab is not None:
            self._grab = None
            if self._moved:
                self.moved_by_user()
            return
        pressed, self.ui.down = self.ui.get(self.ui.down), None
        if pressed is None:
            return
        region = self.ui.at(event.position().x(), event.position().y())
        if pressed.click and region and region.id == pressed.id:
            pressed.click()
        if not self.gone:
            self.refresh()

    def wheelEvent(self, event) -> None:
        if self.ui.scroll_max > 0:
            self.ui.scroll_to(self.ui.scroll_target - event.angleDelta().y() / 120 * 96)
            self.refresh()

    def moved_by_user(self) -> None: ...

    # ---- closing
    gone = False

    def destroy_window(self) -> None:
        if not self.gone:
            self.gone = True
            self._anim.stop()
            self.close()

    def closeEvent(self, event) -> None:
        self.gone = True
        self._anim.stop()
        self.on_closed()
        event.accept()

    def on_closed(self) -> None: ...


class WidgetWindow(GlassWindow):
    def __init__(self, app: "App") -> None:
        h = views.COMPACT_H if app.settings["compact"] else views.WIDGET_H
        self.fit = app.widget_fit(app.current_screen().availableGeometry(), h)
        super().__init__(app, "مواقيت الصلاة", views.WIDGET_W, h,
                         Window.Tool | Window.WindowDoesNotAcceptFocus | widget_layer(bool(app.settings["always_on_top"])))
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._base: Canvas | None = None
        self._base_key = None
        self._morph = None
        self._morph_timer = _timer(self, self._morph_step, single=False)
        self._fade: QtCore.QPropertyAnimation | None = None
        self.move(app.initial_position(self.h))

    # ---- drawing: a cached base plus the small part that changes every second
    def _model(self):
        a = self.app
        return SimpleNamespace(
            theme=a.theme, glass=a.settings["glass"], compact=bool(a.settings["compact"]),
            now=a.now, today=a.schedule, next=a.next, progress=a.progress, city=str(a.settings["city"]),
            date_line=a.date_line, occasion=a.occasion_text, adhkar_evening=a.adhkar_evening,
            adhkar_done=a.adhkar_done(a.adhkar_evening), update=a.updater.label, act=a)

    def _key(self):
        a = self.app
        return (a.now.date(), a.next.prayer_time, sum(t <= a.now for t in a.schedule.values()),
                a.adhkar_evening, a.adhkar_done(a.adhkar_evening), a.updater.label)

    def refresh(self) -> None:
        if not self._morph:
            super().refresh()

    def draw(self) -> None:
        m = self._model()
        if self._base is None or (self._base.pw, self._base.ph) != (self.canvas.pw, self.canvas.ph):
            self._base = Canvas(self.w, self.h, self.canvas.scale)
        views.draw_widget(self._base, self.ui, m)
        self._base_key = self._key()
        self.canvas.copy_from(self._base, 0, 0, self.w, self.h)
        views.draw_widget_dynamic(self.canvas, m)

    def tick(self) -> None:
        if self._morph:
            return
        if self._base is None or self._key() != self._base_key or self.canvas.scale != self.devicePixelRatioF() * self.fit:
            self.refresh()
            return
        m = self._model()
        x, y, w, h = views.dynamic_rect(m.compact)
        self.canvas.copy_from(self._base, x, y, w, h)
        views.draw_widget_dynamic(self.canvas, m)
        k = self.fit
        self.update(QtCore.QRectF(x * k, y * k, w * k, h * k).toAlignedRect())

    # ---- full <-> compact: the height glides while the two layouts cross-fade
    def morph(self) -> None:
        new_h = views.COMPACT_H if self.app.settings["compact"] else views.WIDGET_H
        if new_h == self.h:
            return
        from_h, tall, scale = self.h, max(self.h, new_h), self.canvas.scale
        old, target = Canvas(self.w, tall, scale), Canvas(self.w, tall, scale)
        old.g.drawImage(QtCore.QRectF(0, 0, self.w, from_h), self.canvas.img)
        self.h = new_h
        self._base = Canvas(self.w, new_h, scale)
        m = self._model()
        views.draw_widget(self._base, self.ui, m)
        target.g.drawImage(QtCore.QRectF(0, 0, self.w, new_h), self._base.img)
        views.draw_widget_dynamic(target, m)
        self.canvas.close()
        self.canvas = Canvas(self.w, tall, scale)
        self._anim.stop()
        self._morph = (time.perf_counter(), from_h, new_h, old, target)
        self._morph_step()
        self._morph_timer.start(15)

    def _morph_step(self) -> None:
        if not self._morph:
            return
        t0, from_h, new_h, old, target = self._morph
        t = min(1.0, (time.perf_counter() - t0) / 0.24)
        e = 1 - (1 - t) ** 3
        self.canvas.copy_from(old, 0, 0, self.w, max(from_h, new_h))
        self.canvas.mix_from(target, e)
        self.setFixedSize(round(self.w * self.fit), round((from_h + (new_h - from_h) * e) * self.fit))
        self.update()
        if t >= 1:
            self._morph_timer.stop()
            self._morph = None
            old.close()
            target.close()
            self._base = None
            self.refresh()

    # ---- fade the whole window in or out
    def fade(self, show: bool) -> None:
        if self._fade:
            self._fade.stop()
        if show:
            self.setWindowOpacity(0.0)
            self.show()
        self._fade = QtCore.QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(160)
        self._fade.setStartValue(0.0 if show else 1.0)
        self._fade.setEndValue(1.0 if show else 0.0)
        if not show:
            self._fade.finished.connect(self.hide)
        self._fade.start()

    # ---- size
    def apply_size(self) -> None:
        area, r = self.app.current_screen().availableGeometry(), self.geometry()
        self.fit = self.app.widget_fit(area, self.h)
        w, h = round(self.w * self.fit), round(self.h * self.fit)
        x = r.x() if r.center().x() < area.center().x() else r.x() + r.width() - w
        x = max(area.left(), min(x, area.right() + 1 - w))
        y = max(area.top(), min(r.y(), area.bottom() + 1 - h))
        self.setFixedSize(w, h)
        self.move(x, y)
        self.app.settings["pos_x"], self.app.settings["pos_y"] = x, y

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier and event.angleDelta().y():
            step = 0.05 if event.angleDelta().y() > 0 else -0.05
            self.app.set_size(float(self.app.settings["widget_size"]) + step)

    # ---- moving
    def may_drag(self, y: float) -> bool:
        return not self.app.settings["locked"]

    def moved_by_user(self) -> None:
        self.app.settings["pos_x"], self.app.settings["pos_y"] = self.x(), self.y()
        save_settings(self.app.settings)

    def contextMenuEvent(self, event) -> None:
        self.app.menu.popup(event.globalPos())

    def on_closed(self) -> None:
        self._morph_timer.stop()
        self.app.widget_closed(self)


class Dialog(GlassWindow):
    """Settings, occasions, duas and adhkar: movable by the header, closable with Esc."""

    drag_header = 56.0

    def __init__(self, app: "App", title: str, w: float, h: float, view, tab: int = 0) -> None:
        self.view, self.tab = view, tab
        area = app.current_screen().availableGeometry()
        self.fit = min(1.0, area.height() * 0.97 / h)  # a small screen shows the whole window, smaller
        super().__init__(app, title, w, h, Window.Dialog if app.widget_covers_dialogs() else Window.Window)
        x = area.x() + (area.width() - self.width()) // 2
        other = app.settings_win or app.occasions_win or app.duas_win or app.adhkar_win
        if other:  # sit beside the window that is already open
            r = other.frameGeometry()
            left = r.left() - 16 - self.width()
            x = left if left >= area.left() else min(r.right() + 16, area.right() - self.width())
        self.move(x, area.y() + (area.height() - self.height()) // 2)
        self.stay_above_widget()
        self.refresh()
        self.bring_to_front()

    def stay_above_widget(self) -> None:
        """Without this the widget lies over the dialog where the two overlap."""
        widget = self.app.widget
        if widget and self.app.visible and self.app.widget_covers_dialogs():
            self.winId(), widget.winId()  # makes sure both have a window handle
            self.windowHandle().setTransientParent(widget.windowHandle())

    def bring_to_front(self) -> None:
        self.stay_above_widget()
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def draw(self) -> None:
        self.view(self.canvas, self.ui, self.app.dialog_model(self))

    def focusNextPrevChild(self, _next: bool) -> bool:
        return False  # Tab goes to keyPressEvent

    def keyPressEvent(self, event) -> None:
        ui, key = self.ui, event.key()
        focused = ui.get(ui.focus)
        if key == Key.Key_Escape:
            self.destroy_window()
            return
        if key in (Key.Key_Tab, Key.Key_Backtab):
            ui.move_focus(-1 if key == Key.Key_Backtab else 1)
        elif key in (Key.Key_Return, Key.Key_Enter, Key.Key_Space) and focused and focused.click:
            focused.click()
        elif key in (Key.Key_Left, Key.Key_Up, Key.Key_Right, Key.Key_Down):
            # left/up go forward in a right-to-left layout
            if focused and focused.step:
                focused.step(1 if key in (Key.Key_Left, Key.Key_Up) else -1)
            elif ui.scroll_max > 0 and key in (Key.Key_Up, Key.Key_Down):
                ui.scroll_to(ui.scroll_target + (72 if key == Key.Key_Down else -72))
            else:
                ui.move_focus(1 if key in (Key.Key_Left, Key.Key_Down) else -1)
        elif ui.scroll_max > 0 and key in (Key.Key_PageUp, Key.Key_PageDown, Key.Key_Home, Key.Key_End):
            page = ui.scroll_page * 0.85
            ui.scroll_to({Key.Key_PageUp: ui.scroll_target - page, Key.Key_PageDown: ui.scroll_target + page,
                          Key.Key_Home: 0.0, Key.Key_End: ui.scroll_max}[key])
        else:
            return
        if key in (Key.Key_Tab, Key.Key_Backtab, Key.Key_Left, Key.Key_Right):
            ui.reveal(ui.focus)
        if not self.gone:
            self.refresh()

    def on_closed(self) -> None:
        self.app.dialog_closed(self)


class Toast(QtWidgets.QWidget):
    """Click-to-dismiss card that never takes focus and fades with its own shadow."""

    FADE_IN, FADE_OUT = 0.24, 0.32

    def __init__(self, canvas: Canvas, seconds: float, on_closed, on_click=None) -> None:
        super().__init__(None, Window.ToolTip | CARD | Window.WindowStaysOnTopHint | Window.WindowDoesNotAcceptFocus)
        self.canvas, self.seconds, self._on_closed, self._on_click = canvas, seconds, on_closed, on_click
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(round(canvas.w), round(canvas.h))
        area = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() + 1 - self.width() + 2, area.bottom() + 1 - self.height() + 2)
        self.phase, self.t0, self.alpha, self.start_alpha = "in", time.perf_counter(), 0.0, 1.0
        self._timer = _timer(self, self._step)
        self.show()
        self._timer.start(0)

    def paintEvent(self, _event) -> None:
        painter = QtGui.QPainter(self)
        painter.setOpacity(self.alpha)
        slide = (1 - self.alpha) * 14
        painter.drawImage(QtCore.QRectF(0, slide, self.width(), self.height()), self.canvas.img)
        painter.end()

    def _step(self) -> None:
        elapsed = time.perf_counter() - self.t0
        if self.phase == "in":
            t = min(1.0, elapsed / self.FADE_IN)
            self.alpha = 1 - (1 - t) ** 3
            self.phase = "hold" if t >= 1 else "in"
            self._timer.start(round(self.seconds * 1000) if t >= 1 else 15)
        elif self.phase == "hold":
            if self.underMouse():  # being read: look again shortly
                self._timer.start(1200)
            else:
                self.dismiss()
            return
        else:
            t = min(1.0, elapsed / self.FADE_OUT)
            self.alpha = self.start_alpha * (1 - t) ** 2
            if t >= 1:
                self.close()
                return
            self._timer.start(15)
        self.update()

    def dismiss(self) -> None:
        if self.phase != "out":
            self.phase, self.t0, self.start_alpha = "out", time.perf_counter(), self.alpha
            self._timer.start(0)

    def mouseReleaseEvent(self, _event) -> None:
        action, self._on_click = self._on_click, None
        self.dismiss()
        if action:
            action()

    def closeEvent(self, event) -> None:
        self._timer.stop()
        self._on_closed(self)
        event.accept()


class App(QtCore.QObject):
    located = Signal(object)
    update_news = Signal()
    sound_news = Signal()

    def __init__(self, qt_app, start_hidden: bool = False) -> None:
        super().__init__()
        self.qt_app = qt_app
        first_run = not os.path.exists(SETTINGS_PATH)
        self.settings = load_settings()
        if first_run and PACKAGED:  # install.sh does this itself; a package cannot do it per user
            set_startup_enabled(True)
            save_settings(self.settings)
        self.theme = get_theme(self.settings["theme"])
        self.notified: set[str] = set()
        self.widget: WidgetWindow | None = None
        self.settings_win = self.occasions_win = self.duas_win = self.adhkar_win = None
        self.copied_dua = ""
        self.adhkar_counts_morning: dict[int, int] = {}
        self.adhkar_counts_evening: dict[int, int] = {}
        self.adhkar_evening = False
        self.reset_armed = False
        self._adhkar_day = ""
        self._tap_pause = 0.0             # taps are ignored until then, while the list moves on
        self._reminders: list[tuple[str, str, str]] = []
        self._dua_bag: list[tuple[str, str, str]] = []
        self.toast: Toast | None = None
        self.toast_kind = ""
        self.quitting = False
        self.detecting = False
        self.loc_ok = False
        self.loc_note = "آخر موقع محفوظ" if self.settings["auto_location"] else "اختيار يدوي"
        self._day = None
        self._tip = ""
        self.visible = not start_hidden

        self.icon = self._make_icon()
        qt_app.setWindowIcon(self.icon)
        self._tick_timer = _timer(self, self.tick)
        self._dhikr_timer = _timer(self, lambda: self.show_dhikr(automatic=True), single=False)
        self._save_timer = _timer(self, lambda: save_settings(self.settings))
        self._copy_timer = _timer(self, self._copy_done)
        self._reset_timer = _timer(self, self.disarm_reset)
        self._next_timer = _timer(self, lambda: self.step_adhkar_page(1))
        self._update_timer = _timer(self, self.check_update)
        self.located.connect(self.location_result)
        self.update_news.connect(self.update_changed)
        self.updater = Updater(app_command(), UPDATE_PATH, self._post_update_news, log_msg)
        self.sound_news.connect(self.sound_changed)
        self.player = Player(self._post_sound_news, log_msg)
        self.library = adhan.Library(app_command(), ADHAN_DIR, self._post_sound_news, log_msg)
        self._asked_for_update = False    # the user is waiting for an answer to a check
        self.restart = False

        self.listener = Listener()
        self._notifier = QtCore.QSocketNotifier(self.listener.fileno(), QtCore.QSocketNotifier.Type.Read, self)
        self._notifier.activated.connect(lambda *_: self.on_command(self.listener.read()))

        self.compute()
        self._make_menu()
        self.tray = QtWidgets.QSystemTrayIcon(self.icon, self)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray_clicked)
        self.tray.show()
        self.make_widget()
        self.schedule_dhikr()
        self.tick()
        for screens_changed in (qt_app.screenAdded, qt_app.screenRemoved, qt_app.primaryScreenChanged):
            screens_changed.connect(lambda *_: QtCore.QTimer.singleShot(800, self.keep_on_screen))
        if self.settings["auto_location"]:
            self.detect()
        self.greet_after_update()
        self._update_timer.start(UPDATE_FIRST)

    @staticmethod
    def _make_icon() -> QtGui.QIcon:
        icon = QtGui.QIcon()
        for size in (16, 22, 24, 32, 48, 64, 128):
            canvas = Canvas(size, size)
            views.draw_app_icon(canvas, size)
            canvas.close()
            icon.addPixmap(QtGui.QPixmap.fromImage(canvas.img))
        return icon

    def on_command(self, command: str) -> None:
        if command == "quit":
            self.quit()
        elif command == "show":
            if self.visible and self.widget:
                self.widget.raise_()
            else:
                self.toggle_show()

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
            self.date_line = views.date_line(self.now, gregorian_to_hijri_ar(self._day))
            self.occasions = get_upcoming_occasions(self._day)
            top = self.occasions[0]
            self.occasion_text = views.occasion_phrase(top.days_remaining, top.name)
            prefix = self._day.isoformat()
            self.notified = {e for e in self.notified if e.startswith(prefix)}
        self.adhkar_evening = is_evening_period(self.now, self.today["Fajr"], self.today["Asr"])
        adhkar = adhkar_day(self.now, self.today["Fajr"])
        if adhkar != self._adhkar_day:  # first run, or a new day began at Fajr
            self._adhkar_day = adhkar
            self.adhkar_counts_morning, self.adhkar_counts_evening = load_adhkar_progress(s["adhkar_progress"], adhkar)
            if self.adhkar_win:
                self.adhkar_win.refresh()

    def tick(self) -> None:
        self.compute()
        self.check_alerts()
        tip = f"{self.next.arabic_name} {format_time_12h_ar(self.next.prayer_time)} - {self.settings['city']}"
        if tip != self._tip:
            self._tip = tip
            self.tray.setToolTip(tip)
        if self.widget and self.visible:
            self.widget.tick()
            delay = 1000 - datetime.now().microsecond // 1000 + 4  # stay on the second boundary
        else:
            delay = 4000  # nothing to draw; still well inside every alert window
        self._tick_timer.start(delay)

    def check_alerts(self) -> None:
        for key in OBLIGATORY_PRAYERS:
            at = self.today[key]
            left = (at - self.now).total_seconds()
            name = PRAYER_LABELS_AR[key]
            for kind, enabled, due, title, body in (
                ("pre10", "alert_pre_10m", 570 <= left <= 605, f"اقتربت صلاة {name}",
                 f"باقي 10 دقائق على الأذان ({format_time_12h_ar(at)})"),
                ("adhan", "alert_adhan", -25 <= left <= 0, f"حان الآن وقت صلاة {name}",
                 "حيّ على الصلاة، تقبّل الله منك"),
            ):
                event = f"{at.date().isoformat()}:{key}:{kind}"
                if due and self.settings[enabled] and event not in self.notified:
                    self.notified.add(event)
                    self.prayer_toast(title, body, key, kind)

    # ---- toasts
    def prayer_toast(self, title: str, body: str, key: str, kind: str, trial: bool = False) -> None:
        sounds = []
        if key != "Fajr" or self.settings["adhan_fajr"] or trial:
            sounds = alert_sounds(self.settings, self.library, key, kind)
        if sounds:
            self.player.play(sounds, float(self.settings["adhan_volume"]))
        elif self.settings["alert_sound"]:
            play_gentle_chime()
        if self.settings_win:
            self.settings_win.refresh()
        self.sync_menu()
        if kind == "adhan" and adhan_path(self.settings, self.library) in sounds:
            self.show_toast("adhan", title, body, key, 900.0, self.stop_sound)  # until the adhan ends
        elif QtGui.QGuiApplication.platformName().startswith("wayland"):
            send_system_notification(title, body)  # our own card cannot choose its corner there
        else:
            self.show_toast("prayer", title, body, key, 12.0)

    def test_prayer(self) -> None:
        self.prayer_toast(f"حان الآن وقت صلاة {self.next.arabic_name}", "هكذا يظهر التنبيه عند دخول الوقت",
                          self.next.key, "adhan", trial=True)

    # ---- sounds
    def _post_sound_news(self) -> None:
        try:
            self.sound_news.emit()
        except RuntimeError:
            pass  # the app closed in the meantime

    def ask_for_sound_file(self) -> str:
        return QtWidgets.QFileDialog.getOpenFileName(
            self.settings_win, "اختار ملف الأذان", os.path.expanduser("~"),
            "ملفات الصوت (*.mp3 *.ogg *.oga *.opus *.flac *.wav *.m4a)")[0]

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
        self.sync_menu()

    def open_sound_settings(self) -> None:
        self.open_settings()
        self.settings_win.tab = views.SOUND_TAB
        self.settings_win.refresh()

    def show_dhikr(self, automatic: bool = False) -> None:
        if automatic and (not self.settings["dhikr_enabled"]
                          or (self.toast and self.toast_kind in PRAYER_CARDS)):
            return  # never cover a prayer alert
        if not self._reminders:  # like a shuffled deck: nothing repeats until all were shown
            self._reminders = reminder_pool(bool(self.settings["include_duas_in_dhikr"]))
            random.shuffle(self._reminders)
        title, body, icon_name = self._reminders.pop()
        self.show_toast("dhikr", title, body, icon_name, reading_seconds(body))

    def show_dua(self) -> None:
        """Show a dua from the category that is open in the library."""
        _, title, items = DUAS_CATEGORIES[self.duas_win.tab if self.duas_win else 0]
        if not self._dua_bag or self._dua_bag[0][0] != title:
            self._dua_bag = [(title, body, "book") for body, _ in items]
            random.shuffle(self._dua_bag)
        title, body, icon_name = self._dua_bag.pop()
        self.show_toast("dhikr", title, body, icon_name, reading_seconds(body))

    def copy_dua(self, rid: str, body: str) -> None:
        self.qt_app.clipboard().setText(body)
        self.copied_dua = rid
        if self.duas_win:
            self.duas_win.refresh()
        self._copy_timer.start(1600)

    def _copy_done(self) -> None:
        self.copied_dua = ""
        if self.duas_win:
            self.duas_win.refresh()

    def schedule_dhikr(self) -> None:
        self._dhikr_timer.stop()
        if self.settings["dhikr_enabled"]:
            self._dhikr_timer.start(int(self.settings["dhikr_interval_min"]) * 60_000)

    def show_toast(self, kind: str, title: str, body: str, icon: str, seconds: float, on_click=None) -> None:
        if self.toast:
            self.toast.close()
        scale = QtGui.QGuiApplication.primaryScreen().devicePixelRatio()
        probe = Canvas(1, 1, scale)
        pad = views.TOAST_PAD
        height = views.toast_layout(probe, kind, body)[3]
        probe.close()
        canvas = Canvas(views.TOAST_W + 2 * pad, height + 2 * pad, scale)
        views.draw_toast(canvas, self.theme, kind, title, body, icon)
        canvas.close()
        self.toast, self.toast_kind = Toast(canvas, seconds, self.toast_closed, on_click), kind

    def toast_closed(self, toast) -> None:
        if self.toast is toast:
            self.toast = None

    # ---- the widget window
    def initial_position(self, h: float) -> QtCore.QPoint:
        x, y = self.settings["pos_x"], self.settings["pos_y"]
        if isinstance(x, int) and isinstance(y, int):
            screen = QtGui.QGuiApplication.screenAt(QtCore.QPoint(x + 60, y + 30))
            if screen:  # keep the whole card inside the screen
                area = screen.availableGeometry()
                fit = self.widget_fit(area, h)
                return QtCore.QPoint(max(area.left(), min(x, area.right() + 1 - round(views.WIDGET_W * fit))),
                                     max(area.top(), min(y, area.bottom() + 1 - round(h * fit))))
        area = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        return QtCore.QPoint(area.right() + 1 - round(views.WIDGET_W * self.widget_fit(area, h)) - 24, area.top() + 24)

    def widget_fit(self, area: QtCore.QRect, h: float) -> float:
        """The size the user chose, or the largest one that this screen can show."""
        return min(float(self.settings["widget_size"]), area.height() / h)

    def make_widget(self) -> None:
        self.widget = WidgetWindow(self)
        self.widget.refresh()
        if self.visible:
            self.widget.fade(True)
        for dialog in (self.settings_win, self.occasions_win, self.duas_win, self.adhkar_win):
            if dialog and self.visible and self.widget_covers_dialogs():
                dialog.hide()  # the window manager reads the new relation when the window appears
                dialog.bring_to_front()

    def widget_covers_dialogs(self) -> bool:
        """True where the widget is not kept below every other window."""
        return on_gnome() or bool(self.settings["always_on_top"])

    def widget_closed(self, widget) -> None:
        """Closed from outside, by the window manager for example: same as hiding it."""
        if self.widget is widget:
            self.widget, self.visible = None, False
            if not self.quitting:
                self.sync_menu()

    def rebuild_widget(self) -> None:
        old, self.widget = self.widget, None
        if old:
            old.destroy_window()
        self.make_widget()

    def keep_on_screen(self) -> None:
        if self.widget and QtGui.QGuiApplication.screenAt(self.widget.pos() + QtCore.QPoint(60, 30)) is None:
            self.widget.move(self.initial_position(self.widget.h))

    def current_screen(self):
        at = self.widget.geometry().center() if self.widget else None
        return (at and QtGui.QGuiApplication.screenAt(at)) or QtGui.QGuiApplication.primaryScreen()

    def hide(self) -> None:
        self.visible = False
        if self.widget:
            self.widget.ui.hot, self.widget.ui.inside = None, False
            self.widget.fade(False)
        self.sync_menu()
        if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():  # GNOME without the tray extension
            send_system_notification("مواقيت الصلاة", "الويدجت مخفي. افتحه من قائمة البرامج ليظهر مرة أخرى")

    def toggle_show(self) -> None:
        if self.visible:
            self.hide()
            return
        self.visible = True
        self.tick()
        if self.widget:
            self.widget.refresh()
            self.widget.fade(True)
        else:
            self.make_widget()
        self.sync_menu()

    # ---- settings: every change applies and is saved at once
    def refresh_all(self) -> None:
        for w in (self.widget, self.settings_win, self.occasions_win, self.duas_win, self.adhkar_win):
            if w:
                w.refresh()
        self.sync_menu()

    def put(self, key: str, value: object) -> None:
        self.settings[key] = value
        self._save_timer.start(400)  # one write per burst of changes
        if key == "theme":
            self.theme = get_theme(value)
            self._style_menu()
        if key in ("dhikr_enabled", "dhikr_interval_min"):
            self.schedule_dhikr()
        if key == "check_updates":
            self._update_timer.start(1000)
        if key == "include_duas_in_dhikr":
            self._reminders.clear()  # deal a new deck with the new choice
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
                self.rebuild_widget()
        if self.settings_win:
            self.settings_win.refresh()
        self.sync_menu()

    def toggle_topmost(self) -> None:
        if self.widget:  # keep the place the user sees: the window is made again in its new layer
            self.settings["pos_x"], self.settings["pos_y"] = self.widget.x(), self.widget.y()
        self.settings["always_on_top"] = not self.settings["always_on_top"]
        self.rebuild_widget()
        self.put("always_on_top", self.settings["always_on_top"])

    def toggle_startup(self) -> None:
        set_startup_enabled(not is_startup_enabled())
        self.refresh_all()

    def toggle_lock(self) -> None:
        self.toggle("locked")

    # ---- location: a short-lived helper process keeps the network stack out of memory
    def detect(self) -> None:
        if self.detecting:
            return
        self.detecting, self.loc_ok, self.loc_note = True, False, "جارٍ تحديد الموقع…"

        def _worker() -> None:
            result = None
            try:
                out = subprocess.run(app_command() + ["--locate"], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20).stdout
                result = json.loads(out or b"null")
            except Exception:
                log_msg(traceback.format_exc())
            try:
                self.located.emit(result)
            except RuntimeError:
                pass  # the app closed in the meantime

        threading.Thread(target=_worker, daemon=True).start()
        if self.settings_win:
            self.settings_win.refresh()

    def location_result(self, result) -> None:
        self.detecting = False
        if result:
            city, lat, lng = result
            self.settings.update(city=city, lat=lat, lng=lng)
            self.loc_note, self.loc_ok = "تم التحديد تلقائيًا", True
            log_msg(f"Auto-detected location: {city} ({lat}, {lng})")
            self.put("city", city)
        else:
            self.loc_note = "تعذّر التحديد، مستمرون على آخر موقع"
            self.refresh_all()

    # ---- updates (updates.py has the details)
    def _post_update_news(self) -> None:
        try:
            self.update_news.emit()
        except RuntimeError:
            pass  # the app closed in the meantime

    def check_update(self) -> None:
        """Timer: look for a newer release, unless the user turned this off."""
        if self.settings["check_updates"]:
            self.updater.check()
        self._update_timer.start(UPDATE_EVERY)

    def ask_for_update(self) -> None:
        """Menu: install the update that is known, or look for one and say what was found."""
        if self.updater.info:
            self.start_update()
        else:
            self._asked_for_update = True
            self.updater.check()

    @staticmethod
    def open_site() -> None:
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(SITE_URL))

    def start_update(self) -> None:
        if PACKAGED or HOME_INSTALL:
            self.updater.download()
            self.update_changed()
        else:  # running from the source code: nothing is installed that could be replaced
            self.open_site()

    def _install(self) -> str:
        self.restart = install_update() == "installed"
        return "idle"

    def update_changed(self) -> None:
        up = self.updater
        if up.state == "ready":
            up.install(self._install)
        if self.widget and self.visible:
            self.widget.tick()
        self.sync_menu()
        if up.state != "idle":
            return
        if self.restart:
            self.quit()
            return
        if up.failed:
            up.failed = False
            self.show_toast("notice", "تعذّر تثبيت التحديث", "اضغط هنا لتنزيله من الموقع", "down", 14.0, self.open_site)
        elif not up.online:
            self._update_timer.start(UPDATE_OFFLINE)  # try again soon
            if self._asked_for_update:
                self.show_toast("notice", "تعذّر الاتصال", "اتأكد من الإنترنت وجرّب مرة أخرى", "down", 8.0)
        elif self.toast and self.toast_kind in PRAYER_CARDS and not self._asked_for_update:
            self._update_timer.start(60_000)  # never cover a prayer alert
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
                self.show_toast("notice", "تم تحديث البرنامج", f"أنت الآن على الإصدار {VERSION}", "check", 10.0)
            save_settings(self.settings)

    # ---- morning and evening adhkar
    def adhkar_done(self, is_evening: bool) -> int:
        return (finished_count(EVENING_ADHKAR, self.adhkar_counts_evening) if is_evening
                else finished_count(MORNING_ADHKAR, self.adhkar_counts_morning))

    def _adhkar_changed(self) -> None:
        self.settings["adhkar_progress"] = dump_adhkar_progress(
            self._adhkar_day, self.adhkar_counts_morning, self.adhkar_counts_evening)
        self._save_timer.start(400)
        if self.adhkar_win:
            self.adhkar_win.refresh()
        if self.widget and self.visible:
            self.widget.tick()  # redraws its tile only when a dhikr was finished

    def tap_adhkar(self, is_evening: bool, idx: int) -> None:
        items = EVENING_ADHKAR if is_evening else MORNING_ADHKAR
        counts = self.adhkar_counts_evening if is_evening else self.adhkar_counts_morning
        target = items[idx][2]
        if counts.get(idx, 0) >= target or time.perf_counter() < self._tap_pause:
            return
        counts[idx] = counts.get(idx, 0) + 1
        self.disarm_reset()
        if self.adhkar_win:
            self.adhkar_win.ui.pulse(f"adhkar:{int(is_evening)}:{idx}")
        self._adhkar_changed()
        if counts[idx] == target and self.adhkar_done(is_evening) < len(items):
            # Let the tick be seen, then glide on; a tap meant for the finished card is ignored.
            self._tap_pause = time.perf_counter() + 1.0
            self._next_timer.start(550)

    def step_adhkar_page(self, delta: int) -> None:
        """Bring the next unfinished dhikr to the top; with -1, go back a few cards."""
        self._next_timer.stop()
        dialog = self.adhkar_win
        if not dialog:
            return
        evening = dialog.tab == 1
        items = EVENING_ADHKAR if evening else MORNING_ADHKAR
        counts = self.adhkar_counts_evening if evening else self.adhkar_counts_morning
        tops = [dialog.ui.anchors[f"adhkar:{int(evening)}:{i}"][0] for i in range(len(items))]
        here = max((i for i, top in enumerate(tops) if top <= dialog.ui.scroll_target + 1), default=0)
        if delta < 0:
            goal = max(0, here - views.ADHKAR_PER_PAGE)
        else:
            left = [i for i, (_, _, target) in enumerate(items) if counts.get(i, 0) < target]
            if not left:
                return
            goal = next((i for i in left if i > here), left[0])
            if min(tops[goal], dialog.ui.scroll_max) == dialog.ui.scroll_target:
                goal = left[0]  # already at the end of the list: go back to what was skipped
        dialog.ui.scroll_to(tops[goal])
        dialog.refresh()

    def disarm_reset(self) -> None:
        self._reset_timer.stop()
        if self.reset_armed:
            self.reset_armed = False
            if self.adhkar_win:
                self.adhkar_win.refresh()

    def reset_adhkar(self, is_evening: bool) -> None:
        """The first click asks, the second one within three seconds clears the counts."""
        if not self.reset_armed:
            self.reset_armed = True
            self._reset_timer.start(3000)
            return
        self.disarm_reset()
        (self.adhkar_counts_evening if is_evening else self.adhkar_counts_morning).clear()
        if self.adhkar_win:
            self.adhkar_win.ui.scroll_to(0)
        self._adhkar_changed()

    # ---- dialogs
    def dialog_model(self, dialog: Dialog):
        def _set_tab(i: int) -> None:
            dialog.tab = i
            dialog.ui.scroll = dialog.ui.scroll_target = 0.0
            if dialog is self.duas_win:
                self.copied_dua = ""
            if dialog is self.adhkar_win:
                self.disarm_reset()
                self._next_timer.stop()
                self.show_first_unfinished()

        act = SimpleNamespace(
            close=dialog.destroy_window, set_tab=_set_tab,
            **{n: getattr(self, n) for n in (
                "put", "toggle", "set_city", "set_glass", "set_size", "detect", "test_prayer", "show_dhikr",
                "show_dua", "copy_dua", "tap_adhkar", "step_adhkar_page", "reset_adhkar",
                "toggle_compact", "toggle_topmost", "toggle_startup", "choose_voice", "stop_sound")})
        return SimpleNamespace(
            theme=self.theme, glass=self.settings["glass"], settings=self.settings, tab=dialog.tab,
            city=str(self.settings["city"]), loc_note=self.loc_note, loc_ok=self.loc_ok,
            library=self.library, playing=self.player.playing,
            detecting=self.detecting, startup=is_startup_enabled(), occasions=self.occasions,
            copied_dua=self.copied_dua, reset_armed=self.reset_armed,
            adhkar_counts_morning=self.adhkar_counts_morning,
            adhkar_counts_evening=self.adhkar_counts_evening, act=act)

    def _open(self, name: str, *args, **kwargs) -> bool:
        """Create a dialog, or bring the open one forward. True when it is new."""
        if getattr(self, name):
            getattr(self, name).bring_to_front()
            return False
        setattr(self, name, Dialog(self, *args, **kwargs))
        return True

    def open_settings(self) -> None:
        self._open("settings_win", "إعدادات مواقيت الصلاة", views.SETTINGS_W, views.SETTINGS_H, views.draw_settings)

    def open_occasions(self) -> None:
        self._open("occasions_win", "المناسبات الإسلامية", views.OCCASIONS_W, views.OCCASIONS_H, views.draw_occasions)

    def open_duas(self) -> None:
        self._open("duas_win", "الأدعية المختارة", views.DUAS_W, views.DUAS_H, views.draw_duas)

    def open_adhkar(self) -> None:
        if self._open("adhkar_win", "أذكار الصباح والمساء", views.ADHKAR_W, views.ADHKAR_H,
                      views.draw_adhkar, tab=int(self.adhkar_evening)):
            self.show_first_unfinished()

    def show_first_unfinished(self) -> None:
        """Continue where the user stopped instead of starting from the top."""
        dialog = self.adhkar_win
        dialog.refresh()  # measures the list
        items = EVENING_ADHKAR if dialog.tab == 1 else MORNING_ADHKAR
        counts = self.adhkar_counts_evening if dialog.tab == 1 else self.adhkar_counts_morning
        first = next((i for i, (_, _, target) in enumerate(items) if counts.get(i, 0) < target), 0)
        dialog.ui.scroll_to(dialog.ui.anchors[f"adhkar:{dialog.tab}:{first}"][0], smooth=False)
        dialog.refresh()

    def dialog_closed(self, dialog: Dialog) -> None:
        for name in ("settings_win", "occasions_win", "duas_win", "adhkar_win"):
            if getattr(self, name) is dialog:
                setattr(self, name, None)

    # ---- menu: the same one for the tray icon and a right click on the widget
    def _make_menu(self) -> None:
        self.menu = QtWidgets.QMenu()
        self.menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.menu.setFont(QtGui.QFont(engine().family("r")[0], 10))
        self._actions = {}
        for item in (
            ("stop_sound", "إيقاف الصوت"),
            ("toggle_show", ""),
            ("open_adhkar", "أذكار الصباح والمساء"),
            ("open_duas", "الأدعية المختارة"),
            ("open_occasions", "المناسبات الإسلامية"),
            ("show_dhikr", "اعرض ذكرًا أو دعاءً الآن"),
            ("open_settings", "الإعدادات"),
            None,
            ("toggle_compact", "الوضع المصغّر", "compact"),
            ("toggle_topmost", "فوق كل النوافذ", "always_on_top"),
            ("toggle_lock", "قفل المكان", "locked"),
            ("toggle_startup", STARTUP_LABEL, "startup"),
            None,
            ("ask_for_update", ""),
            ("quit", "إغلاق البرنامج"),
        ):
            if item is None:
                self.menu.addSeparator()
                continue
            action = self.menu.addAction(item[1])
            action.setCheckable(len(item) == 3)
            action.triggered.connect(lambda _checked=False, name=item[0]: getattr(self, name)())
            self._actions[item[0]] = (action, item[2] if len(item) == 3 else None)
        self.menu.aboutToShow.connect(self.sync_menu)
        self._style_menu()
        self.sync_menu()

    def sync_menu(self) -> None:
        for action, key in self._actions.values():
            if key:
                action.setChecked(is_startup_enabled() if key == "startup" else bool(self.settings[key]))
        self._actions["ask_for_update"][0].setText(
            f"تحديث إلى {self.updater.version}" if self.updater.info else "ابحث عن تحديث")
        self._actions["stop_sound"][0].setVisible(self.player.playing)
        self._actions["toggle_show"][0].setText("إخفاء الويدجت" if self.visible else "إظهار الويدجت")

    def _style_menu(self) -> None:
        th = self.theme
        text, accent = th.text & 0xFFFFFF, th.accent & 0xFFFFFF
        hover = "255,255,255,28" if th.dark else "74,50,26,30"
        self.menu.setStyleSheet(
            f"QMenu {{ background: #{th.bg2:06x}; color: #{text:06x}; border: 1px solid rgba({hover}); padding: 6px; }}"
            "QMenu::item { padding: 6px 26px 6px 26px; border-radius: 6px; }"
            f"QMenu::item:selected {{ background: rgba({hover}); }}"
            f"QMenu::item:checked {{ color: #{accent:06x}; }}"
            f"QMenu::separator {{ height: 1px; background: rgba({hover}); margin: 6px 10px; }}")

    def _tray_clicked(self, reason) -> None:
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_show()

    def quit(self) -> None:
        if self.quitting:
            return
        self.quitting = True
        self.player.stop()
        save_settings(self.settings)
        for timer in (self._tick_timer, self._dhikr_timer, self._save_timer, self._copy_timer, self._reset_timer,
                      self._next_timer, self._update_timer):
            timer.stop()
        self._notifier.setEnabled(False)
        self.listener.close()
        self.tray.hide()
        for w in (self.toast, self.settings_win, self.occasions_win, self.duas_win, self.adhkar_win, self.widget):
            if w:
                w.close()
        self.qt_app.quit()


def run_app(start_hidden: bool) -> int:
    def on_error(kind, value, trace) -> None:  # an error in one click must not close the app
        log_msg("".join(traceback.format_exception(kind, value, trace)))
        sys.__excepthook__(kind, value, trace)

    sys.excepthook = on_error
    qt_app = QtWidgets.QApplication(sys.argv[:1])
    qt_app.setApplicationName("salah-widget")
    qt_app.setDesktopFileName("salah-widget")
    qt_app.setQuitOnLastWindowClosed(False)
    app = App(qt_app, start_hidden)
    for number in (signal.SIGINT, signal.SIGTERM):  # logout and "kill" save the settings too
        signal.signal(number, lambda *_: app.quit())
    code = qt_app.exec()
    app.quit()
    return RESTART if app.restart else code
