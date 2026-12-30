"""Try the standalone .exe the way a new user meets it: empty profile, no Python on PATH.

  python tools\\verify_exe.py path\\to\\SalahWidget-Windows.exe

It leaves the widget open on the empty profile, so it can be tried by hand. The profile is
build\\fresh-profile and the results go to tools\\report_exe.txt. Your own settings are not used.
"""

from __future__ import annotations

import ctypes
from ctypes import byref, sizeof, wintypes
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
import winreg

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from salah_ui import win  # noqa: E402
from salah_ui.core import APP_REG_NAME, RUN_REG_PATH  # noqa: E402

EXE = os.path.abspath(sys.argv[1])
PROFILE = os.path.join(ROOT, "build", "fresh-profile")
DATA = os.path.join(PROFILE, "SalahWidget")
report = open(os.path.join(ROOT, "tools", "report_exe.txt"), "w", encoding="utf-8")
k32, psapi = win.kernel32, ctypes.WinDLL("psapi")


def say(text: str) -> None:
    report.write(text + "\n")
    report.flush()


class MEMORY(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in (
        "peak", "ws", "a", "b", "c", "d", "e", "f", "private")]


class ENTRY(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                ("parent", wintypes.DWORD), ("pri", ctypes.c_long), ("flags", wintypes.DWORD),
                ("name", ctypes.c_wchar * 260)]


def processes() -> list[tuple[int, int, str]]:
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap = ctypes.c_void_p(k32.CreateToolhelp32Snapshot(2, 0))
    entry, found = ENTRY(size=sizeof(ENTRY)), []
    ok = ctypes.windll.kernel32.Process32FirstW(snap, byref(entry))
    while ok:
        found.append((entry.pid, entry.parent, entry.name))
        ok = ctypes.windll.kernel32.Process32NextW(snap, byref(entry))
    ctypes.windll.kernel32.CloseHandle(snap)
    return found


def ours() -> list[int]:
    return [pid for pid, _, name in processes() if name.lower() == os.path.basename(EXE).lower()]


def memory(pid: int) -> MEMORY:
    k32.OpenProcess.restype = ctypes.c_void_p
    proc = ctypes.c_void_p(k32.OpenProcess(0x0410, False, pid))
    mem = MEMORY(cb=sizeof(MEMORY))
    psapi.GetProcessMemoryInfo(proc, byref(mem), sizeof(mem))
    ctypes.windll.kernel32.CloseHandle(proc)
    return mem


def startup_value() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH) as key:
            return winreg.QueryValueEx(key, APP_REG_NAME)[0]
    except OSError:
        return None


def main() -> None:
    say(f"exe: {os.path.basename(EXE)}, {os.path.getsize(EXE) / 1048576:.2f} MB")
    say(f"startup entry before: {startup_value()}")
    shutil.rmtree(PROFILE, ignore_errors=True)
    os.makedirs(PROFILE)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "VIRTUAL_ENV", "_PYI"))}
    env["LOCALAPPDATA"] = PROFILE
    env["PATH"] = os.path.join(os.environ["SystemRoot"], "System32")

    out = subprocess.run([EXE, "--locate"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, timeout=60)
    say(f"--locate: exit {out.returncode}, {out.stdout.decode('utf-8', 'replace')!r} {out.stderr[-300:]!r}")

    started = time.perf_counter()
    subprocess.Popen([EXE], env=env)
    while time.perf_counter() - started < 30:
        if win.user32.FindWindowW(win.WINDOW_CLASS_NAME, "مواقيت الصلاة") and ours():
            break
        time.sleep(0.05)
    say(f"first window after {time.perf_counter() - started:.1f} s")
    time.sleep(12)
    first = win.running_instances()
    subprocess.Popen([EXE], env=env)
    time.sleep(12)
    second = win.running_instances()
    say(f"running copies after launch 1: {first}, after launch 2: {second}, processes: {ours()}")
    say("SINGLE INSTANCE " + ("OK" if len(first) == len(second) == 1 and first != second else "PROBLEM"))
    say("files: " + ", ".join(sorted(os.listdir(DATA))))
    with open(os.path.join(DATA, "settings.json"), encoding="utf-8") as f:
        saved = json.load(f)
    say(f"located: {saved['city']} {saved['lat']} {saved['lng']}, theme {saved['theme']}")
    with open(os.path.join(DATA, "salah_widget.log"), encoding="utf-8") as f:
        say("log:\n" + f.read())
    time.sleep(20)
    total = 0.0
    for pid in ours():
        mem = memory(pid)
        total += mem.ws
        say(f"process {pid}: working set {mem.ws / 1048576:.1f} MB (peak {mem.peak / 1048576:.1f}), "
            f"private {mem.private / 1048576:.1f} MB")
    say(f"TOTAL working set {total / 1048576:.1f} MB")
    say(f"startup entry after: {startup_value()}")


try:
    main()
except Exception:
    say("CRASHED\n" + traceback.format_exc())
say("DONE")
report.close()
