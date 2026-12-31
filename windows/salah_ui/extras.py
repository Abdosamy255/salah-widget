"""Texts and rules of the features around the prayer times: adhkar after the prayer, Ramadan,
Friday, the user's own duas and the quick counter.

Nothing here touches the windowing system or the settings file, so both versions share it.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import random

from prayer_times import OBLIGATORY_PRAYERS, gregorian_to_hijri_parts

FRIDAY = 4                       # date.weekday()
AFTER_STEPS = (10, 15, 20, 30)   # minutes between the adhan and the card of the adhkar
FRIDAY_EXTRA = 25                # the sermon makes the Friday prayer end later
SUHOOR_FIRST, SUHOOR_LAST = 45, 15  # the reminder comes this many minutes before Fajr
BEADS = 33
MAX_DUAS, MAX_DUA_LETTERS = 60, 600
KAHF_URL = "https://quran.com/18"

EXTRA_SETTINGS: dict[str, object] = {
    "quiet_fullscreen": True,   # no sound while a film, a game or a presentation fills the screen
    "after_prayer": True,       # a card that opens the adhkar after the prayer
    "after_prayer_min": 20,
    "ramadan": True,            # iftar and suhoor on the widget during the month
    "friday": True,             # Surat al-Kahf, and more salawat among the cards
    "friday_seen": "",
    "hijri_shift": 0,           # days, where the sighting of the moon differs from the calculation
    "tasbih_on": True,          # the counter at the bottom of the widget
    "tasbih": {},
    "after_progress": {},
    "my_duas": [],
}

IFTAR_DUA = "ذَهَبَ الظَّمَأُ، وَابْتَلَّتِ الْعُرُوقُ، وَثَبَتَ الْأَجْرُ إِنْ شَاءَ اللَّهُ"  # Abu Dawud 2357

_TAHLIL = ("لَا إِلَهَ إِلَّا اللَّهُ وَحْدَهُ لَا شَرِيكَ لَهُ، لَهُ الْمُلْكُ وَلَهُ الْحَمْدُ "
           "وَهُوَ عَلَى كُلِّ شَيْءٍ قَدِيرٌ")


def after_prayer_adhkar(ayat_al_kursi: str) -> tuple[tuple[str, str, int], ...]:
    """(title, text, count), checked against dorar.net/azkar (chapter of the adhkar after the prayer)."""
    return (
        ("الاستغفار", "أَسْتَغْفِرُ اللَّهَ", 3),
        ("اللهم أنت السلام",
         "اللَّهُمَّ أَنْتَ السَّلَامُ وَمِنْكَ السَّلَامُ، تَبَارَكْتَ يَا ذَا الْجَلَالِ وَالْإِكْرَامِ", 1),
        ("لا مانع لما أعطيت",
         _TAHLIL + "، اللَّهُمَّ لَا مَانِعَ لِمَا أَعْطَيْتَ، وَلَا مُعْطِيَ لِمَا مَنَعْتَ، "
         "وَلَا يَنْفَعُ ذَا الْجَدِّ مِنْكَ الْجَدُّ", 1),
        ("مخلصين له الدين",
         _TAHLIL + "، لَا حَوْلَ وَلَا قُوَّةَ إِلَّا بِاللَّهِ، لَا إِلَهَ إِلَّا اللَّهُ، وَلَا نَعْبُدُ إِلَّا إِيَّاهُ، "
         "لَهُ النِّعْمَةُ وَلَهُ الْفَضْلُ وَلَهُ الثَّنَاءُ الْحَسَنُ، لَا إِلَهَ إِلَّا اللَّهُ مُخْلِصِينَ لَهُ الدِّينَ "
         "وَلَوْ كَرِهَ الْكَافِرُونَ", 1),
        ("التسبيح", "سُبْحَانَ اللَّهِ", 33),
        ("التحميد", "الْحَمْدُ لِلَّهِ", 33),
        ("التكبير", "اللَّهُ أَكْبَرُ", 33),
        ("تمام المئة", _TAHLIL, 1),
        ("آية الكرسي", ayat_al_kursi, 1),
        ("المعوّذات",
         "قراءة سورة الإخلاص (قُلْ هُوَ اللَّهُ أَحَدٌ)، وسورة الفلق (قُلْ أَعُوذُ بِرَبِّ الْفَلَقِ)، "
         "وسورة الناس (قُلْ أَعُوذُ بِرَبِّ النَّاسِ)", 1),
        ("اللهم أعنّي", "اللَّهُمَّ أَعِنِّي عَلَى ذِكْرِكَ وَشُكْرِكَ وَحُسْنِ عِبَادَتِكَ", 1),
    )


# --------------------------------------------------------------------------- Ramadan
def ramadan_day(day: date, shift: int = 0) -> int:
    """1..30 in Ramadan, otherwise 0."""
    _, month, n = gregorian_to_hijri_parts(day + timedelta(days=shift))
    return n if month == 9 else 0


def meal(key: str, at: datetime, shift: int = 0) -> str:
    """What the next prayer means for someone who fasts: "iftar", "suhoor" or nothing."""
    name = {"Maghrib": "iftar", "Fajr": "suhoor"}.get(key, "")
    return name if name and ramadan_day(at.date(), shift) else ""


# --------------------------------------------------------------------------- after the prayer
def last_prayer(now: datetime, today: dict[str, datetime]) -> tuple[str, str]:
    """(prayer key, id of this very prayer) of the prayer whose time came last."""
    for key in reversed(OBLIGATORY_PRAYERS):
        if today[key] <= now:
            return key, f"{today[key].date().isoformat()}:{key}"
    return "Isha", f"{(now.date() - timedelta(days=1)).isoformat()}:Isha"


def load_counts(raw: object, tag: str, items) -> dict[int, int]:
    """Counts that were saved under ``tag``; anything else, damaged data too, starts from zero."""
    saved = raw.get("counts") if isinstance(raw, dict) and raw.get("tag") == tag else None
    counts = {}
    for key, value in (saved.items() if isinstance(saved, dict) else ()):
        try:
            i, n = int(key), int(value)
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(items) and n > 0:
            counts[i] = min(n, items[i][2])
    return counts


def load_tasbih(raw: object, day: str) -> int:
    try:
        return max(0, min(99_999, int(raw["count"]))) if raw["day"] == day else 0
    except (KeyError, TypeError, ValueError):
        return 0


# --------------------------------------------------------------------------- the user's own duas
def clean_dua(text: object) -> str:
    """One line of words that fit in a card."""
    words = []
    for word in str(text).split():
        words += [word[i:i + 40] for i in range(0, len(word), 40)]
    return " ".join(words)[:MAX_DUA_LETTERS].strip()


def clean_duas(raw: object) -> list[str]:
    texts = [clean_dua(t) for t in raw if isinstance(t, str)] if isinstance(raw, list) else []
    return list(dict.fromkeys(t for t in texts if t))[:MAX_DUAS]


def deal_reminders(pool, mine, salawat, rng=random) -> list[tuple[str, str, str]]:
    """The order of the floating cards. The last one is shown first.

    ``pool`` is shuffled, so nothing in it repeats. Every fourth card is one of the user's own,
    and with ``salawat`` (on Fridays) every second one is a salawat.
    """
    base = list(pool)
    rng.shuffle(base)
    if salawat:
        base = [card for one in base for card in (one, rng.choice(salawat))]
    if not mine:
        return base
    own = [("دعائي", text, "book") for text in mine]
    rng.shuffle(own)
    deck = []
    for i, card in enumerate(base):
        if i % 3 == 0:
            deck.append(own[i // 3 % len(own)])
        deck.append(card)
    return deck[::-1]
