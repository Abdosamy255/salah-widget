"""What a user writes to the developer: a problem or a wish. Both versions share this file.

It goes to a Google Form that only the developer can read. Besides the words themselves only the
version of the app and the name of the system are sent, and the window says so.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading

FORM = "1FAIpQLScY3K14Eg-xeEFSG9KY9fMMyWY61aD-FJC6aZ7PwXg31hFK1Q"  # the id in the public address of the form
FIELDS = {"kind": "entry.202072071", "message": "entry.1903480042", "contact": "entry.609856100", "about": "entry.694177277"}
ADDRESS = "https://docs.google.com/forms/d/e/{}/formResponse"
MAX_MESSAGE, MAX_CONTACT = 2000, 120
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flash on Windows


def clean(text: object, limit: int) -> str:
    """Keep the lines the user wrote, without the empty space around them."""
    lines = [" ".join(line.split()) for line in str(text).replace("\r", "").split("\n")]
    return "\n".join(line for line in lines if line)[:limit].strip()


def system_name() -> str:
    import platform

    if sys.platform == "win32":
        build = sys.getwindowsversion().build
        return f"Windows {11 if build >= 22000 else 10} ({build})"
    try:
        return platform.freedesktop_os_release()["PRETTY_NAME"]
    except (AttributeError, KeyError, OSError):  # Python 3.9, or no such file
        return "Linux"


def send(answers: dict[str, str]) -> None:
    """Raises OSError or ValueError unless the form took the answers."""
    import urllib.parse
    import urllib.request  # costs several MB, so only the helper process loads it

    data = urllib.parse.urlencode({FIELDS[name]: text for name, text in answers.items() if text}).encode()
    request = urllib.request.Request(ADDRESS.format(FORM), data, {"User-Agent": "SalahWidget"})
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.status != 200 or "formResponse" not in response.geturl():
            raise ValueError(f"answer {response.status} from {response.geturl()}")


def helper(argv: list[str]) -> bool:
    """Run as a short-lived process (see Sender). True when the command line was for us."""
    if "--send-feedback" not in argv:
        return False
    try:
        send(json.loads(sys.stdin.readline()))
        sys.stdout.write("ok")
    except Exception as exc:
        sys.stdout.write(f"failed {exc!a}")
    return True


class Sender:
    """The message that is being written. ``post`` is called from a worker thread after every change."""

    def __init__(self, command: list[str], version: str, post, log=lambda text: None) -> None:
        self.command, self.version, self.post, self.log = command, version, post, log
        self.kind = 0            # 0 a problem, 1 a wish
        self.message = self.contact = ""
        self.state = "writing"   # writing, sending, sent, failed

    def start(self) -> bool:
        if self.state == "sending" or not self.message:
            return False
        self.state = "sending"
        answers = {"kind": ("مشكلة", "اقتراح")[self.kind], "message": self.message, "contact": self.contact}

        def run() -> None:
            result = ""
            try:
                answers["about"] = f"{self.version} · {system_name()}"
                result = subprocess.run(self.command + ["--send-feedback"], input=json.dumps(answers).encode() + b"\n",
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60,
                                        creationflags=HIDDEN).stdout.decode("utf-8", "replace")
            except (OSError, subprocess.SubprocessError) as exc:
                result = repr(exc)
            if result == "ok":
                self.state, self.message = "sent", ""
            else:  # the message stays, so nothing has to be written again
                self.state = "failed"
                self.log(f"Feedback: {result or 'no answer'}")
            self.post()

        threading.Thread(target=run, daemon=True).start()
        return True
