"""Every screen of the app as a drawing function: ``draw_x(canvas, ui, model)``.

Nothing here touches the windowing system: the Windows and Linux versions share this file,
and layouts can be rendered to an image for review.
Coordinates are logical pixels; the layout is right-to-left.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import math
import os

from prayer_times import (
    CITIES, GREGORIAN_MONTHS_AR, OBLIGATORY_PRAYERS, PRAYER_LABELS_AR, PRAYER_ORDER, format_time_12h_ar,
)

from adhan import EGYPT, OWN, VOICES
from updates import OFFER, VERSION

from .core import AFTER_ADHKAR, DUAS_CATEGORIES, EVENING_ADHKAR, MORNING_ADHKAR, STARTUP_LABEL, finished_count
from .extras import AFTER_STEPS, BEADS
from .icons import ICONS, icon
from .theme import THEMES, fade, mix
from .track import KHATMA_DAYS, PAGES, daily_pages, juz_at, last_day, streak, surah_at, week_score

WIDGET_W, WIDGET_H, COMPACT_H = 312, 514, 104
TASBIH_H = KHATMA_H = 48              # what each of these two bars adds to the full widget
SETTINGS_W, SETTINGS_H = 480, 660
OCCASIONS_W, OCCASIONS_H = 440, 640
DUAS_W, DUAS_H = 520, 710
ADHKAR_W, ADHKAR_H = 520, 710
TRACK_W, TRACK_H = 440, 660
FEEDBACK_W, FEEDBACK_H = 460, 560
ADHKAR_PER_PAGE = 3                   # cards the "back" button of the adhkar list jumps over
TOAST_W, TOAST_PAD = 372, 18          # TOAST_PAD leaves room for the soft shadow
RADIUS = 8                            # matches the Windows 11 window corner

DAYS_AR = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")
DHIKR_STEPS = (5, 10, 15, 20, 30, 45, 60)
GLASS_MIN, GLASS_MAX = 0.55, 1.0
SIZE_MIN, SIZE_MAX = 0.7, 1.6         # how far the widget can shrink and grow

HERO = (16, 62, 280, 128)             # x, y, w, h of the hero card in the full layout


def days_phrase(n: int) -> str:
    """Arabic plural for a number of days: يومان / 5 أيام / 40 يومًا / 100 يوم."""
    if n == 1:
        return "يوم واحد"
    if n == 2:
        return "يومان"
    tail = n % 100
    if 3 <= tail <= 10:
        return f"{n} أيام"
    if 11 <= tail <= 99:
        return f"{n} يومًا"
    return f"{n} يوم"


def pages_phrase(n: int) -> str:
    if n <= 2:
        return ("لا صفحات", "صفحة واحدة", "صفحتان")[n]
    return f"{n} صفحات" if 3 <= n % 100 <= 10 else f"{n} صفحة"


def occasion_phrase(days: int, name: str) -> str:
    if days == 0:
        return f"اليوم {name}"
    if days == 1:
        return f"غدًا {name}"
    after = "يومين" if days == 2 else days_phrase(days)
    return f"{name} بعد {after}"


def ramadan_phrase(day: int, occasions) -> str:
    eid = next(o for o in occasions if o.name.startswith("عيد الفطر"))
    return f"{day} رمضان  ·  " + occasion_phrase(eid.days_remaining, "العيد")


def widget_height(settings) -> float:
    if settings["compact"]:
        return COMPACT_H
    return WIDGET_H + (TASBIH_H if settings["tasbih_on"] else 0) + (KHATMA_H if settings["khatma_on"] else 0)


# --------------------------------------------------------------------------- shared parts
def glass(c, th, w: float, h: float, alpha: float, radius: float = RADIUS) -> None:
    """Window background: tinted glass, a light falloff from the top, a hairline edge."""
    if not th.dark:  # a dark wallpaper muddies light glass quickly, so keep it denser
        alpha = 1 - (1 - alpha) * 0.4
    a = round(alpha * 255) << 24
    c.clear(0)
    # Slightly larger than the window, whose rounded corners are clipped outside this function.
    c.rrect(-2, -2, w + 4, h + 4, 0.01, fill=a | th.bg2, fill2=a | th.bg)
    c.rrect(0.5, 0.5, w - 1, h - 1, radius - 0.5, stroke=th.edge)


def fit(c, s: str, size: float, weight: str, width: float, low: float = 8.5) -> float:
    """Largest font size (down to ``low``) at which ``s`` fits in ``width``."""
    while size > low and c.measure(s, size, weight) > width:
        size -= 0.5
    return size


def pill_button(c, ui, th, id, x, y, w, h, label, click, primary=False, ic=None, enabled=True, size=12) -> None:
    ui.region(id, x, y, w, h, click, enabled=enabled)
    t = ui.hover(id) if enabled else 0.0
    if primary:
        c.rrect(x, y, w, h, 7, fill=mix(th.accent, th.accent_hi, t * 0.6))
        fg = th.on_accent
    else:
        c.rrect(x, y, w, h, 7, fill=mix(th.card_hi, th.press, t), stroke=th.line)
        fg = th.text if enabled else th.dim
    if ic:
        tw = c.measure(label, size, "s")
        right = x + w / 2 + (tw + 20) / 2
        icon(c, ic, right - 7, y + h / 2, 15, fg if primary else th.accent, 1.5)
        c.text(label, right - 20, y + h / 2 + size * 0.36, size, fg, "s", "r")
    else:
        c.text(label, x + w / 2, y + h / 2 + size * 0.36, size, fg, "s", "c")
    focus_ring(c, ui, th, id, x, y, w, h, 7)


def focus_ring(c, ui, th, id, x, y, w, h, r) -> None:
    if ui.show_focus and ui.focus == id:
        c.rrect(x - 2.5, y - 2.5, w + 5, h + 5, r + 2.5, stroke=th.accent, sw=1.6)


def icon_button(c, ui, th, id, name, cx, cy, size, click, color=None, rest=1.0, glyph=17) -> None:
    half = size / 2
    ui.region(id, cx - half, cy - half, size, size, click)
    t = ui.hover(id)
    if t > 0:
        c.rrect(cx - half, cy - half, size, size, 6, fill=fade(th.press if ui.down == id else th.hover, t))
    base = color or th.sub
    icon(c, name, cx, cy, glyph, mix(fade(base, rest), th.text if color is None else base, t), 1.5)
    focus_ring(c, ui, th, id, cx - half, cy - half, size, size, 6)


def switch(c, ui, th, id, x, y, on: bool, click) -> None:
    """40x22 toggle. In a right-to-left layout "on" slides to the left."""
    t = ui.ease("sw:" + id, 1.0 if on else 0.0)
    h = ui.hover(id)
    c.rrect(x, y, 40, 22, 11, fill=mix(mix(th.track, th.press, h), th.accent, t),
            stroke=fade(th.edge, 1 - t))
    c.circle(x + 29 - 18 * t, y + 11, 7 + 0.8 * h, fill=mix(th.sub, th.on_accent, t))


def switch_row(c, ui, th, id, x, y, w, h, title, sub, on, click) -> None:
    ui.region(id, x, y, w, h, click)
    c.rrect(x + 4, y + 2, w - 8, h - 4, 7, fill=fade(th.hover, ui.hover(id) * 0.6))
    if sub:
        c.text(title, x + w - 16, y + h / 2 - 2, 12.5, th.text, "s")
        c.text(sub, x + w - 16, y + h / 2 + 15, 11, th.sub)
    else:
        c.text(title, x + w - 16, y + h / 2 + 4.5, 12.5, th.text, "s")
    switch(c, ui, th, id, x + 16, y + h / 2 - 11, on, click)
    focus_ring(c, ui, th, id, x + 6, y + 4, w - 12, h - 8, 5)


def segmented(c, ui, th, id, x, y, w, h, options, index, choose, size=12.0) -> None:
    """Options run right-to-left; the selected thumb glides between them."""
    c.rrect(x, y, w, h, 8, fill=th.track)
    n = len(options)
    cell = (w - 6) / n
    if index is not None:
        pos = ui.ease("seg:" + id, float(index))
        c.rrect(x + w - 3 - cell * (pos + 1), y + 3, cell, h - 6, 6, fill=th.accent)
    for i, label in enumerate(options):
        cx = x + w - 3 - cell * (i + 1)
        rid = f"{id}:{i}"
        ui.region(rid, cx, y, cell, h, lambda i=i: choose(i))
        selected = i == index
        if not selected and ui.hover(rid) > 0:
            c.rrect(cx + 1, y + 4, cell - 2, h - 8, 5, fill=fade(th.hover, ui.hover(rid)))
        c.text(label, cx + cell / 2, y + h / 2 + size * 0.36, size,
               th.on_accent if selected else th.sub, "s", "c")
        focus_ring(c, ui, th, rid, cx + 1, y + 4, cell - 2, h - 8, 5)


def slider(c, ui, th, id, x, y, w, value, low, high, choose) -> None:
    """A track that fills from the right; ``y`` is its middle."""
    ui.region(id, x - 10, y - 17, w + 20, 34,
              drag=lambda px: choose(low + (high - low) * max(0.0, min(1.0, (x + w - px) / w))),
              step=lambda d: choose(max(low, min(high, value + 0.05 * d))))
    knob = x + w * (1 - (value - low) / (high - low))
    c.rrect(x, y - 2, w, 4, 2, fill=th.track)
    c.rrect(knob, y - 2, x + w - knob, 4, 2, fill=th.accent)
    c.circle(knob, y, 8.5, fill=th.accent)
    c.circle(knob, y, 3.6 + 1.2 * ui.hover(id), fill=th.on_accent)
    focus_ring(c, ui, th, id, x - 8, y - 13, w + 16, 26, 8)


def section(c, th, title, right, y) -> None:
    c.text(title, right, y, 11.5, th.accent, "s")


def window_header(c, ui, th, w, title, close) -> None:
    c.text(title, w - 24, 35, 16, th.text, "b")
    icon_button(c, ui, th, "close", "close", 32, 29, 32, close, glyph=17)


# --------------------------------------------------------------------------- desktop widget
def _digits(c, s: str, cx: float, y: float, size: float, color: int, weight: str = "b") -> None:
    """Clock text with fixed-width digits, so it never jitters while counting."""
    dw = max(c.measure(d, size, weight) for d in "0258")
    cw = c.measure(":", size, weight)
    x = cx - sum(cw if ch == ":" else dw for ch in s) / 2
    for ch in s:
        step = cw if ch == ":" else dw
        c.text(ch, x + step / 2, y - (size * 0.06 if ch == ":" else 0), size, color, weight, "c", rtl=False)
        x += step


def _countdown(m) -> str:
    total = max(0, int(m.next.remaining.total_seconds()))
    return f"{total // 3600}:{total % 3600 // 60:02d}:{total % 60:02d}"


def _ring(c, th, cx, cy, r, sw, progress, color_track) -> None:
    c.arc(cx, cy, r, 0, 359.99, color_track, sw)
    sweep = max(0.5, 359.5 * progress)
    c.arc(cx, cy, r, -90, sweep, th.accent_hi, sw, th.accent_lo)
    a = math.radians(-90 + sweep)
    ex, ey = cx + r * math.cos(a), cy + r * math.sin(a)
    c.glow(ex, ey, sw * 2.1, fade(th.accent_hi, 0.55))
    c.circle(ex, ey, sw * 0.62, fill=th.accent_hi if th.dark else th.accent)
    c.circle(ex, ey, sw * 0.28, fill=0xFFFFFFFF)


def draw_widget(c, ui, m) -> None:
    ui.begin()
    if m.compact:
        _widget_compact_base(c, ui, m)
    else:
        _widget_full_base(c, ui, m)


def dynamic_rect(compact: bool) -> tuple[float, float, float, float]:
    """The only area that changes every second."""
    return (0, 34, WIDGET_W, COMPACT_H - 36) if compact else HERO


def draw_widget_dynamic(c, m) -> None:
    (_compact_dynamic if m.compact else _full_dynamic)(c, m)


def _widget_controls(c, ui, th, m, cy, size, step) -> None:
    rest = 0.75 + 0.25 * ui.ease("inside", 1.0 if ui.inside else 0.0)
    x = 14 + size / 2
    for id, name, action, color in (
        ("hide", "minus", m.act.hide, None),
        ("compact", "expand" if m.compact else "collapse", m.act.toggle_compact, None),
        ("settings", "gear", m.act.open_settings, None),
    ):
        icon_button(c, ui, th, id, name, x, cy, size, action, color, rest, glyph=16 if size > 25 else 15)
        x += step


def _update_button(c, ui, th, m, x, cy, h) -> float:
    """Accent pill, shown only while there is a newer release. Returns the x where it ends."""
    if not m.update:
        return x
    w = 32 + c.measure(m.update, 11.5, "s")
    ui.region("update", x, cy - h / 2, w, h, m.act.start_update, enabled=m.update == OFFER)
    c.rrect(x, cy - h / 2, w, h, h / 2, fill=mix(th.accent, th.accent_hi, ui.hover("update")))
    icon(c, "down", x + w - 14, cy, 13, th.on_accent, 2.0)
    c.text(m.update, x + w - 23, cy + 4.2, 11.5, th.on_accent, "s")
    return x + w


def _widget_full_base(c, ui, m) -> None:
    th = m.theme
    W = WIDGET_W
    glass(c, th, W, WIDGET_H + (TASBIH_H if m.tasbih_on else 0) + (KHATMA_H if m.khatma_on else 0), m.glass)
    _widget_controls(c, ui, th, m, 32, 28, 30)
    room = min(150, W - 45 - _update_button(c, ui, th, m, 106, 26, 22))

    icon(c, "pin", W - 25, 25, 15, th.accent, 1.5)
    c.text(m.city, W - 37, 30, fit(c, m.city, 14.5, "b", room), th.text, "b")
    c.text(m.date_line, W - 18, 50, 11.5, th.sub)

    x, y, w, h = HERO
    c.rrect(x, y, w, h, 14, fill=th.card_hi, fill2=th.card, stroke=th.line)
    right = x + w - 18
    icon(c, m.next.key, right - 9, y + 27, 19, th.accent, 1.6)
    tomorrow = m.next.prayer_time.date() > m.now.date()
    label = {"iftar": "موعد الإفطار", "suhoor": "آخر وقت السحور"}.get(
        m.meal, "الصلاة القادمة غدًا" if tomorrow else "الصلاة القادمة")
    c.text(label, right - 25, y + 31, 11.5, th.accent if m.meal else th.sub)
    c.text(m.next.arabic_name, right, y + 74, 31, th.text, "b")
    label = format_time_12h_ar(m.next.prayer_time)
    tw = c.measure(label, 12.5, "s")
    c.rrect(right - tw - 18, y + 90, tw + 20, 24, 12, fill=th.active, stroke=th.active_edge)
    c.text(label, right - 8, y + 106.5, 12.5, th.accent, "s")

    # ---- today's schedule
    top, row = 200, 33
    for i, key in enumerate(PRAYER_ORDER):
        ry = top + i * row
        t = m.today[key]
        is_next = key == m.next.key and t == m.next.prayer_time
        past = t <= m.now and not is_next
        if is_next:
            c.rrect(16, ry + 1, W - 32, row - 2, 9, fill=th.active, stroke=th.active_edge)
        fg = th.accent if is_next else (th.dim if past else th.text)
        icon(c, key, W - 38, ry + row / 2, 17, th.accent if is_next else (th.dim if past else th.sub), 1.45)
        weight = "b" if is_next else "s"
        c.text(PRAYER_LABELS_AR[key], W - 56, ry + row / 2 + 4.8, 13, fg, weight)
        c.text(format_time_12h_ar(t), 56 if m.track_on else 30, ry + row / 2 + 4.8, 13, fg, weight, "l")
        if m.track_on and key != "Sunrise" and t <= m.now:
            day, rid = t.date(), "mark:" + key
            ui.region(rid, 16, ry + 1, 112, row - 2, lambda day=day, key=key: m.act.mark_prayer(day, key))
            _mark(c, ui, th, rid, 36, ry + row / 2, 8.5, m.is_marked(day, key))
            focus_ring(c, ui, th, rid, 20, ry + 3, 106, row - 6, 7)

    # ---- adhkar and duas
    items = EVENING_ADHKAR if m.adhkar_evening else MORNING_ADHKAR
    n, done = len(items), m.adhkar_done
    sub = "تمّت، تقبّل الله" if done == n else (f"أتممت {done} من {n}" if done else "ابدأ وردك الآن")
    _tile(c, ui, th, "adhkar", 170, 406, 126, 50, "crescent" if m.adhkar_evening else "Sunrise",
          "أذكار المساء" if m.adhkar_evening else "أذكار الصباح", sub, m.act.open_adhkar,
          progress=done / n)
    _tile(c, ui, th, "duas", 16, 406, 146, 50, "book", "الأدعية المختارة", "كرب · رزق · امتحان", m.act.open_duas)

    # ---- next occasion
    y = 464
    if m.khatma_on:
        _khatma_bar(c, ui, m, 16, y, W - 32, 40)
        y += KHATMA_H
    ui.region("occasions", 16, y, W - 32, 34, m.act.open_occasions)
    t = ui.hover("occasions")
    c.rrect(16, y, W - 32, 34, 9, fill=mix(th.card, th.press, t), stroke=th.line)
    icon(c, "calendar", W - 35, y + 17, 15, th.accent, 1.5)
    c.text(m.occasion, W - 50, y + 21.3, fit(c, m.occasion, 11.5, "s", W - 100), th.text, "s")
    icon(c, "back", 32 - 2 * t, y + 17, 14, th.sub, 1.6)
    if m.tasbih_on:
        _tasbih(c, ui, m, 16, y + 42, W - 32, 40)


def _mark(c, ui, th, rid, cx, cy, r, on: bool) -> None:
    """An empty circle that fills with a tick."""
    t, h = ui.ease("on:" + rid, 1.0 if on else 0.0), ui.hover(rid)
    c.circle(cx, cy, r, fill=fade(th.press, h), stroke=mix(mix(th.dim, th.accent, h), th.ok, t), sw=1.5)
    if t > 0:
        _done_mark(c, th, cx, cy, r, t)


def _khatma_bar(c, ui, m, x, y, w, h) -> None:
    """Today's pages: the bar opens the khatma, its button ticks the portion off."""
    th, k = m.theme, m.khatma
    ui.region("khatma", x, y, w, h, m.act.open_khatma)
    t = ui.hover("khatma")
    c.rrect(x, y, w, h, 11, fill=mix(th.card_hi, th.press, t), stroke=mix(th.line, th.accent, 0.55 * t))
    cx, cy = x + w - 25, y + h / 2
    left = max(0, k["target"] - k["page"]) if k else 0
    finished = bool(k) and not left
    c.circle(cx, cy, 14, fill=th.active)
    if finished:
        c.circle(cx, cy, 15, stroke=th.ok, sw=2)
    elif k and k["page"] > k["from"]:
        c.arc(cx, cy, 15, 0, 359.99, th.track, 2)
        c.arc(cx, cy, 15, -90, 359.5 * (k["page"] - k["from"]) / (k["target"] - k["from"]), th.accent, 2)
    icon(c, "check" if finished else "mushaf", cx, cy, 16, th.ok if finished else th.accent, 1.8 if finished else 1.4)
    right = x + w - 45
    if not k:
        c.text("ورد القرآن", right, cy + 4.5, 12, th.text, "b")
        c.text("ابدأ ختمة", x + 16, cy + 4.2, 11, th.sub, "r", "l")
    elif finished:
        c.text("ختمت القرآن، تقبّل الله" if k["page"] == PAGES else "تمّ ورد اليوم، تقبّل الله", right, cy + 4.5, 12, th.ok, "b")
    else:
        c.text("ورد القرآن", right, y + 17.5, 12, th.text, "b")
        c.text(portion_phrase(k), right, y + 32.5, 10.5, th.sub)
        bw = 62
        ui.region("khatma_done", x + 6, y + 6, bw, h - 12, m.act.finish_portion)
        bt = ui.hover("khatma_done")
        c.rrect(x + 6, y + 6, bw, h - 12, 7, fill=mix(th.active, th.accent, bt))
        c.text("أتممته", x + 6 + bw / 2, cy + 4, 11, mix(th.accent, th.on_accent, bt), "s", "c")
        focus_ring(c, ui, th, "khatma_done", x + 6, y + 6, bw, h - 12, 7)
    focus_ring(c, ui, th, "khatma", x, y, w, h, 11)


def portion_phrase(k) -> str:
    first, last = k["page"] + 1, k["target"]
    return f"صفحة {last}" if first == last else f"من صفحة {first} إلى {last}"


def _tasbih(c, ui, m, x, y, w, h) -> None:
    """Prayer beads: the whole bar counts, a ring closes after every 33."""
    th, n = m.theme, m.tasbih
    ui.region("tasbih", x, y, w, h, m.act.tap_tasbih)
    t = ui.hover("tasbih")
    c.rrect(x, y, w, h, 11, fill=mix(th.card_hi, th.press, t), stroke=mix(th.line, th.accent, 0.55 * t))
    cx, cy = x + w - 25, y + h / 2
    c.circle(cx, cy, 14, fill=th.active)
    ripple = ui.pulsing("tasbih")
    if ripple is not None:
        c.circle(cx, cy, 14 + 6 * ripple, stroke=fade(th.accent, 0.7 * (1 - ripple)), sw=2)
    if n:
        part = (n % BEADS or BEADS) / BEADS
        c.arc(cx, cy, 15, 0, 359.99, th.track, 2)
        c.arc(cx, cy, 15, -90, 359.5 * part, th.accent, 2)
    icon(c, "beads", cx, cy, 16, th.accent, 1.5)
    c.text("السبحة", x + w - 45, cy + 4.5, 12, th.text, "b")
    if not n:
        c.text("اضغط للتسبيح", x + 16, cy + 4.2, 11, th.sub, "r", "l")
    else:
        c.text(str(n), x + w / 2 - 8, cy + 6.5, 18, th.accent, "b", "c", rtl=False)
        armed = m.tasbih_armed
        label = "تأكيد؟" if armed else "تصفير"
        rw = 62
        ui.region("tasbih_reset", x + 6, y + 6, rw, h - 12, m.act.reset_tasbih)
        rt = ui.hover("tasbih_reset")
        c.rrect(x + 6, y + 6, rw, h - 12, 7, fill=th.accent if armed else fade(th.press, rt))
        c.text(label, x + 6 + rw / 2, cy + 4, 11, th.on_accent if armed else mix(th.sub, th.text, rt), "s", "c")
    focus_ring(c, ui, th, "tasbih", x, y, w, h, 11)


def _tile(c, ui, th, id, x, y, w, h, ic, title, sub, click, progress: float | None = None) -> None:
    """Labelled glass button; with ``progress`` its icon wears a small completion ring."""
    ui.region(id, x, y, w, h, click)
    t = ui.hover(id)
    c.rrect(x, y, w, h, 11, fill=mix(th.card_hi, th.press, t), stroke=mix(th.line, th.accent, 0.55 * t))
    cx, cy = x + w - 25, y + h / 2
    finished = progress is not None and progress >= 1
    c.circle(cx, cy, 14, fill=th.active)
    if finished:
        c.circle(cx, cy, 15, stroke=th.ok, sw=2)
    elif progress:
        c.arc(cx, cy, 15, 0, 359.99, th.track, 2)
        c.arc(cx, cy, 15, -90, 359.5 * progress, th.accent, 2)
    icon(c, "check" if finished else ic, cx, cy, 16, th.ok if finished else th.accent, 1.8 if finished else 1.5)
    right = x + w - 45
    c.text(title, right, y + 22, fit(c, title, 12, "b", w - 56), th.text, "b")
    c.text(sub, right, y + 38.5, fit(c, sub, 10.5, "r", w - 56), th.ok if finished else th.sub)
    focus_ring(c, ui, th, id, x, y, w, h, 11)


def _full_dynamic(c, m) -> None:
    th = m.theme
    x, y, _, h = HERO
    cx, cy = x + 64, y + h / 2
    _ring(c, th, cx, cy, 49, 6.5, m.progress, th.track)
    c.text("متبقي", cx, cy - 13, 11, th.sub, "r", "c")
    _digits(c, _countdown(m), cx, cy + 10, 18.5, th.text)


def _widget_compact_base(c, ui, m) -> None:
    th = m.theme
    W = WIDGET_W
    glass(c, th, W, COMPACT_H, m.glass)
    _widget_controls(c, ui, th, m, 21, 24, 25)
    room = min(150, W - 42 - _update_button(c, ui, th, m, 92, 21, 21))
    icon(c, "pin", W - 24, 20, 13, th.accent, 1.4)
    c.text(m.city, W - 34, 24.5, fit(c, m.city, 12, "s", room), th.text, "s")
    c.text(m.next.arabic_name, W - 18, 68, 22, th.text, "b")
    c.text(format_time_12h_ar(m.next.prayer_time), W - 18, 88, 12, th.accent, "s")


def _compact_dynamic(c, m) -> None:
    th = m.theme
    _ring(c, th, 43, 67, 22, 4.5, m.progress, th.track)
    icon(c, m.next.key, 43, 67, 19, th.accent, 1.5)
    _digits(c, _countdown(m), 132, 71, 24, th.text)
    c.text({"iftar": "متبقي على الإفطار", "suhoor": "حتى آخر السحور"}.get(m.meal, "متبقي"), 132, 88, 11, th.sub, "r", "c")


# --------------------------------------------------------------------------- settings
TABS = ("المواقيت", "التنبيهات", "صوت الأذان", "إضافات", "المظهر")
SOUND_TAB, EXTRAS_TAB = 2, 3


def draw_settings(c, ui, m) -> None:
    ui.begin()
    th = m.theme
    W = SETTINGS_W
    glass(c, th, W, SETTINGS_H, max(0.90, m.glass))
    window_header(c, ui, th, W, "الإعدادات", m.act.close)
    pill_button(c, ui, th, "feedback", 60, 14, 142, 30, "مشكلة أو اقتراح؟", m.act.open_feedback, ic="pencil", size=11.5)
    segmented(c, ui, th, "tabs", 20, 58, W - 40, 38, TABS, m.tab, m.act.set_tab)
    (_settings_location, _settings_alerts, _settings_sound, _settings_extras, _settings_look)[m.tab](c, ui, m)


def _settings_location(c, ui, m) -> None:
    th, s, W = m.theme, m.settings, SETTINGS_W
    x, w = 20, W - 40
    # current location
    y = 112
    c.rrect(x, y, w, 122, 12, fill=th.card, stroke=th.line)
    c.circle(x + w - 38, y + 35, 19, fill=th.active)
    icon(c, "pin", x + w - 38, y + 35, 20, th.accent, 1.6)
    c.text(m.city, x + w - 68, y + 33, fit(c, m.city, 15, "b", 200), th.text, "b")
    c.text(m.loc_note, x + w - 68, y + 51, 11, th.ok if m.loc_ok else th.sub)
    pill_button(c, ui, th, "detect", x + 16, y + 19, 132, 32, "حدّد موقعي الآن", m.act.detect,
                ic="target", enabled=not m.detecting)
    c.rrect(x + 16, y + 70, w - 32, 1, 0.1, fill=th.line)
    switch_row(c, ui, th, "auto_location", x, y + 72, w, 48, "تحديد الموقع تلقائيًا عند التشغيل", "",
               bool(s["auto_location"]), lambda: m.act.toggle("auto_location"))

    # preset cities
    y = 256
    section(c, th, "أو اختر مدينتك", W - 24, y)
    cols, gap, ch = 5, 6, 30
    cw = (w - gap * (cols - 1)) / cols
    for i, name in enumerate(CITIES):
        cx = x + w - (i % cols + 1) * cw - (i % cols) * gap
        cy = y + 12 + (i // cols) * (ch + gap)
        on = name == s["city"]
        rid = "city:" + name
        ui.region(rid, cx, cy, cw, ch, lambda name=name: m.act.set_city(name))
        t = ui.hover(rid)
        c.rrect(cx, cy, cw, ch, 7, fill=th.accent if on else mix(th.card, th.press, t),
                stroke=None if on else th.line)
        size = fit(c, name, 11.5, "s", cw - 8)
        c.text(name, cx + cw / 2, cy + ch / 2 + 4.2, size, th.on_accent if on else th.text, "s", "c")
        focus_ring(c, ui, th, rid, cx, cy, cw, ch, 7)

    # calculation
    y = 472
    section(c, th, "ضبط الحساب", W - 24, y)
    y += 12
    c.rrect(x, y, w, 112, 12, fill=th.card, stroke=th.line)
    c.text("وقت العصر", x + w - 16, y + 25, 12.5, th.text, "s")
    c.text("الحنفي يؤخّر العصر", x + w - 16, y + 43, 11, th.sub)
    segmented(c, ui, th, "asr", x + 16, y + 11, 190, 34, ("الجمهور", "الحنفي"), 1 if s["asr_hanafi"] else 0,
              lambda i: m.act.put("asr_hanafi", bool(i)))
    c.rrect(x + 16, y + 56, w - 32, 1, 0.1, fill=th.line)
    c.text("ضبط الدقائق", x + w - 16, y + 81, 12.5, th.text, "s")
    c.text("لمطابقة أذان مسجدك", x + w - 16, y + 99, 11, th.sub)
    off = int(s["minute_offset"])
    step = lambda d: m.act.put("minute_offset", max(-15, min(15, off + d)))
    c.rrect(x + 16, y + 67, 134, 34, 8, fill=th.track)
    icon_button(c, ui, th, "off-", "minus", x + 33, y + 84, 28, lambda: step(-1), glyph=16)
    icon_button(c, ui, th, "off+", "plus", x + 133, y + 84, 28, lambda: step(1), glyph=16)
    c.text(f"{off:+d}" if off else "0", x + 83, y + 89, 14, th.accent if off else th.text, "b", "c", rtl=False)

    c.text("الحساب بطريقة الهيئة المصرية العامة للمساحة، ويعمل بدون إنترنت", W / 2, SETTINGS_H - 26, 11, th.dim, "r", "c")


def _settings_alerts(c, ui, m) -> None:
    th, s, W = m.theme, m.settings, SETTINGS_W
    x, w = 20, W - 40
    y = 128
    section(c, th, "تنبيهات الصلاة", W - 24, y)
    y += 12
    c.rrect(x, y, w, 222, 12, fill=th.card, stroke=th.line)
    rows = (
        ("alert_adhan", "عند دخول وقت الصلاة", "إشعار على الشاشة وقت الأذان"),
        ("alert_pre_10m", "قبل الأذان بـ 10 دقائق", "تذكير للاستعداد والوضوء"),
        ("alert_sound", "نغمة هادئة", "صوت قصير لو النداء الصوتي والأذان مقفولين"),
    )
    for i, (key, title, sub) in enumerate(rows):
        switch_row(c, ui, th, key, x, y + 4 + i * 54, w, 54, title, sub, bool(s[key]),
                   lambda key=key: m.act.toggle(key))
        c.rrect(x + 16, y + 4 + (i + 1) * 54, w - 32, 1, 0.1, fill=th.line)
    pill_button(c, ui, th, "test_prayer", x + 16, y + 177, w - 32, 34, "تجربة تنبيه الصلاة", m.act.test_prayer, ic="bell")

    y = 386
    section(c, th, "الأذكار والأدعية", W - 24, y)
    y += 12
    c.rrect(x, y, w, 236, 12, fill=th.card, stroke=th.line)
    switch_row(c, ui, th, "dhikr_enabled", x, y + 4, w, 52, "أذكار دورية وصلاة على النبي ﷺ",
               "بطاقة صامتة تظهر وتختفي وحدها", bool(s["dhikr_enabled"]), lambda: m.act.toggle("dhikr_enabled"))
    c.rrect(x + 16, y + 56, w - 32, 1, 0.1, fill=th.line)
    switch_row(c, ui, th, "include_duas_in_dhikr", x, y + 58, w, 52, "تضمين الأدعية المختارة مع الأذكار",
               "تذكير بأدعية الرزق والهمّ والعلم دوريًا", bool(s["include_duas_in_dhikr"]),
               lambda: m.act.toggle("include_duas_in_dhikr"))
    c.rrect(x + 16, y + 110, w - 32, 1, 0.1, fill=th.line)
    c.text("تظهر كل", x + w - 16, y + 144, 12.5, th.text, "s")
    cur = int(s["dhikr_interval_min"])
    segmented(c, ui, th, "interval", x + 72, y + 122, 290, 34, tuple(map(str, DHIKR_STEPS)),
              DHIKR_STEPS.index(cur) if cur in DHIKR_STEPS else None,
              lambda i: m.act.put("dhikr_interval_min", DHIKR_STEPS[i]))
    c.text("دقيقة", x + 60, y + 144, 12, th.sub)
    pill_button(c, ui, th, "test_dhikr", x + 16, y + 184, w - 32, 34, "اعرض ذكرًا أو دعاءً الآن", m.act.show_dhikr, ic="beads")


def _settings_sound(c, ui, m) -> None:
    th, s, W = m.theme, m.settings, SETTINGS_W
    x, w = 20, W - 40
    y = 128
    section(c, th, "النداء الصوتي", W - 24, y)
    y += 12
    c.rrect(x, y, w, 116, 12, fill=th.card, stroke=th.line)
    switch_row(c, ui, th, "voice_alerts", x, y + 4, w, 54, "صوت ينبّهك باسم الصلاة",
               "«اقترب موعد صلاة المغرب»، ثم «حان الآن موعد أذان المغرب»", bool(s["voice_alerts"]),
               lambda: m.act.toggle("voice_alerts"))
    c.rrect(x + 16, y + 58, w - 32, 1, 0.1, fill=th.line)
    switch_row(c, ui, th, "adhan_fajr", x, y + 58, w, 54, "تشغيل الصوت في الفجر أيضًا",
               "مقفول في البداية حتى لا يوقظ النائمين", bool(s["adhan_fajr"]), lambda: m.act.toggle("adhan_fajr"))

    y = 284
    section(c, th, "المؤذن", W - 24, y + 1)
    chosen = str(s["adhan_voice"])
    group = m.voice_group
    segmented(c, ui, th, "voices", x, y - 17, 250, 28, ("مشايخ مصر", "مؤذنون آخرون"), group, m.act.show_voices, size=11.5)
    y += 20
    gap, ch = 6, 38
    cw = (w - gap) / 2
    own = os.path.basename(str(s["adhan_file"]))
    choices = [("", "بدون أذان", "النداء الصوتي أو النغمة فقط"),
               (OWN, "ملف من جهازك", own if chosen == OWN and own else "أي أذان تحبه بصيغة MP3")]
    for voice, (name, _) in VOICES.items():
        if (voice in EGYPT) == bool(group):
            continue
        if m.library.busy == voice:
            note = f"يتم التنزيل… {m.library.percent}%" if m.library.percent else "يتم التنزيل…"
        elif m.library.failed == voice:
            note = "تعذّر التنزيل، تأكد من الإنترنت واضغط مرة أخرى"
        elif m.library.have(voice):
            note = "جاهز على جهازك"
        else:
            note = "يُنزَّل مرة واحدة من " + ("إسلام ويب" if voice in EGYPT else "AlAdhan.com")
        choices.append((voice, name, note))
    for i, (voice, name, note) in enumerate(choices):
        cx, cy = x + w - (i % 2 + 1) * cw - (i % 2) * gap, y + (i // 2) * (ch + gap)
        rid, on = "voice:" + voice, voice == chosen
        ui.region(rid, cx, cy, cw, ch, lambda voice=voice: m.act.choose_voice(voice))
        c.rrect(cx, cy, cw, ch, 9, fill=mix(th.active if on else th.card, th.press, ui.hover(rid)),
                stroke=th.accent if on else th.line, sw=1.6 if on else 1.0)
        c.circle(cx + cw - 19, cy + ch / 2, 6.5, stroke=th.accent if on else th.dim, sw=1.4)
        if on:
            c.circle(cx + cw - 19, cy + ch / 2, 3.4, fill=th.accent)
        c.text(name, cx + cw - 34, cy + 16.5, fit(c, name, 12.5, "s", cw - 44), th.text, "s")
        c.text(note, cx + cw - 34, cy + 31, fit(c, note, 10, "r", cw - 44, 8.0), th.sub)
        focus_ring(c, ui, th, rid, cx, cy, cw, ch, 9)

    y = 534
    c.rrect(x, y, w, 50, 12, fill=th.card, stroke=th.line)
    c.text("مستوى الصوت", x + w - 16, y + 29.5, 12.5, th.text, "s")
    slider(c, ui, th, "adhan_volume", x + 62, y + 25, 230, float(s["adhan_volume"]), 0.1, 1.0,
           lambda v: m.act.put("adhan_volume", round(v, 2)))
    c.text(f"{round(float(s['adhan_volume']) * 100)}%", x + 16, y + 29.5, 12, th.sub, "s", "l", rtl=False)
    y = 598
    if m.playing:
        pill_button(c, ui, th, "stop_sound", x, y, w, 38, "إيقاف الصوت", m.act.stop_sound, primary=True, ic="stop", size=12.5)
    else:
        pill_button(c, ui, th, "test_sound", x, y, w, 38, "اسمع التنبيه كاملًا كأنه وقت الصلاة", m.act.test_prayer, ic="play", size=12.5)


def _settings_extras(c, ui, m) -> None:
    th, s, W = m.theme, m.settings, SETTINGS_W
    x, w = 20, W - 40

    def rows(y, items) -> None:
        for i, (key, title, sub) in enumerate(items):
            switch_row(c, ui, th, key, x, y + i * 54, w, 54, title, sub, bool(s[key]), lambda key=key: m.act.toggle(key))
            if i:
                c.rrect(x + 16, y + i * 54, w - 32, 1, 0.1, fill=th.line)

    y = 128
    section(c, th, "بعد الصلاة", W - 24, y)
    y += 12
    c.rrect(x, y, w, 108, 12, fill=th.card, stroke=th.line)
    rows(y + 4, (("after_prayer", "أذكار بعد الصلاة", "بطاقة هادئة تفتح لك الأذكار بالعدّاد"),))
    c.rrect(x + 16, y + 58, w - 32, 1, 0.1, fill=th.line)
    c.text("بعد الأذان بـ", x + w - 16, y + 87, 12.5, th.text, "s")
    cur = int(s["after_prayer_min"])
    segmented(c, ui, th, "after_min", x + 72, y + 66, 220, 34, tuple(map(str, AFTER_STEPS)),
              AFTER_STEPS.index(cur) if cur in AFTER_STEPS else None,
              lambda i: m.act.put("after_prayer_min", AFTER_STEPS[i]))
    c.text("دقيقة", x + 60, y + 87, 12, th.sub)

    y = 280
    section(c, th, "رمضان والجمعة", W - 24, y)
    y += 12
    c.rrect(x, y, w, 168, 12, fill=th.card, stroke=th.line)
    rows(y + 4, (("ramadan", "وضع رمضان", "عدّاد الإفطار والسحور، يعمل وحده في الشهر الكريم"),
                 ("friday", "يوم الجمعة", "تذكير بسورة الكهف وصلوات أكثر على النبي ﷺ")))
    c.rrect(x + 16, y + 112, w - 32, 1, 0.1, fill=th.line)
    c.text("ضبط التاريخ الهجري", x + w - 16, y + 137, 12.5, th.text, "s")
    c.text(f"اليوم {m.hijri}", x + w - 16, y + 155, 11, th.sub)
    off = int(s["hijri_shift"])
    step = lambda d: m.act.put("hijri_shift", max(-2, min(2, off + d)))
    c.rrect(x + 16, y + 123, 134, 34, 8, fill=th.track)
    icon_button(c, ui, th, "hijri-", "minus", x + 33, y + 140, 28, lambda: step(-1), glyph=16)
    icon_button(c, ui, th, "hijri+", "plus", x + 133, y + 140, 28, lambda: step(1), glyph=16)
    c.text(f"{off:+d}" if off else "0", x + 83, y + 145, 14, th.accent if off else th.text, "b", "c", rtl=False)

    y = 492
    section(c, th, "على جهازك", W - 24, y)
    y += 12
    c.rrect(x, y, w, 116, 12, fill=th.card, stroke=th.line)
    rows(y + 4, (("quiet_fullscreen", "بدون صوت أثناء ملء الشاشة", "لو فيلم أو عرض مالي الشاشة، تظهر البطاقة بدون صوت"),
                 ("tasbih_on", "السبحة على الويدجت", "عدّاد سريع يبدأ من جديد كل فجر")))
    c.text("لإضافة أدعيتك الخاصة: افتح «الأدعية المختارة» ثم «أدعيتي»", W / 2, SETTINGS_H - 18, 11, th.dim, "r", "c")


def _settings_look(c, ui, m) -> None:
    th, s, W = m.theme, m.settings, SETTINGS_W
    x, w = 20, W - 40
    y = 128
    section(c, th, "الألوان", W - 24, y)
    y += 12
    gap = 10
    cw = (w - 2 * gap) / 3
    for i, (key, t2) in enumerate(THEMES.items()):
        cx = x + w - (i + 1) * cw - i * gap
        rid = "theme:" + key
        ui.region(rid, cx, y, cw, 116, lambda key=key: m.act.put("theme", key))
        on = t2 is th
        c.rrect(cx, y, cw, 116, 12, fill=mix(th.card, th.press, ui.hover(rid)),
                stroke=th.accent if on else th.line, sw=1.6 if on else 1.0)
        c.rrect(cx + 8, y + 8, cw - 16, 70, 8, fill=0xFF000000 | t2.bg2, fill2=0xFF000000 | t2.bg, stroke=th.line)
        _ring(c, t2, cx + 36, y + 43, 17, 4, 0.68, t2.track)
        c.rrect(cx + cw - 60, y + 28, 44, 6, 3, fill=t2.text)
        c.rrect(cx + cw - 46, y + 41, 30, 5, 2.5, fill=t2.sub)
        c.rrect(cx + cw - 52, y + 53, 36, 7, 3.5, fill=t2.accent)
        c.text(t2.name, cx + cw / 2, y + 101, 12, th.accent if on else th.text, "s", "c")
        focus_ring(c, ui, th, rid, cx, y, cw, 116, 12)

    # size and glass density
    y = 268
    c.rrect(x, y, w, 100, 12, fill=th.card, stroke=th.line)
    sx, sw_ = x + 62, 196
    c.text("حجم الويدجت", x + w - 16, y + 21, 12.5, th.text, "s")
    c.text("أو Ctrl مع عجلة الماوس فوقه", x + w - 16, y + 38, 11, th.sub)
    size = float(s["widget_size"])
    slider(c, ui, th, "widget_size", sx, y + 25, sw_, size, SIZE_MIN, SIZE_MAX, m.act.set_size)
    c.text(f"{round(size * 100)}%", x + 16, y + 29.5, 12, th.sub, "s", "l", rtl=False)
    c.rrect(x + 16, y + 50, w - 32, 1, 0.1, fill=th.line)
    y += 50
    c.text("كثافة الزجاج", x + w - 16, y + 21, 12.5, th.text, "s")
    c.text("كلما قلّت ظهرت الخلفية", x + w - 16, y + 38, 11, th.sub)
    slider(c, ui, th, "glass", sx, y + 25, sw_, m.glass, GLASS_MIN, GLASS_MAX, m.act.set_glass)
    c.text(f"{round(m.glass * 100)}%", x + 16, y + 29.5, 12, th.sub, "s", "l", rtl=False)

    y = 390
    section(c, th, "على سطح المكتب", W - 24, y)
    y += 12
    rows = (
        ("compact", "الوضع المصغّر", "الصلاة القادمة والعدّاد فقط", bool(s["compact"]), m.act.toggle_compact),
        ("always_on_top", "فوق كل النوافذ", "بدلًا من البقاء خلفها على سطح المكتب", bool(s["always_on_top"]), m.act.toggle_topmost),
        ("locked", "قفل المكان", "يمنع تحريكه بالخطأ", bool(s["locked"]), lambda: m.act.toggle("locked")),
        ("startup", STARTUP_LABEL, "يبدأ تلقائيًا بعد تسجيل الدخول", m.startup, m.act.toggle_startup),
        ("check_updates", "التنبيه بالتحديثات الجديدة", f"الإصدار الحالي {VERSION}", bool(s["check_updates"]),
         lambda: m.act.toggle("check_updates")),
    )
    rh = 47
    c.rrect(x, y, w, 8 + rh * len(rows), 12, fill=th.card, stroke=th.line)
    for i, (key, title, sub, on, action) in enumerate(rows):
        switch_row(c, ui, th, key, x, y + 4 + i * rh, w, rh, title, sub, on, action)
        if i:
            c.rrect(x + 16, y + 4 + i * rh, w - 32, 1, 0.1, fill=th.line)


# --------------------------------------------------------------------------- occasions
def draw_occasions(c, ui, m) -> None:
    ui.begin()
    th, W = m.theme, OCCASIONS_W
    glass(c, th, W, OCCASIONS_H, max(0.90, m.glass))
    window_header(c, ui, th, W, "المناسبات الإسلامية", m.act.close)
    x, w = 20, W - 40
    first, rest = m.occasions[0], m.occasions[1:]
    y = 62
    c.rrect(x, y, w, 104, 14, fill=th.active, stroke=th.active_edge)
    c.text("الأقرب", x + w - 20, y + 29, 11, th.accent, "s")
    c.text(first.name, x + w - 20, y + 57, fit(c, first.name, 18, "b", w - 130), th.text, "b")
    c.text(f"{DAYS_AR[first.gregorian_date.weekday()]} {first.gregorian_str}  ·  {first.hijri_str}",
           x + w - 20, y + 82, 11, th.sub)
    if first.days_remaining <= 1:
        c.text("اليوم" if first.days_remaining == 0 else "غدًا", x + 52, y + 60, 24, th.accent, "b", "c")
    else:
        c.text(str(first.days_remaining), x + 52, y + 56, 34, th.accent, "b", "c", rtl=False)
        c.text(days_phrase(first.days_remaining).split()[-1] if first.days_remaining > 2 else "يوم",
               x + 52, y + 76, 11.5, th.sub, "s", "c")

    y = 180
    c.rrect(x, y, w, 8 + 56 * len(rest), 14, fill=th.card, stroke=th.line)
    for i, occ in enumerate(rest):
        ry = y + 4 + i * 56
        if i:
            c.rrect(x + 16, ry, w - 32, 1, 0.1, fill=th.line)
        c.text(occ.name, x + w - 18, ry + 25, 13, th.text, "s")
        c.text(f"{occ.gregorian_str}  ·  {occ.hijri_str}", x + w - 18, ry + 43, 11, th.sub)
        c.text(days_phrase(occ.days_remaining), x + 18, ry + 33, 12.5, th.accent, "s", "l")
    c.text("التواريخ حسابية، وقد تختلف يومًا حسب رؤية الهلال", W / 2, OCCASIONS_H - 27, 11, th.dim, "r", "c")


# --------------------------------------------------------------------------- reading lists
TEXT_SIZE, LINE_H = 20.0, 38.0        # Amiri with vowel marks needs this much air
_line_cache: dict[tuple[str, float, float], list[str]] = {}


def reading_lines(c, body: str, width: float) -> list[str]:
    """Wrapped lines of a dua or dhikr. Cached: a scrolling list asks on every frame."""
    key = (body, TEXT_SIZE, width)
    if key not in _line_cache:
        if len(_line_cache) > 200:
            _line_cache.clear()
        _line_cache[key] = _balanced(c, body, TEXT_SIZE, "n", width)
    return _line_cache[key]


def _scroll_list(c, ui, th, win_h, x, y, w, h, cards, draw_card) -> None:
    """Draw ``cards`` [(id, height, data)] in a scrolling viewport.

    draw_card(id, data, top, height, region) paints one card; ``region(click)``
    registers the part of it that is really visible.
    """
    gap = 10.0
    total = sum(card[1] for card in cards) + gap * (len(cards) - 1)
    offset = ui.scrolled(total, h)
    c.clip(x - 6, y, w + 12, h)
    top = 0.0
    for rid, ch, data in cards:
        ui.anchors[rid] = (top, ch)
        cy = y + top - offset
        seen_top, seen_bottom = max(y, cy), min(y + h, cy + ch)

        def region(click, rid=rid, a=seen_top, b=seen_bottom) -> None:
            # Hidden cards keep an empty region, so the keyboard can still reach them.
            ui.region(rid, x, a, w, max(0.0, b - a), click)

        if seen_bottom > seen_top:
            draw_card(rid, data, cy, ch, region)
        else:
            region(lambda: None)
        top += ch + gap
    # Cards dissolve into the window instead of being cut by a hard edge.
    for edge, amount in ((0, min(1.0, offset / 24)), (1, min(1.0, (ui.scroll_max - offset) / 24))):
        if amount > 0:
            ey = y if edge == 0 else y + h - 22
            tint = mix(0xFF000000 | th.bg2, 0xFF000000 | th.bg, (ey + 11) / win_h)
            solid, clear = fade(tint, 0.92 * amount), fade(tint, 0.0)
            c.rrect(x, ey, w, 22, 0.01, fill=clear if edge else solid, fill2=solid if edge else clear)
    c.unclip()
    if ui.scroll_max <= 0:
        return
    # Slim scroll bar in the left margin, where right-to-left windows keep it.
    bar = max(36.0, h * h / total)
    by = y + (h - bar) * offset / ui.scroll_max

    def drag(_px: float) -> None:
        ui.scroll_to((ui.pointer[1] - y - bar / 2) / max(1.0, h - bar) * ui.scroll_max)

    ui.region("scrollbar", 2, y, x - 4, h, drag=drag)
    t = ui.hover("scrollbar")
    c.rrect(9 - t, by, 3 + 2 * t, bar, 2.5, fill=mix(th.edge, th.accent, 0.35 + 0.5 * t))


def _card(c, th, x, y, w, h, hover: float, lit: float) -> None:
    """Reading card; ``lit`` turns it green for a copied dua or a finished dhikr."""
    c.rrect(x, y, w, h, 14, fill=mix(mix(th.card, th.card_hi, hover), fade(th.ok, 0.13), lit),
            stroke=mix(mix(th.line, th.active_edge, hover), fade(th.ok, 0.6), lit))


def _done_mark(c, th, cx, cy, r, t: float) -> None:
    """Filled disc with a tick that grows with ``t``."""
    c.circle(cx, cy, r * (0.6 + 0.4 * t), fill=fade(th.ok, t))
    if t > 0.3:
        icon(c, "check", cx, cy, r * 1.15, fade(0xFF0B1F18 if th.dark else 0xFFFFFFFF, t), 2.0)


# --------------------------------------------------------------------------- duas library
def draw_duas(c, ui, m) -> None:
    ui.begin()
    th, W, H = m.theme, DUAS_W, DUAS_H
    glass(c, th, W, H, max(0.94, m.glass))
    window_header(c, ui, th, W, "الأدعية المختارة", m.act.close)
    x, w = 20, W - 40
    own = len(DUAS_CATEGORIES)  # the last tab holds what the user wrote
    tab = max(0, min(own, int(m.tab)))
    segmented(c, ui, th, "dua_tabs", x, 58, w, 38, tuple(cat[0] for cat in DUAS_CATEGORIES) + ("أدعيتي",), tab, m.act.set_tab)
    title, items = DUAS_CATEGORIES[tab][1:] if tab < own else ("أدعيتي الخاصة", [(body, "") for body in m.my_duas])
    c.text(title, x + w - 4, 124, 14, th.text, "b")
    if items:
        c.text("اضغط على الدعاء لنسخه", x + 4, 123.5, 11, th.sub, "r", "l")
    top, page = 140, H - 140 - 72

    cards = []
    for i, (body, source) in enumerate(items):
        lines = reading_lines(c, body, w - 48)
        cards.append((f"dua:{tab}:{i}", 24 + LINE_H * len(lines) + 42, (i, body, source, lines)))

    def small_button(rid, bx, by, bw, label, ic, click, strong) -> None:
        if by >= top and by + 26 <= top + page:  # a half hidden button cannot be pressed
            ui.region(rid, bx, by, bw, 26, click)
        t = ui.hover(rid)
        c.rrect(bx, by, bw, 26, 7, fill=th.accent if strong else mix(th.active, th.press, t))
        tone = th.on_accent if strong else mix(th.sub, th.text, t)
        icon(c, ic, bx + bw - 14, by + 13, 14, tone, 1.5)
        c.text(label, bx + bw - 25, by + 17, 11, tone, "s")

    def draw_card(rid, data, y, h, region) -> None:
        i, body, source, lines = data
        region(lambda: m.act.copy_dua(rid, body))
        hover = ui.hover(rid)
        copied = ui.ease("copied:" + rid, 1.0 if m.copied_dua == rid else 0.0)
        _card(c, th, x, y, w, h, hover, copied)
        for k, line in enumerate(lines):
            c.text(line, x + w - 24, y + 24 + LINE_H * k + 19, TEXT_SIZE, th.text, "n")
        fy = y + h - 34
        if source:
            sw = c.measure(source, 11, "s") + 20
            c.rrect(x + w - 20 - sw, fy, sw, 22, 11, fill=th.active)
            c.text(source, x + w - 20 - sw / 2, fy + 15, 11, th.accent, "s", "c")
        else:
            armed = m.dua_armed == i
            small_button(f"edit:{i}", x + w - 20 - 66, fy - 2, 66, "تعديل", "pencil", lambda: m.act.edit_dua(i), False)
            small_button(f"delete:{i}", x + w - 20 - 66 - 8 - 74, fy - 2, 74, "تأكيد؟" if armed else "حذف", "trash",
                         lambda: m.act.delete_dua(i), armed)
        if copied > 0.02:
            _done_mark(c, th, x + 32, fy + 11, 9, copied)
            c.text("تم النسخ", x + 48, fy + 15.3, 11.5, fade(th.ok, copied), "s", "l")
        if copied < 0.98:
            tone = fade(mix(th.sub, th.accent, hover), 1 - copied)
            icon(c, "copy", x + 32, fy + 11, 16, tone, 1.4)
            c.text("نسخ", x + 48, fy + 15.3, 11.5, tone, "s", "l")
        focus_ring(c, ui, th, rid, x, y, w, h, 14)

    if cards:
        _scroll_list(c, ui, th, H, x, top, w, page, cards, draw_card)
    else:
        ui.anchors.clear()
        ui.scrolled(0, page)
        cy = top + page / 2 - 30
        c.circle(W / 2, cy, 34, fill=th.active, stroke=th.active_edge)
        icon(c, "pencil", W / 2, cy, 32, th.accent, 1.5)
        c.text("اكتب دعاءك أو ذكرك المفضّل", W / 2, cy + 66, 15, th.text, "b", "c")
        c.text("يُحفظ على جهازك فقط، ويظهر لك وسط بطاقات الأذكار", W / 2, cy + 90, 12, th.sub, "r", "c")
    if tab < own:
        pill_button(c, ui, th, "show_random_dua", x, H - 58, w, 40, "اعرض دعاءً على الشاشة الآن",
                    m.act.show_dua, primary=True, ic="book", size=13)
    else:
        pill_button(c, ui, th, "show_random_dua", x, H - 58, 150, 40, "اعرض واحدًا الآن", m.act.show_dua,
                    enabled=bool(items), size=12)
        pill_button(c, ui, th, "add_dua", x + 160, H - 58, w - 160, 40, "أضف دعاءً أو ذكرًا", m.act.add_dua,
                    primary=True, ic="plus", size=13)


# --------------------------------------------------------------------------- adhkar
def times_phrase(n: int) -> str:
    if n <= 2:
        return ("مرة واحدة", "مرتان")[n - 1]
    return f"{n} مرات" if n <= 10 else f"{n} مرة"


def draw_adhkar(c, ui, m) -> None:
    ui.begin()
    th, W, H = m.theme, ADHKAR_W, ADHKAR_H
    glass(c, th, W, H, max(0.94, m.glass))
    window_header(c, ui, th, W, "الأذكار", m.act.close)
    x, w = 20, W - 40
    tab = int(m.tab)
    segmented(c, ui, th, "adhkar_tabs", x, 58, w, 38, ("أذكار الصباح", "أذكار المساء", "بعد الصلاة"), tab,
              m.act.set_tab, size=12.5)
    items, counts = ((MORNING_ADHKAR, m.adhkar_counts_morning), (EVENING_ADHKAR, m.adhkar_counts_evening),
                     (AFTER_ADHKAR, m.after_counts))[tab]
    done = finished_count(items, counts)
    prefix = f"adhkar:{tab}:"
    _adhkar_header(c, ui, m, x, 108, w, items, counts, done, tab, prefix)

    cards = []
    for i, (title, body, target) in enumerate(items):
        lines = reading_lines(c, body, w - 48)
        cards.append((f"{prefix}{i}", 74 + LINE_H * len(lines) + 10, (i, title, target, lines)))

    def draw_card(rid, data, y, h, region) -> None:
        i, title, target, lines = data
        region(lambda: m.act.tap_adhkar(tab, i))
        cur = counts.get(i, 0)
        hover = ui.hover(rid)
        full = ui.ease("done:" + rid, 1.0 if cur >= target else 0.0)
        _card(c, th, x, y, w, h, hover, full)
        c.text(title, x + w - 24, y + 31, 14, mix(th.accent, th.ok, full), "b")
        c.text(times_phrase(target), x + w - 24, y + 50, 11, th.sub)
        # the counter: an arc that fills with every tap, then a tick
        cx, cy, r = x + 42, y + 36, 21
        ripple = ui.pulsing(rid)
        if ripple is not None:
            c.circle(cx, cy, r + 13 * ripple, stroke=fade(th.ok if full else th.accent, 0.7 * (1 - ripple)), sw=2)
        if full < 1:
            shown = ui.ease("count:" + rid, cur / target)
            c.arc(cx, cy, r, 0, 359.99, fade(th.track, 1 - full), 4)
            if shown > 0.004:
                c.arc(cx, cy, r, -90, 359.5 * min(1.0, shown), fade(th.accent_hi, 1 - full), 4, fade(th.accent_lo, 1 - full))
            c.text(str(cur), cx, cy + 5.2, 15 if cur < 100 else 13, fade(th.text, 1 - full), "b", "c", rtl=False)
        if full > 0:
            _done_mark(c, th, cx, cy, r, full)
            c.text("تم", cx + r + 10, cy + 5, 13, fade(th.ok, full), "b", "l")
        elif hover > 0:
            c.text("اضغط للعدّ", cx + r + 10, cy + 4.5, 11, fade(th.sub, hover), "r", "l")
        ink = mix(th.text, th.sub, full * 0.8)
        for k, line in enumerate(lines):
            c.text(line, x + w - 24, y + 74 + LINE_H * k + 18, TEXT_SIZE, ink, "n")
        focus_ring(c, ui, th, rid, x, y, w, h, 14)

    _scroll_list(c, ui, th, H, x, 180, w, H - 180 - 70, cards, draw_card)

    by = H - 56
    started = any(counts.values())
    armed = started and getattr(m, "reset_armed", False)
    pill_button(c, ui, th, "adhkar_reset", x, by, 150, 38, "اضغط مرة أخرى للتأكيد" if armed else "ابدأ من جديد",
                lambda: m.act.reset_adhkar(tab), enabled=started, size=11.5 if armed else 12)
    if done < len(items):
        c.rrect(x + 160, by, 42, 38, 7, fill=th.card_hi, stroke=th.line)
        icon_button(c, ui, th, "adhkar_prev", "up", x + 181, by + 19, 34, lambda: m.act.step_adhkar_page(-1))
        pill_button(c, ui, th, "adhkar_next", x + 212, by, w - 212, 38, "انتقل إلى الذكر التالي",
                    lambda: m.act.step_adhkar_page(1), primary=True, ic="down", size=12.5)
    else:
        pill_button(c, ui, th, "adhkar_done", x + 160, by, w - 160, 38, "إغلاق", m.act.close, size=12.5)


def _adhkar_header(c, ui, m, x, y, w, items, counts, done, tab, prefix) -> None:
    """One segment per dhikr; they become a warm banner once all are finished."""
    th, n, h = m.theme, len(items), 60
    full = ui.ease(f"all:{tab}", 1.0 if done == n else 0.0)
    if full < 1:
        k = 1 - full
        c.text(f"أتممت {done} من {n}", x + w - 4, y + 19, 14, fade(th.text, k), "b")
        c.text(f"أذكار صلاة {m.after_name}" if tab == 2 else "يبقى تقدّمك محفوظًا حتى الفجر", x + 4, y + 18.5, 11, fade(th.sub, k), "r", "l")
        gap = 5.0
        cell = (w - gap * (n - 1)) / n
        for i, (_, _, target) in enumerate(items):
            sx = x + w - (i + 1) * cell - i * gap
            part = ui.ease(f"seg:{prefix}{i}", min(1.0, counts.get(i, 0) / target))
            c.rrect(sx, y + 34, cell, 7, 3.5, fill=fade(th.track, k))
            if part > 0.02:
                fw = max(7.0, cell * part)
                c.rrect(sx + cell - fw, y + 34, fw, 7, 3.5, fill=fade(th.ok if part >= 1 else th.accent, k))
    if full > 0:
        c.rrect(x, y, w, h, 14, fill=fade(th.ok, 0.16 * full), stroke=fade(th.ok, 0.55 * full))
        _done_mark(c, th, x + w - 34, y + h / 2, 17, full)
        c.text("تقبّل الله منك!", x + w - 64, y + 27, 16, fade(th.text, full), "b")
        c.text(("أتممت أذكار الصباح كاملة", "أتممت أذكار المساء كاملة", f"أتممت أذكار صلاة {m.after_name}")[tab],
               x + w - 64, y + 46, 11.5, fade(th.sub, full))
        icon(c, ("Sunrise", "crescent", "beads")[tab], x + 34, y + h / 2, 26, fade(th.accent, full), 1.5)


# --------------------------------------------------------------------------- prayers and khatma
def draw_track(c, ui, m) -> None:
    ui.begin()
    th, W = m.theme, TRACK_W
    glass(c, th, W, TRACK_H, max(0.94, m.glass))
    window_header(c, ui, th, W, "صلواتي ووردي", m.act.close)
    segmented(c, ui, th, "track_tabs", 20, 58, W - 40, 38, ("صلواتي", "ورد القرآن"), int(m.tab), m.act.set_tab, size=12.5)
    (_track_prayers, _track_khatma)[int(m.tab)](c, ui, m, 20, W - 40)


def _switches(c, ui, m, x, y, w, rows) -> None:
    th = m.theme
    c.rrect(x, y, w, 8 + 50 * len(rows), 12, fill=th.card, stroke=th.line)
    for i, (key, title, sub) in enumerate(rows):
        switch_row(c, ui, th, key, x, y + 4 + i * 50, w, 50, title, sub, bool(m.settings[key]),
                   lambda key=key: m.act.toggle(key))
        if i:
            c.rrect(x + 16, y + 4 + i * 50, w - 32, 1, 0.1, fill=th.line)


def _track_prayers(c, ui, m, x, w) -> None:
    """The last seven days, today first; every circle can be marked or cleared."""
    th, today, prayed = m.theme, m.now.date(), m.settings["prayed"]
    col = lambda i: x + w - 128 - i * 58
    for i, key in enumerate(OBLIGATORY_PRAYERS):
        c.text(PRAYER_LABELS_AR[key], col(i), 126, 11.5, th.sub, "s", "c")
    top, row = 138, 46
    c.rrect(x, top, w, 7 * row, 14, fill=th.card, stroke=th.line)
    for n in range(7):
        day, y = today - timedelta(days=n), top + n * row
        if n == 0:
            c.rrect(x, y, w, row, 14, fill=th.active, stroke=th.active_edge)
        elif n > 1:
            c.rrect(x + 16, y, w - 32, 1, 0.1, fill=th.line)
        name = ("اليوم", "أمس")[n] if n < 2 else DAYS_AR[day.weekday()]
        c.text(name, x + w - 18, y + row / 2 + 4.8, 13, th.accent if n == 0 else th.text, "b" if n == 0 else "s")
        for i, key in enumerate(OBLIGATORY_PRAYERS):
            cx, cy, rid = col(i), y + row / 2, f"mark:{n}:{key}"
            if not m.is_due(day, key):
                c.circle(cx, cy, 2.5, fill=th.dim)  # its time has not come
                continue
            ui.region(rid, cx - 27, y + 2, 54, row - 4, lambda day=day, key=key: m.act.mark_prayer(day, key))
            _mark(c, ui, th, rid, cx, cy, 12, str(i) in prayed.get(day.isoformat(), ""))
            focus_ring(c, ui, th, rid, cx - 18, cy - 18, 36, 36, 9)

    y, gap = top + 7 * row + 10, 10
    done, due = week_score(prayed, today, sum(m.is_due(today, key) for key in OBLIGATORY_PRAYERS))
    days = streak(prayed, today)
    bw = (w - gap) / 2
    for bx, value, label in ((x + bw + gap, f"{done} من {due}" if due else "0", "في آخر 7 أيام"),
                             (x, days_phrase(days) if days else "0", "أيام كاملة متتالية")):
        c.rrect(bx, y, bw, 58, 12, fill=th.card, stroke=th.line)
        c.text(value, bx + bw / 2, y + 27, 16, th.accent, "b", "c")
        c.text(label, bx + bw / 2, y + 45, 11, th.sub, "r", "c")
    _switches(c, ui, m, x, y + 68, w, (
        ("track_remind", "تذكير قبل خروج الوقت", "بطاقة واحدة قبلها بنصف ساعة، لو لم تعلّم عليها"),
        ("track_on", "العلامات على الويدجت", "دائرة بجانب كل صلاة، اضغطها بعد أن تصلّي")))


def _track_khatma(c, ui, m, x, w) -> None:
    (_khatma_running if m.settings["khatma"] else _khatma_new)(c, ui, m, x, w)
    _switches(c, ui, m, x, TRACK_H - 128, w, (
        ("khatma_remind", "تذكير بعد العشاء", "بطاقة واحدة لو بقي شيء من ورد اليوم"),
        ("khatma_on", "الورد على الويدجت", "صفحات اليوم وزر «أتممته»")))


def _khatma_new(c, ui, m, x, w) -> None:
    th, W = m.theme, TRACK_W
    c.circle(W / 2, 154, 34, fill=th.active, stroke=th.active_edge)
    icon(c, "mushaf", W / 2, 154, 32, th.accent, 1.5)
    c.text("في كم يوم تحب أن تختم القرآن؟", W / 2, 218, 16, th.text, "b", "c")
    segmented(c, ui, th, "khatma_days", x, 236, w, 40, tuple(f"{n} يومًا" if n > 10 else f"{n} أيام" for n in KHATMA_DAYS),
              KHATMA_DAYS.index(m.khatma_days), lambda i: m.act.choose_khatma(KHATMA_DAYS[i]), size=12)
    c.rrect(x, 290, w, 78, 14, fill=th.active, stroke=th.active_edge)
    pages = daily_pages(m.khatma_days, PAGES - m.khatma_page)
    c.text(f"{pages_phrase(pages)} كل يوم", W / 2, 322, 18, th.accent, "b", "c")
    c.text(f"يعني حوالي {pages_phrase(math.ceil(pages / 5))} بعد كل صلاة", W / 2, 348, 12, th.sub, "r", "c")
    c.rrect(x, 382, w, 56, 12, fill=th.card, stroke=th.line)
    c.text("أبدأ من", x + w - 16, 406, 12.5, th.text, "s")
    c.text(f"صفحة {m.khatma_page + 1}  ·  سورة {surah_at(m.khatma_page + 1)}", x + w - 16, 425, 11, th.sub)
    pill_button(c, ui, th, "khatma_from", x + 14, 393, 150, 34, "قرأت جزءًا بالفعل", m.act.ask_page, size=11.5)
    pill_button(c, ui, th, "khatma_start", x, 454, w, 44, "ابدأ الختمة", m.act.start_khatma, primary=True, ic="mushaf", size=14)


def _khatma_running(c, ui, m, x, w) -> None:
    th, k, left = m.theme, m.settings["khatma"], m.khatma_left
    page, finished = k["page"], k["page"] == PAGES
    # ---- today
    y, h = 108, 126
    full = ui.ease("khatma:full", 0.0 if left else 1.0)
    c.rrect(x, y, w, h, 14, fill=mix(th.active, fade(th.ok, 0.16), full), stroke=mix(th.active_edge, fade(th.ok, 0.55), full))
    right = x + w - 18
    cx, cy = x + 62, y + h / 2
    if left:
        size = k["target"] - k["from"]
        c.text("ورد اليوم", right, y + 29, 12, th.accent, "s")
        text = portion_phrase(k)
        c.text(text, right, y + 61, fit(c, text, 19, "b", w - 150), th.text, "b")
        c.text(f"سورة {surah_at(page + 1)}  ·  الجزء {juz_at(page + 1)}", right, y + 86, 12, th.sub)
        c.text(f"حوالي {pages_phrase(math.ceil(size / 5))} بعد كل صلاة", right, y + 106, 11, th.sub)
        c.arc(cx, cy, 40, 0, 359.99, th.track, 6)
        part = ui.ease("khatma:part", (page - k["from"]) / size)
        if part > 0.004:
            c.arc(cx, cy, 40, -90, 359.5 * part, th.accent_hi, 6, th.accent_lo)
        c.text(str(left), cx, cy + 4, 21, th.text, "b", "c", rtl=False)
        c.text("باقية", cx, cy + 20, 10.5, th.sub, "r", "c")
    else:
        c.text("مبارك ختم القرآن" if finished else "تمّ ورد اليوم", right, y + 56, 20, th.text, "b")
        c.text("تقبّل الله منك، ونفعك بما قرأت" if finished else
               f"ورد الغد يبدأ من صفحة {page + 1}", right, y + 84, 12, th.sub)
        _done_mark(c, th, cx, cy, 30, full)
    # ---- what to do with it
    y = 246
    if finished:
        pill_button(c, ui, th, "khatma_end", x, y, w, 44, "ابدأ ختمة جديدة", m.act.end_khatma, primary=True, ic="mushaf", size=13.5)
    elif left:
        pill_button(c, ui, th, "khatma_finish", x + 148, y, w - 148, 44, "أتممت ورد اليوم", m.act.finish_portion,
                    primary=True, ic="check", size=13.5)
        pill_button(c, ui, th, "khatma_open", x, y, 138, 44, "افتح المصحف", m.act.open_mushaf, size=12)
    else:
        pill_button(c, ui, th, "khatma_more", x + 148, y, w - 148, 44, "أكمل القراءة في المصحف", m.act.open_mushaf,
                    ic="mushaf", size=12.5)
        pill_button(c, ui, th, "khatma_undo", x, y, 138, 44, "تراجع", m.act.undo_portion, enabled=page > k["from"], size=12)
    # ---- where the reader stopped
    y = 302
    c.rrect(x, y, w, 60, 12, fill=th.card, stroke=th.line)
    c.text("آخر صفحة قرأتها", x + w - 16, y + 26, 12.5, th.text, "s")
    c.text("اضغط على الرقم لتكتبه", x + w - 16, y + 44, 11, th.sub)
    c.rrect(x + 14, y + 11, 168, 38, 9, fill=th.track)
    icon_button(c, ui, th, "page-", "minus", x + 34, y + 30, 32, lambda: m.act.set_page(page - 1), glyph=16)
    icon_button(c, ui, th, "page+", "plus", x + 162, y + 30, 32, lambda: m.act.set_page(page + 1), glyph=16)
    ui.region("page", x + 56, y + 13, 84, 34, m.act.ask_page)
    c.rrect(x + 56, y + 13, 84, 34, 7, fill=fade(th.press, ui.hover("page")))
    c.text(str(page), x + 98, y + 36, 17, th.accent, "b", "c", rtl=False)
    focus_ring(c, ui, th, "page", x + 56, y + 13, 84, 34, 7)
    # ---- the whole khatma
    y = 374
    c.rrect(x, y, w, 144, 12, fill=th.card, stroke=th.line)
    c.text("الختمة", x + w - 16, y + 27, 12.5, th.text, "s")
    c.text(f"{page} من {PAGES} صفحة  ·  {page * 100 // PAGES}%", x + 16, y + 27, 12, th.accent, "s", "l")
    c.rrect(x + 16, y + 40, w - 32, 8, 4, fill=th.track)
    part = ui.ease("khatma:all", page / PAGES)
    if part > 0:
        fw = max(8.0, (w - 32) * part)
        c.rrect(x + w - 16 - fw, y + 40, fw, 8, 4, fill=th.ok if finished else th.accent)
    end = last_day(k)
    note = "اكتملت الختمة" if finished else \
        f"تختم إن شاء الله {DAYS_AR[end.weekday()]} {end.day} {GREGORIAN_MONTHS_AR[end.month - 1]}"
    c.text(note, x + w - 16, y + 74, 12, th.text, "s")
    if not finished:
        c.text("لو فاتك يوم يتوزّع الباقي على الأيام وحده", x + w - 16, y + 94, 11, th.sub)
        pill_button(c, ui, th, "khatma_end", x + 16, y + 105, w - 32, 28, "اضغط مرة أخرى للتأكيد" if m.khatma_armed
                    else "ابدأ ختمة جديدة من الأول", m.act.end_khatma, size=11.5)


# --------------------------------------------------------------------------- a message to the developer
def draw_feedback(c, ui, m) -> None:
    ui.begin()
    th, W, H, s = m.theme, FEEDBACK_W, FEEDBACK_H, m.sender
    glass(c, th, W, H, max(0.94, m.glass))
    window_header(c, ui, th, W, "مشكلة أو اقتراح", m.act.close)
    x, w = 20, W - 40
    if s.state == "sent":
        _done_mark(c, th, W / 2, 210, 36, 1.0)
        c.text("وصلت رسالتك", W / 2, 292, 20, th.text, "b", "c")
        c.text("شكرًا لك، رأيك يحسّن البرنامج لكل من يستخدمه", W / 2, 320, 12.5, th.sub, "r", "c")
        pill_button(c, ui, th, "feedback_more", x + w / 2 + 5, H - 64, w / 2 - 5, 42, "رسالة أخرى", m.act.write_message, size=12.5)
        pill_button(c, ui, th, "feedback_close", x, H - 64, w / 2 - 5, 42, "إغلاق", m.act.close, primary=True, size=12.5)
        return
    sending = s.state == "sending"
    segmented(c, ui, th, "feedback_kind", x, 62, w, 40, ("عندي مشكلة", "أقترح ميزة"), s.kind, m.act.feedback_kind, size=13)

    # the message: a click anywhere on it opens the text field
    y, h = 116, 244
    if not sending:
        ui.region("message", x, y, w, h, m.act.write_message)
    hover = ui.hover("message")
    c.rrect(x, y, w, h, 14, fill=mix(th.card, th.card_hi, hover), stroke=mix(th.line, th.accent, 0.3 + 0.5 * hover))
    if s.message:
        lines = [line for part in s.message.split("\n") for line in _wrap(c, part, 13.5, "r", w - 40)]
        shown = lines if len(lines) <= 8 else lines[:7] + ["…"]
        for i, line in enumerate(shown):
            c.text(line, x + w - 20, y + 32 + i * 24, 13.5, th.text)
        icon(c, "pencil", x + 22, y + h - 20, 15, th.accent, 1.4)
        c.text("تعديل", x + 36, y + h - 15.5, 11.5, th.accent, "s", "l")
    else:
        c.circle(W / 2, y + 84, 28, fill=th.active, stroke=th.active_edge)
        icon(c, "pencil", W / 2, y + 84, 26, th.accent, 1.5)
        c.text("اضغط هنا واكتب", W / 2, y + 144, 15, th.text, "b", "c")
        c.text(("ماذا حدث؟ وماذا كنت تفعل وقتها؟", "ما الميزة؟ وفيمَ ستفيدك؟")[s.kind], W / 2, y + 168, 12, th.sub, "r", "c")

    y = 372
    c.rrect(x, y, w, 60, 12, fill=th.card, stroke=th.line)
    c.text("للرد عليك (اختياري)", x + w - 16, y + 26, 12.5, th.text, "s")
    note = s.contact or "اترك إيميلًا أو رقمًا لو تحب أن نرد"
    c.text(note, x + w - 16, y + 45, fit(c, note, 11.5, "r", w - 130), th.accent if s.contact else th.sub)
    pill_button(c, ui, th, "contact", x + 14, y + 13, 84, 34, "تعديل" if s.contact else "اكتب", m.act.write_contact,
                enabled=not sending, size=12)
    if s.state == "failed":
        c.text("لم تُرسل. تأكد من الإنترنت وحاول مرة أخرى، وكلامك محفوظ", W / 2, 462, 12, th.accent, "s", "c")
    else:
        c.text(f"يُرسل مع كلامك رقم الإصدار ({VERSION}) ونوع النظام فقط", W / 2, 462, 11, th.dim, "r", "c")
    pill_button(c, ui, th, "feedback_send", x, H - 74, w, 48, "جارٍ الإرسال…" if sending else "إرسال", m.act.send_feedback,
                primary=bool(s.message) and not sending, enabled=bool(s.message) and not sending, size=14)


# --------------------------------------------------------------------------- toasts
def _balanced(c, s: str, size: float, weight: str, width: float) -> list[str]:
    """Wrap to the fewest lines, then narrow them so no word is left alone on the last one."""
    lines = _wrap(c, s, size, weight, width)
    while len(lines) > 1 and width > 120:
        tighter = _wrap(c, s, size, weight, width - 8)
        if len(tighter) != len(lines):
            break
        lines, width = tighter, width - 8
    return lines


def _wrap(c, s: str, size: float, weight: str, width: float) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in s.split():
        trial = f"{cur} {word}" if cur else word
        if cur and c.measure(trial, size, weight) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def toast_layout(c, kind: str, body: str) -> tuple[list[str], float, float, float]:
    """Return (lines, font size, line height, card height)."""
    if kind == "dhikr":
        letters = sum(ch.isalpha() for ch in body)
        size, lh = (18.0, 33.0) if letters > 130 else (21.0, 38.0)
        lines = _balanced(c, body, size, "n", TOAST_W - 44)
        return lines, size, lh, 56 + lh * len(lines) + 14
    size, lh = 12.5, 21.0
    lines = _wrap(c, body, size, "r", TOAST_W - (170 if kind == "adhan" else 96))
    return lines, size, lh, max(84.0, 52 + lh * len(lines) + 12)


def draw_toast(c, th, kind: str, title: str, body: str, icon_name: str) -> None:
    lines, size, lh, h = toast_layout(c, kind, body)
    c.clear(0)
    x, y, w = TOAST_PAD, TOAST_PAD, TOAST_W
    for i in range(12, 0, -1):  # layered outlines make a soft drop shadow
        c.rrect(x - i, y - i + 4, w + 2 * i, h + 2 * i, 14 + i, fill=round(1.5 + (12 - i) * 0.55) << 24)
    c.rrect(x, y, w, h, 14, fill=0xFA000000 | th.bg2, fill2=0xFA000000 | th.bg, stroke=th.edge)
    right = x + w - 20
    if kind == "dhikr":
        icon(c, icon_name, right - 8, y + 27, 18, th.accent, 1.5)
        c.text(title, right - 24, y + 31, 12, th.accent, "s")
        for i, line in enumerate(lines):
            c.text(line, x + w / 2, y + 74 + i * lh, size, th.text, "n", "c")
        return
    c.circle(right - 20, y + h / 2, 22, fill=th.active, stroke=th.active_edge)
    icon(c, icon_name, right - 20, y + h / 2, 23, th.accent, 1.6)
    base = y + h / 2 - (lh * len(lines) + 4) / 2 + 9
    c.text(title, right - 56, base, 15, th.text, "b")
    for i, line in enumerate(lines):
        c.text(line, right - 56, base + 23 + i * lh, size, th.sub)
    if kind == "adhan":  # a click anywhere on the card stops the sound
        bx, by = x + 16, y + h / 2 - 17
        c.rrect(bx, by, 74, 34, 8, fill=th.accent)
        icon(c, "stop", bx + 58, by + 17, 15, th.on_accent, 1.5)
        c.text("إيقاف", bx + 46, by + 21.5, 12.5, th.on_accent, "s")


# --------------------------------------------------------------------------- app icon
def draw_app_icon(c, size: float) -> None:
    """Rounded emerald tile with a gold crescent."""
    c.clear(0)
    k = size / 24
    c.rrect(0.6 * k, 0.6 * k, 22.8 * k, 22.8 * k, 6 * k, fill=0xFF1B5A49, fill2=0xFF0A2A22)
    s = k * 0.86
    c.figure(ICONS["crescent"], 12 * k - 11.6 * s, 12 * k - 12.4 * s, s, fill=0xFFF3CE77)


def date_line(now: datetime, hijri: str) -> str:
    return f"{DAYS_AR[now.weekday()]}  ·  {hijri}"
