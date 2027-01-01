"""What the app does around the prayer times, the same on Windows and Linux.

``Habits`` is a part of ``App``. The system-specific half provides show_toast, open_adhkar,
open_settings, open_track, open_feedback, start_timer, stop_timer, save_soon, ask_text, is_busy and open_url.
"""

from __future__ import annotations

from datetime import date
import random
import time

from adhan import EGYPT, VOICES
from feedback import MAX_CONTACT, MAX_MESSAGE, clean
from prayer_times import OBLIGATORY_PRAYERS, PRAYER_LABELS_AR, format_time_12h_ar

from . import views
from .core import (
    AFTER_ADHKAR, AZKAR_LIST, DUAS_CATEGORIES, EVENING_ADHKAR, MORNING_ADHKAR, dump_adhkar_progress,
    finished_count, play_gentle_chime, reading_seconds, reminder_pool,
)
from .extras import (
    FRIDAY, FRIDAY_EXTRA, IFTAR_DUA, KAHF_URL, MAX_DUAS, SUHOOR_FIRST, SUHOOR_LAST, clean_dua, deal_reminders,
    last_prayer, load_counts, load_tasbih, meal, ramadan_day,
)
from .track import (
    KHATMA_FIRST, KHATMA_LAST, PAGE_URL, PAGES, REMIND_BEFORE, at_page, flip, in_use, marked, new_khatma, read_number,
    roll, time_ends,
)

PRAYER_CARDS = ("prayer", "adhan")  # nothing else may cover these
MORNING, EVENING, AFTER = 0, 1, 2   # tabs of the adhkar window
PRAYERS, KHATMA = 0, 1              # tabs of the tracking window


class Habits:
    def init_habits(self) -> None:
        self.adhkar_counts_morning: dict[int, int] = {}
        self.adhkar_counts_evening: dict[int, int] = {}
        self.after_counts: dict[int, int] = {}
        self.after_key, self._after_tag = "Isha", ""
        self.adhkar_evening = False
        self.reset_armed = False
        self.dua_armed = -1               # the own dua whose delete button was pressed once
        self.copied_dua = ""
        self.tasbih, self.tasbih_armed = 0, False
        chosen = self.settings["adhan_voice"]  # the settings open on the muezzins he belongs to
        self.voice_group = int(chosen in VOICES and chosen not in EGYPT)
        self.ramadan_day, self.meal = 0, ""
        self.khatma_days, self.khatma_page = 30, 0  # what the user is choosing for a new khatma
        self.khatma_armed = False
        self._adhkar_day = ""
        self._tap_pause = 0.0             # taps are ignored until then, while the list moves on
        self._reminders: list[tuple[str, str, str]] = []
        self._dua_bag: list[tuple[str, str, str]] = []

    # ---- the state that follows the clock
    def new_day(self) -> None:
        """Called when the date, or its place in the hijri calendar, changed."""
        s, shift = self.settings, int(self.settings["hijri_shift"])
        self.ramadan_day = ramadan_day(self._day, shift) if s["ramadan"] else 0
        top = self.occasions[0]
        self.occasion_text = (views.ramadan_phrase(self.ramadan_day, self.occasions) if self.ramadan_day
                              else views.occasion_phrase(top.days_remaining, top.name))
        self._reminders.clear()  # Friday has a deck of its own

    def compute_habits(self) -> None:
        s = self.settings
        self.meal = meal(self.next.key, self.next.prayer_time, int(s["hijri_shift"])) if s["ramadan"] else ""
        if s["track_on"] and in_use(s["prayed"], self.now.date()) and not self.is_marked(self.now.date(), "Isha"):
            self.schedule = self.today  # stay on today until Isha is marked too
        self.after_key, tag = last_prayer(self.now, self.today)
        if tag != self._after_tag:
            self._after_tag = tag
            self.after_counts = load_counts(s["after_progress"], tag, AFTER_ADHKAR)
            if self.adhkar_win:
                self.adhkar_win.refresh()

    # ---- alerts
    def quiet(self) -> bool:
        return bool(self.settings["quiet_fullscreen"]) and self.is_busy()

    def check_alerts(self) -> None:
        for key in OBLIGATORY_PRAYERS:
            at = self.today[key]
            left = (at - self.now).total_seconds()
            name = PRAYER_LABELS_AR[key]
            iftar = key == "Maghrib" and self.ramadan_day
            goal = "الإفطار" if iftar else "الأذان"
            for kind, enabled, due, title, body in (
                ("pre10", "alert_pre_10m", 570 <= left <= 605, f"اقتربت صلاة {name}",
                 f"باقي 10 دقائق على {goal} ({format_time_12h_ar(at)})"),
                ("adhan", "alert_adhan", -25 <= left <= 0, f"حان الآن وقت صلاة {name}",
                 IFTAR_DUA if iftar else "حيّ على الصلاة، تقبّل الله منك"),
            ):
                event = f"{at.date().isoformat()}:{key}:{kind}"
                if due and self.settings[enabled] and event not in self.notified:
                    self.notified.add(event)
                    self.prayer_toast(title, body, key, kind)

    def check_habits(self) -> None:
        """Quiet cards that may wait a little: they never replace a card that is being read."""
        if self.toast:
            return
        s, now, today = self.settings, self.now, self.today
        date = now.date().isoformat()
        friday = now.weekday() == FRIDAY
        if s["after_prayer"]:
            for key in OBLIGATORY_PRAYERS:
                wait = int(s["after_prayer_min"]) + (FRIDAY_EXTRA if friday and key == "Dhuhr" else 0)
                event = f"{date}:{key}:after"
                if 0 <= (now - today[key]).total_seconds() - wait * 60 <= 600 and event not in self.notified:
                    self.notified.add(event)
                    if self.adhkar_done(AFTER) < len(AFTER_ADHKAR):
                        self.show_toast("notice", f"أذكار بعد صلاة {PRAYER_LABELS_AR[key]}",
                                        "تقبّل الله منك. اضغط هنا لتبدأها", "beads", 20.0, self.open_after_prayer)
                        return
        if self.ramadan_day:
            left = (today["Fajr"] - now).total_seconds() / 60
            event = f"{date}:suhoor"
            if SUHOOR_LAST <= left <= SUHOOR_FIRST and event not in self.notified:
                self.notified.add(event)
                if s["alert_sound"] and s["adhan_fajr"] and not self.quiet():  # do not wake the house
                    play_gentle_chime()
                self.show_toast("notice", "وقت السحور", f"باقي {round(left)} دقيقة على أذان الفجر "
                                f"({format_time_12h_ar(today['Fajr'])})", "Isha", 20.0)
                return
        if self.remind_to_mark() or self.remind_to_read():
            return
        if friday and s["friday"] and s["friday_seen"] != date and today["Sunrise"] <= now < today["Maghrib"]:
            s["friday_seen"] = date
            self.save_soon()
            self.show_toast("notice", "جمعة مباركة", "لا تنسَ سورة الكهف والصلاة على النبي ﷺ. اضغط هنا لقراءتها",
                            "book", 24.0, lambda: self.open_url(KAHF_URL))

    # ---- the prayers that were prayed
    def is_marked(self, day: date, key: str) -> bool:
        return marked(self.settings["prayed"], day, key)

    def is_due(self, day: date, key: str) -> bool:
        """A prayer can be marked from its time on."""
        today = self.now.date()
        return day < today or (day == today and self.today[key] <= self.now)

    def mark_prayer(self, day: date, key: str) -> None:
        if self.is_due(day, key):
            self.put("prayed", flip(self.settings["prayed"], day, key))

    def remind_to_mark(self) -> bool:
        """One card, half an hour before the time of an unmarked prayer ends."""
        s, now, today = self.settings, self.now, self.today
        day = now.date()
        if not (s["track_remind"] and in_use(s["prayed"], day)):
            return False
        for key in OBLIGATORY_PRAYERS:
            left = (time_ends(today, key) - now).total_seconds() / 60
            event = f"{day.isoformat()}:{key}:unmarked"
            if REMIND_BEFORE - 10 <= left <= REMIND_BEFORE and today[key] < now and event not in self.notified:
                self.notified.add(event)
                if not self.is_marked(day, key):
                    def prayed(key=key) -> None:
                        if not self.is_marked(day, key):
                            self.mark_prayer(day, key)

                    self.show_toast("notice", f"صلّيت {PRAYER_LABELS_AR[key]}؟",
                                    f"باقي {round(left)} دقيقة على نهاية وقتها. لو صلّيتها اضغط هنا", key, 20.0, prayed)
                    return True
        return False

    # ---- the khatma
    def khatma_left(self) -> int:
        """Pages that are left of today's portion; 0 without a khatma."""
        k = self.settings["khatma"]
        return max(0, k["target"] - k["page"]) if k else 0

    def remind_to_read(self) -> bool:
        s, now = self.settings, self.now
        event = f"{now.date().isoformat()}:khatma"
        after = (now - self.today["Isha"]).total_seconds() / 60
        if not (s["khatma_remind"] and KHATMA_FIRST <= after <= KHATMA_LAST) or event in self.notified:
            return False
        self.notified.add(event)
        if not self.khatma_left():
            return False
        self.show_toast("notice", "وردك من القرآن", f"باقي لك اليوم {views.pages_phrase(self.khatma_left())}. "
                        "اضغط هنا لتفتح المصحف", "mushaf", 20.0, self.open_mushaf)
        return True

    def choose_khatma(self, days: int) -> None:
        self.khatma_days = days
        self.track_win.refresh()

    def start_khatma(self) -> None:
        self.put("khatma", new_khatma(self._adhkar_day, self.khatma_days, self.khatma_page))

    def set_page(self, page: int) -> None:
        before = self.settings["khatma"]
        self.put("khatma", at_page(before, page))
        if self.settings["khatma"]["page"] == PAGES > before["page"]:
            self.show_toast("notice", "مبارك ختم القرآن", "تقبّل الله منك، ونفعك بما قرأت", "mushaf", 20.0, self.open_khatma)

    def finish_portion(self) -> None:
        if self.khatma_left():
            self.set_page(self.settings["khatma"]["target"])
        else:
            self.open_khatma()

    def undo_portion(self) -> None:
        self.set_page(self.settings["khatma"]["from"])

    def ask_page(self) -> None:
        k = self.settings["khatma"]
        page = k["page"] if k else self.khatma_page
        now = f" (المسجّلة الآن {page})" if page else ""
        self.ask_text(f"آخر صفحة قرأتها، من 0 إلى {PAGES}{now}", "", self._page_written)  # empty: the number is typed anew

    def _page_written(self, text: str) -> None:
        page = read_number(text)
        if page is None or not 0 <= page <= PAGES:
            return
        if self.settings["khatma"]:
            self.set_page(page)
        elif page < PAGES:
            self.khatma_page = page
            if self.track_win:
                self.track_win.refresh()

    def open_mushaf(self) -> None:
        self.open_url(PAGE_URL.format(min(PAGES, self.settings["khatma"]["page"] + 1)))

    def end_khatma(self) -> None:
        """The first click asks, the second one within three seconds goes back to the choice of days."""
        if not self.khatma_armed and self.settings["khatma"]["page"] < PAGES:
            self.khatma_armed = True
            self.start_timer("khatma", 3000)
            return
        self.stop_timer("khatma")
        self.khatma_armed, self.khatma_page = False, 0
        self.put("khatma", {})

    def disarm_khatma(self) -> None:
        self.stop_timer("khatma")
        self.khatma_armed = False
        if self.track_win:
            self.track_win.refresh()

    def open_khatma(self) -> None:
        self.open_track(KHATMA)

    # ---- a message to the developer
    def feedback_kind(self, kind: int) -> None:
        self.sender.kind = kind
        self.feedback_win.refresh()

    def write_message(self) -> None:
        self.ask_text("اكتب المشكلة بالتفصيل" if self.sender.kind == 0 else "اكتب الميزة التي تتمنّاها",
                      self.sender.message, lambda text: self._feedback_written("message", clean(text, MAX_MESSAGE)))

    def write_contact(self) -> None:
        self.ask_text("إيميل أو رقم للرد عليك (اختياري)", self.sender.contact,
                      lambda text: self._feedback_written("contact", clean(text, MAX_CONTACT).replace("\n", " ")))

    def _feedback_written(self, part: str, text: str) -> None:
        setattr(self.sender, part, text)
        if self.sender.state != "sending":
            self.sender.state = "writing"
        if self.feedback_win:
            self.feedback_win.refresh()

    def send_feedback(self) -> None:
        self.sender.start()
        self.feedback_win.refresh()

    def feedback_changed(self) -> None:
        """The message arrived, or could not be sent."""
        if self.feedback_win:
            self.feedback_win.refresh()
        elif self.sender.state == "sent":
            self.show_toast("notice", "وصلت رسالتك", "شكرًا لك، رأيك يحسّن البرنامج", "check", 8.0)
        elif self.sender.state == "failed":
            self.show_toast("notice", "لم تُرسل رسالتك", "كلامك محفوظ. اضغط هنا لتحاول مرة أخرى", "pencil", 14.0,
                            self.open_feedback)

    # ---- floating cards
    def show_dhikr(self, automatic: bool = False) -> None:
        if automatic and (not self.settings["dhikr_enabled"]
                          or (self.toast and self.toast_kind in (*PRAYER_CARDS, "notice"))):
            return  # never cover a prayer alert, or a card that waits for a click
        if not self._reminders:  # like a shuffled deck: nothing repeats until all were shown
            salawat = [(t, b, "beads") for t, b in AZKAR_LIST if t.startswith("صلاة على النبي")]
            friday = self.settings["friday"] and self.now.weekday() == FRIDAY
            self._reminders = deal_reminders(reminder_pool(bool(self.settings["include_duas_in_dhikr"])),
                                             self.settings["my_duas"], salawat if friday else ())
        title, body, icon_name = self._reminders.pop()
        self.show_toast("dhikr", title, body, icon_name, reading_seconds(body))

    def show_dua(self) -> None:
        """Show a dua from the category that is open in the library."""
        tab = self.duas_win.tab if self.duas_win else 0
        if tab < len(DUAS_CATEGORIES):
            _, title, items = DUAS_CATEGORIES[tab]
            bodies = [body for body, _ in items]
        else:
            title, bodies = "دعائي", self.settings["my_duas"]
        if not bodies:
            return
        if not self._dua_bag or self._dua_bag[0][0] != title:
            self._dua_bag = [(title, body, "book") for body in bodies]
            random.shuffle(self._dua_bag)
        title, body, icon_name = self._dua_bag.pop()
        self.show_toast("dhikr", title, body, icon_name, reading_seconds(body))

    # ---- the user's own duas
    def _duas_changed(self, duas: list[str]) -> None:
        self._dua_bag.clear()
        self._reminders.clear()
        self.dua_armed = -1
        self.put("my_duas", duas)

    def add_dua(self) -> None:
        if len(self.settings["my_duas"]) >= MAX_DUAS:
            self.show_toast("notice", "وصلت للحد الأقصى", f"تقدر تحتفظ بـ {MAX_DUAS} دعاءً. احذف واحدًا لتضيف غيره",
                            "book", 8.0)
            return
        self.ask_text("أضف دعاءً أو ذكرًا من عندك", "", self._dua_written)

    def edit_dua(self, i: int) -> None:
        old = self.settings["my_duas"][i]
        self.ask_text("عدّل الدعاء", old, lambda text: self._dua_written(text, old))

    def _dua_written(self, text: str, old: str = "") -> None:
        text, duas = clean_dua(text), list(self.settings["my_duas"])
        if not text or (text in duas and text != old):
            return
        if old in duas:
            duas[duas.index(old)] = text
        else:
            duas.append(text)
        self._duas_changed(duas)
        self.open_my_duas(to_end=not old)

    def delete_dua(self, i: int) -> None:
        """The first click asks, the second one within three seconds deletes."""
        if self.dua_armed != i:
            self.dua_armed = i
            self.start_timer("dua", 3000)
            return
        self.stop_timer("dua")
        duas = list(self.settings["my_duas"])
        del duas[i]
        self._duas_changed(duas)

    def disarm_dua(self) -> None:
        self.dua_armed = -1
        if self.duas_win:
            self.duas_win.refresh()

    def open_my_duas(self, to_end: bool = False) -> None:
        self.open_duas()
        dialog = self.duas_win
        dialog.tab = len(DUAS_CATEGORIES)
        dialog.refresh()
        if to_end:
            dialog.ui.scroll_to(dialog.ui.scroll_max)
            dialog.refresh()

    # ---- the quick counter on the widget
    def tap_tasbih(self) -> None:
        self.tasbih += 1
        self.disarm_tasbih()
        if self.widget:
            self.widget.ui.pulse("tasbih")
        self._tasbih_changed()

    def reset_tasbih(self) -> None:
        if not self.tasbih_armed:
            self.tasbih_armed = True
            self.start_timer("tasbih", 3000)
            return
        self.tasbih = 0
        self.disarm_tasbih()
        self._tasbih_changed()

    def disarm_tasbih(self) -> None:
        self.stop_timer("tasbih")
        if self.tasbih_armed:
            self.tasbih_armed = False
            if self.widget:
                self.widget.refresh()

    def _tasbih_changed(self) -> None:
        self.settings["tasbih"] = {"day": self._adhkar_day, "count": self.tasbih}
        self.save_soon()

    # ---- the adhkar window: morning, evening, after the prayer
    def adhkar_list(self, tab: int):
        return ((MORNING_ADHKAR, self.adhkar_counts_morning), (EVENING_ADHKAR, self.adhkar_counts_evening),
                (AFTER_ADHKAR, self.after_counts))[int(tab)]

    def adhkar_done(self, tab: int) -> int:
        return finished_count(*self.adhkar_list(tab))

    def open_after_prayer(self) -> None:
        self.open_adhkar()
        self.adhkar_win.tab = AFTER
        self.show_first_unfinished()

    def load_day(self) -> None:
        """A new day of adhkar began at Fajr, or the app just started."""
        self.tasbih = load_tasbih(self.settings["tasbih"], self._adhkar_day)
        self.settings["khatma"] = roll(self.settings["khatma"], self._adhkar_day)
        if self.track_win:
            self.track_win.refresh()

    def _adhkar_changed(self) -> None:
        self.settings["adhkar_progress"] = dump_adhkar_progress(
            self._adhkar_day, self.adhkar_counts_morning, self.adhkar_counts_evening)
        self.settings["after_progress"] = {"tag": self._after_tag,
                                           "counts": {str(i): n for i, n in self.after_counts.items()}}
        self.save_soon()
        if self.adhkar_win:
            self.adhkar_win.refresh()
        if self.widget and self.visible:
            self.widget.tick()  # redraws its tile only when a dhikr was finished

    def tap_adhkar(self, tab: int, idx: int) -> None:
        items, counts = self.adhkar_list(tab)
        target = items[idx][2]
        if counts.get(idx, 0) >= target or time.perf_counter() < self._tap_pause:
            return
        counts[idx] = counts.get(idx, 0) + 1
        self.disarm_reset()
        if self.adhkar_win:
            self.adhkar_win.ui.pulse(f"adhkar:{int(tab)}:{idx}")
        self._adhkar_changed()
        if counts[idx] == target and self.adhkar_done(tab) < len(items):
            # Let the tick be seen, then glide on; a tap meant for the finished card is ignored.
            self._tap_pause = time.perf_counter() + 1.0
            self.start_timer("next", 550)

    def step_adhkar_page(self, delta: int) -> None:
        """Bring the next unfinished dhikr to the top; with -1, go back a few cards."""
        self.stop_timer("next")
        dialog = self.adhkar_win
        if not dialog:
            return
        items, counts = self.adhkar_list(dialog.tab)
        tops = [dialog.ui.anchors[f"adhkar:{dialog.tab}:{i}"][0] for i in range(len(items))]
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
        self.stop_timer("reset")
        if self.reset_armed:
            self.reset_armed = False
            if self.adhkar_win:
                self.adhkar_win.refresh()

    def reset_adhkar(self, tab: int) -> None:
        """The first click asks, the second one within three seconds clears the counts."""
        if not self.reset_armed:
            self.reset_armed = True
            self.start_timer("reset", 3000)
            return
        self.disarm_reset()
        self.adhkar_list(tab)[1].clear()
        if self.adhkar_win:
            self.adhkar_win.ui.scroll_to(0)
        self._adhkar_changed()

    def show_first_unfinished(self) -> None:
        """Continue where the user stopped instead of starting from the top."""
        dialog = self.adhkar_win
        dialog.refresh()  # measures the list
        items, counts = self.adhkar_list(dialog.tab)
        first = next((i for i, (_, _, target) in enumerate(items) if counts.get(i, 0) < target), 0)
        dialog.ui.scroll_to(dialog.ui.anchors[f"adhkar:{dialog.tab}:{first}"][0], smooth=False)
        dialog.refresh()

    def tab_chosen(self, dialog) -> None:
        dialog.ui.scroll = dialog.ui.scroll_target = 0.0
        if dialog is self.duas_win:
            self.copied_dua, self.dua_armed = "", -1
        if dialog is self.adhkar_win:
            self.disarm_reset()
            self.stop_timer("next")
            self.show_first_unfinished()

    # ---- settings
    def habit_setting_changed(self, key: str) -> None:
        if key in ("include_duas_in_dhikr", "friday"):
            self._reminders.clear()  # deal a new deck with the new choice
        if key in ("hijri_shift", "ramadan"):
            self._day = None  # compute() works the date out again
        if key in ("tasbih_on", "khatma_on") and self.widget and not self.settings["compact"]:
            if self.visible and not self.widget._morph:
                self.widget.morph()
            else:
                self.remake_widget()

    def show_voices(self, group: int) -> None:
        self.voice_group = group
        self.settings_win.refresh()

    def open_extras(self) -> None:
        self.open_settings()
        self.settings_win.tab = views.EXTRAS_TAB
        self.settings_win.refresh()

    def widget_extras(self) -> dict[str, object]:
        """What the widget needs to draw the parts that are the same on both systems."""
        s = self.settings
        return dict(
            tasbih_on=bool(s["tasbih_on"]), tasbih=self.tasbih, tasbih_armed=self.tasbih_armed,
            track_on=bool(s["track_on"]), is_marked=self.is_marked, khatma_on=bool(s["khatma_on"]), khatma=s["khatma"])

    def widget_state(self) -> tuple:
        """The widget is drawn again when this changes."""
        s, day = self.settings, self.schedule["Fajr"].date()
        return day, s["prayed"].get(day.isoformat()), self.tasbih, self.khatma_left(), bool(s["khatma"])

    def model_extras(self) -> dict[str, object]:
        """What the windows need to draw all this."""
        return dict(
            copied_dua=self.copied_dua, reset_armed=self.reset_armed, my_duas=self.settings["my_duas"],
            dua_armed=self.dua_armed, voice_group=self.voice_group, after_counts=self.after_counts, after_name=PRAYER_LABELS_AR[self.after_key],
            adhkar_counts_morning=self.adhkar_counts_morning, adhkar_counts_evening=self.adhkar_counts_evening,
            sender=self.sender, now=self.now, is_due=self.is_due, khatma_days=self.khatma_days, khatma_page=self.khatma_page,
            khatma_armed=self.khatma_armed, khatma_left=self.khatma_left(),
            hijri=self.date_line.split("·")[-1].strip())


HABIT_ACTIONS = ("show_dhikr", "show_dua", "copy_dua", "add_dua", "edit_dua", "delete_dua", "tap_adhkar",
                 "step_adhkar_page", "reset_adhkar", "show_voices", "mark_prayer", "choose_khatma", "start_khatma", "set_page",
                 "finish_portion", "undo_portion", "ask_page", "open_mushaf", "end_khatma", "open_feedback",
                 "feedback_kind", "write_message", "write_contact", "send_feedback")
