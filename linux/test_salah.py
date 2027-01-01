"""Tests for the Linux version. Run: python3 test_salah.py (no screen needed)."""

from datetime import date, datetime, timedelta
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from prayer_times import (
    CITIES,
    calculate_prayer_times,
    format_countdown,
    format_time_12h_ar,
    get_next_prayer,
    get_upcoming_occasions,
    gregorian_to_hijri_ar,
    gregorian_to_hijri_parts,
    hijri_to_gregorian,
)


class TestPrayerTimes(unittest.TestCase):
    def test_cairo_winter_accuracy(self) -> None:
        lat, lng = CITIES["القاهرة"]
        times = calculate_prayer_times(date(2026, 12, 30), lat, lng, tz_offset_hours=2.0)

        # Verify strict chronological order
        self.assertLess(times["Fajr"], times["Sunrise"])
        self.assertLess(times["Sunrise"], times["Dhuhr"])
        self.assertLess(times["Dhuhr"], times["Asr"])
        self.assertLess(times["Asr"], times["Maghrib"])
        self.assertLess(times["Maghrib"], times["Isha"])

        # Verify exact Cairo Dec 30 Egypt Survey ranges (UTC+2)
        self.assertEqual(times["Fajr"].hour, 5)
        self.assertIn(times["Fajr"].minute, range(15, 24))
        self.assertEqual(times["Sunrise"].hour, 6)
        self.assertIn(times["Sunrise"].minute, range(47, 56))
        self.assertIn(times["Dhuhr"].hour, (11, 12))
        self.assertEqual(times["Asr"].hour, 14)
        self.assertIn(times["Asr"].minute, range(40, 52))
        self.assertEqual(times["Maghrib"].hour, 17)
        self.assertIn(times["Maghrib"].minute, range(3, 12))
        self.assertEqual(times["Isha"].hour, 18)
        self.assertIn(times["Isha"].minute, range(24, 35))

    def test_next_prayer_rollover_after_isha(self) -> None:
        lat, lng = CITIES["القاهرة"]
        late_night = datetime(2026, 12, 30, 22, 0, 0)
        _, nxt = get_next_prayer(late_night, lat, lng, tz_offset_hours=2.0)
        self.assertEqual(nxt.key, "Fajr")
        self.assertEqual(nxt.prayer_time.date(), date(2026, 12, 31))
        self.assertGreater(nxt.remaining.total_seconds(), 6 * 3600)

    def test_formatting_and_hijri(self) -> None:
        self.assertEqual(format_time_12h_ar(datetime(2026, 12, 30, 5, 19)), "05:19 ص")
        self.assertEqual(format_time_12h_ar(datetime(2026, 12, 30, 12, 0)), "12:00 م")
        self.assertEqual(format_time_12h_ar(datetime(2026, 12, 30, 18, 30)), "06:30 م")
        self.assertEqual(format_countdown(timedelta(hours=1, minutes=5, seconds=9)), "01:05:09")
        hijri = gregorian_to_hijri_ar(date(2026, 12, 30))
        self.assertIn("هـ", hijri)

    def test_hijri_roundtrip_and_occasions(self) -> None:
        today = date(2026, 12, 30)
        hy, hm, hd = gregorian_to_hijri_parts(today)
        self.assertEqual(hijri_to_gregorian(hy, hm, hd), today)

        occasions = get_upcoming_occasions(today)
        self.assertEqual(len(occasions), 8)
        # Verify sorted ascending by days_remaining and all >= 0
        days = [o.days_remaining for o in occasions]
        self.assertEqual(days, sorted(days))
        self.assertGreaterEqual(days[0], 0)
        names = {o.name for o in occasions}
        self.assertIn("بداية شهر رمضان المبارك", names)
        self.assertIn("عيد الفطر المبارك", names)
        self.assertIn("عيد الأضحى المبارك", names)


class TestAppHelpers(unittest.TestCase):
    def test_settings_roundtrip_and_damage(self) -> None:
        from salah_ui.core import DEFAULT_SETTINGS, load_settings, save_settings

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "new-folder", "settings.json")
            save_settings({"city": "الإسكندرية", "minute_offset": 1}, path)
            self.assertEqual((load_settings(path)["city"], load_settings(path)["minute_offset"]), ("الإسكندرية", 1))
            save_settings({"glass": "x", "minute_offset": 99, "lat": None, "city": "المنيا"}, path)
            cfg = load_settings(path)
            self.assertEqual((cfg["glass"], cfg["minute_offset"]), (DEFAULT_SETTINGS["glass"], 15))
            self.assertEqual((cfg["lat"], cfg["lng"]), CITIES["المنيا"])
            with open(path, "w", encoding="utf-8") as f:
                f.write("{broken")
            self.assertEqual(load_settings(path)["city"], "القاهرة")

    def test_autostart_entry(self) -> None:
        from salah_ui.core import APP_SCRIPT, ICON_SVG_PATH, is_startup_enabled, set_startup_enabled

        self.assertTrue(os.path.isfile(APP_SCRIPT) and os.path.isfile(ICON_SVG_PATH))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "autostart", "salah-widget.desktop")
            self.assertFalse(is_startup_enabled(path))
            self.assertTrue(set_startup_enabled(True, path) and is_startup_enabled(path))
            with open(path, encoding="utf-8") as f:
                text = f.read()
            self.assertTrue(text.startswith("[Desktop Entry]\n"))
            self.assertIn(f'"{APP_SCRIPT}"', text)
            self.assertTrue(set_startup_enabled(False, path))
            self.assertFalse(is_startup_enabled(path))

    def test_chime_is_a_wav_file(self) -> None:
        import io
        import wave

        from salah_ui.core import build_chime

        with wave.open(io.BytesIO(build_chime())) as w:
            self.assertGreater(w.getnframes() / w.getframerate(), 1.5)

    def test_package_is_complete(self) -> None:
        for name in ("salah_linux.py", "install.sh", "uninstall.sh"):
            with open(os.path.join(HERE, name), "rb") as f:
                raw = f.read()
            self.assertTrue(raw.startswith(b"#!/usr/bin/env "), f"{name} is empty or has no shebang")
            self.assertNotIn(b"\r", raw, f"{name} must use Unix line endings")
            self.assertTrue(os.access(os.path.join(HERE, name), os.X_OK), f"{name} is not executable")
        for name in ("install.sh", "uninstall.sh"):
            subprocess.run(["bash", "-n", os.path.join(HERE, name)], check=True)

    def test_shared_files_match_the_windows_version(self) -> None:
        windows = os.path.join(os.path.dirname(HERE), "windows")
        if not os.path.isdir(windows):
            self.skipTest("only in the repository")
        for name in ("prayer_times.py", "updates.py", "test_updates.py", "adhan.py", "test_adhan.py", "feedback.py", "test_feedback.py", "test_habits.py", "test_track.py", "salah_ui/extras.py", "salah_ui/habits.py", "salah_ui/track.py", "salah_ui/views.py", "salah_ui/ui.py", "salah_ui/icons.py", "salah_ui/theme.py"):
            with open(os.path.join(HERE, name), "rb") as a, open(os.path.join(windows, name), "rb") as b:
                self.assertEqual(a.read(), b.read(), f"copy {name} to the other version too")


class TestInterface(unittest.TestCase):
    def test_arabic_day_phrases(self) -> None:
        from salah_ui.views import days_phrase, occasion_phrase

        self.assertEqual([days_phrase(n) for n in (1, 2, 7, 40, 100, 137)],
                         ["يوم واحد", "يومان", "7 أيام", "40 يومًا", "100 يوم", "137 يومًا"])
        self.assertEqual(occasion_phrase(0, "عيد الفطر"), "اليوم عيد الفطر")

    def test_bundled_fonts_draw_real_pixels(self) -> None:
        from salah_ui.gfx import FONTS, Canvas

        for weight in FONTS:
            canvas = Canvas(200, 60)
            canvas.text("العصر", 190, 40, 28, 0xFFFFFFFF, weight)
            self.assertGreater(sum(1 for b in canvas.pixels()[3::4] if b > 128), 100, weight)
            self.assertGreater(canvas.measure("العصر", 28, weight), 30)
            canvas.close()

    def test_every_dhikr_fits_its_card(self) -> None:
        from salah_ui.core import AZKAR_LIST
        from salah_ui.gfx import Canvas
        from salah_ui.views import TOAST_W, toast_layout

        canvas = Canvas(1, 1)
        for _, body in AZKAR_LIST:
            lines, size, _, _ = toast_layout(canvas, "dhikr", body)
            self.assertEqual(" ".join(lines), body)
            self.assertTrue(all(canvas.measure(line, size, "n") <= TOAST_W - 40 for line in lines))

    def test_every_dua_fits_toast_and_duas_window(self) -> None:
        from types import SimpleNamespace
        from salah_ui.core import ALL_DUAS, DUAS_CATEGORIES
        from salah_ui.gfx import Canvas
        from salah_ui.theme import get_theme
        from salah_ui.ui import UI
        from salah_ui.views import DUAS_H, DUAS_W, TOAST_W, draw_duas, toast_layout

        canvas = Canvas(DUAS_W, DUAS_H)
        self.assertGreaterEqual(len(ALL_DUAS), 20)
        for _, body in ALL_DUAS:
            lines, size, _, _ = toast_layout(canvas, "dhikr", body)
            self.assertEqual(" ".join(lines), body)
            self.assertTrue(all(canvas.measure(line, size, "n") <= TOAST_W - 40 for line in lines))

        noop = lambda *a, **kw: None
        act = SimpleNamespace(close=noop, set_tab=noop, copy_dua=noop, show_dua=noop)
        ui = UI()
        for tab_idx in range(len(DUAS_CATEGORIES)):
            model = SimpleNamespace(
                theme=get_theme("royal"), glass=0.9, tab=tab_idx,
                copied_dua="", my_duas=[], dua_armed=-1, act=act,
            )
            draw_duas(canvas, ui, model)
            self.assertGreater(sum(1 for b in canvas.pixels()[3::4] if b > 128), 1000)
        canvas.close()

    def test_morning_and_evening_adhkar_pages_render(self) -> None:
        from types import SimpleNamespace
        from salah_ui.core import EVENING_ADHKAR, MORNING_ADHKAR
        from salah_ui.gfx import Canvas
        from salah_ui.theme import get_theme
        from salah_ui.ui import UI
        from salah_ui.views import ADHKAR_H, ADHKAR_PER_PAGE, ADHKAR_W, draw_adhkar

        self.assertEqual(len(MORNING_ADHKAR), 12)
        self.assertEqual(len(EVENING_ADHKAR), 12)

        canvas = Canvas(ADHKAR_W, ADHKAR_H)
        noop = lambda *a, **kw: None
        act = SimpleNamespace(
            close=noop, set_tab=noop, tap_adhkar=noop,
            step_adhkar_page=noop, reset_adhkar=noop,
        )
        ui = UI()
        pages = (len(MORNING_ADHKAR) + ADHKAR_PER_PAGE - 1) // ADHKAR_PER_PAGE
        for tab_idx in (0, 1):
            for pg in range(pages):
                model = SimpleNamespace(
                    theme=get_theme("royal"), glass=0.9, tab=tab_idx,
                    adhkar_page=pg, adhkar_counts_morning={0: 1},
                    adhkar_counts_evening={1: 1}, after_counts={}, act=act,
                )
                draw_adhkar(canvas, ui, model)
                self.assertGreater(sum(1 for b in canvas.pixels()[3::4] if b > 128), 1000)
        canvas.close()


class TestAdhkarAndDuas(unittest.TestCase):
    @staticmethod
    def _model(**extra):
        from types import SimpleNamespace

        from salah_ui.theme import get_theme

        noop = lambda *a, **kw: None
        act = SimpleNamespace(**{n: noop for n in (
            "close", "set_tab", "copy_dua", "show_dua", "tap_adhkar", "step_adhkar_page", "reset_adhkar",
            "add_dua", "edit_dua", "delete_dua")})
        model = SimpleNamespace(theme=get_theme("sand"), glass=0.8, tab=0, copied_dua="", act=act,
                                adhkar_counts_morning={}, adhkar_counts_evening={}, reset_armed=False, after_counts={},
                                after_name="الظهر", my_duas=["دعاء كتبته بنفسي " * 12] * 5, dua_armed=-1)
        model.__dict__.update(extra)
        return model

    def test_long_dua_is_complete(self) -> None:
        from salah_ui.core import DUAS_CATEGORIES

        self.assertEqual([c[0] for c in DUAS_CATEGORIES], ["الحزن", "فك الكرب", "الامتحان", "الرزق", "جوامع"])
        plain = "".join(ch for ch in DUAS_CATEGORIES[0][2][0][0] if ch.isalpha() or ch == " ")
        self.assertTrue(plain.startswith("اللهم إني عبدك ابن عبدك ابن أمتك ناصيتي بيدك"))
        self.assertTrue(plain.endswith("أن تجعل القرآن ربيع قلبي ونور صدري وجلاء حزني وذهاب همي"))

    def test_every_text_keeps_its_words_and_fits_its_card(self) -> None:
        from salah_ui import views
        from salah_ui.core import ALL_DUAS, AFTER_ADHKAR, EVENING_ADHKAR, MORNING_ADHKAR
        from salah_ui.gfx import Canvas

        canvas = Canvas(1, 1)
        width = views.DUAS_W - 40 - 48
        for body in [b for _, b in ALL_DUAS] + [b for _, b, _ in MORNING_ADHKAR + EVENING_ADHKAR + AFTER_ADHKAR]:
            lines = views.reading_lines(canvas, body, width)
            self.assertEqual(" ".join(lines), body)
            self.assertTrue(all(canvas.measure(line, views.TEXT_SIZE, "n") <= width for line in lines))

    def test_scrolling_reaches_every_card(self) -> None:
        from salah_ui import views
        from salah_ui.core import DUAS_CATEGORIES
        from salah_ui.gfx import Canvas
        from salah_ui.ui import UI

        canvas = Canvas(views.DUAS_W, views.DUAS_H)
        for draw, tabs in ((views.draw_duas, len(DUAS_CATEGORIES) + 1), (views.draw_adhkar, 3)):
            for tab in range(tabs):
                ui, model = UI(), self._model(tab=tab)
                draw(canvas, ui, model)
                for rid in list(ui.anchors):
                    ui.reveal(rid)
                    ui.scroll = ui.scroll_target
                    draw(canvas, ui, model)
                    region = ui.get(rid)
                    self.assertAlmostEqual(region.h, min(ui.anchors[rid][1], ui.scroll_page), delta=0.6, msg=rid)

    def test_progress_is_saved_for_one_day_only(self) -> None:
        from salah_ui.core import dump_adhkar_progress, load_adhkar_progress

        raw = dump_adhkar_progress("2026-12-30", {0: 1, 11: 37}, {2: 1})
        self.assertEqual(load_adhkar_progress(raw, "2026-12-30"), ({0: 1, 11: 37}, {2: 1}))
        self.assertEqual(load_adhkar_progress(raw, "2026-12-31"), ({}, {}))
        damaged = {"day": "d", "morning": {"0": 999, "x": 1, "50": 1, "3": -2}, "evening": [1]}
        self.assertEqual(load_adhkar_progress(damaged, "d"), ({0: 1}, {}))
        self.assertEqual(load_adhkar_progress(None, "d"), ({}, {}))

    def test_the_adhkar_day_starts_at_fajr(self) -> None:
        from salah_ui.core import adhkar_day, is_evening_period

        fajr, asr = datetime(2026, 12, 31, 5, 17), datetime(2026, 12, 31, 14, 53)
        for hour, evening, day in ((0, True, "2026-12-30"), (6, False, "2026-12-31"), (16, True, "2026-12-31")):
            now = datetime(2026, 12, 31, hour, 30)
            self.assertEqual((is_evening_period(now, fajr, asr), adhkar_day(now, fajr)), (evening, day))

    def test_reminders_mix_without_repeats(self) -> None:
        from salah_ui.core import ALL_DUAS, AZKAR_LIST, reading_seconds, reminder_pool

        for include in (True, False):
            bodies = [body for _, body, _ in reminder_pool(include)]
            self.assertEqual(len(bodies), len(set(bodies)))
            self.assertTrue({b for _, b in AZKAR_LIST} <= set(bodies))
            self.assertEqual({b for _, b in ALL_DUAS} <= set(bodies), include)
        self.assertGreater(reading_seconds(ALL_DUAS[0][1]), 20)
        self.assertEqual(reading_seconds("سبحان الله"), 9.0)

    def test_tapping_counts_finishes_and_moves_on(self) -> None:
        from types import SimpleNamespace
        from unittest import mock

        from salah_ui.app import App
        from salah_ui.core import EVENING_ADHKAR

        app = SimpleNamespace(adhkar_counts_morning={}, adhkar_counts_evening={}, adhkar_win=None, _tap_pause=0.0,
                              disarm_reset=mock.Mock(), _adhkar_changed=mock.Mock(), start_timer=mock.Mock(),
                              after_counts={})
        app.adhkar_list = lambda tab: App.adhkar_list(app, tab)
        app.adhkar_done = lambda evening: App.adhkar_done(app, evening)
        for _ in range(5):  # the card needs three taps, the rest must not count
            App.tap_adhkar(app, True, 4)
        self.assertEqual(app.adhkar_counts_evening, {4: 3})
        app.start_timer.assert_called_once_with("next", 550)
        App.tap_adhkar(app, True, 5)  # too soon after the finished card
        self.assertNotIn(5, app.adhkar_counts_evening)
        app.adhkar_counts_evening = {i: t for i, (_, _, t) in enumerate(EVENING_ADHKAR)}
        self.assertEqual((app.adhkar_done(True), app.adhkar_done(False)), (12, 0))


class TestAlerts(unittest.TestCase):
    def test_reminder_and_adhan_fire_once_at_the_right_time(self) -> None:
        from types import SimpleNamespace

        from salah_ui.app import App

        lat, lng = CITIES["المنيا"]
        today = calculate_prayer_times(date(2026, 12, 30), lat, lng, tz_offset_hours=2.0)
        fired: list[tuple[datetime, str]] = []
        app = SimpleNamespace(today=today, notified=set(), settings={"alert_adhan": True, "alert_pre_10m": True}, ramadan_day=0)
        app.prayer_toast = lambda title, body, key, kind: fired.append((app.now, key))
        app.now = datetime(2026, 12, 30)
        while app.now.day == 30:  # a whole day at the slowest tick the app uses
            App.check_alerts(app)
            app.now += timedelta(seconds=4)

        self.assertEqual(len(fired), 10)
        for i, key in enumerate(("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")):
            (reminder, k1), (adhan, k2) = fired[2 * i:2 * i + 2]
            self.assertEqual((k1, k2), (key, key))
            self.assertLessEqual(abs((today[key] - reminder).total_seconds() - 600), 6)
            self.assertTrue(0 <= (adhan - today[key]).total_seconds() <= 4)


def setUpModule() -> None:
    global _qt  # fonts need a running QApplication
    from salah_ui.qt import QtWidgets

    _qt = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestInstallUpdate(unittest.TestCase):
    """The two ways an update is installed, with a real .deb when dpkg-deb is there."""

    @classmethod
    def setUpClass(cls) -> None:
        script = os.path.join(HERE, "packaging", "build_deb.sh")
        if not os.path.exists(script) or not shutil.which("dpkg-deb"):
            raise unittest.SkipTest("needs the repository and dpkg-deb")
        subprocess.run([script], check=True, stdout=subprocess.DEVNULL)
        cls.deb = os.path.join(HERE, "dist", "SalahWidget-Linux.deb")

    def test_files_are_swapped_in_the_users_folder(self) -> None:
        from salah_ui.core import install_update

        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(tmp, "salah_ui"))
            for name in ("salah_linux.py", "updates.py", "salah_ui/app.py", "uninstall.sh"):
                with open(os.path.join(tmp, name), "w") as f:
                    f.write("old")
            self.assertEqual(install_update(self.deb, tmp), "installed")
            for name in ("salah_linux.py", "updates.py", "salah_ui/app.py", "salah_ui/fonts/Cairo-Bold.ttf"):
                with open(os.path.join(tmp, name), "rb") as new, open(os.path.join(HERE, name), "rb") as here:
                    self.assertEqual(new.read(), here.read(), name)
            self.assertTrue(os.path.exists(os.path.join(tmp, "uninstall.sh")))
            self.assertFalse([n for _, _, names in os.walk(tmp) for n in names if n.endswith(".new")])

    def test_a_broken_package_changes_nothing(self) -> None:
        from salah_ui.core import install_update

        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "bad.deb")
            with open(self.deb, "rb") as f, open(bad, "wb") as out:
                out.write(f.read()[:9000])
            with self.assertRaises(Exception):
                install_update(bad, tmp)
            self.assertEqual(os.listdir(tmp), ["bad.deb"])


class TestPlayer(unittest.TestCase):
    """The real player with stand-ins for the system's programs."""

    def run_player(self, scripts: dict[str, str], action=None):
        import threading
        import time
        from unittest import mock

        from salah_ui.core import Player

        with tempfile.TemporaryDirectory() as tmp:
            for name, body in scripts.items():
                with open(os.path.join(tmp, name), "w") as f:
                    f.write(f'#!/bin/sh\necho {name} "$@" >> {tmp}/log\n{body}\n')
                os.chmod(os.path.join(tmp, name), 0o755)
            ended, start = threading.Event(), time.monotonic()
            with mock.patch.dict(os.environ, PATH=tmp + ":/usr/bin:/bin"), \
                    mock.patch("shutil.which", lambda n: os.path.join(tmp, n) if n in scripts else None):
                player = Player(ended.set)
                player.play(["/x/a.mp3", "/x/b.mp3"], 0.5)
                if action:
                    time.sleep(0.4)
                    action(player)
                self.assertTrue(ended.wait(5))
            self.assertFalse(player.playing)
            with open(os.path.join(tmp, "log")) as f:
                return f.read().splitlines(), time.monotonic() - start

    def test_a_player_that_refuses_the_file_is_followed_by_the_next(self) -> None:
        log, _ = self.run_player({"paplay": "exit 1", "mpg123": "exit 0"})
        self.assertEqual([line.split()[0] for line in log], ["paplay", "mpg123"] * 2)
        self.assertIn("--volume=32768", log[0])

    def test_stop_is_immediate_and_final(self) -> None:
        log, seconds = self.run_player({"paplay": "exec /bin/sleep 30", "mpv": "exit 0"}, lambda p: p.stop())
        self.assertEqual(len(log), 1)
        self.assertLess(seconds, 2)


class TestWholeApp(unittest.TestCase):
    """Opens the real app on an empty profile and presses everything that can be pressed."""

    def setUp(self) -> None:
        from unittest import mock

        from salah_ui import app as app_module, single

        self.errors: list[str] = []
        self.tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self.tmp.name, "settings.json")
        load, save = app_module.load_settings, app_module.save_settings
        self.saved = lambda: load(path)
        self.played: list[list[str]] = []
        case = self

        class SilentPlayer:
            """Remembers what it should play and never ends by itself."""
            playing = False

            def __init__(self, post, log) -> None: ...

            def play(self, paths, volume) -> None:
                self.playing = True
                case.played.append([os.path.basename(p) for p in paths])

            def stop(self) -> None:
                self.playing = False

        self.patches = [
            mock.patch.object(app_module, "Player", SilentPlayer),
            mock.patch.object(app_module, "ADHAN_DIR", os.path.join(self.tmp.name, "adhan")),
            mock.patch.object(app_module.App, "ask_for_sound_file", lambda _app: ""),
            mock.patch.object(app_module, "load_settings", lambda: load(path)),
            mock.patch.object(app_module, "save_settings", lambda s: save(s, path)),
            mock.patch.object(app_module, "SETTINGS_PATH", path),
            mock.patch.object(app_module, "app_command", lambda: ["false"]),  # helpers: as if offline
            mock.patch.object(app_module, "set_startup_enabled"),
            mock.patch.object(app_module, "play_gentle_chime"),
            mock.patch.object(app_module.App, "open_site", staticmethod(lambda: None)),
            mock.patch.object(single, "SOCKET_PATH", os.path.join(self.tmp.name, "s.sock")),
            mock.patch.object(sys, "excepthook", lambda *error: self.errors.append("".join(traceback.format_exception(*error)))),
        ]
        for p in self.patches:
            p.start()
        self.app = app_module.App(_qt)
        self.wait()
        self.assertEqual(self.app.toast_kind, "notice")  # the invitation to choose a muezzin
        self.app.toast.close()
        self.wait()

    def tearDown(self) -> None:
        self.app.quit()
        self.wait()
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()
        self.assertEqual(self.errors, [])

    def wait(self, seconds: float = 0.05) -> None:
        import time

        end = time.monotonic() + seconds
        while time.monotonic() < end:
            _qt.processEvents()

    def press(self, window, rid: str) -> None:
        from salah_ui.qt import QtCore, QtGui

        window.ui.reveal(rid)
        window.ui.scroll = window.ui.scroll_target
        window.refresh()
        r = window.ui.get(rid)
        self.assertIsNotNone(r, rid)
        at = QtCore.QPointF((r.x + r.w / 2) * getattr(window, "fit", 1.0), (r.y + r.h / 2) * getattr(window, "fit", 1.0))
        kinds, left = QtCore.QEvent.Type, QtCore.Qt.MouseButton.LeftButton
        for kind, held in ((kinds.MouseButtonPress, left), (kinds.MouseButtonRelease, QtCore.Qt.MouseButton.NoButton)):
            _qt.sendEvent(window, QtGui.QMouseEvent(kind, at, window.mapToGlobal(at), left, held,
                                                    QtCore.Qt.KeyboardModifier.NoModifier))
        self.wait()

    def test_every_button_of_every_window(self) -> None:
        a = self.app
        a.open_url = lambda url: None
        self.addCleanup(lambda: a.__dict__.pop("open_url", None))
        for opener, name, tabs in (("settings", "settings_win", 4), ("occasions", "occasions_win", 1),
                                   ("duas", "duas_win", 5), ("adhkar", "adhkar_win", 2), ("khatma", "track_win", 2), ("feedback", "feedback_win", 1)):
            if opener == "feedback":
                a.open_feedback()
            else:
                self.press(a.widget, opener)
            window = getattr(a, name)
            self.assertIsNotNone(window, name)
            for tab in range(tabs):
                a.dialog_model(window).act.set_tab(tab) if tabs > 1 else None
                window.refresh()
                for rid in [r.id for r in window.ui.regions if r.enabled and r.click]:
                    if rid != "close" and window.ui.get(rid):
                        self.press(window, rid)
                        window.tab = tab
                        window.refresh()
            window.destroy_window()
            if a.settings["compact"]:  # pressed in the settings; the next window opens from the full widget
                a.toggle_compact()
            self.wait(0.5)
            self.assertIsNone(getattr(a, name))
        self.assertTrue(self.saved()["theme"])

    def test_marks_and_khatma(self) -> None:
        a = self.app
        a.settings.update(prayed={}, khatma={}, khatma_on=True, track_on=True, compact=False)
        a.open_track()
        window = a.track_win
        yesterday = a.now.date() - timedelta(days=1)
        window.ui.get("mark:1:Isha").click()
        self.assertEqual(a.settings["prayed"], {yesterday.isoformat(): "4"})
        a.open_khatma()
        self.assertIs(a.track_win, window)
        window.ui.get("khatma_days:0").click()
        window.ui.get("khatma_start").click()
        a.widget.refresh()
        a.widget.ui.get("khatma_done").click()
        self.assertEqual(a.settings["khatma"]["page"], 87)
        window.ui.get("page").click()
        a.input_win.edit.setPlainText("٩٠")
        a.input_win.save()
        self.assertEqual(a.settings["khatma"]["page"], 90)
        a.toggle("khatma_on")
        self.wait(0.6)
        self.assertIsNone(a.widget.ui.get("khatma"))
        a.toggle("khatma_on")
        self.wait(0.6)
        window.ui.get("khatma_end").click()
        a.disarm_khatma()
        self.assertTrue(a.settings["khatma"])
        window.destroy_window()
        self.assertIsNone(a.track_win)
        a.settings.update(prayed={}, khatma={})

    def test_own_duas_counter_and_after_prayer(self) -> None:
        from salah_ui import views

        a = self.app
        a.settings.update(my_duas=[], tasbih_on=True, compact=False)
        a.add_dua()
        a.input_win.edit.setPlainText("اللهم بارك لنا في وقتنا")
        a.input_win.save()
        self.assertEqual(a.settings["my_duas"], ["اللهم بارك لنا في وقتنا"])
        self.assertIsNone(a.input_win)
        self.assertEqual(a.duas_win.tab, 5)
        a.edit_dua(0)
        self.assertEqual(a.input_win.edit.toPlainText(), "اللهم بارك لنا في وقتنا")
        a.input_win.close()  # nothing changes
        self.assertEqual(len(a.settings["my_duas"]), 1)
        a.duas_win.ui.get("delete:0").click()
        a.disarm_dua()  # three seconds passed
        a.duas_win.ui.get("delete:0").click()
        a.duas_win.ui.get("delete:0").click()
        self.assertEqual(a.settings["my_duas"], [])
        a.duas_win.destroy_window()

        a.widget.refresh()
        a.tasbih = 0
        for _ in range(3):
            a.widget.ui.get("tasbih").click()
        a.widget.refresh()
        self.assertEqual(a.settings["tasbih"]["count"], 3)
        a.toggle("tasbih_on")
        self.wait(0.6)
        self.assertAlmostEqual(a.widget.height(), (views.WIDGET_H + views.KHATMA_H) * a.widget.fit, delta=1)
        self.assertIsNone(a.widget.ui.get("tasbih"))
        a.toggle("tasbih_on")
        self.wait(0.6)
        self.assertIsNotNone(a.widget.ui.get("tasbih"))

        a.open_after_prayer()
        self.assertEqual(a.adhkar_win.tab, 2)
        a.adhkar_win.destroy_window()
        before = a.date_line
        a.put("hijri_shift", 1)
        self.assertNotEqual(a.date_line, before)
        a.put("hijri_shift", 0)
        a.open_extras()
        self.assertEqual(a.settings_win.tab, views.EXTRAS_TAB)
        a.settings_win.destroy_window()

    def test_full_screen_means_no_sound(self) -> None:
        from unittest import mock

        a = self.app
        with mock.patch.object(a.player, "play") as play, mock.patch("salah_ui.app.play_gentle_chime") as chime:
            for busy in (True, False):
                with mock.patch("salah_ui.app.screen_is_busy", return_value=busy):
                    a.prayer_toast("t", "b", "Asr", "adhan")
                self.assertEqual(bool(play.called or chime.called), not busy)
        a.toast and a.toast.close()

    def test_widget_grows_and_shrinks(self) -> None:
        from salah_ui import views
        from salah_ui.qt import QtCore, QtGui

        a = self.app
        a.settings["compact"] or a.toggle_compact()  # small enough for the screen of any test machine
        self.wait(0.4)
        right = a.widget.geometry().right()
        for size in (1.6, 0.7, 1.2):
            a.set_size(size)
            self.wait()
            self.assertAlmostEqual(a.widget.width(), views.WIDGET_W * size, delta=1)
            self.assertAlmostEqual(a.widget.height(), views.COMPACT_H * size, delta=1)
            self.assertAlmostEqual(a.widget.geometry().right(), right, delta=1)  # it sat at the right edge
            self.assertAlmostEqual(a.widget.canvas.pw, a.widget.width() * a.widget.devicePixelRatioF(), delta=2)
            a.tick()
        self.press(a.widget, "settings")  # the buttons are where they are drawn
        self.assertIsNotNone(a.settings_win)
        a.settings_win.destroy_window()
        middle = QtCore.QPointF(20, 20)
        for delta, size in ((120, 1.25), (-120, 1.2)):
            _qt.sendEvent(a.widget, QtGui.QWheelEvent(
                middle, a.widget.mapToGlobal(middle), QtCore.QPoint(), QtCore.QPoint(0, delta),
                QtCore.Qt.MouseButton.NoButton, QtCore.Qt.KeyboardModifier.ControlModifier,
                QtCore.Qt.ScrollPhase.NoScrollPhase, False))
            self.assertEqual(a.settings["widget_size"], size)
        a.toggle_compact()
        self.wait(0.4)
        self.assertAlmostEqual(a.widget.height(), views.widget_height(a.settings) * a.widget.fit, delta=1)
        a.quit()
        self.assertEqual(self.saved()["widget_size"], 1.2)

    def test_compact_hide_and_show(self) -> None:
        a = self.app
        compact = a.settings["compact"]
        self.press(a.widget, "compact")
        self.wait(0.4)
        self.assertEqual(a.settings["compact"], not compact)
        a.toggle_show()
        self.wait(0.3)
        self.assertFalse(a.widget.isVisible())
        a.on_command("show")
        self.wait(0.3)
        self.assertTrue(a.widget.isVisible())

    def test_widget_closed_by_the_window_manager_comes_back(self) -> None:
        a = self.app
        a.widget.close()
        self.wait(0.1)
        self.assertEqual((a.widget, a.visible), (None, False))
        a.tick()
        a.on_command("show")
        self.wait(0.3)
        self.assertTrue(a.widget.isVisible())

    def test_widget_layer_on_each_desktop(self) -> None:
        from unittest import mock

        from salah_ui.app import Window, widget_layer

        for desktop, layer in (("ubuntu:GNOME", Window.Widget), ("GNOME", Window.Widget),
                               ("KDE", Window.WindowStaysOnBottomHint), ("X-Cinnamon", Window.WindowStaysOnBottomHint),
                               ("XFCE", Window.WindowStaysOnBottomHint)):
            with mock.patch.dict(os.environ, XDG_CURRENT_DESKTOP=desktop):
                self.assertEqual(widget_layer(False), layer, desktop)
                self.assertEqual(widget_layer(True), Window.WindowStaysOnTopHint)
                self.app.open_duas()
                self.wait()
                parent = self.app.duas_win.windowHandle().transientParent()
                self.assertEqual(parent is not None, "GNOME" in desktop, desktop)
                self.app.duas_win.destroy_window()
                self.wait()

    def test_adhkar_progress_survives_a_restart(self) -> None:
        a = self.app
        a.tap_adhkar(True, 0)
        a.quit()
        self.assertEqual(self.saved()["adhkar_progress"]["evening"], {"0": 1})

    def test_update_button_and_card(self) -> None:
        a = self.app
        self.assertIsNone(a.widget.ui.get("update"))
        a.updater.info = {"version": "9.1", "url": "", "sha256": "", "size": 1}
        a.update_changed()
        self.assertTrue(a.widget.ui.get("update").enabled)
        self.assertEqual((a.toast_kind, self.saved()["update_seen"]), ("notice", "9.1"))
        a.toast.close()
        self.wait()
        a.update_changed()  # told once, the button stays
        self.assertIsNone(a.toast)
        a.updater.state, a.updater.percent = "downloading", 40
        a.update_changed()
        self.assertFalse(a.widget.ui.get("update").enabled)
        a.updater.state = "idle"

    def test_adhan_from_choice_to_stop(self) -> None:
        from datetime import datetime as moment

        a = self.app
        a.settings["alert_sound"] = True
        a.open_sound_settings()
        self.press(a.settings_win, "voices:1")       # the muezzins from other countries
        self.press(a.settings_win, "voice:nafees")   # not here yet and the helper fails, as if offline
        self.wait(0.4)
        self.assertEqual((a.library.failed, a.library.busy, self.played), ("nafees", "", []))
        os.makedirs(a.library.folder)
        open(a.library.path("nafees"), "wb").close()
        a.library.arrived = "nafees"
        a.sound_changed()                            # it arrived: played once so the user hears it
        self.assertEqual(self.played.pop(), ["nafees.mp3"])
        self.press(a.settings_win, "stop_sound")
        self.assertFalse(a.player.playing)
        self.press(a.settings_win, "voice:nafees")   # already here: played at once
        self.assertEqual(self.played.pop(), ["nafees.mp3"])

        def alert(key: str, seconds: int) -> list:
            a.stop_sound()
            a.now = a.today[key] - timedelta(seconds=seconds)
            a.check_alerts()
            self.wait()
            return self.played.pop() if self.played else []

        self.assertEqual(alert("Maghrib", 600), ["pre_Maghrib.ogg"])
        self.assertEqual(a.toast_kind, "prayer")
        self.assertEqual(alert("Maghrib", 0), ["now_Maghrib.ogg", "nafees.mp3"])
        self.assertEqual(a.toast_kind, "adhan")
        a.show_dhikr(automatic=True)                 # must not cover the stop button
        self.assertEqual(a.toast_kind, "adhan")
        self.assertTrue(a._actions["stop_sound"][0].isVisible())
        a.toast.mouseReleaseEvent(None)              # a click on the card
        self.wait(0.6)
        self.assertEqual((a.player.playing, a.toast), (False, None))
        self.assertFalse(a._actions["stop_sound"][0].isVisible())
        self.assertEqual(alert("Fajr", 0), [])       # silent until the user allows it
        a.toggle("adhan_fajr")
        self.assertEqual(alert("Fajr", 600), ["pre_Fajr.ogg"])
        a.toggle("voice_alerts")
        self.assertEqual(alert("Isha", 600), [])
        self.assertEqual(alert("Isha", 0), ["nafees.mp3"])
        a.choose_voice("")
        self.assertEqual(alert("Asr", 0), [])

    def test_offline_check_is_quiet_unless_asked(self) -> None:
        a = self.app
        for asked in (False, True):
            a.ask_for_update() if asked else a.check_update()
            self.wait(0.6)
            self.assertFalse(a.updater.online)
            self.assertEqual(a.toast is not None, asked)


if __name__ == "__main__":
    unittest.main()
