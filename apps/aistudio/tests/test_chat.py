"""Offline tests: markdown stripping, wrapping, request building, and the SSE
reader against a local fake of the Messages API (no network, no real key)."""

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from aistudio import api, store
from aistudio.text import SANS, plain, spans, wrap


class Fake(BaseHTTPRequestHandler):
    status = 200
    events = []
    seen = {}

    def do_POST(self):
        n = int(self.headers.get("content-length", 0))
        Fake.seen = {"body": json.loads(self.rfile.read(n)), "version": self.headers.get("anthropic-version"),
                     "has_key": bool(self.headers.get("x-api-key")),
                     "has_gkey": bool(self.headers.get("x-goog-api-key")), "path": self.path}
        self.send_response(Fake.status)
        if Fake.status != 200 and "streamGenerateContent" in self.path:
            body = json.dumps({"error": {"code": 400, "status": "INVALID_ARGUMENT",
                                         "message": "API key not valid.",
                                         "details": [{"reason": "API_KEY_INVALID"}]}}).encode()
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if Fake.status != 200:
            body = json.dumps({"type": "error", "error": {"type": "authentication_error",
                                                           "message": "invalid x-api-key"}}).encode()
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        for ev in Fake.events:
            if "type" in ev:
                self.wfile.write(("event: %s\n" % ev["type"]).encode())
            self.wfile.write(("data: %s\n\n" % json.dumps(ev)).encode())
            self.wfile.flush()

    def log_message(self, *a):
        pass


def deltas(*parts, stop="end_turn"):
    ev = [{"type": "message_start", "message": {"id": "m"}},
          {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}]
    ev += [{"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": p}}
           for p in parts]
    ev += [{"type": "content_block_stop", "index": 0},
           {"type": "message_delta", "delta": {"stop_reason": stop}, "usage": {"output_tokens": 3}},
           {"type": "message_stop"}]
    return ev


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.old, cls.gold = api.API_URL, api.GEMINI_URL
        api.API_URL = "http://127.0.0.1:%d/v1/messages" % cls.srv.server_port
        api.GEMINI_URL = "http://127.0.0.1:%d/v1beta/models/%%s:streamGenerateContent?alt=sse" \
            % cls.srv.server_port
        cls.dir = tempfile.mkdtemp()
        cls.key = os.path.join(cls.dir, "api_key")
        with open(cls.key, "w") as f:
            f.write("test-placeholder-key-0000")
        os.chmod(cls.key, 0o644)

    @classmethod
    def tearDownClass(cls):
        api.API_URL, api.GEMINI_URL = cls.old, cls.gold
        cls.srv.shutdown()

    def ask(self, model="claude-haiku-5-5"):
        out = {"text": "", "done": None, "err": None}
        msgs = [{"role": "user", "text": "hi"}, {"role": "assistant", "text": ""},
                {"role": "user", "text": "again"}]
        r = api.Reply(model, msgs, lambda t: out.__setitem__("text", out["text"] + t),
                      lambda s: out.__setitem__("done", s), lambda e: out.__setitem__("err", e),
                      key_path=self.key)
        r.start()
        r.join(10)
        return out

    def test_stream(self):
        Fake.status, Fake.events = 200, deltas("Hel", "lo ", "there")
        out = self.ask()
        self.assertEqual(out["text"], "Hello there")
        self.assertEqual(out["done"], "end_turn")
        b = Fake.seen["body"]
        self.assertEqual(Fake.seen["version"], api.API_VERSION)
        self.assertTrue(Fake.seen["has_key"])
        self.assertEqual(b["model"], "claude-haiku-5-5")
        self.assertEqual(b["thinking"], {"type": "disabled"})
        self.assertEqual(b["output_config"], {"effort": "low"})
        self.assertTrue(b["stream"])
        self.assertNotIn("temperature", b)
        # the empty assistant turn is dropped and the two user turns merged
        self.assertEqual(b["messages"], [{"role": "user", "content": "hi\n\nagain"}])

    def test_sonnet_thinking_off(self):
        Fake.status, Fake.events = 200, deltas("ok")
        self.ask("claude-sonnet-5-5")
        self.assertEqual(Fake.seen["body"]["thinking"], {"type": "between_tools"})

    def test_max_tokens(self):
        Fake.status, Fake.events = 200, deltas("long", stop="max_tokens")
        self.assertEqual(self.ask()["done"], "max_tokens")

    def test_401(self):
        Fake.status = 401
        out = self.ask()
        self.assertIn("key rejected", out["err"].text)
        self.assertFalse(out["err"].offline)
        Fake.status = 200

    def test_stream_error(self):
        Fake.status, Fake.events = 200, [{"type": "error", "error": {"type": "overloaded_error",
                                                                      "message": "Overloaded"}}]
        self.assertIn("busy", self.ask()["err"].text)

    def test_offline(self):
        api.API_URL, saved = "http://127.0.0.1:9/v1/messages", api.API_URL
        try:
            out = self.ask()
        finally:
            api.API_URL = saved
        self.assertTrue(out["err"].offline)

    def test_gemini_stream(self):
        chunk = lambda parts, fin=None: {"candidates": [dict(
            {"content": {"role": "model", "parts": parts}}, **({"finishReason": fin} if fin else {}))]}
        Fake.status, Fake.events = 200, [chunk([{"text": "plan", "thought": True}]),
                                         chunk([{"text": "Hi "}]),
                                         chunk([{"text": "there", "thoughtSignature": "x"}], "STOP")]
        out = self.ask("gemini-3.8-flash")
        self.assertEqual(out["text"], "Hi there")
        self.assertEqual(out["done"], "end_turn")
        self.assertTrue(Fake.seen["has_gkey"])
        self.assertFalse(Fake.seen["has_key"])
        self.assertIn("gemini-3.8-flash:streamGenerateContent", Fake.seen["path"])
        self.assertNotIn("key=", Fake.seen["path"])          # the key never goes in the URL
        b = Fake.seen["body"]
        self.assertEqual(b["contents"], [{"role": "user", "parts": [{"text": "hi\n\nagain"}]}])
        self.assertIn("You are Gemini", b["systemInstruction"]["parts"][0]["text"])
        self.assertEqual(b["generationConfig"]["thinkingConfig"], {"thinkingLevel": "LOW"})
        self.assertNotIn("temperature", b["generationConfig"])

    def test_gemini_limits(self):
        c = {"candidates": [{"content": {"parts": [{"text": "x"}]}, "finishReason": "MAX_TOKENS"}]}
        Fake.status, Fake.events = 200, [c]
        self.assertEqual(self.ask("gemini-3.8-flash")["done"], "max_tokens")
        Fake.events = [{"promptFeedback": {"blockReason": "SAFETY"}}]
        self.assertEqual(self.ask("gemini-3.8-flash")["done"], "refusal")

    def test_gemini_bad_key(self):
        Fake.status = 400
        out = self.ask("gemini-3.8-flash")
        Fake.status = 200
        self.assertIn("key rejected", out["err"].text)

    def test_key_paths(self):
        self.assertTrue(api.key_path_for("gemini-3.8-flash").endswith("aistudio/gemini_key"))
        self.assertTrue(api.key_path_for("claude-haiku-5-5").endswith("aistudio/claude_key"))
        self.assertIn("You are Claude", api.system_for("claude-haiku-5-5"))

    def test_key_status(self):
        self.assertEqual(api.key_status(self.key), "ok")
        self.assertEqual(os.stat(self.key).st_mode & 0o777, 0o600)     # tightened
        self.assertEqual(api.key_status(os.path.join(self.dir, "nope")), "missing")


class MigrateTest(unittest.TestCase):
    def test_migrate(self):
        h = tempfile.mkdtemp()
        def put(p, text="x" * 20):
            p = os.path.join(h, p)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                f.write(text)
        put(".config/claude-chat/api_key")
        put(".config/claude-chat/gemini_key")
        put(".config/aistudio/gemini_key", "new-one-kept-000000")   # already there: kept
        put(".config/claudechat/config.json", "{}")
        put(".local/share/claude-chat/20261130-120000.json", "{}")
        put(".cache/claudechat/claudechat.log", "log")
        store.migrate(h)
        j = lambda p: os.path.join(h, p)
        self.assertTrue(os.path.isfile(j(".config/aistudio/claude_key")))
        with open(j(".config/aistudio/gemini_key")) as f:
            self.assertEqual(f.read(), "new-one-kept-000000")
        self.assertTrue(os.path.isfile(j(".config/aistudio/config.json")))
        self.assertTrue(os.path.isfile(j(".local/share/aistudio/20261130-120000.json")))
        self.assertTrue(os.path.isfile(j(".config/claude-chat/gemini_key")))  # not overwritten
        self.assertFalse(os.path.exists(j(".config/claudechat")))
        self.assertFalse(os.path.exists(j(".cache/claudechat")))
        self.assertFalse(os.path.exists(j(".local/share/claude-chat")))
        store.migrate(h)                                         # twice is harmless


class TextTest(unittest.TestCase):
    def test_plain(self):
        md = "## Title\n**Bold** and *it* and `code`\n- one\n* two\n```py\nx = 1\n```\n[site](http://x)"
        self.assertEqual(plain(md), "Title\nBold and it and code\n• one\n• two\nx = 1\nsite")
        self.assertEqual(plain("2 * 3 * 4"), "2 * 3 * 4")
        self.assertEqual(plain("snake_case_name"), "snake_case_name")

    def test_wrap(self):
        s = "word " * 40 + "\n\n" + "x" * 200
        for line in wrap(s, SANS, 200):
            self.assertLessEqual(SANS.getlength(line), 200)
        self.assertEqual("".join(wrap("x" * 200, SANS, 200)), "x" * 200)
        self.assertEqual(spans("", SANS, 100), [(0, 0)])


class StoreTest(unittest.TestCase):
    def test_roundtrip(self):
        d = tempfile.mkdtemp()
        c = store.Chat(d, "claude-haiku-5-5")
        c.save()
        self.assertFalse(c.exists())                      # empty chats leave no file
        c.add("user", "  hello\nworld ")
        c.add("assistant", "hi")
        c.save()
        got = store.list_chats(d)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].title, "hello world")
        self.assertEqual(got[0].messages, c.messages)
        store.TRASH = os.path.join(d, "Trash")
        store.trash(got[0])
        self.assertEqual(store.list_chats(d), [])
        self.assertEqual(len(os.listdir(os.path.join(d, "Trash", "files"))), 1)


if __name__ == "__main__":
    unittest.main()
