"""Adhan voices: the list, and fetching one when the user picks it. Both versions share this file.

The recordings are not part of this project. They stay with the two sites that offer them for
download, AlAdhan.com (https://aladhan.com/download-adhans) and Islamweb
(https://audio.islamweb.net/audio/adhan); a copy goes from there to the user's own computer.
Any audio file the user has works as well.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading

SOURCE = "https://cdn.aladhan.com/audio/adhans/"
ISLAMWEB = "https://audio.islamweb.net/audio/download/"
VOICES: dict[str, tuple[str, str]] = {  # id -> (name, file at SOURCE, or a number at ISLAMWEB)
    "refaat": ("محمد رفعت", "122665"),
    "abdulbasit": ("عبد الباسط عبد الصمد", "88633"),
    "minshawi": ("محمد صديق المنشاوي", "88639"),
    "husary": ("محمود خليل الحصري", "122667"),
    "mustafa": ("مصطفى إسماعيل", "176760"),
    "banna": ("محمد علي البنا", "122666"),
    "shaisha": ("أبو العينين شعيشع", "122662"),
    "noaina": ("أحمد نعينع", "122663"),
    "alafasy": ("مشاري العفاسي", "a7.mp3"),
    "alafasy2": ("مشاري العفاسي (2)", "a4.mp3"),
    "alafasy3": ("مشاري العفاسي (3)", "a9.mp3"),
    "zahrani": ("منصور الزهراني", "a11-mansour-al-zahrani.mp3"),
    "nafees": ("أحمد النفيس", "a1.mp3"),
    "ozcan": ("مصطفى أوزجان", "a2.mp3"),
}
EGYPT = tuple(voice for voice, (_, file) in VOICES.items() if file.isdigit())
OWN = "file"  # the voice id that stands for the user's own file
MIN_BYTES, MAX_BYTES = 100_000, 25_000_000
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flash on Windows


def address(voice: str) -> str:
    return (ISLAMWEB if voice in EGYPT else SOURCE) + VOICES[voice][1]


def is_mp3(start: bytes) -> bool:
    return start[:3] == b"ID3" or (len(start) > 1 and start[0] == 0xFF and start[1] & 0xE0 == 0xE0)


def fetch(voice: str, path: str, progress=lambda percent: None) -> None:
    """Save a recording to ``path``. Nothing is left there unless it arrived complete."""
    import urllib.request  # costs several MB, so only the helper process loads it

    request = urllib.request.Request(address(voice), headers={"User-Agent": "SalahWidget"})
    part, done, shown = path + ".part", 0, -1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with urllib.request.urlopen(request, timeout=30) as response, open(part, "wb") as f:
            size = int(response.headers.get("Content-Length") or 0)
            while done <= MAX_BYTES:
                block = response.read(65536)
                if not block:
                    break
                if not done and not is_mp3(block):
                    raise ValueError("not an MP3 file")
                f.write(block)
                done += len(block)
                if size and done * 100 // size != shown:
                    shown = done * 100 // size
                    progress(min(100, shown))
        if not MIN_BYTES <= done <= MAX_BYTES or (size and done != size):
            raise ValueError("the recording did not arrive complete")
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)


def helper(argv: list[str]) -> bool:
    """Run as a short-lived process (see Library). True when the command line was for us."""
    if "--fetch-adhan" not in argv:
        return False

    def show(value: object) -> None:
        sys.stdout.write(f"{value}\n")
        sys.stdout.flush()

    voice, path = argv[argv.index("--fetch-adhan") + 1:][:2]
    try:
        fetch(voice, path, show)
        show("ok")
    except Exception as exc:
        show(f"failed {exc!r}")
    return True


class Library:
    """The voices on this computer. ``post`` is called from a worker thread after every change."""

    def __init__(self, command: list[str], folder: str, post, log=lambda text: None) -> None:
        self.command, self.folder, self.post, self.log = command, folder, post, log
        self.busy = ""       # the voice that is being fetched
        self.percent = 0
        self.failed = ""     # the voice that could not be fetched
        self.arrived = ""    # fetched just now, not played yet

    def path(self, voice: str) -> str:
        return os.path.join(self.folder, voice + ".mp3")

    def have(self, voice: str) -> bool:
        return voice in VOICES and os.path.isfile(self.path(voice))

    def get(self, voice: str) -> bool:
        if self.busy or voice not in VOICES:
            return False
        self.busy, self.percent, self.failed = voice, 0, ""

        def run() -> None:
            last = ""
            try:
                with subprocess.Popen(self.command + ["--fetch-adhan", voice, self.path(voice)],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      creationflags=HIDDEN) as proc:
                    for line in proc.stdout:
                        last = line.decode("utf-8", "replace").strip()
                        if last.isdigit():
                            self.percent = int(last)
                            self.post()
            except OSError as exc:
                last = repr(exc)
            if last == "ok":
                self.arrived = voice
            else:
                self.failed = voice
                self.log(f"Adhan: {last or 'the download stopped'}")
            self.busy = ""
            self.post()

        threading.Thread(target=run, daemon=True).start()
        return True
