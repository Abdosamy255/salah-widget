"""The marks of the prayers, and the khatma."""

from datetime import date, datetime, timedelta
import json
import os
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from prayer_times import OBLIGATORY_PRAYERS

from salah_ui import track, views
from salah_ui.core import DEFAULT_SETTINGS, load_settings, save_settings
from test_habits import FakeApp

DAY = date(2027, 1, 1)


def cards(app: FakeApp, start: datetime, hours: float) -> list[tuple[str, str]]:
    """(time, title) of the cards of these two features, on a clock that runs."""
    app.shown.clear()
    for n in range(int(hours * 120)):
        app.at(start + timedelta(seconds=30 * n))
        app.check_habits()
    return [(f"{at:%H:%M}", title) for at, _, title, _, _ in app.shown if "صلّيت" in title or "وردك" in title]


class TestPrayers(unittest.TestCase):
    def test_marks(self) -> None:
        p = track.flip({}, DAY, "Asr")
        p = track.flip(p, DAY, "Fajr")
        self.assertEqual(p, {"2027-01-01": "02"})
        self.assertTrue(track.marked(p, DAY, "Asr"))
        self.assertEqual(track.flip(track.flip(p, DAY, "Asr"), DAY, "Fajr"), {})  # empty days are not kept

    def test_damaged_marks(self) -> None:
        raw = {"2027-01-01": "4419x", "2027-13-01": "0", "20270102": "0", "2027-01-03": 5, "2027-01-04": ""}
        self.assertEqual(track.clean_prayed(raw), {"2027-01-01": "14"})
        for bad in (None, [], "x"):
            self.assertEqual(track.clean_prayed(bad), {})
        many = {(DAY + timedelta(days=n)).isoformat(): "0" for n in range(500)}
        self.assertEqual(len(track.clean_prayed(many)), track.KEEP_DAYS)

    def test_streak_and_week(self) -> None:
        day = lambda n: (DAY - timedelta(days=n)).isoformat()
        p = {day(1): "01234", day(2): "01234", day(4): "01234"}
        self.assertEqual(track.streak(p, DAY), 2)  # today is not over yet
        self.assertEqual(track.streak({**p, day(0): "01234"}, DAY), 3)
        self.assertEqual(track.streak({}, DAY), 0)
        self.assertEqual(track.week_score(p, DAY, 3), (15, 23))
        self.assertEqual(track.week_score({}, DAY, 3), (0, 3))

    def test_a_prayer_is_marked_only_from_its_time_on(self) -> None:
        app = FakeApp(datetime(2027, 1, 1, 14))
        app.mark_prayer(DAY, "Dhuhr")
        app.mark_prayer(DAY, "Asr")
        app.mark_prayer(DAY + timedelta(days=1), "Fajr")
        app.mark_prayer(DAY - timedelta(days=1), "Isha")
        self.assertEqual(app.settings["prayed"], {"2026-12-31": "4", "2027-01-01": "1"})

    def test_the_widget_stays_on_today_until_isha_is_marked(self) -> None:
        late = datetime(2027, 1, 1, 21)
        app = FakeApp(late)
        self.assertEqual(app.schedule["Fajr"].date(), DAY + timedelta(days=1))  # as before, for who never marks
        app = FakeApp(late, prayed={"2027-01-01": "0123"})
        self.assertEqual(app.schedule["Fajr"].date(), DAY)
        before = app.widget_state()
        app.mark_prayer(DAY, "Isha")
        app.at(late)
        self.assertEqual(app.schedule["Fajr"].date(), DAY + timedelta(days=1))
        self.assertNotEqual(app.widget_state(), before)

    def test_reminder(self) -> None:
        start = datetime(2027, 1, 1)
        self.assertEqual(cards(FakeApp(start), start, 24), [])  # nobody who does not use the marks is asked
        yesterday = {"2026-12-31": "0"}
        shown = cards(FakeApp(start, prayed=yesterday), start, 24)
        self.assertEqual([title for _, title in shown],
                         [f"صلّيت {n}؟" for n in ("الفجر", "الظهر", "العصر", "المغرب", "العشاء")])
        for (at, _), key in zip(shown, OBLIGATORY_PRAYERS):
            app = FakeApp(datetime.strptime(f"2027-01-01 {at}", "%Y-%m-%d %H:%M"))
            left = (track.time_ends(app.today, key) - app.now).total_seconds() / 60
            self.assertTrue(19 <= left <= 31, (key, left))
        self.assertEqual(len(cards(FakeApp(start, prayed={**yesterday, "2027-01-01": "01234"}), start, 24)), 0)
        self.assertEqual(len(cards(FakeApp(start, prayed=yesterday, track_remind=False), start, 24)), 0)

    def test_a_click_on_the_card_marks_the_prayer(self) -> None:
        app = FakeApp(datetime(2027, 1, 1, 14), prayed={"2026-12-31": "0"})
        cards(app, datetime(2027, 1, 1, 14), 1)
        app.shown[-1][4]()
        app.shown[-1][4]()  # a second click does not clear it
        self.assertEqual(app.settings["prayed"]["2027-01-01"], "1")

    def test_isha_ends_the_same_day_all_year(self) -> None:
        for n in range(365):
            app = FakeApp(datetime(2027, 1, 1, 22) + timedelta(days=n))
            self.assertLess(app.today["Isha"] + timedelta(hours=1), track.time_ends(app.today, "Isha"))
            self.assertEqual(track.time_ends(app.today, "Isha").date(), app.now.date())


class TestKhatma(unittest.TestCase):
    def test_pages(self) -> None:
        self.assertEqual(len(track.SURAHS), 114)
        for page, surah, juz in ((1, "الفاتحة", 1), (2, "البقرة", 1), (42, "البقرة", 3), (50, "آل عمران", 3), (106, "النساء", 6),
                                 (293, "الإسراء", 15), (440, "فاطر", 22), (562, "الملك", 29), (582, "النبأ", 30), (604, "الإخلاص", 30)):
            self.assertEqual((track.surah_at(page), track.juz_at(page)), (surah, juz), page)

    def test_every_pace_ends_on_time(self) -> None:
        for days in (*track.KHATMA_DAYS, 1):
            k = track.new_khatma(DAY.isoformat(), days)
            end, n = track.last_day(k), 0
            while k["page"] < track.PAGES:
                k = track.roll(k, (DAY + timedelta(days=n)).isoformat())
                self.assertLessEqual(k["target"] - k["page"], track.daily_pages(days))
                k, n = track.at_page(k, k["target"]), n + 1
            self.assertEqual((n, end), (days, DAY + timedelta(days=days - 1)))

    def test_missed_days_are_spread_and_a_late_khatma_keeps_its_pace(self) -> None:
        k = track.new_khatma("2027-01-01", 30)
        self.assertEqual((k["from"], k["target"]), (0, 21))
        k = track.roll(k, "2027-01-11")  # ten days without reading
        self.assertEqual(k["target"], 31)
        k = track.roll(track.at_page(k, 500), "2027-03-01")  # long after the last day
        self.assertEqual((k["from"], k["target"]), (500, 521))
        self.assertEqual(track.last_day(k), date(2027, 3, 5))
        self.assertIs(track.roll(k, "2027-03-01"), k)
        self.assertEqual(track.roll({}, "2027-03-01"), {})

    def test_damaged_khatma(self) -> None:
        good = track.new_khatma("2027-01-01", 30, 40)
        self.assertEqual(track.clean_khatma(json.loads(json.dumps(good))), good)
        for bad in (None, {}, [], {**good, "page": 700}, {**good, "days": 0}, {**good, "day": "x"}, {**good, "from": 50},
                    {**good, "target": "a"}):
            self.assertEqual(track.clean_khatma(bad), {})

    def test_settings_file(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.json")
            k = track.new_khatma("2027-01-01", 30)
            save_settings({**DEFAULT_SETTINGS, "khatma": k, "prayed": {"2027-01-01": "01"}}, path)
            s = load_settings(path)
            self.assertEqual((s["khatma"], s["prayed"]), (k, {"2027-01-01": "01"}))
        self.assertEqual((DEFAULT_SETTINGS["khatma"], DEFAULT_SETTINGS["prayed"]), ({}, {}))

    def test_reading(self) -> None:
        app = FakeApp(datetime(2027, 1, 1, 14))
        app.finish_portion()  # no khatma yet: the button opens the window
        self.assertEqual(app.track_win.tab, 1)
        app.choose_khatma(60)
        app.start_khatma()
        self.assertEqual(app.khatma_left(), 11)
        app.ask_page()
        self.assertEqual(app.asked[1], "")
        app.asked[2]("٥")
        self.assertEqual(app.khatma_left(), 6)
        for wrong in ("", "abc", "605", "-1", "5.5"):
            app.asked[2](wrong)
        self.assertEqual(app.settings["khatma"]["page"], 5)
        app.finish_portion()
        self.assertEqual((app.khatma_left(), app.settings["khatma"]["page"]), (0, 11))
        app.undo_portion()
        self.assertEqual(app.khatma_left(), 11)
        app.open_mushaf()
        self.assertEqual(app.url, "https://quran.com/page/1")
        app.at(datetime(2027, 1, 2, 3))  # before Fajr it is still yesterday's portion
        self.assertEqual(app.settings["khatma"]["day"], "2027-01-01")
        app.at(datetime(2027, 1, 2, 9))
        self.assertEqual(app.settings["khatma"]["day"], "2027-01-02")

    def test_starting_in_the_middle_and_finishing(self) -> None:
        app = FakeApp(datetime(2027, 1, 1, 14))
        app.open_khatma()
        app.ask_page()
        app.asked[2]("300")
        app.start_khatma()
        self.assertEqual((app.settings["khatma"]["from"], app.settings["khatma"]["target"]), (300, 311))
        app.set_page(604)
        self.assertEqual(app.shown[-1][2], "مبارك ختم القرآن")
        app.open_mushaf()
        self.assertEqual(app.url, "https://quran.com/page/604")
        app.at(datetime(2027, 1, 5, 9))
        self.assertEqual(app.khatma_left(), 0)
        app.end_khatma()  # a finished khatma needs no second click
        self.assertEqual(app.settings["khatma"], {})
        app.start_khatma()
        app.end_khatma()
        self.assertTrue(app.settings["khatma"] and "khatma" in app.timers)
        app.disarm_khatma()
        app.end_khatma()
        app.end_khatma()
        self.assertEqual(app.settings["khatma"], {})

    def test_reminder(self) -> None:
        evening = datetime(2027, 1, 1, 18)
        k = track.new_khatma("2027-01-01", 30)
        self.assertEqual([t for _, t in cards(FakeApp(evening, khatma=k), evening, 5)], ["وردك من القرآن"])
        for quiet in (dict(khatma={}), dict(khatma=track.at_page(k, 21)), dict(khatma=k, khatma_remind=False)):
            self.assertEqual(cards(FakeApp(evening, **quiet), evening, 5), [])


class TestDrawing(unittest.TestCase):
    def setUp(self) -> None:
        from salah_ui.theme import get_theme
        from salah_ui.ui import UI
        self.theme, self.ui, self.act = get_theme("emerald"), UI(), mock.MagicMock()

    def window(self, app, tab):
        from salah_ui.gfx import Canvas
        canvas = Canvas(views.TRACK_W, views.TRACK_H)
        views.draw_track(canvas, self.ui, SimpleNamespace(
            tab=tab, theme=self.theme, glass=0.9, act=self.act, settings=app.settings, **app.model_extras()))
        canvas.close()
        return [r.id for r in self.ui.regions]

    def test_window(self) -> None:
        app = FakeApp(datetime(2027, 1, 1, 14))
        ids = self.window(app, 0)
        self.assertEqual(len([i for i in ids if i.startswith("mark:")]), 2 + 6 * 5)
        self.ui.get("mark:1:Isha").click()
        self.act.mark_prayer.assert_called_once_with(DAY - timedelta(days=1), "Isha")
        self.assertIn("khatma_start", self.window(app, 1))
        self.ui.get("khatma_days:0").click()
        self.act.choose_khatma.assert_called_once_with(7)
        app.start_khatma()
        self.assertIn("khatma_finish", self.window(app, 1))
        self.ui.get("page+").click()
        self.act.set_page.assert_called_with(1)
        app.finish_portion()
        self.assertIn("khatma_undo", self.window(app, 1))
        app.set_page(604)
        self.assertNotIn("khatma_finish", self.window(app, 1))

    def test_widget(self) -> None:
        from salah_ui.gfx import Canvas
        for on in (True, False):
            app = FakeApp(datetime(2027, 1, 1, 14), track_on=on, khatma_on=on, khatma=track.new_khatma("2027-01-01", 30))
            height = views.widget_height(app.settings)
            canvas = Canvas(views.WIDGET_W, height)
            views.draw_widget(canvas, self.ui, SimpleNamespace(
                theme=self.theme, glass=1.0, compact=False, now=app.now, today=app.schedule, next=app.next, progress=0.5,
                city="المنيا", date_line=app.date_line, occasion=app.occasion_text, adhkar_evening=False, adhkar_done=0,
                update="", meal="", **app.widget_extras(), act=self.act))
            canvas.close()
            ids = [r.id for r in self.ui.regions]
            self.assertEqual([i for i in ids if i.startswith("mark:")], ["mark:Fajr", "mark:Dhuhr"] if on else [])
            self.assertEqual("khatma_done" in ids, on)
            self.assertLess(max(r.y + r.h for r in self.ui.regions), height)
            if on:
                r = self.ui.get("khatma_done")
                self.assertEqual(self.ui.at(r.x + 5, r.y + 5).id, "khatma_done")


if __name__ == "__main__":
    unittest.main()
