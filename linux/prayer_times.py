"""Offline astronomical Islamic prayer times calculator (Egyptian Survey default).

Implements standard solar position equations (Jean Meeus / PrayTimes) with zero
external dependencies. Default method: Egyptian General Authority of Survey
(Fajr 19.5 deg, Isha 17.5 deg).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import math

# Preset cities: Arabic Display Name -> (latitude, longitude)
CITIES: dict[str, tuple[float, float]] = {
    "القاهرة": (30.0444, 31.2357),
    "الجيزة": (30.0131, 31.2089),
    "الإسكندرية": (31.2001, 29.9187),
    "المنصورة": (31.0409, 31.3785),
    "طنطا": (30.7865, 31.0004),
    "الزقازيق": (30.5877, 31.5020),
    "بنها": (30.4660, 31.1848),
    "شبين الكوم": (30.5503, 31.0103),
    "دمياط": (31.4175, 31.8144),
    "بورسعيد": (31.2653, 32.3019),
    "الإسماعيلية": (30.5965, 32.2715),
    "السويس": (29.9668, 32.5498),
    "الفيوم": (29.3084, 30.8428),
    "بني سويف": (29.0661, 31.0994),
    "المنيا": (28.0871, 30.7618),
    "أسيوط": (27.1783, 31.1859),
    "سوهاج": (26.5569, 31.6948),
    "قنا": (26.1551, 32.7160),
    "الأقصر": (25.6872, 32.6396),
    "أسوان": (24.0889, 32.8998),
    "مكة المكرمة": (21.3891, 39.8579),
    "المدينة المنورة": (24.5247, 39.5692),
    "الرياض": (24.7136, 46.6753),
}

EN_TO_AR_CITY: dict[str, str] = {
    "cairo": "القاهرة",
    "giza": "الجيزة",
    "al jizah": "الجيزة",
    "alexandria": "الإسكندرية",
    "mansoura": "المنصورة",
    "al mansurah": "المنصورة",
    "tanta": "طنطا",
    "zagazig": "الزقازيق",
    "az zaqaziq": "الزقازيق",
    "banha": "بنها",
    "benha": "بنها",
    "shibin al kawm": "شبين الكوم",
    "shibin el kom": "شبين الكوم",
    "damietta": "دمياط",
    "dumyat": "دمياط",
    "port said": "بورسعيد",
    "bur sa'id": "بورسعيد",
    "ismailia": "الإسماعيلية",
    "suez": "السويس",
    "as suways": "السويس",
    "faiyum": "الفيوم",
    "fayoum": "الفيوم",
    "beni suef": "بني سويف",
    "minya": "المنيا",
    "al minya": "المنيا",
    "asyut": "أسيوط",
    "assiut": "أسيوط",
    "sohag": "سوهاج",
    "suhaj": "سوهاج",
    "qena": "قنا",
    "qina": "قنا",
    "luxor": "الأقصر",
    "aswan": "أسوان",
    "mecca": "مكة المكرمة",
    "makkah": "مكة المكرمة",
    "medina": "المدينة المنورة",
    "madinah": "المدينة المنورة",
    "riyadh": "الرياض",
    "6th of october": "٦ أكتوبر",
    "new cairo": "القاهرة الجديدة",
    "nasr city": "مدينة نصر",
    "helwan": "حلوان",
    "damanhur": "دمنهور",
    "kafr el-sheikh": "كفر الشيخ",
    "kafr ash shaykh": "كفر الشيخ",
    "hurghada": "الغردقة",
    "sharm el-sheikh": "شرم الشيخ",
}


def fetch_auto_location(timeout: float = 5.0) -> tuple[str, float, float] | None:
    """Detect approximate city and (lat, lng) automatically via IP geolocation."""
    # Imported here because the network stack costs several MB and is rarely needed.
    import json
    import urllib.request

    endpoints = (
        ("http://ip-api.com/json/?fields=status,city,lat,lon", "lat", "lon"),
        ("https://ipwho.is/", "latitude", "longitude"),
    )
    for url, lat_k, lon_k in endpoints:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SalahWidget/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if data.get("status") == "fail" or data.get("success") is False:
                continue
            lat = float(data[lat_k])
            lng = float(data[lon_k])
            raw_city = str(data.get("city") or "").strip()
            ar_city = EN_TO_AR_CITY.get(raw_city.lower(), raw_city or "موقعي الحالي")
            return ar_city, round(lat, 4), round(lng, 4)
        except Exception:
            continue
    return None

PRAYER_LABELS_AR: dict[str, str] = {
    "Fajr": "الفجر",
    "Sunrise": "الشروق",
    "Dhuhr": "الظهر",
    "Asr": "العصر",
    "Maghrib": "المغرب",
    "Isha": "العشاء",
}

PRAYER_ORDER: tuple[str, ...] = ("Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha")
OBLIGATORY_PRAYERS: tuple[str, ...] = ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")

HIJRI_MONTHS_AR: tuple[str, ...] = (
    "محرم", "صفر", "ربيع الأول", "ربيع الآخر",
    "جمادى الأولى", "جمادى الآخرة", "رجب", "شعبان",
    "رمضان", "شوال", "ذو القعدة", "ذو الحجة",
)


def _dtr(deg: float) -> float:
    return math.radians(deg)


def _rtd(rad: float) -> float:
    return math.degrees(rad)


def _sin_d(deg: float) -> float:
    return math.sin(_dtr(deg))


def _cos_d(deg: float) -> float:
    return math.cos(_dtr(deg))


def _tan_d(deg: float) -> float:
    return math.tan(_dtr(deg))


def _asin_d(val: float) -> float:
    return _rtd(math.asin(max(-1.0, min(1.0, val))))


def _acos_d(val: float) -> float:
    return _rtd(math.acos(max(-1.0, min(1.0, val))))


def _atan2_d(y: float, x: float) -> float:
    return _rtd(math.atan2(y, x))


def _acot_d(x: float) -> float:
    return _rtd(math.atan(1.0 / x))


def _fix_angle(deg: float) -> float:
    return deg - 360.0 * math.floor(deg / 360.0)


def _fix_hour(hr: float) -> float:
    return hr - 24.0 * math.floor(hr / 24.0)


def _julian_day(year: int, month: int, day: int) -> float:
    if month <= 2:
        year -= 1
        month += 12
    a = math.floor(year / 100)
    b = 2 - a + math.floor(a / 4)
    return (
        math.floor(365.25 * (year + 4716))
        + math.floor(30.6001 * (month + 1))
        + day
        + b
        - 1524.5
    )


def _sun_position(jd: float) -> tuple[float, float]:
    """Return (declination_deg, equation_of_time_hours) for Julian date jd."""
    d = jd - 2451545.0
    g = _fix_angle(357.529 + 0.98560028 * d)
    q = _fix_angle(280.459 + 0.98564736 * d)
    l = _fix_angle(q + 1.915 * _sin_d(g) + 0.020 * _sin_d(2 * g))
    e = 23.439 - 0.00000036 * d

    ra = _atan2_d(_cos_d(e) * _sin_d(l), _cos_d(l)) / 15.0
    ra = _fix_hour(ra)
    eqt = q / 15.0 - ra
    if eqt > 12.0:
        eqt -= 24.0
    elif eqt < -12.0:
        eqt += 24.0
    decl = _asin_d(_sin_d(e) * _sin_d(l))
    return decl, eqt


def _sun_angle_time(
    jdate: float,
    lat: float,
    angle: float,
    default_time_day_frac: float,
    ccw: bool = False,
) -> float:
    decl, eqt = _sun_position(jdate + default_time_day_frac)
    noon = _fix_hour(12.0 - eqt)
    num = -_sin_d(angle) - _sin_d(decl) * _sin_d(lat)
    den = _cos_d(decl) * _cos_d(lat)
    t = _acos_d(num / den) / 15.0
    return noon - t if ccw else noon + t


def _mid_day(jdate: float, default_time_day_frac: float) -> float:
    _, eqt = _sun_position(jdate + default_time_day_frac)
    return _fix_hour(12.0 - eqt)


def _asr_time(jdate: float, lat: float, factor: int, default_time_day_frac: float) -> float:
    decl, _ = _sun_position(jdate + default_time_day_frac)
    angle = -_acot_d(factor + _tan_d(abs(lat - decl)))
    return _sun_angle_time(jdate, lat, angle, default_time_day_frac, ccw=False)


def get_local_utc_offset_hours(dt: datetime | None = None) -> float:
    """Return the system's current UTC offset in hours (handles DST automatically)."""
    now = dt if dt is not None else datetime.now().astimezone()
    if now.tzinfo is None:
        now = now.astimezone()
    offset = now.utcoffset()
    return (offset.total_seconds() / 3600.0) if offset else 2.0


def _hours_to_datetime(target_date: date, hours: float) -> datetime:
    total_minutes = round(hours * 60)
    base = datetime(target_date.year, target_date.month, target_date.day, 0, 0, 0)
    return base + timedelta(minutes=total_minutes)


def calculate_prayer_times(
    target_date: date,
    lat: float,
    lng: float,
    tz_offset_hours: float | None = None,
    fajr_angle: float = 19.5,
    isha_angle: float = 17.5,
    asr_hanafi: bool = False,
    minute_offset: int = 0,
) -> dict[str, datetime]:
    """Calculate all 6 daily prayer times as naive local datetime objects."""
    if tz_offset_hours is None:
        tz_offset_hours = get_local_utc_offset_hours()

    jdate = _julian_day(target_date.year, target_date.month, target_date.day) - lng / (15.0 * 24.0)

    # Initial fractional-day estimates
    times = {
        "Fajr": 5.0 / 24.0,
        "Sunrise": 6.0 / 24.0,
        "Dhuhr": 12.0 / 24.0,
        "Asr": 13.0 / 24.0,
        "Maghrib": 18.0 / 24.0,
        "Isha": 18.0 / 24.0,
    }

    asr_factor = 2 if asr_hanafi else 1
    sunrise_angle = 0.833  # Atmospheric refraction + solar radius

    # Two iterations converge to sub-second accuracy
    for _ in range(2):
        fajr = _sun_angle_time(jdate, lat, fajr_angle, times["Fajr"], ccw=True)
        sunrise = _sun_angle_time(jdate, lat, sunrise_angle, times["Sunrise"], ccw=True)
        dhuhr = _mid_day(jdate, times["Dhuhr"])
        asr = _asr_time(jdate, lat, asr_factor, times["Asr"])
        maghrib = _sun_angle_time(jdate, lat, sunrise_angle, times["Maghrib"], ccw=False)
        isha = _sun_angle_time(jdate, lat, isha_angle, times["Isha"], ccw=False)
        times = {
            "Fajr": fajr / 24.0,
            "Sunrise": sunrise / 24.0,
            "Dhuhr": dhuhr / 24.0,
            "Asr": asr / 24.0,
            "Maghrib": maghrib / 24.0,
            "Isha": isha / 24.0,
        }

    # Adjust from solar time to local standard/DST clock time
    tz_shift = tz_offset_hours - (lng / 15.0)
    adj_hours = minute_offset / 60.0
    result: dict[str, datetime] = {}
    for key in PRAYER_ORDER:
        hr = _fix_hour(times[key] * 24.0 + tz_shift + adj_hours)
        result[key] = _hours_to_datetime(target_date, hr)
    return result


@dataclass
class NextPrayerInfo:
    key: str
    arabic_name: str
    prayer_time: datetime
    remaining: timedelta


def get_next_prayer(
    now: datetime,
    lat: float,
    lng: float,
    tz_offset_hours: float | None = None,
    asr_hanafi: bool = False,
    minute_offset: int = 0,
    include_sunrise: bool = False,
) -> tuple[dict[str, datetime], NextPrayerInfo]:
    """Return today's prayer schedule and the upcoming prayer with countdown."""
    today = now.date()
    today_times = calculate_prayer_times(
        today, lat, lng, tz_offset_hours=tz_offset_hours,
        asr_hanafi=asr_hanafi, minute_offset=minute_offset,
    )
    candidates = PRAYER_ORDER if include_sunrise else OBLIGATORY_PRAYERS

    for key in candidates:
        p_dt = today_times[key]
        if p_dt > now:
            return today_times, NextPrayerInfo(
                key=key,
                arabic_name=PRAYER_LABELS_AR[key],
                prayer_time=p_dt,
                remaining=p_dt - now,
            )

    # All prayers for today have passed -> next prayer is tomorrow's Fajr
    tomorrow = today + timedelta(days=1)
    tomorrow_times = calculate_prayer_times(
        tomorrow, lat, lng, tz_offset_hours=tz_offset_hours,
        asr_hanafi=asr_hanafi, minute_offset=minute_offset,
    )
    fajr_dt = tomorrow_times["Fajr"]
    return today_times, NextPrayerInfo(
        key="Fajr",
        arabic_name=PRAYER_LABELS_AR["Fajr"],
        prayer_time=fajr_dt,
        remaining=fajr_dt - now,
    )


def format_time_12h_ar(dt: datetime) -> str:
    """Format a datetime as Arabic 12-hour clock, e.g. '05:19 ص' or '06:30 م'."""
    hr = dt.hour
    suffix = "ص" if hr < 12 else "م"
    hr12 = hr % 12
    if hr12 == 0:
        hr12 = 12
    return f"{hr12:02d}:{dt.minute:02d} {suffix}"


def format_countdown(delta: timedelta) -> str:
    """Format a positive timedelta as HH:MM:SS."""
    total_secs = max(0, int(delta.total_seconds()))
    hrs, rem = divmod(total_secs, 3600)
    mins, secs = divmod(rem, 60)
    return f"{hrs:02d}:{mins:02d}:{secs:02d}"


def gregorian_to_hijri_parts(d: date) -> tuple[int, int, int]:
    """Convert Gregorian date to tabular Hijri (year, month, day)."""
    jd = int(_julian_day(d.year, d.month, d.day) + 0.5)
    l = jd - 1948440 + 10632
    n = (l - 1) // 10631
    l = l - 10631 * n + 354
    j = (
        ((10985 - l) // 5316) * ((50 * l) // 17719)
        + (l // 5670) * ((43 * l) // 15238)
    )
    l = (
        l
        - ((30 - j) // 15) * ((17719 * j) // 50)
        - (j // 16) * ((15238 * j) // 43)
        + 29
    )
    month = (24 * l) // 709
    day = l - (709 * month) // 24
    year = 30 * n + j - 30
    return year, month, day


def gregorian_to_hijri_ar(d: date) -> str:
    """Convert Gregorian date to tabular Hijri date string in Arabic."""
    year, month, day = gregorian_to_hijri_parts(d)
    month_name = HIJRI_MONTHS_AR[max(0, min(11, month - 1))]
    return f"{day} {month_name} {year} هـ"


def hijri_to_gregorian(hy: int, hm: int, hd: int) -> date:
    """Convert tabular Hijri (year, month, day) back to Gregorian date."""
    jd = (
        (11 * hy + 3) // 30
        + 354 * hy
        + 30 * hm
        - (hm - 1) // 2
        + hd
        + 1948440
        - 385
    )
    l = jd + 68569
    n = (4 * l) // 146097
    l = l - (146097 * n + 3) // 4
    i = (4000 * (l + 1)) // 1461001
    l = l - (1461 * i) // 4 + 31
    j = (80 * l) // 2447
    day = l - (2447 * j) // 80
    l = j // 11
    month = j + 2 - 12 * l
    year = 100 * (n - 49) + i + l
    return date(year, month, day)


ISLAMIC_OCCASIONS: tuple[tuple[str, int, int], ...] = (
    ("بداية شهر رمضان المبارك", 9, 1),
    ("عيد الفطر المبارك", 10, 1),
    ("يوم عرفة", 12, 9),
    ("عيد الأضحى المبارك", 12, 10),
    ("رأس السنة الهجرية", 1, 1),
    ("المولد النبوي الشريف", 3, 12),
    ("ليلة الإسراء والمعراج", 7, 27),
    ("ليلة النصف من شعبان", 8, 15),
)

GREGORIAN_MONTHS_AR: tuple[str, ...] = (
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
)


@dataclass
class OccasionInfo:
    name: str
    hijri_str: str
    gregorian_date: date
    gregorian_str: str
    days_remaining: int


def get_upcoming_occasions(today: date, shift: int = 0) -> list[OccasionInfo]:
    """Return upcoming Islamic occasions sorted by nearest date first.

    ``shift`` moves the hijri calendar by some days, where the moon was sighted on another day.
    """
    real_today, today = today, today + timedelta(days=shift)
    hy, _, _ = gregorian_to_hijri_parts(today)
    items: list[OccasionInfo] = []
    for name, hm, hd in ISLAMIC_OCCASIONS:
        g_date = hijri_to_gregorian(hy, hm, hd)
        target_hy = hy
        if g_date < today:
            target_hy = hy + 1
            g_date = hijri_to_gregorian(target_hy, hm, hd)
        days_left = (g_date - today).days
        g_date -= today - real_today
        h_str = f"{hd} {HIJRI_MONTHS_AR[hm - 1]} {target_hy} هـ"
        g_str = f"{g_date.day} {GREGORIAN_MONTHS_AR[g_date.month - 1]} {g_date.year}"
        items.append(
            OccasionInfo(
                name=name,
                hijri_str=h_str,
                gregorian_date=g_date,
                gregorian_str=g_str,
                days_remaining=days_left,
            )
        )
    items.sort(key=lambda o: o.days_remaining)
    return items
