"""End-to-end check on a real Windows desktop: tests, screenshots of every view, RAM, CPU.

Run verify.bat. Results go to tools/report.txt and tools/previews/*.png.
"""

from __future__ import annotations

import ctypes
from ctypes import byref, sizeof, wintypes
from datetime import datetime
import io
import os
import subprocess
import sys
import time
import traceback
from types import SimpleNamespace
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "tools", "previews")
REPORT = os.path.join(ROOT, "tools", "report.txt")
os.makedirs(OUT, exist_ok=True)
report = open(REPORT, "w", encoding="utf-8")


def say(text: str) -> None:
    report.write(text + "\n")
    report.flush()


class MEMORY(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
        (n, ctypes.c_size_t) for n in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
            "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage",
            "PeakPagefileUsage", "PrivateUsage")]


def run_tests() -> None:
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.discover(ROOT, "test_*.py")
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    say("== tests ==\n" + stream.getvalue())
    say(f"TESTS {'PASSED' if result.wasSuccessful() else 'FAILED'}: {result.testsRun} run")


def render_previews() -> None:
    from prayer_times import CITIES, get_next_prayer, get_upcoming_occasions, gregorian_to_hijri_ar
    from salah_ui import views as V
    from salah_ui.core import AZKAR_LIST, DEFAULT_SETTINGS
    from salah_ui.gfx import Canvas
    from salah_ui.theme import THEMES
    from salah_ui.ui import UI

    class Act:
        def __getattr__(self, name):
            return lambda *a: None

    from salah_ui.track import at_page, new_khatma

    now = datetime(2026, 12, 30, 14, 5, 17)
    lat, lng = CITIES["المنيا"]
    today, nxt = get_next_prayer(now, lat, lng, 2.0)
    occ = get_upcoming_occasions(now.date())
    KHATMA = at_page(new_khatma("2026-12-30", 30, 62), 70)
    settings = dict(DEFAULT_SETTINGS, city="المنيا", khatma=KHATMA, prayed={"2026-12-29": "01234", "2026-12-30": "0"})

    def model(theme, **extra):
        m = SimpleNamespace(
            theme=THEMES[theme], now=now, today=today, next=nxt, progress=0.64, city="المنيا",
            date_line=V.date_line(now, gregorian_to_hijri_ar(now.date())), glass=1.0, compact=False,
            occasion=V.occasion_phrase(occ[0].days_remaining, occ[0].name), occasions=occ, settings=settings,
            adhkar_evening=True, adhkar_done=5, copied_dua="", reset_armed=False, update="",
            adhkar_counts_morning={}, adhkar_counts_evening={}, after_counts={0: 3, 4: 12}, after_name="الظهر",
            my_duas=["اللهم بارك لي في وقتي وعلّمني ما ينفعني", "يا رب"], dua_armed=1, hijri="21 رجب 1448 هـ", voice_group=0,
            meal="", tasbih_on=True, tasbih=47, tasbih_armed=False, track_on=True, khatma_on=True,
            is_marked=lambda day, key: key == "Fajr", khatma=KHATMA,
            is_due=lambda day, key: day < now.date() or today[key] <= now, khatma_days=30, khatma_page=0,
            sender=__import__("feedback").Sender([], "", None), khatma_armed=False, khatma_left=KHATMA["target"] - KHATMA["page"],
            tab=0, act=Act(), playing=False, library=__import__("adhan").Library([], "", None), loc_note="تم التحديد تلقائيًا", loc_ok=True, detecting=False, startup=True)
        m.__dict__.update(extra)
        return m

    for name in THEMES:
        for compact in (False, True):
            c = Canvas(V.WIDGET_W, V.widget_height({"compact": compact, "tasbih_on": True, "khatma_on": True}), 1.5)
            m = model(name, compact=compact)
            t = time.perf_counter()
            V.draw_widget(c, UI(), m)
            V.draw_widget_dynamic(c, m)
            say(f"draw {name} compact={compact}: {(time.perf_counter() - t) * 1000:.1f} ms")
            c.save_png(os.path.join(OUT, f"widget_{name}{'_compact' if compact else ''}.png"))
    for compact in (False, True):
        c = Canvas(V.WIDGET_W, V.widget_height({"compact": compact, "tasbih_on": True, "khatma_on": True}), 1.5)
        m = model("sand", compact=compact, update="تحديث", city="المدينة المنورة")
        V.draw_widget(c, UI(), m)
        V.draw_widget_dynamic(c, m)
        c.save_png(os.path.join(OUT, f"update{'_compact' if compact else ''}.png"))
    for tab in range(5):
        c = Canvas(V.SETTINGS_W, V.SETTINGS_H, 1.5)
        V.draw_settings(c, UI(), model("emerald", tab=tab))
        c.save_png(os.path.join(OUT, f"settings_{tab}.png"))
    for name in THEMES:
        for tab, chosen in enumerate((settings, settings, dict(settings, khatma={}))):
            c = Canvas(V.TRACK_W, V.TRACK_H, 1.5)
            V.draw_track(c, UI(), model(name, tab=min(tab, 1), settings=chosen))
            c.save_png(os.path.join(OUT, f"track_{name}_{tab}.png"))
    c = Canvas(V.OCCASIONS_W, V.OCCASIONS_H, 1.5)
    V.draw_occasions(c, UI(), model("emerald"))
    c.save_png(os.path.join(OUT, "occasions.png"))
    # Whole lists in one tall picture, every tab in every theme.
    from salah_ui.core import DUAS_CATEGORIES, EVENING_ADHKAR

    normal = V.DUAS_H, V.ADHKAR_H
    partial, everything = {0: 1, 4: 2, 10: 4, 11: 37}, {i: a[2] for i, a in enumerate(EVENING_ADHKAR)}
    for name in THEMES:
        for kind, draw, tabs, tall in (("duas", V.draw_duas, len(DUAS_CATEGORIES) + 1, 1260), ("adhkar", V.draw_adhkar, 3, 2560)):
            for tab in range(tabs):
                V.DUAS_H = V.ADHKAR_H = tall
                c = Canvas(V.DUAS_W, tall, 1.0)
                draw(c, UI(), model(name, tab=tab, adhkar_counts_morning=partial))
                c.save_png(os.path.join(OUT, f"{kind}_{name}_{tab}.png"))
    V.DUAS_H, V.ADHKAR_H = normal
    c, ui = Canvas(V.ADHKAR_W, V.ADHKAR_H, 1.5), UI()
    m = model("sand", tab=1, adhkar_counts_evening=everything)
    V.draw_adhkar(c, ui, m)
    ui.scroll = ui.scroll_target = 400.0
    t = time.perf_counter()
    V.draw_adhkar(c, ui, m)
    say(f"one scrolling frame of the adhkar list: {(time.perf_counter() - t) * 1000:.1f} ms")
    c.save_png(os.path.join(OUT, "adhkar_done.png"))
    probe = Canvas(1, 1, 1.5)
    for i, (title, body) in enumerate(AZKAR_LIST):
        h = V.toast_layout(probe, "dhikr", body)[3]
        c = Canvas(V.TOAST_W + 36, h + 36, 1.5)
        V.draw_toast(c, THEMES[list(THEMES)[i % 3]], "dhikr", title, body, "beads")
        c.save_png(os.path.join(OUT, f"dhikr_{i:02d}.png"))
    h = V.toast_layout(probe, "prayer", "حيّ على الصلاة، تقبّل الله منك")[3]
    c = Canvas(V.TOAST_W + 36, h + 36, 1.5)
    V.draw_toast(c, THEMES["emerald"], "prayer", "حان الآن وقت صلاة العصر", "حيّ على الصلاة، تقبّل الله منك", "Asr")
    c.save_png(os.path.join(OUT, "toast_prayer.png"))


def check_tray(host: int, pid: int) -> None:
    """Is the icon registered with the shell, and does a click hide and show the widget?"""
    from salah_ui import win

    class ID(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT), ("guid", ctypes.c_byte * 16)]

    rect = wintypes.RECT()
    found = win.shell32.Shell_NotifyIconGetRect(byref(ID(sizeof(ID), host, 1)), byref(rect)) == 0
    say(f"== tray ==\nicon registered: {found}")

    def shown() -> bool:
        hwnd = None
        while True:
            hwnd = win.user32.FindWindowExW(None, hwnd, win.WINDOW_CLASS_NAME, "مواقيت الصلاة")
            if not hwnd:
                return False
            if ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
                return True

    states = [shown()]
    for _ in range(2):
        win.user32.PostMessageW(host, win.WM_TRAYICON, 1, win.WM_LBUTTONUP)
        time.sleep(1.2)
        states.append(shown())
    say(f"visible, after click, after second click: {states}\nTRAY TOGGLE {'OK' if states == [True, False, True] else 'PROBLEM'}")


def measure_app() -> None:
    from salah_ui import win
    from salah_ui.core import app_command

    psapi, k32 = ctypes.WinDLL("psapi"), win.kernel32
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(MEMORY), wintypes.DWORD]
    k32.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(wintypes.FILETIME)] * 4

    before = win.running_instances()
    say(f"== single instance ==\nrunning before launch: {[p for _, p in before]}")
    for _, pid in before:
        proc = k32.OpenProcess(0x0410, False, pid)
        mem = MEMORY(cb=sizeof(MEMORY))
        psapi.GetProcessMemoryInfo(proc, byref(mem), sizeof(mem))
        k32.CloseHandle(proc)
        say(f"copy already in use: working set {mem.WorkingSetSize / 1048576:.1f} MB "
            f"(peak {mem.PeakWorkingSetSize / 1048576:.1f}), private {mem.PrivateUsage / 1048576:.1f} MB")
    subprocess.Popen(app_command())
    time.sleep(8)
    first = win.running_instances()
    subprocess.Popen(app_command())
    time.sleep(8)
    second = win.running_instances()
    say(f"after launch 1: {[p for _, p in first]}\nafter launch 2: {[p for _, p in second]}")
    say("SINGLE INSTANCE " + ("OK" if len(first) == len(second) == 1 and first[0][1] != second[0][1] else "PROBLEM"))
    if not second:
        return

    host, pid = second[0]
    check_tray(host, pid)
    proc = k32.OpenProcess(0x0410, False, pid)

    def cpu() -> float:
        t = [wintypes.FILETIME() for _ in range(4)]
        k32.GetProcessTimes(proc, *[byref(x) for x in t])
        return sum((x.dwHighDateTime << 32 | x.dwLowDateTime) for x in t[2:]) / 1e7

    def gdi() -> int:
        return ctypes.windll.user32.GetGuiResources(ctypes.c_void_p(proc), 0)

    time.sleep(10)
    objects = gdi()
    c0, t0 = cpu(), time.perf_counter()
    time.sleep(30)
    used, wall = cpu() - c0, time.perf_counter() - t0
    mem = MEMORY(cb=sizeof(MEMORY))
    psapi.GetProcessMemoryInfo(proc, byref(mem), sizeof(mem))
    say(f"GDI objects {objects} -> {gdi()} (steady means nothing leaks)")
    k32.CloseHandle(proc)
    mb = 1024 * 1024
    say("== idle cost, full widget visible and counting ==")
    say(f"working set {mem.WorkingSetSize / mb:.1f} MB (peak {mem.PeakWorkingSetSize / mb:.1f}), "
        f"private {mem.PrivateUsage / mb:.1f} MB")
    say(f"cpu {used:.3f} s over {wall:.1f} s = {100 * used / wall:.2f}% of one core, "
        f"{100 * used / wall / (os.cpu_count() or 1):.3f}% of the machine")


say(f"python {sys.version.split()[0]}, {datetime.now():%Y-%m-%d %H:%M:%S}")
for step in (run_tests, render_previews, measure_app):
    try:
        step()
    except Exception:
        say(f"{step.__name__} CRASHED\n" + traceback.format_exc())
say("DONE")
report.close()
