"""AI Studio: a chat client for Claude (Anthropic) and Gemini (Google), on flipkit.

The home screen is the chat. Its transcript and the input box are drawn at the
panel's native resolution (the kit canvas's photo layer, like Terminal); the
soft-key bar, banners, lists and dialogs are the kit's 2x pixel art. While the
chat is on screen the keyboard types (the kit's typing mode): letters go into the
input box, Enter sends, and the soft keys move to Fn+4..8.
"""

import getpass
import glob
import logging
import os
import socket
import threading
import time

from PIL import Image, ImageDraw

from flipkit import icons as kicons
from flipkit.anim import now
from flipkit.gfx import (BLACK, DIM, DROP, GREEN, KEY, KEY_HI, KEY_SH, MID, ORANGE, RED, SCALE, W,
                         WHITE, fit)
from flipkit.ui import AH, App, Confirm, ListScreen

from . import api, icons, store
from .text import LH, MONO, SANS, SMALL, plain, spans, wrap

log = logging.getLogger("aistudio")

TW = W * SCALE                 # the native-resolution area: 308 px wide...
PAD = 5                        # side margin, native px
SB_W = 4                       # room kept for the scrollbar
GUT = PAD + 14                 # replies start here, after their 9 px mark
BOT_W = TW - GUT - PAD - SB_W  # replies wrap to this
BUB_PX, BUB_PY = 8, 3          # padding inside the user's keys
USER_W = 200                   # the user's keys: right-aligned, narrower
BLOCK_GAP = 7
IN_PX, IN_PY = 6, 2            # the input box's padding
MAX_INPUT_ROWS = 3
SLEEPS = (30, 60, 120, 300, 0)


def TH():
    return AH() * SCALE        # ...and 142 tall (above the soft-key bar)


def _address():
    """This device's IP on the local network (no traffic: a UDP socket's own address)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "<device ip>"


def _glyph(d, x, y, rows, color, px=1):
    """Draw '#'/'.' pixel art (or one colour of an o/w glyph) at px native px per dot."""
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch != ".":
                d.rectangle((x + i * px, y + j * px, x + i * px + px - 1, y + j * px + px - 1),
                            fill=color)


def _user():
    try:
        return getpass.getuser()
    except Exception:
        return "dog"


def wiki_app():
    """The launcher name of an installed Wiki app, or None."""
    for path in glob.glob("/usr/share/APPLaunch/applications/*.desktop"):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        name = next((ln[5:].strip() for ln in lines if ln.startswith("Name=")), "")
        if "wiki" in name.lower() or "wiki" in path.rsplit("/", 1)[-1].lower():
            return name or "Wiki"
    return None


class ChatApp(App):
    TITLE = "CHAT KEYS"
    HELP = (("TYPE", "WRITE A MESSAGE"), ("ENTER", "SEND"), ("SHIFT", "CAPITALS"),
            ("SYM", "SYMBOLS"), ("DEL", "DELETE LEFT"), ("FN+Z C", "MOVE THE CURSOR"),
            ("FN+F X", "SCROLL THE CHAT"), ("FN+4", "PAST CHATS"), ("FN+5", "NEW CHAT"),
            ("FN+6", "STOP / TRY AGAIN"), ("FN+7", "SETTINGS"), ("FN+8", "SEND"))

    def __init__(self, settings=None, folder=store.DATA_DIR, key_dir=api.KEY_DIR, net=True):
        App.__init__(self)
        self.cfg = settings
        saved = settings.load() if settings else {}
        self.settings.update({k: v for k, v in saved.items() if k in ("sleep",)})
        if settings:
            self.save_setting = settings.save
        ids = [m for m, _ in api.MODELS]
        self.folder, self.key_dir = folder, key_dir
        self.model = saved.get("model") if saved.get("model") in ids else ids[0]
        if api.key_status(self.key_path) != "ok":
            # No key for this one: start on a model whose key is there, if any.
            self.model = next((m for m in ids if api.key_status(api.key_path_for(m, key_dir)) == "ok"),
                              self.model)
        self.chat = store.Chat(folder, self.model)
        self.input, self.cur, self.caps = "", 0, False
        self.scroll = 0                    # native px scrolled up from the bottom
        self.reply = None                  # the api.Reply streaming now
        self.reply_msg = None
        self.error = None                  # why the last reply failed
        self.lock = threading.Lock()
        self.wake_event = threading.Event()
        self.key_state = api.key_status(self.key_path)
        self._key_at = time.monotonic()
        self.online = None                 # None: not checked yet
        self.wiki = wiki_app()
        self.address = None
        self._net_kick = threading.Event()
        if net:
            threading.Thread(target=self._watch_net, daemon=True).start()

    @property
    def key_path(self):
        return api.key_path_for(self.model, self.key_dir)

    @property
    def name(self):
        """Who's answering: Claude or Gemini."""
        return api.assistant_name(self.model)

    # ---- background: network and key file ---------------------------------------

    def _watch_net(self):
        while not self.quit:
            if self.reply is None:
                up = api.online(host=api.GEMINI_HOST if api.provider(self.model) == "gemini"
                                else api.API_HOST)
                if up != self.online:
                    log.info("online: %s", up)
                    self.online = up
                    if not up:
                        self.wiki = wiki_app()
                    self.wake_event.set()
            self._net_kick.wait(10 if not self.online else 60)
            self._net_kick.clear()

    def update(self, st):
        # The key file: checked by metadata only, every 2 s until it's there.
        every = 10 if self.key_state == "ok" else 2
        if time.monotonic() - self._key_at > every:
            self._key_at = time.monotonic()
            k = api.key_status(self.key_path)
            if k != self.key_state:
                log.info("key file: %s", k)
                if k == "ok" and self.key_state != "ok" and not self.stack:
                    self.toast("API KEY FOUND", GREEN, kicons.CHECK)
                self.key_state = k

    # ---- chatting ---------------------------------------------------------------

    def send(self, _app=None):
        text = self.input.strip()
        if self.key_state != "ok":
            self.toast("NO API KEY: SEE SETTINGS")
            return
        if self.reply is not None or not text:
            return
        self.chat.add("user", text)
        self.input, self.cur = "", 0
        self._start_reply()

    def retry(self, _app=None):
        if self.reply is None and self.chat.messages and self.chat.messages[-1]["role"] == "user":
            self._start_reply()

    def stop(self, _app=None):
        if self.reply is not None:
            self.reply.cancel()

    def _start_reply(self):
        self.error = None
        self.scroll = 0
        self.chat.model = self.model
        history = [dict(m) for m in self.chat.messages]
        self.reply_msg = self.chat.add("assistant", "")
        self.reply = api.Reply(self.model, history, self._on_text, self._on_done,
                               self._on_error, self.key_path)
        log.info("sending %d turns to %s", len(history), self.model)
        self.reply.start()

    def _on_text(self, t):
        with self.lock:
            if self.reply_msg is not None:
                self.reply_msg["text"] += t
        self.wake_event.set()

    def _finish(self, chat, error=None, offline=False):
        with self.lock:
            m = self.reply_msg
            if m is not None and not m["text"].strip() and m in chat.messages:
                chat.messages.remove(m)
            self.reply, self.reply_msg = None, None
            if chat is self.chat:
                self.error = error
            if offline:
                self.online = False
                self._net_kick.set()
            elif error is None:
                self.online = True
        try:
            chat.save()
        except OSError:
            log.exception("saving the chat failed")
        self.wake_event.set()

    def _on_done(self, stop):
        chat, m = self.chat, self.reply_msg
        err = None
        if stop == "max_tokens" and m is not None:
            m["text"] += " …"
        elif stop == "refusal":
            err = "%s declined to answer that." % self.name
        self._finish(chat, err)

    def _on_error(self, ex):
        self._finish(self.chat, ex.text, ex.offline)

    def open_chat(self, chat):
        self.stop()
        if self.reply is not None:
            self.reply.join(2)
        self.chat = chat
        self.scroll, self.error = 0, None

    def new_chat(self, _app=None):
        self.open_chat(store.Chat(self.folder, self.model))

    def set_model(self, model):
        changed = api.provider(model) != api.provider(self.model)
        self.model = model
        self.set_setting("model", model)
        if changed:
            self.key_state = api.key_status(self.key_path)
            self._key_at = time.monotonic()
            self._net_kick.set()

    def shutdown(self):
        self.stop()
        try:
            self.chat.save()
        except OSError:
            pass
        App.shutdown(self)

    # ---- keys -------------------------------------------------------------------

    def wants_text(self):
        if self.stack:
            return App.wants_text(self)
        return self.key_state == "ok"

    def help_rows(self, screen=None):
        if screen is not None:
            return App.help_rows(self, screen)
        if self.key_state != "ok":
            return [("4", "PAST CHATS"), ("7", "SETTINGS"), ("ESC", "TWICE TO QUIT"),
                    ("FN+H", "THIS HELP")]
        return list(self.HELP) + [("ESC", "TWICE TO QUIT"), ("FN+H", "THIS HELP")]

    def home_softkeys(self, st):
        listing = ("", icons.LIST, lambda a: a.push(ChatList(a)))
        setup = ("", kicons.GEAR, lambda a: a.push(SettingsScreen()))
        if self.key_state != "ok":
            return [listing, None, None, setup, None]
        if self.reply is not None:
            mid = ("", kicons.STOP, self.stop)
        elif self.error and self.chat.messages and self.chat.messages[-1]["role"] == "user":
            mid = ("REDO", None, self.retry)
        else:
            mid = None
        return [listing, ("NEW", None, self.new_chat), mid, setup,
                ("SEND", None, self.send) if self.reply is None else None]

    def home_key(self, k):
        if self.key_state != "ok":
            if k == "back":
                App.home_key(self, k)
            return
        if k.startswith("ch:"):
            ch = k[3:]
            if self.caps and ch.isalpha():
                ch = ch.swapcase()
            if len(self.input) < 4000:
                self.input = self.input[:self.cur] + ch + self.input[self.cur:]
                self.cur += 1
        elif k == "del":
            if self.cur:
                self.input = self.input[:self.cur - 1] + self.input[self.cur:]
                self.cur -= 1
        elif k == "fdel":
            self.input = self.input[:self.cur] + self.input[self.cur + 1:]
        elif k == "left":
            self.cur = max(0, self.cur - 1)
        elif k == "right":
            self.cur = min(len(self.input), self.cur + 1)
        elif k == "home":
            self.cur = 0
        elif k == "end":
            self.cur = len(self.input)
        elif k == "caps":
            self.caps = not self.caps
        elif k == "up":
            self.scroll += LH * 3
        elif k == "down":
            self.scroll = max(0, self.scroll - LH * 3)
        elif k == "ok":
            self.send()
        elif k == "back":
            App.home_key(self, k)

    # ---- sleep and pacing -------------------------------------------------------

    def backlight_level(self):
        if self.reply is not None and not self.stack:
            return 1.0                     # stay on while a reply streams in
        return App.backlight_level(self)

    def ambient(self, st, screen):
        return screen is None and self.reply is not None

    # ---- drawing ----------------------------------------------------------------

    def draw_home(self, c, st):
        if self.key_state != "ok":
            self.draw_keycard(c)
            return
        with self.lock:
            messages = list(self.chat.messages)
            streaming = self.reply is not None
        th = TH()
        box = self._input_layout()
        ih = len(box[1]) * LH + 2 * IN_PY + 4
        iy = th - ih - 2
        if not messages and not self.error:
            self._draw_welcome(c, iy // SCALE)     # the kit's pixel art and lettering
            img = Image.new("RGB", (TW, ih), BLACK)
            d = ImageDraw.Draw(img)
            d.fontmode = "1"
            self._draw_input(d, 0, ih, box, streaming)
            c.photo = (img, (0, iy))
            return
        img = Image.new("RGB", (TW, th), BLACK)
        d = ImageDraw.Draw(img)
        d.fontmode = "1"
        self._draw_transcript(img, messages, streaming, iy - 4)
        self._draw_input(d, iy, ih, box, streaming)
        c.photo = (img, (0, 0))

    # The transcript: blocks, bottom-aligned, scrolled in native px. Only the kit's
    # palette and 1-bit text, so the themes (inverted, glass) recolour it too.

    def _blocks(self, messages, streaming):
        """(kind, lines, height): "user" keys, "bot" replies, "dots", "error"."""
        out = []
        last = len(messages) - 1
        for i, m in enumerate(messages):
            if m["role"] == "user":
                lines = wrap(m["text"], SANS, USER_W)
                out.append(("user", lines, len(lines) * LH + 2 * BUB_PY + 2))
                continue
            txt = plain(m["text"])
            if not txt and streaming and i == last:
                out.append(("dots", [], LH))
            else:
                lines = wrap(txt, SANS, BOT_W) or [""]
                out.append(("cursor" if streaming and i == last else "bot", lines, len(lines) * LH))
        if self.error:
            lines = wrap(self.error, SMALL, BOT_W - 18)
            out.append(("error", lines, len(lines) * 13 + 8))
        return out

    def _draw_transcript(self, img, messages, streaming, view_h):
        blocks = self._blocks(messages, streaming)
        total = sum(b[2] for b in blocks) + BLOCK_GAP * (len(blocks) - 1) + 2
        max_scroll = max(0, total - view_h)
        self.scroll = min(self.scroll, max_scroll)
        view = Image.new("RGB", (TW, view_h), BLACK)
        d = ImageDraw.Draw(view)
        d.fontmode = "1"
        y = (view_h - total + self.scroll) if total > view_h else 2
        mark = icons.MINI_STAR if api.provider(self.chat.model or self.model) == "gemini" \
            else icons.MINI_SPARK
        for kind, lines, h in blocks:
            if y + h > 0 and y < view_h:
                if kind == "user":
                    self._draw_key(d, y, lines, h)
                elif kind == "dots":
                    _glyph(d, PAD, y + 3, mark, ORANGE)
                    on = int(now() * 4) % 4
                    for k in range(3):
                        x = GUT + k * 8
                        d.rectangle((x, y + 7, x + 3, y + 10), fill=ORANGE if k == on else DIM)
                elif kind == "error":
                    x0, x1 = GUT - 4, TW - PAD - SB_W
                    d.rectangle((x0, y, x1, y + h - 1), outline=RED, width=2)
                    _glyph(d, x0 + 6, y + 4, kicons.WARN, RED)
                    for n, ln in enumerate(lines):
                        d.text((x0 + 16, y + 3 + n * 13), ln, font=SMALL, fill=RED)
                else:
                    _glyph(d, PAD, y + 3, mark, ORANGE)
                    for n, ln in enumerate(lines):
                        d.text((GUT, y + n * LH), ln, font=SANS, fill=WHITE)
                    if kind == "cursor":
                        x = GUT + int(SANS.getlength(lines[-1], mode="1")) + 2
                        ty = y + (len(lines) - 1) * LH
                        d.rectangle((x, ty + 3, x + 5, ty + 13), fill=ORANGE)
            y += h + BLOCK_GAP
        if max_scroll:                             # Wiki's scrollbar: a 2 px orange thumb
            thumb = max(10, view_h * view_h // total)
            ty = (view_h - thumb) * (max_scroll - self.scroll) // max_scroll
            d.rectangle((TW - 2, ty, TW - 1, ty + thumb - 1), fill=ORANGE)
        img.paste(view, (0, 0))

    def _draw_key(self, d, y, lines, h):
        """The user's message: a raised key like the soft keys, orange lettering."""
        w = max(int(SANS.getlength(ln, mode="1")) for ln in lines) + 2 * BUB_PX
        x1 = TW - PAD - SB_W - 2                    # room for the drop shadow
        x0, y1 = x1 - w, y + h - 3
        d.rectangle((x0 + 2, y + 2, x1 + 2, y1 + 2), fill=DROP)        # shadow, down-right
        d.rectangle((x0, y, x1, y1), fill=KEY)
        d.rectangle((x0, y, x1, y + 1), fill=KEY_HI)                   # lit top and left
        d.rectangle((x0, y, x0 + 1, y1), fill=KEY_HI)
        d.rectangle((x0, y1 - 1, x1, y1), fill=KEY_SH)                 # shaded bottom and right
        d.rectangle((x1 - 1, y, x1, y1), fill=KEY_SH)
        for n, ln in enumerate(lines):
            d.text((x0 + BUB_PX, y + BUB_PY + n * LH), ln, font=SANS, fill=ORANGE)

    # The input box: Wiki's search box (a 2 px frame), with an orange cursor.

    def _input_layout(self):
        """(spans of the input text, the rows shown, the cursor's row and x)."""
        room = TW - 2 * PAD - 2 * IN_PX - (int(MONO.getlength("CAPS", mode="1")) + 6 if self.caps else 0)
        sp = spans(self.input, SANS, room) if self.input else [(0, 0)]
        li = 0
        for i, (a, b) in enumerate(sp):
            if a <= self.cur <= b:
                li = i
        first = max(0, min(li - MAX_INPUT_ROWS + 1, len(sp) - MAX_INPUT_ROWS)) \
            if len(sp) > MAX_INPUT_ROWS else 0
        first = min(first, li)
        shown = list(range(first, min(len(sp), first + MAX_INPUT_ROWS)))
        a = sp[li][0]
        cx = PAD + IN_PX + int(SANS.getlength(self.input[a:self.cur], mode="1"))
        return sp, shown, li, cx

    def _draw_input(self, d, y, h, box, streaming):
        sp, shown, li, cx = box
        d.rectangle((PAD - 2, y, TW - PAD + 1, y + h - 1), outline=MID if self.input else DIM,
                    width=2)
        ty = y + IN_PY + 2
        if not self.input:
            if self.online is False:
                hint, col = "Offline: no connection", RED
            elif streaming:
                hint, col = "%s is writing…" % self.name, MID
            else:
                hint, col = "Message %s" % self.name, DIM
            d.text((PAD + IN_PX + 4, ty), hint, font=SANS, fill=col)
        for n, i in enumerate(shown):
            a, b = sp[i]
            d.text((PAD + IN_PX, ty + n * LH), self.input[a:b], font=SANS, fill=WHITE)
            if i == li:
                d.rectangle((cx, ty + n * LH + 2, cx + 1, ty + n * LH + 13), fill=ORANGE)
        if self.caps:
            d.text((TW - PAD - IN_PX + 2 - MONO.getlength("CAPS", mode="1"), ty + 2), "CAPS", font=MONO,
                   fill=MID)

    def _draw_welcome(self, c, bottom):
        """An empty chat: the model's mark, name and model, or the offline state."""
        if self.online is False:
            lines = [("NO CONNECTION", WHITE), ("%s NEEDS WI-FI" % self.name.upper(), MID)]
            if self.wiki:
                lines.append(("%s WORKS OFFLINE" % self.wiki.upper(), ORANGE))
            h = 16 + 5 + len(lines) * 9
            y = max(0, (bottom - h) // 2)
            c.bitmap(W // 2 - 11, y, icons.WIFI, MID, scale=2)
            c.bitmap(W // 2 - 11, y, icons.NO_WIFI_SLASH, RED, scale=2)
            y += 21
            for t, col in lines:
                c.text(W // 2, y, fit(t, W), col, align="center")
                y += 9
            return
        model = api.model_name(self.model).replace("GEMINI ", "")
        h = 32 + 5 + 7 + 3 + 7
        if bottom < h + 2:                 # a tall input box: just the words
            if bottom >= 18:
                y = (bottom - 17) // 2
                c.text(W // 2, y, self.name.upper(), WHITE, align="center")
                c.text(W // 2, y + 10, model, MID, align="center")
            return
        y = max(0, (bottom - h) // 2)
        x = W // 2 - 16
        art = icons.STAR if api.provider(self.model) == "gemini" else icons.SPARK
        c.bitmap(x, y, icons.layer(art, "o"), ORANGE, scale=2)
        c.bitmap(x, y, icons.layer(art, "w"), WHITE, scale=2)
        c.text(W // 2, y + 37, self.name.upper(), WHITE, align="center")
        c.text(W // 2, y + 47, model, MID, align="center")

    def draw_keycard(self, c):
        """No key yet: how to add one over SSH. Drawn at native resolution."""
        if self.address is None:
            self.address = _address()
        user = _user()
        img = Image.new("RGB", (TW, TH()), BLACK)
        d = ImageDraw.Draw(img)
        d.fontmode = "1"
        prov = api.provider(self.model)
        who, fname, site = api.PROVIDERS[prov]
        other = api.PROVIDERS["gemini" if prov == "anthropic" else "anthropic"][0]
        title = ("The %s key file is empty" % who) if self.key_state == "empty" else \
            ("Add your Anthropic API key" if prov == "anthropic" else "Add your Gemini API key")
        rows = [(title, SANS, ORANGE),
                ("From %s, over SSH:" % site, SANS, WHITE),
                ("ssh %s@%s" % (user, self.address), MONO, WHITE),
                ("mkdir -p ~/.config/aistudio", MONO, WHITE),
                ("nano ~/.config/aistudio/%s" % fname, MONO, WHITE),
                ("Paste the key, Ctrl+O to save, Ctrl+X.", SANS, MID),
                ("This screen moves on by itself.", SANS, MID),
                ("Use %s instead: Fn+7, Model." % other, SANS, DIM)]
        y = 4
        for i, (t, f, col) in enumerate(rows):
            d.text((PAD, y), t, font=f, fill=col)
            y += (13 if f is MONO else LH) + (3 if i == 0 else 4 if i == 4 else 0)
        c.photo = (img, (0, 0))


# ---- screens -------------------------------------------------------------------

class ChatList(ListScreen):
    """Past chats, newest first, with New chat on top."""

    TITLE = "CHATS KEYS"
    KEEP_CASE = True
    HELP = (("FN+F X", "CHOOSE"), ("OK", "OPEN"), ("DEL", "DELETE"), ("8", "DELETE"))

    def __init__(self, app):
        ListScreen.__init__(self)
        self.reload(app)
        cur = app.chat
        for i, ch in enumerate(self.chats):
            if ch.id == cur.id:
                self.sel = i + 1

    def reload(self, app):
        self.chats = store.list_chats(app.folder)

    def items(self, app, st):
        out = [(kicons.ARROW_RIGHT, "New chat", None, self._new)]
        for ch in self.chats:
            out.append((None, ch.title or "(untitled)", store.when(ch.updated),
                        lambda a, ch=ch: self._open(a, ch)))
        return out

    def _new(self, app):
        app.new_chat()
        app.pop()

    def _open(self, app, ch):
        app.open_chat(ch)
        app.pop()

    def _selected(self):
        return self.chats[self.sel - 1] if 0 < self.sel <= len(self.chats) else None

    def softkeys(self, app, st):
        keys = ListScreen.softkeys(self, app, st)
        if self._selected():
            keys[4] = ("", icons.TRASH, "del")
        return keys

    def key(self, app, k):
        if k == "del":
            ch = self._selected()
            if ch:
                app.push(DeleteChat(self, ch))
            return
        ListScreen.key(self, app, k)


class DeleteChat(Confirm):
    CLOSE_ALL = False

    def __init__(self, listing, chat):
        self.listing, self.chat = listing, chat
        Confirm.__init__(self, "DELETE THIS CHAT?", fit(chat.title or "(untitled)", W - 40),
                         self._yes)

    def _yes(self, app):
        try:
            store.trash(self.chat)
        except OSError:
            log.exception("trash failed")
            app.toast("COULDN'T DELETE IT", RED, kicons.WARN)
            return
        if app.chat.id == self.chat.id:
            app.new_chat()
        self.listing.reload(app)
        self.listing.sel = min(self.listing.sel, len(self.listing.chats))
        app.toast("MOVED TO TRASH", GREEN, kicons.CHECK)


class SettingsScreen(ListScreen):
    TITLE = "SETTINGS KEYS"
    HELP = (("FN+F X", "CHOOSE"), ("OK", "CHANGE"))

    def items(self, app, st):
        sleep = app.settings.get("sleep", 120)
        return [
            (None, "Model", api.model_name(app.model), self._model),
            (None, "Claude key", self._key("claude-haiku-5-5", app),
             lambda a: a.push(KeyInfo("anthropic"))),
            (None, "Gemini key", self._key("gemini-3.8-flash", app),
             lambda a: a.push(KeyInfo("gemini"))),
            (None, "Screen sleep", ("%d S" % sleep if sleep < 60 else "%d MIN" % (sleep // 60))
             if sleep else "NEVER", self._sleep),
        ]

    @staticmethod
    def _key(model, app):
        return "SET" if api.key_status(api.key_path_for(model, app.key_dir)) == "ok" else "MISSING"

    def _model(self, app):
        ids = [m for m, _ in api.MODELS]
        app.set_model(ids[(ids.index(app.model) + 1) % len(ids)] if app.model in ids else ids[0])

    def _sleep(self, app):
        cur = app.settings.get("sleep", 120)
        nxt = SLEEPS[(SLEEPS.index(cur) + 1) % len(SLEEPS)] if cur in SLEEPS else 120
        app.set_setting("sleep", nxt)


class KeyInfo:
    """Settings > API key: where the key goes and how to put it there."""

    modal = False
    TITLE = "API KEY"
    HELP = ()

    def __init__(self, prov="anthropic"):
        self.prov = prov

    def busy(self):
        return False

    def softkeys(self, app, st):
        return [("", kicons.BACK, "back"), None, None, None, None]

    def key(self, app, k):
        if k in ("back", "ok"):
            app.pop()

    def draw(self, app, c, st):
        who, fname, site = api.PROVIDERS[self.prov]
        path = os.path.join(app.key_dir, fname)
        img = Image.new("RGB", (TW, TH()), BLACK)
        d = ImageDraw.Draw(img)
        d.fontmode = "1"
        if api.key_status(path) == "ok":
            rows = [("The %s API key is set." % who, SANS, GREEN),
                    ("It's read from", SANS, WHITE),
                    ("~/.config/aistudio/%s" % fname, MONO, WHITE),
                    ("(kept at mode 600). To change it,", SANS, MID),
                    ("edit that file over SSH.", SANS, MID)]
        else:
            if app.address is None:
                app.address = _address()
            rows = [("No %s API key yet." % who, SANS, ORANGE),
                    ("Get one at %s, then:" % site, SANS, WHITE),
                    ("ssh %s@%s" % (_user(), app.address), MONO, WHITE),
                    ("mkdir -p ~/.config/aistudio", MONO, WHITE),
                    ("nano ~/.config/aistudio/%s" % fname, MONO, WHITE),
                    ("Paste the key, Ctrl+O to save, Ctrl+X.", SANS, MID)]
        y = 4
        for t, f, col in rows:
            d.text((PAD, y), t, font=f, fill=col)
            y += LH + 3
        c.photo = (img, (0, 0))
