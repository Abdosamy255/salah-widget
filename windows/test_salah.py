"""Unit tests for Salah Desktop Widget prayer calculations and app helpers."""

from datetime import date, datetime, timedelta
import importlib.util
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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
    def test_import_icon_and_settings(self) -> None:
        app_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "salah_widget_app.pyw")
        spec = importlib.util.spec_from_file_location("salah_widget_app", app_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            ico = os.path.join(tmp, "tray.ico")
            mod.ensure_tray_icon(ico)
            self.assertTrue(os.path.exists(ico))

            cfg_p = os.path.join(tmp, "settings.json")
            mod.save_settings({"city": "الإسكندرية", "minute_offset": 1}, cfg_p)
            loaded = mod.load_settings(cfg_p)
            self.assertEqual(loaded["city"], "الإسكندرية")
            self.assertEqual(loaded["minute_offset"], 1)

    def test_damaged_settings_fall_back(self) -> None:
        from salah_ui.core import load_settings, save_settings

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "settings.json")
            save_settings({"glass": "x", "minute_offset": 99, "lat": None, "city": "المنيا"}, path)
            cfg = load_settings(path)
            self.assertEqual(cfg["glass"], 0.78)
            self.assertEqual(cfg["minute_offset"], 15)
            self.assertEqual((cfg["lat"], cfg["lng"]), CITIES["المنيا"])
            with open(path, "w", encoding="utf-8") as f:
                f.write("{broken")
            self.assertEqual(load_settings(path)["city"], "القاهرة")


    def test_update_waits_for_a_scanner(self) -> None:
        import threading
        import time
        from unittest import mock

        from salah_ui import core

        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "a.exe")
            for path, text in ((exe, "old"), (exe + ".new", "new")):
                with open(path, "w") as f:
                    f.write(text)
            held = open(exe + ".new")  # Windows refuses to move a file that is open
            threading.Timer(1.0, held.close).start()
            with mock.patch.multiple(core, NEW_EXE=exe + ".new", OLD_EXE=exe + ".old"), \
                    mock.patch.object(core.sys, "executable", exe), \
                    mock.patch.object(core.subprocess, "Popen") as start:
                before = time.monotonic()
                core.replace_running_exe()
            self.assertGreater(time.monotonic() - before, 0.8)
            start.assert_called_once()
            with open(exe) as new, open(exe + ".old") as old:
                self.assertEqual((new.read(), old.read()), ("new", "old"))

    def test_startup_entry_follows_a_moved_program(self) -> None:
        import winreg

        from unittest import mock

        from salah_ui import core

        with mock.patch.object(core, "APP_REG_NAME", "SalahWidgetSelfTest"), tempfile.TemporaryDirectory() as tmp:
            def registered() -> str:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, core.RUN_REG_PATH) as key:
                    return winreg.QueryValueEx(key, "SalahWidgetSelfTest")[0]

            exe = os.path.join(tmp, "SalahWidget.exe")
            open(exe, "w").close()
            try:
                core.repair_startup()  # nothing registered: stays that way
                self.assertFalse(core.is_startup_enabled())
                with mock.patch.object(core, "app_command", lambda: [exe]):
                    self.assertTrue(core.set_startup_enabled(True))
                core.repair_startup()  # still there: left alone
                self.assertEqual(registered(), f'"{exe}"')
                os.remove(exe)
                core.repair_startup()
                self.assertEqual(registered(), " ".join(f'"{part}"' for part in core.app_command()))
            finally:
                core.set_startup_enabled(False)
            self.assertFalse(core.is_startup_enabled())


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

        from salah_ui import app as app_module
        from salah_ui.core import EVENING_ADHKAR

        app = SimpleNamespace(adhkar_counts_morning={}, adhkar_counts_evening={}, adhkar_win=None, _tap_pause=0.0,
                              after_counts={})
        app.adhkar_list = lambda tab: app_module.App.adhkar_list(app, tab)
        app.adhkar_done = lambda evening: app_module.App.adhkar_done(app, evening)
        app.disarm_reset, app._adhkar_changed, app.start_timer = mock.Mock(), mock.Mock(), mock.Mock()
        for _ in range(5):  # the card needs three taps, the rest must not count
            app_module.App.tap_adhkar(app, True, 4)
        self.assertEqual(app.adhkar_counts_evening, {4: 3})
        app.start_timer.assert_called_once_with("next", 550)
        app_module.App.tap_adhkar(app, True, 5)  # too soon after the finished card
        self.assertNotIn(5, app.adhkar_counts_evening)
        app.adhkar_counts_evening = {i: t for i, (_, _, t) in enumerate(EVENING_ADHKAR)}
        self.assertEqual(app.adhkar_done(True), 12)
        self.assertEqual(app.adhkar_done(False), 0)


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


if __name__ == "__main__":
    unittest.main()
