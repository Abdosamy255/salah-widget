"""Tests for updates.py, against a small web server on this computer."""

import hashlib
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import updates

FILE = os.urandom(300_000)


class Server(http.server.BaseHTTPRequestHandler):
    release: dict = {}
    body = FILE

    def do_GET(self) -> None:
        data = json.dumps(self.release).encode() if self.path == "/latest" else self.body
        self.send_response(200)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args) -> None:
        pass


class TestUpdates(unittest.TestCase):
    def setUp(self) -> None:
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{self.server.server_port}/"
        self.url = base + "v9.0/App.bin"
        for name, value in (("API_URL", base + "latest"), ("DOWNLOADS", base)):
            patch = mock.patch.object(updates, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.publish()
        Server.body = FILE

    def publish(self, tag: str = "v9.0", **changes) -> None:
        asset = {"name": "App.bin", "size": len(FILE), "browser_download_url": self.url,
                 "digest": "sha256:" + hashlib.sha256(FILE).hexdigest()}
        asset.update(changes.pop("asset", {}))
        Server.release = {"tag_name": tag, "draft": False, "prerelease": False, "assets": [asset], **changes}

    def test_versions_compare_as_numbers(self) -> None:
        p = updates.parse_version
        self.assertTrue(p("v1.10") > p("1.9.9") > p("v1.2") == p("1.2.0"))

    def test_only_a_newer_complete_release_is_offered(self) -> None:
        self.assertEqual(updates.find_update("App.bin")["version"], "9.0")
        self.assertIsNone(updates.find_update("Other.bin"))
        for changes in (dict(tag="v" + updates.VERSION), dict(tag="v0.9"), dict(prerelease=True), dict(draft=True),
                        dict(asset={"digest": None}), dict(asset={"browser_download_url": "http://example.com/App.bin"})):
            self.publish(**changes)
            self.assertIsNone(updates.find_update("App.bin"), changes)

    def test_download_checks_the_file(self) -> None:
        info = updates.find_update("App.bin")
        with tempfile.TemporaryDirectory() as tmp:
            path, seen = os.path.join(tmp, "new", "App.bin"), []
            updates.download(info, path, seen.append)
            with open(path, "rb") as f:
                self.assertEqual(f.read(), FILE)
            self.assertEqual((seen[-1], seen), (100, sorted(seen)))
            os.remove(path)
            for body in (FILE[:-1], FILE + b"x", b"y" + FILE[1:]):
                Server.body = body
                with self.assertRaises(ValueError):
                    updates.download(info, path)
                self.assertEqual(os.listdir(os.path.dirname(path)), [])
            with self.assertRaises(ValueError):
                updates.download(dict(info, url="http://example.com/App.bin"), path)

    def _updater(self, path: str) -> updates.Updater:
        """The real helper processes, pointed at the test server."""
        code = (f"import sys; sys.path.insert(0, {HERE!r}); import updates; updates.API_URL = {updates.API_URL!r}; "
                f"updates.DOWNLOADS = {updates.DOWNLOADS!r}; updates.helper(sys.argv, 'App.bin')")
        self.changes = 0

        def post() -> None:
            self.changes += 1
        return updates.Updater([sys.executable, "-c", code], path, post)

    def _finish(self, up: updates.Updater, busy: str) -> None:
        end = time.monotonic() + 30
        while up.state == busy and time.monotonic() < end:
            time.sleep(0.02)

    def test_check_then_download_in_helper_processes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "App.bin")
            up = self._updater(path)
            self.assertEqual((up.label, up.download()), ("", False))
            self.assertTrue(up.check())
            self.assertFalse(up.check())  # one thing at a time
            self._finish(up, "checking")
            self.assertEqual((up.online, up.version, up.label), (True, "9.0", updates.OFFER))
            self.assertTrue(up.download())
            self._finish(up, "downloading")
            self.assertEqual((up.state, up.percent, up.failed), ("ready", 100, False))
            self.assertEqual(os.path.getsize(path), len(FILE))
            self.assertGreater(self.changes, 1)

    def test_damaged_download_is_reported_and_offered_again(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            up = self._updater(os.path.join(tmp, "App.bin"))
            up.check()
            self._finish(up, "checking")
            Server.body = b"nope"
            up.download()
            self._finish(up, "downloading")
            self.assertEqual((up.state, up.failed, up.label), ("idle", True, updates.OFFER))
            self.assertEqual(os.listdir(tmp), [])

    def test_offline(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        up = self._updater("unused")
        up.check()
        self._finish(up, "checking")
        self.assertEqual((up.online, up.info, up.failed), (False, None, False))


if __name__ == "__main__":
    unittest.main()
