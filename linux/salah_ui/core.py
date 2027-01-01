"""Settings, autostart, icon, chime and texts: everything without a window."""

from __future__ import annotations

from datetime import datetime, timedelta
import io
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time

import adhan
from prayer_times import CITIES, OBLIGATORY_PRAYERS, calculate_prayer_times

from .extras import EXTRA_SETTINGS, after_prayer_adhkar, clean_duas
from .track import TRACK_SETTINGS, clean_khatma, clean_prayed

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_SCRIPT = os.path.join(APP_DIR, "salah_linux.py")

XDG_CONFIG_HOME = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
DATA_DIR = os.path.join(XDG_CONFIG_HOME, "salah-widget")
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
LOG_PATH = os.path.join(DATA_DIR, "salah_widget.log")
ICON_SVG_PATH = os.path.join(APP_DIR, "salah-widget.svg")
AUTOSTART_PATH = os.path.join(XDG_CONFIG_HOME, "autostart", "salah-widget.desktop")
# Installed from the .deb: the app belongs to the system and is started through its command.
LAUNCHER = "/usr/bin/salah-widget"
PACKAGED = APP_DIR == "/usr/share/salah-widget"
# Installed by install.sh into the user's own files.
HOME_INSTALL = APP_DIR == os.path.join(
    os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"), "salah-widget")
ASSET = "SalahWidget-Linux.deb"  # the file of a release that belongs to this version
UPDATE_PATH = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"),
                           "salah-widget", ASSET)
ADHAN_DIR = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"),
                         "salah-widget-adhan")
SOUNDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sounds")
SOUND_TYPE = ".ogg"  # every version of the system's players opens it
STARTUP_LABEL = "التشغيل مع بداية الجهاز"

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

def adhkar_day(now: datetime, fajr: datetime) -> str:
    return (now.date() if now >= fajr else now.date() - timedelta(days=1)).isoformat()


def is_evening_period(now: datetime, fajr: datetime, asr: datetime) -> bool:
    return now >= asr or now < fajr


def finished_count(items: tuple[tuple[str, str, int], ...], counts: dict[int, int]) -> int:
    return sum(counts.get(i, 0) >= target for i, (_, _, target) in enumerate(items))


def dump_adhkar_progress(day: str, morning: dict[int, int], evening: dict[int, int]) -> dict[str, object]:
    return {
        "day": day,
        "morning": {str(i): n for i, n in morning.items()},
        "evening": {str(i): n for i, n in evening.items()},
    }


def load_adhkar_progress(raw: object, day: str) -> tuple[dict[int, int], dict[int, int]]:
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
    pool = {body: (title, body, "beads") for title, body in AZKAR_LIST}
    if include_duas:
        for title, body in ALL_DUAS:
            pool.setdefault(body, (title, body, "book"))
    return list(pool.values())


def reading_seconds(text: str) -> float:
    letters = sum(ch.isalpha() for ch in text)
    return max(9.0, min(32.0, 5.0 + letters / 9))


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
    "glass": 0.90,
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
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except OSError:
        log_msg("Could not save settings")


def log_msg(msg: str) -> None:
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 256_000:
            os.replace(LOG_PATH, LOG_PATH + ".old")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Linux XDG Autostart (.desktop)
# ---------------------------------------------------------------------------
def app_command() -> list[str]:
    """How to start this app again, with the Python (or venv) that runs it now."""
    return [LAUNCHER] if PACKAGED else [sys.executable, APP_SCRIPT]


def desktop_entry() -> str:
    """The launcher file, used for the app menu, the desktop icon and autostart."""
    command = " ".join(f'"{part}"' for part in app_command())
    icon = "salah-widget" if PACKAGED else ICON_SVG_PATH
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        "Name=Salah Widget\n"
        "Name[ar]=مواقيت الصلاة والأذكار\n"
        "Comment=Islamic prayer times, adhkar and duas on the desktop\n"
        "Comment[ar]=مواقيت الصلاة والأذكار والأدعية على سطح المكتب\n"
        f"TryExec={app_command()[0]}\n"  # ignored by the desktop once the app is removed
        f"Exec={command}\n"
        f"Icon={icon}\n"
        "Terminal=false\n"
        "Categories=Utility;\n"
        "StartupNotify=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def is_startup_enabled(path: str = AUTOSTART_PATH) -> bool:
    return os.path.isfile(path)


def set_startup_enabled(enable: bool, path: str = AUTOSTART_PATH) -> bool:
    try:
        if enable:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(desktop_entry())
        elif os.path.exists(path):
            os.remove(path)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Updates
# ---------------------------------------------------------------------------
def deb_files(path: str, prefix: str = "./usr/share/salah-widget/") -> dict[str, bytes]:
    """The app's files inside a .deb (an "ar" archive that holds data.tar.xz)."""
    with open(path, "rb") as f:
        if f.read(8) != b"!<arch>\n":
            raise ValueError("not a .deb file")
        while True:
            header = f.read(60)
            if len(header) < 60:
                raise ValueError("no data in the .deb file")
            name, size = header[:16].strip().rstrip(b"/"), int(header[48:58])
            if name == b"data.tar.xz":
                break
            f.seek(size + size % 2, 1)
        data = io.BytesIO(f.read(size))
    files = {}
    with tarfile.open(fileobj=data, mode="r:xz") as tar:
        for member in tar:
            inner = member.name[len(prefix):]
            if member.isfile() and member.name.startswith(prefix) and ".." not in inner.split("/"):
                files[inner] = tar.extractfile(member).read()
    if not {"salah_linux.py", "salah_ui/app.py"} <= files.keys():
        raise ValueError("the .deb file is not complete")
    return files


def install_update(path: str = UPDATE_PATH, app_dir: str = APP_DIR) -> str:
    """Install the downloaded .deb. Returns "installed", "cancelled" or "opened" (in the system's
    installer, which takes over); raises when it does not work."""
    if not PACKAGED:  # our own folder: write each file next to the old one, then swap
        files = deb_files(path)
        for inner, content in files.items():
            target = os.path.join(app_dir, inner)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target + ".new", "wb") as f:
                f.write(content)
        for inner in files:
            os.replace(os.path.join(app_dir, inner + ".new"), os.path.join(app_dir, inner))
        os.chmod(os.path.join(app_dir, "salah_linux.py"), 0o755)
        return "installed"
    if shutil.which("pkexec") is None:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "opened"
    done = subprocess.run(["pkexec", "/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=120", "install", "-y", path], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if done.returncode in (126, 127):  # the password window was closed, or nobody could show one
        return "cancelled"
    if done.returncode:
        raise RuntimeError(done.stdout.decode("utf-8", "replace")[-400:])
    return "installed"


# ---------------------------------------------------------------------------
# Linux Native Chime (PipeWire / PulseAudio / ALSA) & Notifications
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
    return (
        b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
        + b"data" + struct.pack("<I", len(data)) + data
    )


def play_gentle_chime() -> None:
    """Play synthesized chime on Linux via pw-play, paplay, or aplay."""
    def _play() -> None:
        player = shutil.which("pw-play") or shutil.which("paplay") or shutil.which("aplay")
        if not player:
            return
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tf.write(build_chime())
                tmp_path = tf.name
            subprocess.run(
                [player, tmp_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except Exception:
            pass
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
    threading.Thread(target=_play, daemon=True).start()


def send_system_notification(title: str, body: str) -> None:
    """Send native Freedesktop notification via notify-send if installed."""
    notify = shutil.which("notify-send")
    if not notify:
        return
    try:
        subprocess.Popen(
            [notify, "-a", "مواقيت الصلاة", "-i", ICON_SVG_PATH, title, body],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


def player_commands(path: str, volume: float) -> list[list[str]]:
    """Ways to play a file with the programs that are installed, the most usual first."""
    percent = round(volume * 100)
    ways = (
        ["paplay", f"--volume={round(volume * 65536)}", path],
        ["pw-play", f"--volume={volume:.2f}", path],
        ["mpg123", "-q", "-f", str(round(volume * 32768)), path],
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-volume", str(percent), path],
        ["mpv", "--no-video", "--really-quiet", f"--volume={percent}", path],
        ["gst-play-1.0", "-q", "--no-interactive", f"--volume={volume:.2f}", path],
        ["cvlc", "--play-and-exit", "--quiet", path],
    )
    return [way for way in ways if shutil.which(way[0]) and (way[0] != "mpg123" or path.lower().endswith(".mp3"))]


class Player:
    """Plays audio files one after the other with a program of the system."""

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
                if not stop.is_set() and not self._play_file(path, volume, stop):
                    self.log(f"Sound: no program could play {path}")
        finally:
            if self._stop is stop:
                self._stop = None
            self.post()

    @staticmethod
    def _play_file(path: str, volume: float, stop: threading.Event) -> bool:
        for command in player_commands(path, volume):
            try:
                proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
            except OSError:
                continue
            while proc.poll() is None:
                if stop.wait(0.15):
                    proc.terminate()
                    proc.wait()
                    return True
            if proc.returncode == 0:
                return True  # older players refuse MP3 files; then the next one is tried
        return False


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
    idx = OBLIGATORY_PRAYERS.index(next_key) if next_key in OBLIGATORY_PRAYERS else 0
    if idx == 0:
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
