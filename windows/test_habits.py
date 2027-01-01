"""After-prayer adhkar, Ramadan, Friday, own duas, the quick counter and silence in full screen."""

from datetime import date, datetime, timedelta
import json
import os
import random
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from prayer_times import CITIES, calculate_prayer_times, get_next_prayer, get_upcoming_occasions, gregorian_to_hijri_ar, hijri_to_gregorian

from feedback import Sender
from salah_ui import extras, habits, views
from salah_ui.core import (
    AFTER_ADHKAR, ALL_DUAS, DEFAULT_SETTINGS, DUAS_CATEGORIES, EVENING_ADHKAR, MORNING_ADHKAR, adhkar_day,
    load_settings, reminder_pool, save_settings,
)

try:
    from salah_ui.qt import QtWidgets
    _qt = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["test"])  # fonts need it on Linux
except ImportError:
    pass  # Windows


def plain(text: str) -> str:
    return "".join(ch for ch in text if ch.isalpha() or ch == " ")


class FakeWindow:
    def __init__(self, tab: int = 0) -> None:
        self.tab, self.ui = tab, mock.MagicMock()

    def refresh(self) -> None: ...


class FakeApp(habits.Habits):
    """The shared half of the app on a clock that the test moves."""

    def __init__(self, now: datetime, **settings) -> None:
        self.settings = json.loads(json.dumps(DEFAULT_SETTINGS))
        self.settings.update(settings)
        self.toast, self.toast_kind = None, ""
        self.widget = self.duas_win = self.adhkar_win = self.settings_win = self.track_win = self.feedback_win = None
        self.sender = Sender([], "test", lambda: None)
        self.visible, self.busy, self.notified, self.shown, self.alerts = True, False, set(), [], []
        self.timers: set[str] = set()
        self.init_habits()
        self.at(now)

    def at(self, now: datetime) -> "FakeApp":
        shift = int(self.settings["hijri_shift"])
        lat, lng = CITIES["المنيا"]
        self.now, self._day = now, now.date()
        self.today, self.next = get_next_prayer(now, lat, lng, 2.0)
        self.schedule = self.today if self.next.prayer_time.date() == now.date() else calculate_prayer_times(
            now.date() + timedelta(days=1), lat, lng, 2.0)
        self.occasions = get_upcoming_occasions(self._day, shift)
        self.date_line = views.date_line(now, gregorian_to_hijri_ar(self._day + timedelta(days=shift)))
        self.new_day()
        day = adhkar_day(now, self.today["Fajr"])
        if day != self._adhkar_day:
            self._adhkar_day = day
            self.load_day()
        self.compute_habits()
        return self

    def show_toast(self, kind, title, body, icon, seconds, on_click=None):
        self.shown.append((self.now, kind, title, body, on_click))

    def prayer_toast(self, title, body, key, kind):
        self.alerts.append((key, kind, title, body))

    def put(self, key, value):
        self.settings[key] = value

    def start_timer(self, name, ms):
        self.timers.add(name)

    def stop_timer(self, name):
        self.timers.discard(name)

    def save_soon(self): ...

    def is_busy(self):
        return self.busy

    def open_url(self, url):
        self.url = url

    def ask_text(self, title, text, done):
        self.asked = (title, text, done)

    def open_track(self, tab=0):
        self.track_win = self.track_win or FakeWindow()
        self.track_win.tab = tab

    def open_feedback(self): ...

    def open_duas(self):
        self.duas_win = self.duas_win or FakeWindow()


def whole_day(app: FakeApp, day: date) -> list:
    app.shown.clear()
    now = datetime(day.year, day.month, day.day)
    while now.date() == day:
        app.at(now)
        app.check_habits()
        now += timedelta(seconds=30)
    return [(at, title) for at, _, title, _, _ in app.shown]


class TestTexts(unittest.TestCase):
    def test_corrected_hadith(self) -> None:
        debt = plain(DUAS_CATEGORIES[3][2][0][0])  # Muslim 2713, complete
        self.assertTrue(debt.startswith("اللهم رب السماوات ورب الأرض ورب العرش العظيم ربنا ورب كل شيء فالق الحب والنوى"))
        self.assertIn("ومنزل التوراة والإنجيل والفرقان أعوذ بك من شر كل شيء أنت آخذ بناصيته", debt)
        self.assertIn("وأنت الظاهر فليس فوقك شيء وأنت الباطن فليس دونك شيء اقض عنا الدين وأغننا من الفقر", debt)
        for items in (MORNING_ADHKAR, EVENING_ADHKAR):  # Muslim 2692
            self.assertEqual((plain(items[-1][1]), items[-1][2]), ("سبحان الله وبحمده", 100))

    def test_after_prayer(self) -> None:
        self.assertEqual([n for _, _, n in AFTER_ADHKAR], [3, 1, 1, 1, 33, 33, 33, 1, 1, 1, 1])
        self.assertEqual(AFTER_ADHKAR[8][1], MORNING_ADHKAR[0][1])
        everything = " ".join(plain(text) for _, text, _ in AFTER_ADHKAR)
        self.assertNotIn("أجرني من النار", everything)  # not authentic
        self.assertIn("ولا ينفع ذا الجد منك الجد", everything)


class TestRamadan(unittest.TestCase):
    first = hijri_to_gregorian(1448, 9, 1)

    def test_days_and_meals(self) -> None:
        self.assertEqual([extras.ramadan_day(self.first + timedelta(days=n)) for n in (-1, 0, 9, 29)], [0, 1, 10, 30])
        self.assertEqual(extras.ramadan_day(self.first - timedelta(days=1), 1), 1)
        self.assertEqual(extras.ramadan_day(self.first, -1), 0)
        evening = datetime(self.first.year, self.first.month, self.first.day, 17, 40)
        self.assertEqual(extras.meal("Maghrib", evening), "iftar")
        self.assertEqual(extras.meal("Maghrib", evening - timedelta(days=1)), "")
        self.assertEqual(extras.meal("Fajr", evening), "suhoor")
        self.assertEqual(extras.meal("Asr", evening), "")

    def test_the_night_before_counts_down_to_the_first_suhoor(self) -> None:
        eve = datetime.combine(self.first - timedelta(days=1), datetime.min.time())
        app = FakeApp(eve.replace(hour=22))
        self.assertEqual((app.ramadan_day, app.meal), (0, "suhoor"))
        app.at(datetime.combine(self.first, datetime.min.time()).replace(hour=16))
        self.assertEqual((app.ramadan_day, app.meal), (1, "iftar"))
        self.assertTrue(app.occasion_text.startswith("1 رمضان  ·  العيد بعد 30"))
        app.settings["ramadan"] = False
        app.at(app.now)
        self.assertEqual((app.ramadan_day, app.meal), (0, ""))

    def test_iftar_dua_and_suhoor_card(self) -> None:
        app = FakeApp(datetime.combine(self.first, datetime.min.time()), after_prayer=False, friday=False)
        shown = whole_day(app, self.first)
        self.assertEqual([title for _, title in shown], ["وقت السحور"])
        left = (app.today["Fajr"] - shown[0][0]).total_seconds() / 60
        self.assertTrue(44 <= left <= 45, left)
        app.at(app.today["Maghrib"])
        app.check_alerts()
        self.assertEqual(app.alerts[-1][3], extras.IFTAR_DUA)

    def test_hijri_shift_moves_every_date(self) -> None:
        normal, moved = (get_upcoming_occasions(date(2026, 12, 31), shift) for shift in (0, 1))
        for a, b in zip(normal, moved):
            self.assertEqual((a.name, a.gregorian_date - timedelta(days=1), a.days_remaining - 1),
                             (b.name, b.gregorian_date, b.days_remaining))


class TestCards(unittest.TestCase):
    def test_after_prayer_card_comes_once_for_every_prayer(self) -> None:
        day = date(2026, 12, 31)
        app = FakeApp(datetime(2026, 12, 31))
        shown = whole_day(app, day)
        self.assertEqual(len(shown), 5)
        for (at, title), key in zip(shown, ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")):
            self.assertTrue(title.startswith("أذكار بعد صلاة"))
            self.assertTrue(20 <= (at - app.today[key]).total_seconds() / 60 <= 21)

    def test_friday(self) -> None:
        day = date(2027, 1, 1)
        app = FakeApp(datetime(2027, 1, 1))
        shown = whole_day(app, day)
        self.assertEqual(sum(title == "جمعة مباركة" for _, title in shown), 1)
        dhuhr = next(at for at, title in shown if "الظهر" in title)
        self.assertTrue(45 <= (dhuhr - app.today["Dhuhr"]).total_seconds() / 60 <= 46)
        next(click for _, _, title, _, click in app.shown if title == "جمعة مباركة")()
        self.assertEqual(app.url, extras.KAHF_URL)
        again = FakeApp(datetime(2027, 1, 1, 13), friday_seen="2027-01-01")  # the program was started again
        again.check_habits()
        self.assertFalse([t for _, _, t, _, _ in again.shown if t == "جمعة مباركة"])

    def test_never_replaces_a_card(self) -> None:
        app = FakeApp(datetime(2026, 12, 31))
        app.at(app.today["Asr"] + timedelta(minutes=21))
        app.toast = object()
        app.check_habits()
        self.assertEqual(app.shown, [])
        app.toast = None
        app.check_habits()
        self.assertEqual(len(app.shown), 1)
        app.toast, app.toast_kind = object(), "notice"
        app.show_dhikr(automatic=True)
        self.assertEqual(len(app.shown), 1)

    def test_silence_only_in_full_screen(self) -> None:
        app = FakeApp(datetime(2026, 12, 31, 12))
        self.assertFalse(app.quiet())
        app.busy = True
        self.assertTrue(app.quiet())
        app.settings["quiet_fullscreen"] = False
        self.assertFalse(app.quiet())


class TestCounting(unittest.TestCase):
    def test_after_prayer_counts_start_again_with_the_next_prayer(self) -> None:
        app = FakeApp(datetime(2026, 12, 31, 12, 30))
        self.assertEqual(app.after_key, "Dhuhr")
        for _ in range(5):
            app.tap_adhkar(habits.AFTER, 0)
        self.assertEqual(app.after_counts, {0: 3})
        self.assertIn("next", app.timers)
        restarted = FakeApp(app.now, after_progress=json.loads(json.dumps(app.settings["after_progress"])))
        self.assertEqual(restarted.after_counts, {0: 3})
        app.at(app.today["Asr"])
        self.assertEqual((app.after_key, app.after_counts), ("Asr", {}))
        self.assertEqual(FakeApp(datetime(2026, 12, 31, 1)).after_key, "Isha")

    def test_tasbih(self) -> None:
        app = FakeApp(datetime(2026, 12, 31, 12, 30))
        for _ in range(40):
            app.tap_tasbih()
        saved = app.settings["tasbih"]
        self.assertEqual(FakeApp(datetime(2026, 12, 31, 23), tasbih=saved).tasbih, 40)
        self.assertEqual(FakeApp(datetime(2027, 1, 1, 3), tasbih=saved).tasbih, 40)  # until Fajr
        self.assertEqual(FakeApp(datetime(2027, 1, 1, 9), tasbih=saved).tasbih, 0)
        app.reset_tasbih()
        self.assertEqual(app.tasbih, 40)  # the first click only asks
        app.reset_tasbih()
        self.assertEqual((app.tasbih, app.settings["tasbih"]["count"]), (0, 0))
        for damaged in (None, [], {"day": "d"}, {"day": "d", "count": "x"}):
            self.assertEqual(extras.load_tasbih(damaged, "d"), 0)


class TestOwnDuas(unittest.TestCase):
    def test_add_edit_delete(self) -> None:
        app = FakeApp(datetime(2026, 12, 31, 12))
        app.add_dua()
        app.asked[2]("  اللهم   بارك\nلنا  ")
        app.add_dua()
        app.asked[2]("يا رب")
        app.asked[2]("يا رب")  # twice the same
        app.asked[2](" \n ")
        self.assertEqual(app.settings["my_duas"], ["اللهم بارك لنا", "يا رب"])
        app.edit_dua(0)
        self.assertEqual(app.asked[1], "اللهم بارك لنا")
        app.asked[2]("اللهم بارك لنا في وقتنا")
        self.assertEqual(app.settings["my_duas"], ["اللهم بارك لنا في وقتنا", "يا رب"])
        app.delete_dua(1)
        self.assertEqual(len(app.settings["my_duas"]), 2)
        app.delete_dua(1)
        self.assertEqual(app.settings["my_duas"], ["اللهم بارك لنا في وقتنا"])

    def test_settings_survive_damage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.json")
            for raw, good in ((None, []), ("x", []), ([1, " ", "يا رب", "يا رب"], ["يا رب"])):
                save_settings({"my_duas": raw, "hijri_shift": 9, "after_prayer_min": "x"}, path)
                s = load_settings(path)
                self.assertEqual((s["my_duas"], s["hijri_shift"], s["after_prayer_min"]), (good, 2, 20))
        self.assertLessEqual(len(extras.clean_dua("ا" * 5000)), extras.MAX_DUA_LETTERS)
        self.assertEqual(len(extras.clean_duas([f"دعاء {i}" for i in range(99)])), extras.MAX_DUAS)

    def test_the_deck(self) -> None:
        pool, salawat = reminder_pool(True), [("صلاة على النبي ﷺ", "x", "beads")]
        rng = random.Random(1)
        self.assertEqual(sorted(extras.deal_reminders(pool, [], (), rng)), sorted(pool))
        deck = extras.deal_reminders(pool, ["أ", "ب"], (), rng)
        self.assertEqual({c for c in deck if c[0] != "دعائي"}, set(pool))
        self.assertEqual(deck[-1][0], "دعائي")  # the first card that will be shown
        self.assertEqual({b for t, b, _ in deck if t == "دعائي"}, {"أ", "ب"})
        friday = extras.deal_reminders(pool, [], salawat, rng)
        self.assertEqual(sum(c[1] == "x" for c in friday), len(pool))
        self.assertGreaterEqual(len(ALL_DUAS), 20)


class TestDrawing(unittest.TestCase):
    def test_buttons_of_the_new_screens(self) -> None:
        from salah_ui.gfx import Canvas
        from salah_ui.theme import get_theme
        from salah_ui.ui import UI

        app = FakeApp(datetime(2027, 2, 10, 16), my_duas=["يا رب"])
        act = mock.MagicMock()
        base = dict(theme=get_theme("sand"), glass=0.9, act=act, settings=app.settings, **app.model_extras())
        canvas, ui = Canvas(views.DUAS_W, views.DUAS_H), UI()
        own = len(DUAS_CATEGORIES)
        views.draw_duas(canvas, ui, SimpleNamespace(tab=own, **base))
        for rid in (f"dua:{own}:0", "edit:0", "delete:0", "add_dua"):
            ui.get(rid).click()
        act.copy_dua.assert_called_once_with(f"dua:{own}:0", "يا رب")
        act.edit_dua.assert_called_once_with(0)
        act.delete_dua.assert_called_once_with(0)
        r = ui.get("delete:0")
        self.assertEqual(ui.at(r.x + 5, r.y + 5).id, "delete:0")  # not the card under it
        views.draw_duas(canvas, ui, SimpleNamespace(tab=own, **{**base, "my_duas": []}))
        self.assertIsNone(ui.get("delete:0"))
        views.draw_adhkar(canvas, ui, SimpleNamespace(tab=2, **base))
        ui.get("adhkar:2:0").click()
        act.tap_adhkar.assert_called_once_with(2, 0)
        canvas.close()
        canvas = Canvas(views.SETTINGS_W, views.SETTINGS_H)
        views.draw_settings(canvas, ui, SimpleNamespace(tab=views.EXTRAS_TAB, **base))
        for key in ("after_prayer", "ramadan", "friday", "quiet_fullscreen", "tasbih_on"):
            ui.get(key).click()
            act.toggle.assert_called_with(key)
        ui.get("hijri+").click()
        act.put.assert_called_with("hijri_shift", 1)
        library = SimpleNamespace(busy="", failed="", percent=0, have=lambda voice: False)
        for group, shown, hidden in ((0, "refaat", "alafasy"), (1, "alafasy", "refaat")):
            views.draw_settings(canvas, ui, SimpleNamespace(
                tab=views.SOUND_TAB, library=library, playing=False, **{**base, "voice_group": group}))
            self.assertIsNone(ui.get("voice:" + hidden))
            for voice in (shown, "", "file"):
                ui.get("voice:" + voice).click()
                act.choose_voice.assert_called_with(voice)
        canvas.close()


if __name__ == "__main__":
    unittest.main()
