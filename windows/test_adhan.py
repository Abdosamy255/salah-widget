"""Tests of adhan.py, the same for both versions. A small local server stands in for the internet."""

from __future__ import annotations

import http.server
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import adhan  # noqa: E402
from salah_ui.core import DEFAULT_SETTINGS, SOUNDS, SOUND_TYPE, adhan_path, alert_sounds  # noqa: E402

GOOD = b"ID3" + bytes(300_000)
FILES = {"/a7.mp3": GOOD, "/a4.mp3": b"<html>" + bytes(300_000), "/a9.mp3": b"ID3 short"}


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = FILES.get(self.path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Length", str(len(body or b"") + (500 if self.path == "/a1.mp3" else 0)))
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *args) -> None: ...


class TestAdhan(unittest.TestCase):
    def setUp(self) -> None:
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.source = f"http://127.0.0.1:{self.server.server_port}/"
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = os.path.join(self.tmp.name, "voices")

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def test_only_a_complete_recording_is_kept(self) -> None:
        path, shown = os.path.join(self.folder, "x.mp3"), []
        with mock.patch.object(adhan, "SOURCE", self.source), mock.patch.dict(os.environ, no_proxy="127.0.0.1"):
            adhan.fetch("alafasy", path, shown.append)
            self.assertEqual((os.path.getsize(path), shown[-1]), (len(GOOD), 100))
            os.remove(path)
            for voice in ("alafasy2", "alafasy3", "zahrani"):  # a web page, far too short, missing
                with self.assertRaises((OSError, ValueError), msg=voice):
                    adhan.fetch(voice, path)
                self.assertEqual(os.listdir(self.folder), [])

    def test_library_reports_progress_and_the_end(self) -> None:
        script = ("import os, sys; sys.path.insert(0, sys.argv[1]); os.environ['no_proxy'] = '127.0.0.1'; "
                  "import adhan; adhan.SOURCE = sys.argv[2]; adhan.helper(sys.argv)")
        library = adhan.Library([sys.executable, "-c", script, HERE, self.source], self.folder, lambda: None)
        for voice, arrived, failed in (("alafasy", "alafasy", ""), ("zahrani", "", "zahrani")):
            library.arrived = ""
            self.assertTrue(library.get(voice))
            self.assertFalse(library.get("ozcan"))  # one at a time
            end = time.monotonic() + 20
            while library.busy and time.monotonic() < end:
                time.sleep(0.05)
            self.assertEqual((library.arrived, library.failed, library.have(voice)), (arrived, failed, bool(arrived)))

    def test_every_voice_has_an_address(self) -> None:
        self.assertEqual((len(adhan.EGYPT), len(adhan.VOICES)), (8, 14))
        self.assertEqual(adhan.address("refaat"), "https://audio.islamweb.net/audio/download/122665")
        self.assertEqual(adhan.address("alafasy"), "https://cdn.aladhan.com/audio/adhans/a7.mp3")

    def test_what_is_played(self) -> None:
        library = adhan.Library([], self.folder, lambda: None)
        s = dict(DEFAULT_SETTINGS)
        names = lambda key, kind: [os.path.basename(p) for p in alert_sounds(s, library, key, kind)]
        self.assertEqual(names("Asr", "pre10"), ["pre_Asr" + SOUND_TYPE])
        self.assertEqual(names("Asr", "adhan"), ["now_Asr" + SOUND_TYPE])
        s["adhan_voice"] = "zahrani"
        self.assertEqual(adhan_path(s, library), "")  # chosen, not fetched yet
        os.makedirs(self.folder)
        open(library.path("zahrani"), "wb").close()
        self.assertEqual(names("Asr", "adhan"), ["now_Asr" + SOUND_TYPE, "zahrani.mp3"])
        s["adhan_voice"], s["adhan_file"], s["voice_alerts"] = adhan.OWN, library.path("zahrani"), False
        self.assertEqual((names("Asr", "adhan"), names("Asr", "pre10")), (["zahrani.mp3"], []))
        s["adhan_file"] = "gone.mp3"
        self.assertEqual(names("Asr", "adhan"), [])

    def test_every_sentence_is_included(self) -> None:
        for kind in ("pre", "now"):
            for key in ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha"):
                self.assertGreater(os.path.getsize(os.path.join(SOUNDS, f"{kind}_{key}{SOUND_TYPE}")), 5000)


if __name__ == "__main__":
    unittest.main()
