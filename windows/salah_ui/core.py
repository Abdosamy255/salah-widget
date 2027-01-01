"""Settings, startup registration, icon, chime and texts: everything without a window."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import math
import os
import struct
import subprocess
import sys
import threading
import time
import winreg

import adhan
from prayer_times import CITIES, OBLIGATORY_PRAYERS, calculate_prayer_times

from .extras import EXTRA_SETTINGS, after_prayer_adhkar, clean_duas
from .track import TRACK_SETTINGS, clean_khatma, clean_prayed

FROZEN = bool(getattr(sys, "frozen", False))
SCRIPT_DIR = (os.path.dirname(os.path.abspath(sys.executable)) if FROZEN
              else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP_SCRIPT = os.path.join(SCRIPT_DIR, "salah_widget_app.pyw")
# A packaged .exe may live in a read-only folder, so its data goes to the user profile.
DATA_DIR = (os.path.join(os.environ.get("LOCALAPPDATA", SCRIPT_DIR), "SalahWidget") if FROZEN else SCRIPT_DIR)
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
LOG_PATH = os.path.join(DATA_DIR, "salah_widget.log")
ICON_PATH = os.path.join(DATA_DIR, "tray.ico")

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_REG_NAME = "SalahDesktopWidget"
ASSET = "SalahWidget-Windows.exe"  # the file of a release that belongs to this version
ADHAN_DIR = os.path.join(DATA_DIR, "adhan_audio")
SOUNDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sounds")
SOUND_TYPE = ".mp3"  # what Windows can play without extra parts
NEW_EXE, OLD_EXE = sys.executable + ".new", sys.executable + ".old"
STARTUP_LABEL = "التشغيل مع ويندوز"

AZKAR_LIST: tuple[tuple[str, str], ...] = (
    ("صلاة على النبي ﷺ", "اللَّهُمَّ صَلِّ وَسَلِّمْ وَبَارِكْ عَلَى نَبِيِّنَا مُحَمَّدٍ ﷺ"),
    ("صلاة على النبي ﷺ", "اللَّهُمَّ صَلِّ عَلَى مُحَمَّدٍ وَعَلَى آلِ مُحَمَّدٍ كَمَا صَلَّيْتَ عَلَى إِبْرَاهِيمَ"),
    ("ذكر الله", "سُبْحَانَ اللَّهِ وَبِحَمْدِهِ، سُبْحَانَ اللَّهِ الْعَظِيمِ"),
    ("استغفار", "أَسْتَغْفِرُ اللَّهَ الْعَظِيمَ وَأَتُوبُ إِلَيْهِ"),
    ("كنز من الجنة", "لَا حَوْلَ وَلَا قُوَّةَ إِلَّا بِاللَّهِ الْعَلِيِّ الْعَظِيمِ"),
    ("توحيد", "لَا إِلَهَ إِلَّا اللَّهُ وَحْدَهُ لَا شَرِيكَ لَهُ، لَهُ الْمُلْكُ وَلَهُ الْحَمْدُ وَهُوَ عَلَى كُلِّ شَيْءٍ قَدِيرٌ"),
    ("الباقيات الصالحات", "سُبْحَانَ اللَّهِ، وَالْحَمْدُ لِلَّهِ، وَلَا إِلَهَ إِلَّا اللَّهُ، وَاللَّهُ أَكْبَرُ"),
    ("دعاء عظيم", "اللَّهُمَّ أَعِنِّي عَلَى ذِكْرِكَ وَشُكْرِكَ وَحُسْنِ عِبَادَتِكَ"),
    ("تفريج الهم", "لَا إِلَهَ إِلَّا أَنْتَ سُبْحَانَكَ إِنِّي كُنْتُ مِنَ الظَّالِمِينَ"),
    ("توكل على الله", "حَسْبِيَ اللَّهُ لَا إِلَهَ إِلَّا هُوَ عَلَيْهِ تَوَكَّلْتُ وَهُوَ رَبُّ الْعَرْشِ الْعَظِيمِ"),
    ("صلاة على النبي ﷺ", "صَلَّى اللَّهُ عَلَى مُحَمَّدٍ، صَلَّى اللَّهُ عَلَيْهِ وَسَلَّمَ"),
    ("استغفار", "رَبِّ اغْفِرْ لِي وَتُبْ عَلَيَّ إِنَّكَ أَنْتَ التَّوَّابُ الرَّحِيمُ"),
    ("دعاء التوفيق", "يَا حَيُّ يَا قَيُّومُ بِرَحْمَتِكَ أَسْتَغِيثُ أَصْلِحْ لِي شَأْنِي كُلَّهُ"),
    ("ذكر الله", "الْحَمْدُ لِلَّهِ حَمْدًا كَثِيرًا طَيِّبًا مُبَارَكًا فِيهِ"),
    ("دعاء العلم", "اللَّهُمَّ انْفَعْنِي بِمَا عَلَّمْتَنِي وَعَلِّمْنِي مَا يَنْفَعُنِي وَزِدْنِي عِلْمًا"),
    ("صلاة على النبي ﷺ", "عَطِّرْ لِسَانَكَ بِالصَّلَاةِ عَلَى النَّبِيِّ ﷺ"),
)

# Curated authentic Prophetic & Quranic Duas organized by theme:
# (short_tab_label, full_category_title, tuple of (dua_text, source_label))
DUAS_CATEGORIES: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    (
        "الحزن",
        "أدعية إزالة الهمّ والحزن",
        (
            (
                "اللَّهُمَّ إِنِّي عَبْدُكَ، ابْنُ عَبْدِكَ، ابْنُ أَمَتِكَ، نَاصِيَتِي بِيَدِكَ، مَاضٍ فِيَّ حُكْمُكَ، عَدْلٌ فِيَّ قَضَاؤُكَ، أَسْأَلُكَ بِكُلِّ اسْمٍ هُوَ لَكَ، سَمَّيْتَ بِهِ نَفْسَكَ، أَوْ أَنْزَلْتَهُ فِي كِتَابِكَ، أَوْ عَلَّمْتَهُ أَحَدًا مِنْ خَلْقِكَ، أَوِ اسْتَأْثَرْتَ بِهِ فِي عِلْمِ الْغَيْبِ عِنْدَكَ، أَنْ تَجْعَلَ الْقُرْآنَ رَبِيعَ قَلْبِي، وَنُورَ صَدْرِي، وَجَلَاءَ حُزْنِي، وَذَهَابَ هَمِّي",
                "دعاء الهمّ والحزن · رواه أحمد",
            ),
            (
                "اللَّهُمَّ إِنِّي أَعُوذُ بِكَ مِنَ الْهَمِّ وَالْحَزَنِ، وَالْعَجْزِ وَالْكَسَلِ، وَالْبُخْلِ وَالْجُبْنِ، وَضَلَعِ الدَّيْنِ وَغَلَبَةِ الرِّجَالِ",
                "صحيح البخاري",
            ),
            (
                "اللَّهُمَّ رَحْمَتَكَ أَرْجُو فَلَا تَكِلْنِي إِلَى نَفْسِي طَرْفَةَ عَيْنٍ، وَأَصْلِحْ لِي شَأْنِي كُلَّهُ، لَا إِلَهَ إِلَّا أَنْتَ",
                "سنن أبي داود",
            ),
            (
                "حَسْبِيَ اللَّهُ لَا إِلَهَ إِلَّا هُوَ عَلَيْهِ تَوَكَّلْتُ وَهُوَ رَبُّ الْعَرْشِ الْعَظِيمِ",
                "قرآن كريم · سورة التوبة",
            ),
        ),
    ),
    (
        "فك الكرب",
        "أدعية فك الكرب والضيق",
        (
            (
                "لَا إِلَهَ إِلَّا اللَّهُ الْعَظِيمُ الْحَلِيمُ، لَا إِلَهَ إِلَّا اللَّهُ رَبُّ الْعَرْشِ الْعَظِيمِ، لَا إِلَهَ إِلَّا اللَّهُ رَبُّ السَّمَاوَاتِ وَرَبُّ الْأَرْضِ وَرَبُّ الْعَرْشِ الْكَرِيمِ",
                "دعاء الكرب · متفق عليه",
            ),
            (
                "لَا إِلَهَ إِلَّا أَنْتَ سُبْحَانَكَ إِنِّي كُنْتُ مِنَ الظَّالِمِينَ",
                "دعوة ذي النون · قرآن كريم",
            ),
            (
                "يَا حَيُّ يَا قَيُّومُ بِرَحْمَتِكَ أَسْتَغِيثُ، أَصْلِحْ لِي شَأْنِي كُلَّهُ، وَلَا تَكِلْنِي إِلَى نَفْسِي طَرْفَةَ عَيْنٍ",
                "حديث صحيح",
            ),
            (
                "اللَّهُمَّ إِنِّي وَكَّلْتُكَ أَمْرِي فَكُنْ لِي خَيْرَ وَكِيلٍ، وَدَبِّرْ لِي أَمْرِي فَإِنِّي لَا أُحْسِنُ التَّدْبِيرَ",
                "دعاء مأثور",
            ),
        ),
    ),
    (
        "الامتحان",
        "أدعية المذاكرة والامتحان",
        (
            (
                "اللَّهُمَّ إِنِّي أَسْتَوْدِعُكَ مَا قَرَأْتُ وَمَا حَفِظْتُ وَمَا تَعَلَّمْتُ، فَرُدَّهُ إِلَيَّ عِنْدَ حَاجَتِي إِلَيْهِ، إِنَّكَ عَلَى كُلِّ شَيْءٍ قَدِيرٌ",
                "دعاء بعد المذاكرة",
            ),
            (
                "اللَّهُمَّ إِنِّي أَسْأَلُكَ فَهْمَ النَّبِيِّينَ، وَحِفْظَ الْمُرْسَلِينَ، وَالْمَلَائِكَةِ الْمُقَرَّبِينَ، اللَّهُمَّ افْتَحْ عَلَيَّ فُتُوحَ الْعَارِفِينَ",
                "دعاء قبل المذاكرة",
            ),
            (
                "رَبِّ أَدْخِلْنِي مُدْخَلَ صِدْقٍ وَأَخْرِجْنِي مُخْرَجَ صِدْقٍ، وَاجْعَلْ لِي مِنْ لَدُنْكَ سُلْطَانًا نَصِيرًا، اللَّهُمَّ لَا سَهْلَ إِلَّا مَا جَعَلْتَهُ سَهْلًا، وَأَنْتَ تَجْعَلُ الْحَزْنَ إِذَا شِئْتَ سَهْلًا",
                "دعاء دخول الامتحان",
            ),
            (
                "اللَّهُمَّ يَا مُعَلِّمَ إِبْرَاهِيمَ عَلِّمْنِي، وَيَا مُفَهِّمَ سُلَيْمَانَ فَهِّمْنِي، وَيَا جَامِعَ النَّاسِ لِيَوْمٍ لَا رَيْبَ فِيهِ اجْمَعْ عَلَيَّ ضَالَّتِي",
                "دعاء عند النسيان",
            ),
        ),
    ),
    (
        "الرزق",
        "أدعية الرزق والبركة",
        (
            (
                "اللَّهُمَّ رَبَّ السَّمَاوَاتِ وَرَبَّ الْأَرْضِ وَرَبَّ الْعَرْشِ الْعَظِيمِ، رَبَّنَا وَرَبَّ كُلِّ شَيْءٍ، فَالِقَ الْحَبِّ وَالنَّوَى، وَمُنْزِلَ التَّوْرَاةِ وَالْإِنْجِيلِ وَالْفُرْقَانِ، أَعُوذُ بِكَ مِنْ شَرِّ كُلِّ شَيْءٍ أَنْتَ آخِذٌ بِنَاصِيَتِهِ، اللَّهُمَّ أَنْتَ الْأَوَّلُ فَلَيْسَ قَبْلَكَ شَيْءٌ، وَأَنْتَ الْآخِرُ فَلَيْسَ بَعْدَكَ شَيْءٌ، وَأَنْتَ الظَّاهِرُ فَلَيْسَ فَوْقَكَ شَيْءٌ، وَأَنْتَ الْبَاطِنُ فَلَيْسَ دُونَكَ شَيْءٌ، اقْضِ عَنَّا الدَّيْنَ، وَأَغْنِنَا مِنَ الْفَقْرِ",
                "صحيح مسلم",
            ),
            (
                "اللَّهُمَّ إِنْ كَانَ رِزْقِي فِي السَّمَاءِ فَأَنْزِلْهُ، وَإِنْ كَانَ فِي الْأَرْضِ فَأَخْرِجْهُ، وَإِنْ كَانَ بَعِيدًا فَقَرِّبْهُ، وَإِنْ كَانَ قَلِيلًا فَكَثِّرْهُ، وَإِنْ كَانَ كَثِيرًا فَبَارِكْ لِي فِيهِ",
                "دعاء سعة الرزق",
            ),
            (
                "اللَّهُمَّ اكْفِنِي بِحَلَالِكَ عَنْ حَرَامِكَ، وَأَغْنِنِي بِفَضْلِكَ عَمَّنْ سِوَاكَ",
                "سنن الترمذي",
            ),
            (
                "اللَّهُمَّ إِنِّي أَسْأَلُكَ عِلْمًا نَافِعًا، وَرِزْقًا طَيِّبًا، وَعَمَلًا مُتَقَبَّلًا",
                "سنن ابن ماجه",
            ),
        ),
    ),
    (
        "جوامع",
        "جوامع الدعاء وراحة البال",
        (
            (
                "اللَّهُمَّ إِنِّي أَسْأَلُكَ مِنَ الْخَيْرِ كُلِّهِ عَاجِلِهِ وَآجِلِهِ، مَا عَلِمْتُ مِنْهُ وَمَا لَمْ أَعْلَمْ، وَأَعُوذُ بِكَ مِنَ الشَّرِّ كُلِّهِ عَاجِلِهِ وَآجِلِهِ، مَا عَلِمْتُ مِنْهُ وَمَا لَمْ أَعْلَمْ",
                "جوامع الخير · ابن ماجه",
            ),
            (
                "اللَّهُمَّ إِنِّي أَسْأَلُكَ رَاحَةَ الْبَالِ، وَسَكِينَةَ النَّفْسِ، وَانْشِرَاحَ الصَّدْرِ، وَتَيْسِيرَ الْأَمْرِ",
                "دعاء راحة البال",
            ),
            (
                "رَبِّ ارْحَمْهُمَا كَمَا رَبَّيَانِي صَغِيرًا، رَبَّنَا هَبْ لَنَا مِنْ أَزْوَاجِنَا وَذُرِّيَّاتِنَا قُرَّةَ أَعْيُنٍ وَاجْعَلْنَا لِلْمُتَّقِينَ إِمَامًا",
                "للوالدين والأهل · قرآن كريم",
            ),
            (
                "رَبَّنَا آتِنَا فِي الدُّنْيَا حَسَنَةً وَفِي الْآخِرَةِ حَسَنَةً وَقِنَا عَذَابَ النَّارِ",
                "قرآن كريم",
            ),
        ),
    ),
)

ALL_DUAS: tuple[tuple[str, str], ...] = tuple(
    (full_title, body)
    for _, full_title, items in DUAS_CATEGORIES
    for body, _ in items
)

# Authentic Morning & Evening Adhkar: (title, arabic_text, target_count)
_SHARED_ADHKAR_HEAD: tuple[tuple[str, str, int], ...] = (
    (
        "آية الكرسي",
        "اللَّهُ لَا إِلَهَ إِلَّا هُوَ الْحَيُّ الْقَيُّومُ، لَا تَأْخُذُهُ سِنَةٌ وَلَا نَوْمٌ، لَهُ مَا فِي السَّمَاوَاتِ وَمَا فِي الْأَرْضِ، مَنْ ذَا الَّذِي يَشْفَعُ عِنْدَهُ إِلَّا بِإِذْنِهِ، يَعْلَمُ مَا بَيْنَ أَيْدِيهِمْ وَمَا خَلْفَهُمْ، وَلَا يُحِيطُونَ بِشَيْءٍ مِنْ عِلْمِهِ إِلَّا بِمَا شَاءَ، وَسِعَ كُرْسِيُّهُ السَّمَاوَاتِ وَالْأَرْضَ، وَلَا يَئُودُهُ حِفْظُهُمَا، وَهُوَ الْعَلِيُّ الْعَظِيمُ",
        1,
    ),
    (
        "سيد الاستغفار",
        "اللَّهُمَّ أَنْتَ رَبِّي لَا إِلَهَ إِلَّا أَنْتَ، خَلَقْتَنِي وَأَنَا عَبْدُكَ، وَأَنَا عَلَى عَهْدِكَ وَوَعْدِكَ مَا اسْتَطَعْتُ، أَعُوذُ بِكَ مِنْ شَرِّ مَا صَنَعْتُ، أَبُوءُ لَكَ بِنِعْمَتِكَ عَلَيَّ، وَأَبُوءُ بِذَنْبِي فَاغْفِرْ لِي فَإِنَّهُ لَا يَغْفِرُ الذُّنُوبَ إِلَّا أَنْتَ",
        1,
    ),
)

_SHARED_ADHKAR_TAIL: tuple[tuple[str, str, int], ...] = (
    (
        "المعوّذات الثلاث",
        "قراءة سورة الإخلاص (قُلْ هُوَ اللَّهُ أَحَدٌ)، وسورة الفلق (قُلْ أَعُوذُ بِرَبِّ الْفَلَقِ)، وسورة الناس (قُلْ أَعُوذُ بِرَبِّ النَّاسِ)",
        3,
    ),
    (
        "التحصين من كل سوء",
        "بِسْمِ اللَّهِ الَّذِي لَا يَضُرُّ مَعَ اسْمِهِ شَيْءٌ فِي الْأَرْضِ وَلَا فِي السَّمَاءِ وَهُوَ السَّمِيعُ الْعَلِيمُ",
        3,
    ),
    (
        "الرضا بالله",
        "رَضِيتُ بِاللَّهِ رَبًّا، وَبِالْإِسْلَامِ دِينًا، وَبِمُحَمَّدٍ ﷺ نَبِيًّا",
        3,
    ),
    (
        "دعاء العافية",
        "اللَّهُمَّ عَافِنِي فِي بَدَنِي، اللَّهُمَّ عَافِنِي فِي سَمْعِي، اللَّهُمَّ عَافِنِي فِي بَصَرِي، لَا إِلَهَ إِلَّا أَنْتَ",
        3,
    ),
    (
        "الاستغاثة وإصلاح الشأن",
        "يَا حَيُّ يَا قَيُّومُ بِرَحْمَتِكَ أَسْتَغِيثُ، أَصْلِحْ لِي شَأْنِي كُلَّهُ، وَلَا تَكِلْنِي إِلَى نَفْسِي طَرْفَةَ عَيْنٍ",
        1,
    ),
    (
        "كفاية الهمّ",
        "حَسْبِيَ اللَّهُ لَا إِلَهَ إِلَّا هُوَ عَلَيْهِ تَوَكَّلْتُ وَهُوَ رَبُّ الْعَرْشِ الْعَظِيمِ",
        7,
    ),
    (
        "الصلاة على النبي ﷺ",
        "اللَّهُمَّ صَلِّ وَسَلِّمْ وَبَارِكْ عَلَى نَبِيِّنَا مُحَمَّدٍ ﷺ",
        10,
    ),
    (
        "التسبيح والتحميد",
        "سُبْحَانَ اللَّهِ وَبِحَمْدِهِ",
        100,
    ),
)

MORNING_ADHKAR: tuple[tuple[str, str, int], ...] = (
    *_SHARED_ADHKAR_HEAD,
    (
        "أصبحنا وأصبح الملك لله",
        "أَصْبَحْنَا وَأَصْبَحَ الْمُلْكُ لِلَّهِ، وَالْحَمْدُ لِلَّهِ، لَا إِلَهَ إِلَّا اللَّهُ وَحْدَهُ لَا شَرِيكَ لَهُ، لَهُ الْمُلْكُ وَلَهُ الْحَمْدُ وَهُوَ عَلَى كُلِّ شَيْءٍ قَدِيرٌ، رَبِّ أَسْأَلُكَ خَيْرَ مَا فِي هَذَا الْيَوْمِ وَخَيْرَ مَا بَعْدَهُ، وَأَعُوذُ بِكَ مِنْ شَرِّ مَا فِي هَذَا الْيَوْمِ وَشَرِّ مَا بَعْدَهُ",
        1,
    ),
    (
        "اللهم بك أصبحنا",
        "اللَّهُمَّ بِكَ أَصْبَحْنَا، وَبِكَ أَمْسَيْنَا، وَبِكَ نَحْيَا، وَبِكَ نَمُوتُ، وَإِلَيْكَ النُّشُورُ",
        1,
    ),
    *_SHARED_ADHKAR_TAIL,
)

EVENING_ADHKAR: tuple[tuple[str, str, int], ...] = (
    *_SHARED_ADHKAR_HEAD,
    (
        "أمسينا وأمسى الملك لله",
        "أَمْسَيْنَا وَأَمْسَى الْمُلْكُ لِلَّهِ، وَالْحَمْدُ لِلَّهِ، لَا إِلَهَ إِلَّا اللَّهُ وَحْدَهُ لَا شَرِيكَ لَهُ، لَهُ الْمُلْكُ وَلَهُ الْحَمْدُ وَهُوَ عَلَى كُلِّ شَيْءٍ قَدِيرٌ، رَبِّ أَسْأَلُكَ خَيْرَ مَا فِي هَذِهِ اللَّيْلَةِ وَخَيْرَ مَا بَعْدَهَا، وَأَعُوذُ بِكَ مِنْ شَرِّ مَا فِي هَذِهِ اللَّيْلَةِ وَشَرِّ مَا بَعْدَهَا",
        1,
    ),
    (
        "اللهم بك أمسينا",
        "اللَّهُمَّ بِكَ أَمْسَيْنَا، وَبِكَ أَصْبَحْنَا، وَبِكَ نَحْيَا، وَبِكَ نَمُوتُ، وَإِلَيْكَ الْمَصِيرُ",
        1,
    ),
    *_SHARED_ADHKAR_TAIL,
)

AFTER_ADHKAR = after_prayer_adhkar(_SHARED_ADHKAR_HEAD[0][1])


# ---------------------------------------------------------------------------
# Daily progress of the morning and evening adhkar
# ---------------------------------------------------------------------------
def adhkar_day(now: datetime, fajr: datetime) -> str:
    """The day a count belongs to. It starts at Fajr, so finishing the evening
    adhkar after midnight still counts for the evening that just passed."""
    return (now.date() if now >= fajr else now.date() - timedelta(days=1)).isoformat()


def is_evening_period(now: datetime, fajr: datetime, asr: datetime) -> bool:
    """Evening adhkar run from Asr until the next Fajr."""
    return now >= asr or now < fajr


def finished_count(items: tuple[tuple[str, str, int], ...], counts: dict[int, int]) -> int:
    return sum(counts.get(i, 0) >= target for i, (_, _, target) in enumerate(items))


def dump_adhkar_progress(day: str, morning: dict[int, int], evening: dict[int, int]) -> dict[str, object]:
    return {"day": day, "morning": {str(i): n for i, n in morning.items()},
            "evening": {str(i): n for i, n in evening.items()}}


def load_adhkar_progress(raw: object, day: str) -> tuple[dict[int, int], dict[int, int]]:
    """Return (morning, evening) counts saved for ``day``; anything else starts from zero."""
    result: list[dict[int, int]] = []
    for name, items in (("morning", MORNING_ADHKAR), ("evening", EVENING_ADHKAR)):
        counts: dict[int, int] = {}
        saved = raw.get(name) if isinstance(raw, dict) and raw.get("day") == day else None
        for key, value in (saved.items() if isinstance(saved, dict) else ()):
            try:
                i, n = int(key), int(value)
            except (TypeError, ValueError):
                continue
            if 0 <= i < len(items) and n > 0:
                counts[i] = min(n, items[i][2])
        result.append(counts)
    return result[0], result[1]


def reminder_pool(include_duas: bool) -> list[tuple[str, str, str]]:
    """Everything the floating reminder can show as (title, text, icon), without repeats."""
    pool = {body: (title, body, "beads") for title, body in AZKAR_LIST}
    if include_duas:
        for title, body in ALL_DUAS:
            pool.setdefault(body, (title, body, "book"))
    return list(pool.values())


def reading_seconds(text: str) -> float:
    """How long a reminder stays up: long enough to read it calmly."""
    letters = sum(ch.isalpha() for ch in text)  # vowel marks are not letters
    return max(9.0, min(34.0, 5.0 + letters / 9))


def copy_text_to_clipboard(text: str) -> bool:
    """Copy Unicode text to Windows clipboard using 64-bit safe Win32 calls."""
    import ctypes
    from ctypes import wintypes

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GlobalAlloc.argtypes, k32.GlobalAlloc.restype = [wintypes.UINT, ctypes.c_size_t], ctypes.c_void_p
    k32.GlobalLock.argtypes, k32.GlobalLock.restype = [ctypes.c_void_p], ctypes.c_void_p
    k32.GlobalUnlock.argtypes, k32.GlobalUnlock.restype = [ctypes.c_void_p], wintypes.BOOL
    u32.OpenClipboard.argtypes, u32.OpenClipboard.restype = [wintypes.HWND], wintypes.BOOL
    u32.EmptyClipboard.argtypes, u32.EmptyClipboard.restype = [], wintypes.BOOL
    u32.SetClipboardData.argtypes, u32.SetClipboardData.restype = [wintypes.UINT, ctypes.c_void_p], ctypes.c_void_p
    u32.CloseClipboard.argtypes, u32.CloseClipboard.restype = [], wintypes.BOOL

    encoded = text.encode("utf-16-le") + b"\x00\x00"
    for _ in range(6):  # another program may hold the clipboard for a moment
        if u32.OpenClipboard(None):
            break
        time.sleep(0.015)
    else:
        return False
    try:
        u32.EmptyClipboard()
        h_mem = k32.GlobalAlloc(0x0002, len(encoded))
        if not h_mem:
            return False
        ptr = k32.GlobalLock(h_mem)
        if not ptr:
            return False
        try:
            ctypes.memmove(ptr, encoded, len(encoded))
        finally:
            k32.GlobalUnlock(h_mem)
        return bool(u32.SetClipboardData(13, h_mem))
    finally:
        u32.CloseClipboard()


def log_msg(msg: str) -> None:
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 256_000:
            os.replace(LOG_PATH, LOG_PATH + ".old")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Icon
# ---------------------------------------------------------------------------
def ensure_tray_icon(icon_path: str) -> str:
    """Create the multi-size app icon if the file is missing."""
    if os.path.exists(icon_path):
        return icon_path
    from .gfx import Canvas
    from .views import draw_app_icon

    sizes = (16, 20, 24, 32, 40, 48, 64, 128)
    images = []
    for size in sizes:
        canvas = Canvas(size, size)
        draw_app_icon(canvas, size)
        raw = canvas.pixels()
        rows = [bytearray(raw[y * size * 4:(y + 1) * size * 4]) for y in range(size)]
        for row in rows:  # icons store straight alpha, the canvas is premultiplied
            for i in range(0, len(row), 4):
                a = row[i + 3]
                if 0 < a < 255:
                    for c in range(i, i + 3):
                        row[c] = min(255, row[c] * 255 // a)
        mask = bytes(((size + 31) // 32) * 4 * size)
        header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, size * size * 4 + len(mask), 0, 0, 0, 0)
        images.append(header + b"".join(reversed(rows)) + mask)
        canvas.close()
    offset = 6 + 16 * len(sizes)
    entries = b""
    for size, image in zip(sizes, images):
        entries += struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(image), offset)
        offset += len(image)
    with open(icon_path, "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, len(sizes)) + entries + b"".join(images))
    return icon_path


# ---------------------------------------------------------------------------
# Settings and Windows startup
# ---------------------------------------------------------------------------
DEFAULT_SETTINGS: dict[str, object] = {
    "city": "القاهرة",
    "lat": 30.0444,
    "lng": 31.2357,
    "auto_location": True,
    "asr_hanafi": False,
    "minute_offset": 0,
    "always_on_top": False,
    "locked": False,
    "compact": False,
    "theme": "emerald",
    "glass": 0.78,
    "widget_size": 1.0,
    "alert_adhan": True,
    "alert_pre_10m": True,
    "alert_sound": True,
    "voice_alerts": True,    # a voice says which prayer is near and when its time comes
    "adhan_voice": "",       # an id of adhan.VOICES, adhan.OWN, or "" for no adhan
    "adhan_file": "",        # the user's own recording, for adhan.OWN
    "adhan_fajr": False,     # off at first: the computer may be on while the house sleeps
    "adhan_volume": 0.8,
    "adhan_offered": False,  # the user was told once that the adhan can be heard
    "dhikr_enabled": True,
    "include_duas_in_dhikr": True,
    "dhikr_interval_min": 20,
    "check_updates": True,
    "update_seen": "",       # the newest version the user was told about
    "last_version": "",      # the version that ran last, to say when an update is done
    "adhkar_progress": {},
    "pos_x": None,
    "pos_y": None,
    **EXTRA_SETTINGS,
    **TRACK_SETTINGS,
}


def load_settings(path: str = SETTINGS_PATH) -> dict[str, object]:
    cfg = dict(DEFAULT_SETTINGS)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update(data)
    except (OSError, ValueError):
        pass
    # A hand-edited or damaged value falls back to its default instead of crashing.
    for key, low, high in (("minute_offset", -15, 15), ("dhikr_interval_min", 5, 240), ("glass", 0.55, 1.0),
                           ("adhan_volume", 0.1, 1.0), ("widget_size", 0.7, 1.6),
                           ("after_prayer_min", 5, 60), ("hijri_shift", -2, 2)):
        kind = type(DEFAULT_SETTINGS[key])
        try:
            cfg[key] = kind(max(low, min(high, kind(cfg[key]))))
        except (TypeError, ValueError):
            cfg[key] = DEFAULT_SETTINGS[key]
    try:
        cfg["lat"], cfg["lng"] = float(cfg["lat"]), float(cfg["lng"])
    except (TypeError, ValueError):
        cfg["lat"], cfg["lng"] = CITIES.get(str(cfg.get("city")), CITIES["القاهرة"])
    cfg["my_duas"] = clean_duas(cfg["my_duas"])
    cfg["prayed"], cfg["khatma"] = clean_prayed(cfg["prayed"]), clean_khatma(cfg["khatma"])
    return cfg


def save_settings(cfg: dict[str, object], path: str = SETTINGS_PATH) -> None:
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except OSError:
        log_msg("Could not save settings")


def is_startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, APP_REG_NAME)
            return True
    except OSError:
        return False


def app_command() -> list[str]:
    """How to start this app again: the packaged .exe, or pythonw with this script."""
    if FROZEN:
        return [sys.executable]
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return [pythonw if os.path.exists(pythonw) else sys.executable, APP_SCRIPT]


def set_startup_enabled(enable: bool) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                command = " ".join(f'"{part}"' for part in app_command())
                winreg.SetValueEx(key, APP_REG_NAME, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, APP_REG_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def repair_startup() -> None:
    """Windows keeps the path that was registered. When that file is gone, because the
    .exe was moved out of Downloads for example, point the entry at the running copy."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            command = str(winreg.QueryValueEx(key, APP_REG_NAME)[0])
    except OSError:
        return  # not registered
    parts = [part for part in command.split('"') if part.strip()]
    if not all(os.path.exists(part) for part in parts):
        set_startup_enabled(True)


# ---------------------------------------------------------------------------
# Updates
# ---------------------------------------------------------------------------
def _patiently(action, *args, seconds: float = 8.0, **options):
    """A virus scanner holds a new file for a moment, and then Windows refuses to move or start it."""
    end = time.monotonic() + seconds
    while True:
        try:
            return action(*args, **options)
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.25)


def replace_running_exe() -> None:
    """Put the downloaded .exe in the place of this one and start it. Windows lets a running
    program be renamed, though not overwritten; the new copy closes this one when it starts."""
    exe = sys.executable
    if os.path.exists(OLD_EXE):
        _patiently(os.remove, OLD_EXE)
    _patiently(os.rename, NEW_EXE, NEW_EXE)  # wait until it can be moved, while this one is still in place
    _patiently(os.rename, exe, OLD_EXE)
    try:
        _patiently(os.rename, NEW_EXE, exe)
        # Without this the new program would look for its files in the folder of the old one.
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI", "_MEI"))}
        _patiently(subprocess.Popen, [exe], env=dict(env, PYINSTALLER_RESET_ENVIRONMENT="1"), close_fds=True)
    except OSError:
        if os.path.exists(exe):
            _patiently(os.replace, exe, NEW_EXE)
        _patiently(os.rename, OLD_EXE, exe)
        raise


def clean_after_update() -> None:
    """Remove what an update left behind, once the previous copy has closed."""
    def _clean() -> None:
        for _ in range(20):
            try:
                for path in (OLD_EXE, NEW_EXE, NEW_EXE + ".part"):
                    if os.path.exists(path):
                        os.remove(path)
                return
            except OSError:
                time.sleep(2)
    if FROZEN and any(os.path.exists(path) for path in (OLD_EXE, NEW_EXE, NEW_EXE + ".part")):
        threading.Thread(target=_clean, daemon=True).start()


# ---------------------------------------------------------------------------
# Chime
# ---------------------------------------------------------------------------
def build_chime(rate: int = 22050) -> bytes:
    """Three soft bell notes as an in-memory WAV file."""
    notes = ((0.00, 523.25), (0.28, 659.26), (0.56, 783.99))
    total = int(rate * 2.1)
    mix = [0.0] * total
    for start, freq in notes:
        first = int(start * rate)
        w = 2 * math.pi * freq / rate
        for i in range(total - first):
            t = i / rate
            env = min(1.0, t / 0.012) * math.exp(-3.4 * t)
            mix[first + i] += env * (math.sin(w * i) + 0.28 * math.sin(2 * w * i) * math.exp(-3 * t))
    tail = int(rate * 0.15)
    for i in range(tail):
        mix[total - 1 - i] *= i / tail
    data = struct.pack(f"<{total}h", *(int(max(-1.0, min(1.0, v * 0.20)) * 32767) for v in mix))
    return (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" + struct.pack("<I", len(data)) + data)


def play_gentle_chime() -> None:
    def _play() -> None:
        import winsound
        try:
            winsound.PlaySound(build_chime(), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        except RuntimeError:
            pass
    threading.Thread(target=_play, daemon=True).start()


class Player:
    """Plays audio files one after the other through Windows' own media player (MCI)."""

    def __init__(self, post, log=lambda text: None) -> None:
        self.post, self.log = post, log
        self._stop: threading.Event | None = None

    @property
    def playing(self) -> bool:
        return self._stop is not None

    def play(self, paths: list[str], volume: float) -> None:
        self.stop()
        self._stop = stop = threading.Event()
        threading.Thread(target=self._run, args=(list(paths), volume, stop), daemon=True).start()

    def stop(self) -> None:
        if self._stop:
            self._stop.set()
            self._stop = None

    def _run(self, paths: list[str], volume: float, stop: threading.Event) -> None:
        try:
            for path in paths:
                try:
                    if not stop.is_set():
                        self._play_file(path, volume, stop)
                except OSError as exc:  # the next file may still work
                    self.log(f"Sound: {exc}")
        finally:
            if self._stop is stop:
                self._stop = None
            self.post()

    _lock = threading.Lock()  # MCI fails when two threads start it at the same moment

    @classmethod
    def _play_file(cls, path: str, volume: float, stop: threading.Event) -> None:
        import ctypes

        winmm = ctypes.WinDLL("winmm")
        alias = f"salah{threading.get_ident()}"  # MCI names belong to the thread that opened them

        def mci(command: str) -> str:
            answer = ctypes.create_unicode_buffer(256)
            with cls._lock:
                code = winmm.mciSendStringW(command, answer, 256, None)
            if code:
                winmm.mciGetErrorStringW(code, answer, 256)
                raise OSError(f"{command}: {answer.value}")
            return answer.value

        mci(f'open "{path}" type mpegvideo alias {alias}')
        try:
            mci(f"setaudio {alias} volume to {round(volume * 1000)}")
            mci(f"play {alias}")
            while mci(f"status {alias} mode") == "playing" and not stop.wait(0.2):
                pass
        finally:
            mci(f"close {alias}")


def pick_sound_file(owner: int = 0) -> str:
    """The standard "open file" window. Returns "" when it is cancelled."""
    import ctypes
    from ctypes import wintypes

    class OpenFileName(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("owner", wintypes.HWND), ("instance", wintypes.HINSTANCE),
                    ("filter", wintypes.LPCWSTR), ("custom", wintypes.LPWSTR), ("max_custom", wintypes.DWORD),
                    ("filter_index", wintypes.DWORD), ("file", wintypes.LPWSTR), ("max_file", wintypes.DWORD),
                    ("file_title", wintypes.LPWSTR), ("max_title", wintypes.DWORD), ("folder", wintypes.LPCWSTR),
                    ("title", wintypes.LPCWSTR), ("flags", wintypes.DWORD), ("offset", wintypes.WORD),
                    ("extension", wintypes.WORD), ("default", wintypes.LPCWSTR), ("data", wintypes.LPARAM),
                    ("hook", ctypes.c_void_p), ("template", wintypes.LPCWSTR), ("reserved", ctypes.c_void_p),
                    ("reserved2", wintypes.DWORD), ("flags_ex", wintypes.DWORD)]

    path = ctypes.create_unicode_buffer(1024)
    kinds = ctypes.create_unicode_buffer("ملفات الصوت\0*.mp3;*.wav;*.wma;*.m4a\0\0")
    ask = OpenFileName(size=ctypes.sizeof(OpenFileName), owner=owner, max_file=1024, title="اختار ملف الأذان",
                       flags=0x80000 | 0x1000 | 0x800 | 0x8 | 0x4)  # explorer style, file must exist, keep folder
    ask.file, ask.filter = ctypes.cast(path, wintypes.LPWSTR), ctypes.cast(kinds, wintypes.LPCWSTR)
    return path.value if ctypes.WinDLL("comdlg32").GetOpenFileNameW(ctypes.byref(ask)) else ""


def adhan_path(settings: dict[str, object], library) -> str:
    """The recording to play at prayer time, or "" when there is none."""
    voice = str(settings["adhan_voice"])
    if voice == adhan.OWN:
        path = str(settings["adhan_file"])
        return path if os.path.isfile(path) else ""
    return library.path(voice) if library.have(voice) else ""


def alert_sounds(settings: dict[str, object], library, key: str, kind: str) -> list[str]:
    """Files to play one after the other for an alert: the spoken sentence, then the adhan."""
    sounds = []
    if settings["voice_alerts"]:
        sounds.append(os.path.join(SOUNDS, f"{'pre' if kind == 'pre10' else 'now'}_{key}{SOUND_TYPE}"))
    if kind == "adhan":
        sounds.append(adhan_path(settings, library))
    return [path for path in sounds if path]


def compute_prayer_progress(
    now: datetime,
    today_times: dict[str, datetime],
    next_key: str,
    next_dt: datetime,
    lat: float,
    lng: float,
    asr_hanafi: bool,
    minute_offset: int,
) -> float:
    """Return 0.0..1.0 progress elapsed between the previous prayer and next_dt."""
    idx = OBLIGATORY_PRAYERS.index(next_key) if next_key in OBLIGATORY_PRAYERS else 0
    if idx == 0:
        # Next is Fajr -> previous was Isha (today if late night, else yesterday)
        if next_dt.date() > now.date():
            prev_dt = today_times["Isha"]
        else:
            yest = now.date() - timedelta(days=1)
            prev_dt = calculate_prayer_times(
                yest, lat, lng, asr_hanafi=asr_hanafi, minute_offset=minute_offset
            )["Isha"]
    else:
        prev_dt = today_times[OBLIGATORY_PRAYERS[idx - 1]]
    total = max(1.0, (next_dt - prev_dt).total_seconds())
    elapsed = (now - prev_dt).total_seconds()
    return max(0.0, min(1.0, elapsed / total))
