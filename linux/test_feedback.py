"""The message to the developer, against a form on this computer."""

import http.server
import json
import os
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock
from urllib.parse import parse_qs

import feedback
from salah_ui import views
from test_habits import FakeApp, datetime

HERE = os.path.dirname(os.path.abspath(__file__))


class Form(http.server.BaseHTTPRequestHandler):
    status, got = 200, []

    def do_POST(self) -> None:
        Form.got.append(parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        self.send_response(Form.status)
        self.end_headers()

    def log_message(self, *args) -> None: ...


class TestSending(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), Form)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.address = f"http://127.0.0.1:{cls.server.server_address[1]}/{{}}/formResponse"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def sender(self, address: str) -> feedback.Sender:
        fields = {name: f"entry.{i}" for i, name in enumerate(feedback.FIELDS, 1)}
        script = ("import sys; sys.path.insert(0, sys.argv[1]); import feedback, json; feedback.FORM = 'test'; "
                  "feedback.ADDRESS = sys.argv[2]; feedback.FIELDS = json.loads(sys.argv[3]); feedback.helper(sys.argv)")
        return feedback.Sender([sys.executable, "-c", script, HERE, address, json.dumps(fields)], "1.7", lambda: None)

    def wait(self, sender) -> None:
        end = time.monotonic() + 30
        while sender.state == "sending" and time.monotonic() < end:
            time.sleep(0.05)

    def test_a_message_arrives_as_written(self) -> None:
        Form.status, Form.got = 200, []
        s = self.sender(self.address)
        self.assertFalse(s.start())  # nothing written yet
        text = "الصوت بيقطع & بيرجع = 100%\nسطر تاني 🙂"
        s.kind, s.message = 1, text
        self.assertTrue(s.start())
        self.assertFalse(s.start())  # one at a time
        self.wait(s)
        self.assertEqual((s.state, s.message), ("sent", ""))
        (got,) = Form.got
        self.assertEqual((got["entry.1"], got["entry.2"]), (["اقتراح"], [text]))
        self.assertNotIn("entry.3", got)  # no contact was given
        self.assertTrue(got["entry.4"][0].startswith("1.7 · "))

    def test_a_message_that_did_not_arrive_is_kept(self) -> None:
        Form.status = 400
        for address in (self.address, "http://127.0.0.1:9/{}/formResponse"):
            s = self.sender(address)
            s.message = "مشكلة"
            s.start()
            self.wait(s)
            self.assertEqual((s.state, s.message), ("failed", "مشكلة"))

    def test_clean(self) -> None:
        self.assertEqual(feedback.clean("  أول   سطر \r\n\r\n ثاني ", 99), "أول سطر\nثاني")
        self.assertEqual(len(feedback.clean("ا" * 9000, feedback.MAX_MESSAGE)), feedback.MAX_MESSAGE)
        self.assertEqual(feedback.clean(" \n ", 9), "")
        self.assertTrue(feedback.system_name())


class TestWindow(unittest.TestCase):
    def setUp(self) -> None:
        from salah_ui.theme import get_theme
        from salah_ui.ui import UI
        self.app, self.ui, self.act = FakeApp(datetime(2027, 1, 1, 14)), UI(), mock.MagicMock()
        self.app.feedback_win = SimpleNamespace(refresh=lambda: None)
        self.theme = get_theme("royal")

    def ids(self) -> list[str]:
        from salah_ui.gfx import Canvas
        canvas = Canvas(views.FEEDBACK_W, views.FEEDBACK_H)
        views.draw_feedback(canvas, self.ui, SimpleNamespace(
            theme=self.theme, glass=0.9, act=self.act, settings=self.app.settings, **self.app.model_extras()))
        canvas.close()
        return [r.id for r in self.ui.regions if r.enabled]

    def test_states(self) -> None:
        app, s = self.app, self.app.sender
        self.assertIn("message", self.ids())
        self.assertNotIn("feedback_send", self.ids())
        app.write_message()
        app.asked[2](" البرنامج   بيقفل ")
        app.write_contact()
        app.asked[2]("me@example.com\n")
        self.assertEqual((s.message, s.contact), ("البرنامج بيقفل", "me@example.com"))
        self.assertIn("feedback_send", self.ids())
        s.message = "كلمة " * 400
        self.ids()  # long messages are cut, not drawn over the rest
        s.state = "sending"
        self.assertFalse({"message", "contact", "feedback_send"} & set(self.ids()))
        s.state = "sent"
        self.assertIn("feedback_more", self.ids())
        app.write_message()
        app.asked[2]("رسالة أخرى")
        self.assertEqual(s.state, "writing")

    def test_news_when_the_window_was_closed(self) -> None:
        self.app.feedback_win = None
        for state, title in (("sent", "وصلت رسالتك"), ("failed", "لم تُرسل رسالتك")):
            self.app.sender.state = state
            self.app.feedback_changed()
            self.assertEqual(self.app.shown[-1][2], title)


if __name__ == "__main__":
    unittest.main()
