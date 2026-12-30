"""Finding, downloading and checking a newer release. No window code; both versions share this file.

A new release needs nothing special: publish it on GitHub with a higher version tag (v1.3) and the
same file names, and every running copy offers it. GitHub gives the SHA-256 of each file, and a
download that does not match it is thrown away.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading

VERSION = "1.2.1"
SITE_URL = "https://salah-widget.vercel.app/"
API_URL = "https://api.github.com/repos/Abdosamy255/salah-widget/releases/latest"
DOWNLOADS = "https://github.com/Abdosamy255/salah-widget/releases/download/"
MAX_BYTES = 200_000_000
OFFER = "تحديث"  # the update button while it can be pressed
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flash on Windows


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.10' -> (1, 10); trailing zeros do not count, so 1.2 equals 1.2.0."""
    parts = [int(n) for n in re.findall(r"\d+", text)[:4]]
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _open(url: str, timeout: float):
    # Imported here because the network stack costs several MB and is rarely needed.
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": f"SalahWidget/{VERSION}"})
    return urllib.request.urlopen(request, timeout=timeout)


def find_update(asset: str, timeout: float = 10.0) -> dict[str, object] | None:
    """The newer release that carries ``asset``, or None. Raises OSError/ValueError when offline."""
    with _open(API_URL, timeout) as response:
        release = json.loads(response.read(2_000_000).decode("utf-8"))
    tag = str(release["tag_name"])
    if release.get("draft") or release.get("prerelease") or parse_version(tag) <= parse_version(VERSION):
        return None
    for item in release.get("assets", ()):
        url, digest = str(item.get("browser_download_url")), str(item.get("digest") or "")
        if item.get("name") == asset and url.startswith(DOWNLOADS) and re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            return {"version": tag.lstrip("vV"), "url": url, "sha256": digest[7:], "size": int(item["size"])}
    return None  # published, but the file for this system is not there yet


def download(info: dict[str, object], path: str, progress=lambda percent: None) -> None:
    """Save the file to ``path``. Nothing is left there unless size and SHA-256 match."""
    import hashlib

    url, size = str(info["url"]), int(info["size"])
    if not url.startswith(DOWNLOADS) or not 0 < size <= MAX_BYTES:
        raise ValueError("unexpected download")
    part, digest, done, shown = path + ".part", hashlib.sha256(), 0, -1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with _open(url, 30.0) as response, open(part, "wb") as f:
            while done <= size:
                block = response.read(65536)
                if not block:
                    break
                f.write(block)
                digest.update(block)
                done += len(block)
                if done * 100 // size != shown:
                    shown = done * 100 // size
                    progress(min(100, shown))
        if done != size or digest.hexdigest() != info["sha256"]:
            raise ValueError("the downloaded file is damaged")
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)


def helper(argv: list[str], asset: str) -> bool:
    """Run as a short-lived process (see Updater). True when the command line was for us."""
    if "--check-update" in argv:
        try:
            answer = {"online": True, "update": find_update(asset)}
        except Exception as exc:
            answer = {"online": False, "error": repr(exc)}
        sys.stdout.write(json.dumps(answer))
        return True
    if "--download-update" in argv:
        def show(value: object) -> None:
            sys.stdout.write(f"{value}\n")
            sys.stdout.flush()
        try:
            download(json.loads(sys.stdin.readline()), argv[argv.index("--download-update") + 1], show)
            show("ok")
        except Exception as exc:
            show(f"failed {exc!r}")
        return True
    return False


class Updater:
    """What the app knows about updates. Work runs in helper processes, which keeps the network
    stack out of the app's memory; ``post`` is called from a worker thread after every change."""

    def __init__(self, command: list[str], target: str, post, log=lambda text: None) -> None:
        self.command, self.target, self.post, self.log = command, target, post, log
        self.info: dict[str, object] | None = None
        self.state = "idle"      # idle, checking, downloading, ready, installing
        self.online = True
        self.failed = False      # the last download or installation did not work
        self.percent = 0

    @property
    def version(self) -> str:
        return str(self.info["version"]) if self.info else ""

    @property
    def label(self) -> str:
        """Text of the button on the widget; empty while there is nothing to offer."""
        if self.state == "downloading":
            return f"{self.percent}%"
        if self.state in ("ready", "installing"):
            return "يثبّت…"
        return OFFER if self.info else ""

    def _start(self, state: str, work) -> bool:
        if self.state != "idle":
            return False
        self.state = state

        def run() -> None:
            result = "idle"
            try:
                result = work()
            except Exception as exc:
                self.failed = True
                self.log(f"Update: {exc!r}")
            self.state = result
            self.post()

        threading.Thread(target=run, daemon=True).start()
        return True

    def check(self) -> bool:
        def work() -> str:
            try:
                out = subprocess.run(self.command + ["--check-update"], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60,
                                     creationflags=HIDDEN).stdout
                answer = json.loads(out)
            except (OSError, ValueError, subprocess.SubprocessError):
                answer = {"online": False}
            self.online = bool(answer["online"])
            if self.online:
                self.info = answer["update"]
            return "idle"
        return self._start("checking", work)

    def download(self) -> bool:
        if not self.info:
            return False

        def work() -> str:
            self.failed, self.percent = False, 0
            with subprocess.Popen(self.command + ["--download-update", self.target], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=HIDDEN) as proc:
                proc.stdin.write(json.dumps(self.info).encode() + b"\n")
                proc.stdin.flush()
                last = ""
                for line in proc.stdout:
                    last = line.decode("utf-8", "replace").strip()
                    if last.isdigit():
                        self.percent = int(last)
                        self.post()
            if last != "ok":
                raise RuntimeError(last or "the download stopped")
            return "ready"
        return self._start("downloading", work)

    def install(self, work) -> bool:
        """Run ``work()`` (which returns the next state) once the file is ready."""
        if self.state != "ready":
            return False
        self.state = "idle"
        return self._start("installing", work)
