"""The prayers that were prayed, and the khatma (reading the whole Quran): rules and data.

Nothing here touches the windowing system or the settings file, so both versions share it.
Pages are those of the Madinah mushaf. Page data: Tanzil.net metadata (CC BY 3.0).
"""

from __future__ import annotations

from bisect import bisect_right
from datetime import date, datetime, timedelta
import math

from prayer_times import OBLIGATORY_PRAYERS

PAGES = 604
KHATMA_DAYS = (7, 15, 30, 60, 90)
REMIND_BEFORE = 30                  # minutes before the time of a prayer ends
KHATMA_FIRST, KHATMA_LAST = 45, 75  # the reminder comes this many minutes after Isha
KEEP_DAYS = 400                     # older marks are dropped
PAGE_URL = "https://quran.com/page/{}"

TRACK_SETTINGS: dict[str, object] = {
    "track_on": True,       # a circle to mark beside each prayer on the widget
    "track_remind": True,   # one card before the time of an unmarked prayer ends
    "prayed": {},           # day -> places in OBLIGATORY_PRAYERS, such as "013"
    "khatma_on": True,      # the bar on the widget
    "khatma_remind": True,
    "khatma": {},
}

SURAHS = (
    "الفاتحة|البقرة|آل عمران|النساء|المائدة|الأنعام|الأعراف|الأنفال|التوبة|يونس|هود|يوسف|الرعد|"
    "إبراهيم|الحجر|النحل|الإسراء|الكهف|مريم|طه|الأنبياء|الحج|المؤمنون|النور|الفرقان|الشعراء|النمل|"
    "القصص|العنكبوت|الروم|لقمان|السجدة|الأحزاب|سبأ|فاطر|يس|الصافات|ص|الزمر|غافر|فصلت|الشورى|الزخرف|"
    "الدخان|الجاثية|الأحقاف|محمد|الفتح|الحجرات|ق|الذاريات|الطور|النجم|القمر|الرحمن|الواقعة|الحديد|"
    "المجادلة|الحشر|الممتحنة|الصف|الجمعة|المنافقون|التغابن|الطلاق|التحريم|الملك|القلم|الحاقة|"
    "المعارج|نوح|الجن|المزمل|المدثر|القيامة|الإنسان|المرسلات|النبأ|النازعات|عبس|التكوير|الانفطار|"
    "المطففين|الانشقاق|البروج|الطارق|الأعلى|الغاشية|الفجر|البلد|الشمس|الليل|الضحى|الشرح|التين|العلق|"
    "القدر|البينة|الزلزلة|العاديات|القارعة|التكاثر|العصر|الهمزة|الفيل|قريش|الماعون|الكوثر|الكافرون|"
    "النصر|المسد|الإخلاص|الفلق|الناس"
).split("|")
# The first page whose top line belongs to each surah, or to one after it.
_SURAH_TOP = (
    1, 2, 50, 77, 107, 128, 151, 177, 187, 208, 222, 236, 249, 256, 262, 268, 282, 294, 305, 313, 322, 332,
    342, 350, 360, 367, 377, 386, 397, 405, 411, 415, 418, 428, 435, 441, 446, 453, 459, 468, 477, 483, 490,
    496, 499, 503, 507, 511, 516, 518, 521, 524, 526, 529, 532, 535, 538, 542, 546, 549, 552, 553, 555, 556,
    558, 560, 562, 565, 567, 569, 571, 572, 574, 576, 578, 579, 581, 582, 584, 585, 586, 587, 588, 590, 590,
    591, 592, 593, 593, 595, 595, 596, 597, 597, 597, 598, 598, 599, 600, 600, 601, 601, 601, 602, 602, 602,
    603, 603, 603, 604, 604, 604, 605, 605)
_JUZ = (1, 22, 42, 62, 82, 102, 121, 142, 162, 182, 201, 222, 242, 262, 282, 302, 322, 342, 362, 382, 402, 422, 442,
        462, 482, 502, 522, 542, 562, 582)


def surah_at(page: int) -> str:
    """The surah at the top of a page."""
    return SURAHS[bisect_right(_SURAH_TOP, page) - 1]


def juz_at(page: int) -> int:
    return bisect_right(_JUZ, page)


# --------------------------------------------------------------------------- prayers
def clean_prayed(raw: object) -> dict[str, str]:
    """day -> sorted places of the marked prayers; damaged entries are dropped."""
    days = {}
    for day, marks in (raw.items() if isinstance(raw, dict) else ()):
        try:
            good = date.fromisoformat(day).isoformat() == day
        except (TypeError, ValueError):
            continue
        marks = "".join(sorted(set(marks) & set("01234"))) if isinstance(marks, str) else ""
        if good and marks:
            days[day] = marks
    return dict(sorted(days.items())[-KEEP_DAYS:])


def marked(prayed: dict[str, str], day: date, key: str) -> bool:
    return str(OBLIGATORY_PRAYERS.index(key)) in prayed.get(day.isoformat(), "")


def flip(prayed: dict[str, str], day: date, key: str) -> dict[str, str]:
    marks = set(prayed.get(day.isoformat(), "")) ^ {str(OBLIGATORY_PRAYERS.index(key))}
    return clean_prayed({**prayed, day.isoformat(): "".join(marks)})


def in_use(prayed: dict[str, str], day: date) -> bool:
    """Someone who never marks a prayer, or stopped, is not reminded to."""
    return any((day - timedelta(days=n)).isoformat() in prayed for n in range(4))


def streak(prayed: dict[str, str], day: date) -> int:
    """Complete days in a row. An unfinished today does not break the row before it."""
    def full(d: date) -> bool:
        return prayed.get(d.isoformat()) == "01234"

    if not full(day):
        day -= timedelta(days=1)
    n = 0
    while full(day - timedelta(days=n)):
        n += 1
    return n


def week_score(prayed: dict[str, str], day: date, due_today: int) -> tuple[int, int]:
    """(prayed, due) in the last seven days, from the first day that was ever marked."""
    first = min(prayed, default=day.isoformat())
    done = due = 0
    for n in range(7):
        d = (day - timedelta(days=n)).isoformat()
        if d >= first:
            done += len(prayed.get(d, ""))
            due += due_today if n == 0 else 5
    return done, max(due, done)


def time_ends(today: dict[str, datetime], key: str) -> datetime:
    """When the time of a prayer ends; for Isha the middle of the night, or a little before midnight."""
    if key == "Isha":
        night = today["Fajr"] + timedelta(days=1) - today["Maghrib"]
        return min(today["Maghrib"] + night / 2, today["Isha"].replace(hour=23, minute=55))
    return today[{"Fajr": "Sunrise", "Dhuhr": "Asr", "Asr": "Maghrib", "Maghrib": "Isha"}[key]]


# --------------------------------------------------------------------------- khatma
def daily_pages(days: int, left: int = PAGES) -> int:
    return math.ceil(left / max(1, days))


def new_khatma(day: str, days: int, page: int = 0) -> dict[str, object]:
    """``page`` is the last page that was read."""
    return roll({"start": day, "days": days, "day": "", "from": page, "page": page, "target": page}, day)


def roll(k: dict[str, object], day: str) -> dict[str, object]:
    """Deal today's portion: what is left, over the days that are left. After the last day the pace stays."""
    if not k or k["day"] == day:
        return k
    left = PAGES - k["page"]
    days = (date.fromisoformat(k["start"]) - date.fromisoformat(day)).days + k["days"]
    portion = daily_pages(days, left) if days > 0 else min(left, daily_pages(k["days"]))
    return {**k, "day": day, "from": k["page"], "target": k["page"] + portion}


def clean_khatma(raw: object) -> dict[str, object]:
    """The saved khatma, or {} when there is none or it is damaged."""
    try:
        k = {name: str(raw[name]) for name in ("start", "day")}
        k.update({name: int(raw[name]) for name in ("days", "from", "page", "target")})
        for name in ("start", "day"):
            date.fromisoformat(k[name])
    except (KeyError, TypeError, ValueError):
        return {}
    ok = 1 <= k["days"] <= 1000 and 0 <= k["from"] <= k["page"] <= PAGES and k["from"] <= k["target"] <= PAGES
    return k if ok else {}


def at_page(k: dict[str, object], page: int) -> dict[str, object]:
    """The reader stopped after this page."""
    page = max(0, min(PAGES, page))
    return {**k, "page": page, "from": min(k["from"], page)}


def last_day(k: dict[str, object]) -> date:
    """The day the khatma ends at its present pace."""
    planned = date.fromisoformat(k["start"]) + timedelta(days=k["days"] - 1)
    day = date.fromisoformat(k["day"])
    if planned >= day:
        return planned
    return day + timedelta(days=daily_pages(daily_pages(k["days"]), PAGES - k["target"]))


def read_number(text: str) -> int | None:
    """A page number as people type it, in Arabic digits too."""
    try:
        return int(str(text).strip())
    except ValueError:
        return None
