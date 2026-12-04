"""Chat backends, streamed over SSE with requests (already on the device; the
SDKs would pull in httpx, pydantic and friends: too much for ~150 MB):

  Anthropic Messages API   (Claude models)   key in ~/.config/aistudio/claude_key
  Gemini generateContent   (Gemini models)   key in ~/.config/aistudio/gemini_key

A key is read from its file only when a request is sent, and is never logged or
shown. Logs get the HTTP status and the API's error type, nothing else.
"""

import json
import logging
import os
import socket
import stat
import threading

API_URL = "https://api.anthropic.com/v1/messages"
API_HOST = "api.anthropic.com"
API_VERSION = "2026-10-21"
KEY_DIR = os.path.expanduser("~/.config/aistudio")
KEY_PATH = os.path.join(KEY_DIR, "claude_key")

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/%s:streamGenerateContent?alt=sse"
GEMINI_HOST = "generativelanguage.googleapis.com"
GEMINI_KEY_PATH = os.path.join(KEY_DIR, "gemini_key")

# (model id, name on screen). The first is the default.
MODELS = (("claude-haiku-5-5", "HAIKU 5.5"), ("claude-sonnet-5-5", "SONNET 5.5"),
          ("gemini-3.8-flash", "GEMINI 3.8 FLASH"))
MAX_TOKENS = 2048
GEMINI_MAX_TOKENS = 4096     # Gemini counts its (unskippable) thinking in this too

# provider -> (name on screen, key file name, where to get a key)
PROVIDERS = {"anthropic": ("Claude", "claude_key", "console.anthropic.com"),
             "gemini": ("Gemini", "gemini_key", "aistudio.google.com")}

SYSTEM = (
    "You are %s, chatting with the user on a pocket computer (a CardputerZero) whose "
    "screen is 320x170 pixels and shows about 48 characters by 9 lines. Keep answers short: "
    "usually one to four sentences, and only go longer when the user asks for detail. "
    "Write plain text only: no markdown, no headings, no bold or italics, no tables, no emoji. "
    "For a list, put each item on its own line starting with \"- \". Show code only when "
    "asked, and keep it brief."
)

log = logging.getLogger("aistudio.api")


def model_name(model):
    return dict(MODELS).get(model, model.upper())


def provider(model):
    return "gemini" if model.startswith("gemini") else "anthropic"


def assistant_name(model):
    return PROVIDERS[provider(model)][0]


def key_path_for(model, key_dir=KEY_DIR):
    return os.path.join(key_dir, PROVIDERS[provider(model)][1])


def system_for(model):
    return SYSTEM % assistant_name(model)


def key_status(path=KEY_PATH):
    """"ok", "missing" or "empty", from the file's metadata only (never its contents).
    A key file readable by others is tightened to mode 600."""
    try:
        st = os.stat(path)
    except OSError:
        return "missing"
    if st.st_size < 10:
        return "empty"
    if st.st_mode & 0o077:
        try:
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
            log.info("key file was readable by others: set to 600")
        except OSError:
            pass
    return "ok"


def online(timeout=3.0, host=API_HOST):
    """Can we reach the API host? (DNS + a TCP connect, no request.)"""
    try:
        socket.create_connection((host, 443), timeout=timeout).close()
        return True
    except OSError:
        return False


def request_body(model, messages):
    """The request: plain chat, no tools. Thinking is off, so replies start at once
    and there are no thinking blocks to keep: Haiku 5.5 takes "disabled" (at effort
    high or below); Sonnet 5.5 rejects that and turns thinking off with "between_tools"."""
    thinking = {"type": "between_tools"} if model.startswith("claude-sonnet-5-5") \
        else {"type": "disabled"}
    return {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "stream": True,
        "system": system_for(model),
        "messages": messages,
        "thinking": thinking,
        "output_config": {"effort": "low"},
    }


def to_api(messages):
    """Our stored turns -> API messages: user/assistant only, empty ones dropped,
    consecutive turns of one role merged (a failed reply leaves two user turns)."""
    out = []
    for m in messages:
        if m.get("role") not in ("user", "assistant") or not m.get("text", "").strip():
            continue
        if out and out[-1]["role"] == m["role"]:
            out[-1]["content"] += "\n\n" + m["text"]
        else:
            out.append({"role": m["role"], "content": m["text"]})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def gemini_body(model, messages):
    """The Gemini request. Thinking can't be turned off on 3.8 Flash ("minimal" is
    an error), so it's LOW, and its thoughts aren't asked for. No temperature:
    3.6 Flash and later ignore it."""
    return {
        "systemInstruction": {"parts": [{"text": system_for(model)}]},
        "contents": [{"role": "model" if m["role"] == "assistant" else "user",
                      "parts": [{"text": m["content"]}]} for m in messages],
        "generationConfig": {"maxOutputTokens": GEMINI_MAX_TOKENS,
                             "thinkingConfig": {"thinkingLevel": "LOW"}},
    }


# Gemini finish reasons -> ours (anything else ends the turn normally).
_GEMINI_STOP = {"MAX_TOKENS": "max_tokens", "SAFETY": "refusal", "PROHIBITED_CONTENT": "refusal",
                "BLOCKLIST": "refusal", "SPII": "refusal", "RECITATION": "refusal"}


class ApiError(Exception):
    def __init__(self, text, offline=False):
        Exception.__init__(self, text)
        self.text = text
        self.offline = offline


def _http_error(status, payload):
    etype = msg = ""
    try:
        err = json.loads(payload).get("error", {})
        etype, msg = err.get("type", ""), err.get("message", "")
    except (ValueError, AttributeError):
        pass
    log.info("http %s %s", status, etype)
    if status == 401:
        return ApiError("API key rejected. Check the key file.")
    if status == 403:
        return ApiError("This key can't use that model.")
    if status == 429:
        return ApiError("Rate limited. Wait a moment and try again.")
    if status == 529 or etype == "overloaded_error":
        return ApiError("Claude is busy right now. Try again.")
    if "credit" in msg.lower():
        return ApiError("Out of API credit.")
    if status >= 500:
        return ApiError("Server error %d. Try again." % status)
    return ApiError(("Error %d: %s" % (status, msg or etype))[:120])


def _gemini_error(status, payload):
    gstat = reason = msg = ""
    try:
        err = json.loads(payload)
        err = (err[0] if isinstance(err, list) else err).get("error", {})
        gstat, msg = err.get("status", ""), err.get("message", "")
        reason = next((d.get("reason", "") for d in err.get("details", []) if "reason" in d), "")
    except (ValueError, AttributeError, IndexError):
        pass
    log.info("gemini http %s %s %s", status, gstat, reason)
    if reason == "API_KEY_INVALID" or status == 401:
        return ApiError("API key rejected. Check the key file.")
    if status == 403:
        return ApiError("This key can't use Gemini.")
    if status == 429 or gstat == "RESOURCE_EXHAUSTED":
        return ApiError("Gemini quota or rate limit reached. Wait a moment.")
    if status == 503 or gstat == "UNAVAILABLE":
        return ApiError("Gemini is busy right now. Try again.")
    if status >= 500:
        return ApiError("Server error %d. Try again." % status)
    return ApiError(("Error %d: %s" % (status, msg or gstat))[:120])


class Reply(threading.Thread):
    """One streamed reply. Text arrives in on_text(str); then on_done(stop_reason)
    or on_error(ApiError). cancel() stops it (on_done("cancelled"))."""

    def __init__(self, model, messages, on_text, on_done, on_error, key_path=None):
        threading.Thread.__init__(self, daemon=True)
        self.model, self.messages = model, messages
        self.on_text, self.on_done, self.on_error = on_text, on_done, on_error
        self.key_path = key_path or key_path_for(model)
        self.cancelled = False
        self._resp = None

    def cancel(self):
        self.cancelled = True
        r = self._resp
        if r is not None:
            try:
                r.close()
            except Exception:
                pass

    def run(self):
        try:
            self.on_done(self._stream())
        except ApiError as ex:
            if self.cancelled:
                self.on_done("cancelled")
            else:
                self.on_error(ex)
        except Exception:
            if self.cancelled:
                self.on_done("cancelled")
            else:
                log.exception("reply failed")
                self.on_error(ApiError("Something went wrong (see the log)."))

    def _key(self):
        try:
            with open(self.key_path) as f:
                return f.read().strip()
        except OSError:
            raise ApiError("No API key.")

    def _stream(self):
        if provider(self.model) == "gemini":
            return self._stream_gemini()
        import requests

        key = self._key()
        headers = {"x-api-key": key, "anthropic-version": API_VERSION,
                   "content-type": "application/json", "accept": "text/event-stream"}
        body = request_body(self.model, to_api(self.messages))
        try:
            r = requests.post(API_URL, headers=headers, data=json.dumps(body), stream=True,
                              timeout=(10, 90))
        except (requests.ConnectionError, requests.Timeout):
            raise ApiError("No connection.", offline=True)
        finally:
            key = headers = None
        self._resp = r
        with r:
            if r.status_code != 200:
                raise _http_error(r.status_code, r.text)
            stop = None
            try:
                for line in r.iter_lines(chunk_size=None, decode_unicode=False):
                    if self.cancelled:
                        return "cancelled"
                    if not line.startswith(b"data:"):
                        continue
                    try:
                        ev = json.loads(line[5:].decode("utf-8"))
                    except ValueError:
                        continue
                    t = ev.get("type")
                    if t == "content_block_delta":
                        d = ev.get("delta", {})
                        if d.get("type") == "text_delta" and d.get("text"):
                            self.on_text(d["text"])
                    elif t == "message_delta":
                        stop = ev.get("delta", {}).get("stop_reason") or stop
                    elif t == "error":
                        e = ev.get("error", {})
                        log.info("stream error %s", e.get("type"))
                        if e.get("type") == "overloaded_error":
                            raise ApiError("Claude is busy right now. Try again.")
                        raise ApiError(("Error: %s" % (e.get("message") or e.get("type")))[:120])
                    elif t == "message_stop":
                        break
            except (requests.ConnectionError, requests.Timeout):
                if self.cancelled:
                    return "cancelled"
                raise ApiError("Connection lost.", offline=True)
            log.info("reply done: %s", stop)
            return stop or "end_turn"

    def _stream_gemini(self):
        import requests

        key = self._key()
        headers = {"x-goog-api-key": key, "content-type": "application/json",
                   "accept": "text/event-stream"}
        body = gemini_body(self.model, to_api(self.messages))
        try:
            r = requests.post(GEMINI_URL % self.model, headers=headers, data=json.dumps(body),
                              stream=True, timeout=(10, 90))
        except (requests.ConnectionError, requests.Timeout):
            raise ApiError("No connection.", offline=True)
        finally:
            key = headers = None
        self._resp = r
        with r:
            if r.status_code != 200:
                raise _gemini_error(r.status_code, r.text)
            stop = None
            try:
                for line in r.iter_lines(chunk_size=None, decode_unicode=False):
                    if self.cancelled:
                        return "cancelled"
                    if not line.startswith(b"data:"):
                        continue
                    try:
                        ev = json.loads(line[5:].decode("utf-8"))
                    except ValueError:
                        continue
                    if "error" in ev:
                        raise _gemini_error(ev["error"].get("code", 500), json.dumps(ev))
                    if ev.get("promptFeedback", {}).get("blockReason"):
                        log.info("gemini blocked: %s", ev["promptFeedback"]["blockReason"])
                        return "refusal"
                    for cand in ev.get("candidates", [])[:1]:
                        for part in cand.get("content", {}).get("parts", []):
                            if part.get("text") and not part.get("thought"):
                                self.on_text(part["text"])
                        if cand.get("finishReason"):
                            stop = cand["finishReason"]
            except (requests.ConnectionError, requests.Timeout):
                if self.cancelled:
                    return "cancelled"
                raise ApiError("Connection lost.", offline=True)
            log.info("gemini reply done: %s", stop)
            return _GEMINI_STOP.get(stop, "end_turn")
