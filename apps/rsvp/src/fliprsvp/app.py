"""Reader: an RSVP speed reader. One word at a time, flashed in the same
place, its optimal recognition point (ORP) letter in the accent colour and
pinned under a notch, so the eyes never move.

The big word and the paused context are DejaVu Sans at the panel's native
resolution (the canvas's photo layer, like Wiki); everything else is the
kit's pixel art. While playing only the word band changes, so each word
costs the SPI panel ~45 rows, and the frame interval is the time to the
next word, not a fixed rate.
"""

import os
import threading
import time

from PIL import Image, ImageDraw, ImageFont

from flipkit import anim, icons, theme
from flipkit.gfx import (BLACK, DIM, DROP, MID, ORANGE, PILL_UP, RED, SCALE, W, WHITE, fit,
                         text_width)
from flipkit.ui import AH, App, ListScreen, draw_spinner

from . import engine
from .books import PARAGRAPH, load
from .engine import Player

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIRS = (os.environ.get("FLIPRSVP_FONTS", ""), "/usr/share/fonts/truetype/dejavu",
             os.path.join(HERE, "..", "..", "..", "..", "tools", "uicheck", "fixtures", "fonts"))

# Layout, in canvas px (the panel shows them 2x).
PIN = 56                 # the ORP notch: a bit left of centre, as in print RSVP readers
TOP_LINE = 13            # reticle above the word
BOT_LINE = 39            # reticle below it, which is also the progress bar
BAND = (15, BOT_LINE)    # the word's rows (native layer from here down)
CTX_Y = 41               # paused: the sentence around the word
WORD_SIZES = (32, 28, 24, 20, 16, 13)
CTX_SIZE, CTX_LH, CTX_LINES = 12, 13, 4
SAVE_EVERY = 15          # s, while playing

BOOK = ["###.###", "#..#..#", "#..#..#", "#..#..#", "###.###"]

_fonts = {}


def length(f, s):
    """Advance of s as drawn 1-bit (a little wider than the smooth metrics)."""
    try:
        return f.getlength(s, mode="1")
    except TypeError:
        return f.getlength(s)


def font(size, bold=False):
    key = (size, bold)
    if key not in _fonts:
        name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
        path = next((os.path.join(d, name) for d in FONT_DIRS
                     if d and os.path.exists(os.path.join(d, name))), None)
        _fonts[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default()
    return _fonts[key]


def accent():
    """The ORP letter's colour, already in the theme's own colours."""
    n = theme.name()
    if n == "glass":
        return PILL_UP
    if n == "inverted":
        return theme.color(RED)
    return ORANGE


def word_layout(word, k):
    """(font, x of the word) so letter k sits centred on the pin, or the
    biggest size that fits between the margins."""
    pin, left_edge, right_edge = PIN * SCALE, 4, W * SCALE - 4
    for size in WORD_SIZES:
        f = font(size)
        before = length(f, word[:k])
        mid = length(f, word[k]) if word else 0
        x = pin - before - mid / 2
        if x >= left_edge and x + length(f, word) <= right_edge:
            return f, x
    f = font(WORD_SIZES[-1])
    return f, max(left_edge, min(pin - length(f, word[:k]), right_edge - length(f, word)))


def draw_word(img, d, word, y_mid):
    k = engine.orp(word)
    f, x = word_layout(word, k)
    base = y_mid + int(f.size * 0.36)          # caps centred on the band
    ink = theme.color(WHITE)
    for part, col in ((word[:k], ink), (word[k:k + 1], accent()), (word[k + 1:], ink)):
        if part:
            d.text((x, base), part, font=f, fill=col, anchor="ls")
            x += length(f, part)


class Reading:
    """The reading screen: the word, the reticle, the speed; paused, the text around it."""

    modal = False
    TITLE = "READING"
    HELP = (("OK", "PLAY / PAUSE"),
            ("Z C", "WPM, PAUSED: WORD"),
            ("- =", "SLOWER / FASTER"),
            ("F X", "SENTENCE BACK/NEXT"),
            ("P", "PARAGRAPH BACK"),
            ("T", "CHAPTERS"))

    def __init__(self, path, book, state, clock):
        self.path, self.book, self.state, self.clock = path, book, state, clock
        st = state.book(path)
        pos = st.get("pos", 0)
        if st.get("total") != len(book):            # the file changed: keep the same place roughly
            pos = int(pos * len(book) / st["total"]) if st.get("total") else 0
        self.player = Player(book, pos, st.get("wpm") or state.wpm or engine.DEFAULT_WPM)
        self.wpm_t = -1e9
        self.saved_at = clock()
        self._ctx = None
        state.update(path, title=book.title, total=len(book), pos=self.player.pos,
                     wpm=self.player.wpm)

    # ---- state ----
    @property
    def keep_awake(self):
        return self.player.playing

    def busy(self):
        return False

    def ambient(self):
        return anim.now() - self.wpm_t < 1.5

    def save(self):
        self.saved_at = self.clock()
        self.state.update(self.path, pos=self.player.pos, wpm=self.player.wpm, total=len(self.book))

    def tick(self, app):
        p = self.player
        if p.tick(self.clock()):
            if self.clock() - self.saved_at > SAVE_EVERY:
                self.save()
        elif p.playing is False and p.pos >= len(self.book) - 1 and getattr(self, "_was_playing", False):
            self.save()
            app.toast("THE END")
        self._was_playing = p.playing

    def wait(self):
        return self.player.wait(self.clock())

    # ---- keys ----
    def softkeys(self, app, st):
        if self.player.playing:
            return [("", icons.BACK, "back"), ("-", None, "minus"), ("", icons.PAUSE, "ok"),
                    ("+", None, "plus"), None]
        return [("", icons.BACK, "back"), ("", icons.ARROW_LEFT, "left"), ("", icons.PLAY, "ok"),
                ("", icons.ARROW_RIGHT, "right"),
                ("CHAP", None, "toc") if len(self.book.chapters) > 1 else None]

    def _speed(self, d):
        p = self.player
        p.set_wpm(p.wpm + d * engine.WPM_STEP, self.clock())
        self.wpm_t = anim.now()

    def key(self, app, k):
        p, b = self.player, self.book
        if k == "back":
            p.pause()
            self.save()
            app.pop()
        elif k == "ok":
            if p.playing:
                p.pause()
                self.save()
            else:
                p.play(self.clock())
        elif k in ("plus", "minus"):
            self._speed(1 if k == "plus" else -1)
        elif k in ("left", "right"):
            if p.playing:
                self._speed(1 if k == "right" else -1)
            else:
                p.seek(p.pos + (1 if k == "right" else -1))
        elif k == "up":
            s = b.sentence_start(p.pos)
            p.seek(b.sentence_start(s - 1) if p.pos == s or p.playing and p.pos - s < 2 else s)
            self._restart()
        elif k == "down":
            p.seek(b.next_sentence(p.pos))
            self._restart()
        elif k == "para":
            s = b.paragraph_start(p.pos)
            p.seek(b.paragraph_start(s - 1) if p.pos == s else s)
            self._restart()
        elif k == "toc":
            if len(b.chapters) > 1:
                p.pause()
                self.save()
                app.push(Chapters(self))
        elif k != "other":
            app.overlay.show("FN+H FOR HELP", 2)

    def _restart(self):
        if self.player.playing:
            self.player.play(self.clock())

    # ---- drawing ----
    def draw(self, app, c, st):
        p, b = self.player, self.book
        # Speed, top right: dim, bright for a moment after a change.
        lab = "%d WPM" % p.wpm
        c.text(W, 0, lab, ORANGE if anim.now() - self.wpm_t < 1.5 else DIM if p.playing else MID,
               align="right")
        if not p.playing:
            ch = b.chapters[b.chapter_at(p.pos)][0]
            pct = "%d%%" % int(100 * p.pos / max(1, len(b) - 1))
            c.text(0, 0, pct, MID)
            room = W - text_width(lab) - text_width(pct) - 12
            c.text(text_width(pct) + 6, 0, fit(ch, room, keep_case=True), MID, keep_case=True)
        # Reticle: two lines with a notch at the pin; the lower one fills with progress.
        c.hline(0, TOP_LINE, W, DIM)
        c.vline(PIN, TOP_LINE, 2, ORANGE)
        done = int(round(W * p.pos / max(1, len(b) - 1)))
        c.hline(0, BOT_LINE, W, DIM)
        c.hline(0, BOT_LINE, done, ORANGE)
        c.vline(PIN, BOT_LINE - 1, 2, ORANGE)
        # Native-resolution layer: the word, and when paused the context.
        y0 = BAND[0]
        img = Image.new("RGB", (W * SCALE, (AH() - y0) * SCALE), theme.bg())
        d = ImageDraw.Draw(img)
        d.fontmode = "1"
        draw_word(img, d, b.words[p.pos], (BAND[1] - BAND[0]) * SCALE // 2)
        if not p.playing:
            self._draw_context(d, (CTX_Y - y0) * SCALE)
        c.photo = (img, (0, y0 * SCALE))
        c.photo_real = True                     # already in the theme's colours
        c.over = []
        c.keep_over_photo(0, BOT_LINE - 1, W, 2)

    def context_lines(self, width):
        """Wrapped lines [(first, last, x, text)] round the current word (a long
        word's pieces put back together), paragraph breaks kept."""
        b, pos = self.book, self.player.pos
        key = (pos, width)
        if self._ctx and self._ctx[0] == key:
            return self._ctx[1]
        s = b.sentence_start(pos)
        start = b.sentence_start(s - 1) if s > 0 and pos - s < 25 else s
        start = max(start, pos - 40)
        while start > 0 and b.joined(start - 1):
            start -= 1
        f = font(CTX_SIZE)
        space = length(f, " ") + 1
        lines, cur, x = [], [], 0.0
        i, end = start, min(len(b), pos + 45)
        while i < end:
            j, w = i, b.words[i]
            while b.joined(j) and j + 1 < len(b):
                j += 1
                w = w[:-1] + b.words[j]
            wl = length(f, w)
            if cur and x + wl > width:
                lines.append(cur)
                cur, x = [], 0.0
            cur.append((i, j, x, w))
            x += wl + space
            if b.pause(j) == PARAGRAPH:
                lines.append(cur)
                cur, x = [], 0.0
            i = j + 1
        if cur:
            lines.append(cur)
        self._ctx = (key, lines)
        return lines

    def _draw_context(self, d, y):
        b, pos = self.book, self.player.pos
        lines = self.context_lines(W * SCALE - 8)
        at = next((n for n, ln in enumerate(lines) if any(i <= pos <= j for i, j, _, _ in ln)), 0)
        first = max(0, min(at - 1, len(lines) - CTX_LINES))
        s0 = b.sentence_start(pos)
        s1 = b.next_sentence(pos)
        f = font(CTX_SIZE)
        near, far, ink, acc = theme.color(WHITE), theme.color(MID), theme.color(MID), accent()
        for n, ln in enumerate(lines[first:first + CTX_LINES]):
            base = y + n * CTX_LH + CTX_SIZE - 2
            for i, j, x, w in ln:
                cur = i <= pos <= j
                col = acc if cur else near if s0 <= i < s1 or (i == s1 and s1 == len(b) - 1) \
                    else far if i > pos else ink
                d.text((4 + x, base), w, font=f, fill=col, anchor="ls")
                if cur:
                    d.line((4 + x, base + 2, 4 + x + length(f, w), base + 2), fill=acc)


class Chapters(ListScreen):
    TITLE = "CHAPTERS"
    HELP = (("F X", "CHOOSE"), ("OK", "GO THERE"))
    KEEP_CASE = True

    def __init__(self, reading):
        super().__init__()
        self.r = reading
        self.sel = reading.book.chapter_at(reading.player.pos)

    def items(self, app, st):
        b = self.r.book
        n = max(1, len(b) - 1)

        def go(i):
            def f(a):
                self.r.player.seek(b.chapters[i][1])
                self.r.save()
                a.pop()
            return f
        return [(None, t, "%d%%" % int(100 * s / n), go(i)) for i, (t, s) in enumerate(b.chapters)]


class Loading:
    """Opening a book (an epub can take a few seconds the first time)."""

    modal = False
    TITLE = "OPENING"

    def __init__(self, path, title):
        self.path, self.title = path, title
        self.book = self.error = None
        self.done = threading.Event()
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        try:
            self.book = load(self.path)
        except Exception as e:                   # noqa: BLE001 - any broken file
            self.error = str(e) or e.__class__.__name__
        self.done.set()

    def busy(self):
        return True

    def key(self, app, k):
        if k == "back":
            app.pop()

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), None, None, None, None]

    def draw(self, app, c, st):
        draw_spinner(c, W // 2, 24)
        c.text(W // 2, 40, "OPENING", ORANGE, align="center")
        c.text(W // 2, 52, fit(self.title, W - 8, keep_case=True), MID, align="center", keep_case=True)


class Shelf(ListScreen):
    KEEP_CASE = True

    def items(self, app, st):
        out = []
        for path, title in app.library.items:
            pr = app.library.progress(path)
            val = "" if pr is None else "DONE" if pr >= 1 else "%d%%" % int(pr * 100)
            out.append((BOOK, title, val, lambda a, p=path, t=title: a.open(p, t)))
        return out

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("READ", None, "ok"),
                ("", icons.ARROW_DOWN, "down"), None]


class Reader(App):
    TITLE = "READER"
    HELP = (("F X", "CHOOSE A BOOK"), ("OK", "READ"))
    KEEP_BANNER = ()

    def __init__(self, state, library, clock=time.monotonic):
        super().__init__()
        self.store, self.library, self.clock = state, library, clock
        self.library.refresh()
        self.shelf = Shelf()

    # Home: the library.
    def draw_home(self, c, st):
        if not self.library.items:
            c.text(W // 2, 24, "NO BOOKS", ORANGE, align="center")
            c.text(W // 2, 38, "PUT .EPUB OR .TXT IN ~/BOOKS", MID, align="center")
            return
        self.shelf.draw(self, c, st)

    def home_softkeys(self, st):
        return self.shelf.softkeys(self, st)

    def home_key(self, k):
        if k in ("up", "down", "ok"):
            self.shelf.key(self, k)
        else:
            super().home_key(k)

    def busy(self):
        return self.shelf.busy()

    def ambient(self, st, screen):
        return screen is None and self.shelf.ambient()

    def open(self, path, title):
        self.push(Loading(path, title))

    def pop(self):
        super().pop()
        if not self.stack:
            self.library.refresh()             # progress and order changed

    # Every frame: the reader's clock, and a finished load.
    def update(self, st):
        top = self.stack[-1] if self.stack else None
        if isinstance(top, Reading):
            top.tick(self)
        elif isinstance(top, Loading) and top.done.is_set():
            self.stack.pop()
            if top.error:
                self.toast("CAN'T OPEN: " + top.error[:60])
                self.library.refresh()
            else:
                self.stack.append(Reading(top.path, top.book, self.store, self.clock))

    @property
    def frame_interval(self):
        top = self.stack[-1] if self.stack else None
        wait = top.wait() if isinstance(top, Reading) else None
        return self._interval if wait is None else min(self._interval, wait)

    def shutdown(self):
        for s in self.stack:
            if isinstance(s, Reading):
                s.player.pause()
                s.save()
        super().shutdown()
