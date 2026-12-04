"""Wiki: an offline Wikipedia reader for Kiwix ZIM files.

Home is the search box: type, and title suggestions appear (full-text
matches when titles run out); a question ("capital of france?") gets a quick
answer row on top. Articles are read in DejaVu Sans at the panel's native
resolution, with sections, links, back history, bookmarks and recent pages.
"""

import logging
import os
import threading
import time

from PIL import Image

from flipkit import icons
from flipkit.anim import now
from flipkit.gfx import BLACK, DIM, DROP, H, MID, ORANGE, SCALE, W, WHITE
from flipkit.ui import AH, App, Confirm, ListScreen, draw_spinner

from . import answer, textview
from .article import Article
from .textview import PX_W, Fonts, draw_text, fit, render_line, wrap_block
from .zimlib import HAVE_LIBZIM, SyncBook, data_dirs, find_zims, size_text
from .zimserver import RemoteBook

log = logging.getLogger("flipwiki")

MARK_OFF = ["#####", "#...#", "#...#", "#...#", "#...#", "#.#.#", "##.##", "#...#"]
MARK_ON = ["#####", "#####", "#####", "#####", "#####", "#####", "##.##", "#...#"]
BOOK = [
    "..##.....##..",
    ".#..##.##..#.",
    ".#....#....#.",
    ".#....#....#.",
    ".#....#....#.",
    ".#....#....#.",
    ".###..#..###.",
    "#...##.##...#",
    "#############",
]


def native_layer(c, h=None):
    """Start drawing at native resolution: the kit art so far, scaled up, as the
    canvas's photo layer. Returns the image to draw text on (308 x h px)."""
    h = h or AH() * SCALE
    img = c.img.crop((0, 0, W, h // SCALE)).resize((W * SCALE, h), Image.NEAREST)
    c.photo = (img, (0, 0))
    c.over = []
    return img


def paragraph(img, x, y, text, fonts, width, style="n", max_lines=99):
    """Wrapped text at native resolution; returns the y below it."""
    lines, _ = wrap_block(("p", [(text, style, -1)], 0), 1, fonts, width, 0)
    for ln in lines[:max_lines]:
        img.paste(render_line(ln, fonts, width), (x, y + ln.y))
    if lines[:max_lines]:
        return y + lines[:max_lines][-1].y + fonts.lh
    return y


# ---------------------------------------------------------------------------
# The article reader


class ArticleScreen:
    modal = False
    TITLE = "ARTICLE KEYS"
    HELP = (("F X", "SCROLL"), ("Z C", "PAGE UP / DOWN"), ("OK L", "LINKS"),
            ("T", "SECTIONS"), ("B", "BOOKMARK"), ("R", "RANDOM ARTICLE"),
            ("S", "SEARCH"), ("+ -", "TEXT SIZE"), ("ESC", "BACK A PAGE"))

    def __init__(self, app):
        self.app = app
        self.art = None
        self.hist = []               # [(path, block)] pages to go back to
        self.y = self.target = 0.0
        self.speed = 0.0
        self.t_last = now()
        self.pending = None          # ("frag", id) / ("block", n) / ("find", text)

    @property
    def view_h(self):
        return AH() * SCALE

    def open(self, path, frag=None, block=None, find=None, push=True):
        app = self.app
        got = app.book.content(path)
        if got is None:
            app.toast("NOT IN THIS FILE")
            return False
        title, path, data, redirect_frag = got
        frag = frag or redirect_frag
        if self.art:
            self._remember()
            if push:
                self.hist.append((self.art.path, self.art.top_block(self.y)))
                del self.hist[:-50]
            self.art.close()
        self.art = Article(title, path, data, app.text_size, PX_W - 7, app.wake_ev, sync=app.sync)
        self.y = self.target = 0.0
        self.pending = (("frag", frag) if frag else ("block", block) if block
                        else ("find", find) if find else None)
        app.store.visit(app.book.name, path, title, block or 0)
        return True

    def _remember(self):
        if self.art:
            self.app.store.visit(self.app.book.name, self.art.path, self.art.title,
                                 self.art.top_block(self.y))

    def on_exit(self, app):
        self._remember()
        if self.art:
            self.art.close()
        self.art = None
        self.hist = []

    # ---- moving ----

    def max_y(self):
        return max(0, self.art.estimated_height() - self.view_h + 8)

    def scroll_to(self, y, glide=True):
        self.art.layout_to(y + self.view_h * 2)
        self.target = float(max(0, min(self.max_y(), y)))
        if not glide:
            self.y = self.target
        # Constant speed (an even band of rows per frame), quick for big jumps.
        self.speed = max(300.0, abs(self.target - self.y) / 0.16)
        self.t_last = now()

    def jump_block(self, bi):
        y = self.art.block_y(bi)
        if y is not None:
            self.scroll_to(y - 2, glide=False)

    def follow(self, app, path, frag):
        if self.art and path == self.art.path:
            bi = self.art.anchor_block(frag) if frag else 0
            if bi is not None:
                self.hist.append((self.art.path, self.art.top_block(self.y)))
                self.jump_block(bi)
            return
        self.open(path, frag=frag or None)

    def back(self, app):
        if self.hist:
            path, block = self.hist.pop()
            self.open(path, block=block, push=False)
        else:
            app.pop()

    def set_size(self, app, step):
        bi = self.art.top_block(self.y)
        app.step_size(step)
        self.art.set_size(app.text_size)
        self.jump_block(bi)
        app.toast("TEXT %dPX" % app.text_size)

    # ---- screen protocol ----

    def busy(self):
        return self.art is not None and (abs(self.target - self.y) > 0.5 or not self.art.lines)

    def ambient(self):
        return self.art is not None and not self.art.done

    def softkeys(self, app, st):
        marked = self.art and app.store.is_marked(app.book.name, self.art.path)
        return [("", icons.BACK, "back"),
                ("TOC", None, lambda a: self.toc(a)),
                ("LINK", None, lambda a: self.links(a)),
                ("", MARK_ON if marked else MARK_OFF, lambda a: self.mark(a)),
                ("MORE", None, lambda a: a.push(MoreScreen(in_article=True)))]

    def toc(self, app):
        if self.art:
            app.push(TocScreen(self))

    def links(self, app):
        if self.art:
            items, start = self.art.links_from(self.y)
            if not items:
                app.toast("NO LINKS YET" if not self.art.done else "NO LINKS")
                return
            app.push(LinksScreen(self, items, start))

    def mark(self, app):
        on = app.store.toggle_mark(app.book.name, self.art.path, self.art.title)
        app.toast("BOOKMARKED" if on else "BOOKMARK REMOVED")

    def key(self, app, k):
        if self.art is None:
            app.pop()
            return
        lh = self.art.fonts.lh
        if k == "up":
            self.scroll_to(self.target - lh * 2)
        elif k == "down":
            self.scroll_to(self.target + lh * 2)
        elif k == "left":
            self.scroll_to(self.target - (self.view_h - lh * 2))
        elif k == "right":
            self.scroll_to(self.target + (self.view_h - lh * 2))
        elif k == "plus":
            self.set_size(app, 1)
        elif k == "minus":
            self.set_size(app, -1)
        elif k in ("ok", "links"):
            self.links(app)
        elif k == "toc":
            self.toc(app)
        elif k == "mark":
            self.mark(app)
        elif k == "random":
            app.random_article()
        elif k == "search":
            app.pop_all()
        elif k == "top":
            self.scroll_to(0, glide=False)
        elif k == "back":
            self.back(app)

    def _resolve_pending(self):
        kind, val = self.pending
        bi = None
        if kind == "frag":
            bi = self.art.anchor_block(val)
        elif kind == "block":
            bi = val if val < len(self.art.parser.blocks) else None
        elif kind == "find":
            key = val[:40]
            for i, (_, runs, _) in enumerate(self.art.parser.blocks):
                if key in "".join(t for t, _, _ in runs):
                    bi = i
                    break
        if bi is not None:
            self.pending = None
            self.jump_block(bi)
        elif self.art.done:
            self.pending = None

    def draw(self, app, c, st):
        art = self.art
        if art is None:
            return
        if self.pending:
            self._resolve_pending()
        t = now()
        dt, self.t_last = min(0.1, t - self.t_last), t
        d = self.target - self.y
        if d:
            step = self.speed * max(dt, 1 / 30)
            self.y = self.target if abs(d) <= step else self.y + (step if d > 0 else -step)
        vh = self.view_h
        if not art.lines:
            art.layout_to(vh)
        if not art.lines:
            draw_spinner(c, W // 2, AH() // 2)
            return
        img = native_layer(c)
        y0 = int(round(self.y))
        for i, ln in art.visible_lines(y0, vh):
            img.paste(art.line_image(i), (3, ln.y - y0))
            if ln.kind == "h" and ln.level <= 2:
                ry = ln.y - y0 + ln.h + 1
                if 0 <= ry < vh:
                    img.paste(DROP if ln.level == 2 else DIM, (3, ry, PX_W - 7, ry + 1))
        # Scroll position, along the right edge.
        total = max(vh, art.estimated_height())
        th = max(10, vh * vh // total)
        ty = int((vh - th) * min(1.0, self.y / max(1, total - vh)))
        img.paste(DROP, (PX_W - 3, 0, PX_W - 1, vh))
        img.paste(ORANGE if art.done else MID, (PX_W - 3, ty, PX_W - 1, ty + th))
        if not art.done and art.height < self.y + vh:
            draw_text(img, PX_W - 60, vh - art.fonts.lh, "loading…", MID, art.fonts.n)


class TocScreen(ListScreen):
    KEEP_CASE = True
    TITLE = "SECTIONS KEYS"
    HELP = (("F X", "CHOOSE"), ("OK", "GO THERE"))

    def __init__(self, reader):
        super().__init__()
        self.reader = reader
        here = reader.art.top_block(reader.y)
        for i, (_, _, bi, _) in enumerate(reader.art.headings()):
            if bi <= here:
                self.sel = i + 1

    def items(self, app, st):
        art = self.reader.art
        out = [(None, art.title, "", lambda a: self.go(a, 0))]
        for level, text, bi, _ in art.headings():
            out.append((None, "  " * (level - 2) + text, "", lambda a, bi=bi: self.go(a, bi)))
        return out

    def go(self, app, bi):
        app.pop()
        if bi == 0:
            self.reader.scroll_to(0, glide=False)
        else:
            self.reader.jump_block(bi)


class LinksScreen(ListScreen):
    KEEP_CASE = True
    TITLE = "LINKS KEYS"
    HELP = (("F X", "CHOOSE"), ("OK", "OPEN IT"))

    def __init__(self, reader, links, start):
        super().__init__()
        self.reader, self.links, self.sel = reader, links, start

    def items(self, app, st):
        return [(None, text, "", lambda a, p=path, f=frag: self.go(a, p, f))
                for _, path, frag, text in self.links]

    def go(self, app, path, frag):
        app.pop()
        self.reader.follow(app, path, frag)


# ---------------------------------------------------------------------------
# Lists: recent, bookmarks, library, more


class RecentScreen(ListScreen):
    KEEP_CASE = True
    TITLE = "RECENT KEYS"
    HELP = (("F X", "CHOOSE"), ("OK", "OPEN"))
    EMPTY = "NOTHING READ YET"

    def entries(self, app):
        return app.store.for_book(app.store.recent, app.book.name)

    def items(self, app, st):
        return [(None, r["title"], "", lambda a, r=r: self.go(a, r)) for r in self.entries(app)]

    def go(self, app, r):
        while app.stack and app.stack[-1] is not app.reader:
            app.stack.pop()
        app.open_article(r["path"], block=r.get("block", 0))

    def draw(self, app, c, st):
        if not self.entries(app):
            c.text(W // 2, AH() // 2 - 3, self.EMPTY, MID, align="center")
        super().draw(app, c, st)


class MarksScreen(RecentScreen):
    TITLE = "BOOKMARKS KEYS"
    HELP = (("F X", "CHOOSE"), ("OK", "OPEN"), ("8", "REMOVE"))
    EMPTY = "NO BOOKMARKS YET"

    def entries(self, app):
        return app.store.for_book(app.store.marks, app.book.name)

    def go(self, app, r):
        while app.stack and app.stack[-1] is not app.reader:
            app.stack.pop()
        app.open_article(r["path"])

    def softkeys(self, app, st):
        keys = super().softkeys(app, st)
        if self.entries(app):
            keys[4] = ("DEL", None, lambda a: self.remove(a))
        return keys

    def remove(self, app):
        es = self.entries(app)
        if not es:
            return
        r = es[min(self.sel, len(es) - 1)]

        class Ask(Confirm):
            CLOSE_ALL = False

        app.push(Ask("REMOVE BOOKMARK?", fit_title(r["title"]),
                     lambda a: a.store.remove_mark(a.book.name, r["path"])))


def fit_title(t):
    from flipkit.gfx import fit as kfit
    return kfit(t, W - 40)


class BooksScreen(ListScreen):
    KEEP_CASE = True
    TITLE = "LIBRARY KEYS"
    HELP = (("F X", "CHOOSE"), ("OK", "USE THIS FILE"))

    def items(self, app, st):
        out = []
        for p in app.zims:
            name = os.path.basename(p)
            mark = "• " if app.book and app.book.path == p else ""
            out.append((None, mark + os.path.splitext(name)[0], size_text(os.path.getsize(p)),
                        lambda a, p=p: a.choose_book(p)))
        return out


class MoreScreen(ListScreen):
    TITLE = "MORE KEYS"
    HELP = (("F X", "CHOOSE"), ("OK", "DO IT"))

    def __init__(self, in_article=False):
        super().__init__()
        self.in_article = in_article

    def items(self, app, st):
        out = []
        if self.in_article:
            out.append((icons.HOME, "SEARCH", "", lambda a: a.pop_all()))
        out += [
            (None, "RANDOM ARTICLE", "", lambda a: a.random_article()),
            (None, "RECENT", "", lambda a: a.push(RecentScreen())),
            (None, "BOOKMARKS", "", lambda a: a.push(MarksScreen())),
            (None, "TEXT SIZE", "%dPX" % app.text_size, lambda a: self.size(a)),
            (None, "SUGGEST AS YOU TYPE", "ON" if app.live else "OFF", lambda a: a.toggle_live()),
            (None, "MAIN PAGE", "", lambda a: a.main_page()),
            (None, "LIBRARY", "%d FILE%s" % (len(app.zims), "" if len(app.zims) == 1 else "S"),
             lambda a: a.push(BooksScreen())),
            (icons.INFO, "ABOUT THIS FILE", "", lambda a: a.about()),
        ]
        return out

    def size(self, app):
        app.step_size(1)
        if app.reader.art and app.reader in app.stack:
            bi = app.reader.art.top_block(app.reader.y)
            app.reader.art.set_size(app.text_size)
            app.reader.jump_block(bi)


# ---------------------------------------------------------------------------
# Quick answer


class AnswerScreen:
    modal = False
    TITLE = "ANSWER KEYS"
    HELP = (("OK", "READ THE ARTICLE"),)

    def __init__(self, question):
        self.q = question
        self.result = None
        self.t0 = now()

    def busy(self):
        return self.result is None

    def softkeys(self, app, st):
        ok = isinstance(self.result, dict)
        return [("", icons.BACK, "back"), None, ("OPEN", None, "ok") if ok else None, None, None]

    def key(self, app, k):
        if k == "back":
            app.pop()
        elif k == "ok" and isinstance(self.result, dict):
            r = self.result
            app.pop()
            app.open_article(r["path"], find=r["text"])

    def draw(self, app, c, st):
        if self.result is None:
            draw_spinner(c, W // 2, AH() // 2)
        img = native_layer(c)
        f = Fonts(app.text_size)
        y = paragraph(img, 4, 2, self.q.rstrip("?") + "?", f, PX_W - 8, "m", max_lines=2)
        img.paste(DROP, (4, y + 2, PX_W - 4, y + 3))
        y += 7
        r = self.result
        if r is None:
            return
        if not isinstance(r, dict):
            paragraph(img, 4, y, "No answer found in this file. Try different words, or search "
                      "the titles instead.", f, PX_W - 8, "m")
            return
        bottom = AH() * SCALE - f.lh - 2
        fb = Fonts(app.text_size + 1)
        max_lines = max(1, (bottom - y) // fb.lh)
        lines, _ = wrap_block(("p", [(r["text"], "n", -1)], 0), 1, fb, PX_W - 8, 0)
        for ln in lines[:max_lines]:
            img.paste(render_line(ln, fb, PX_W - 8), (4, y + ln.y))
        draw_text(img, 4, bottom, fit("— " + r["title"], PX_W - 8, f.b), ORANGE, f.b)


# ---------------------------------------------------------------------------
# The app: home is the search box


class WikiApp(App):
    TITLE = "WIKI KEYS"
    HELP = (("TYPE", "A TITLE"), ("ENTER", "OPEN IT / MATCHES"), ("TAB", "SHOW MATCHES"),
            ("FN+F X", "CHOOSE A MATCH"), ("DEL", "ERASE"), ("? AT END", "QUICK ANSWER"),
            ("ESC", "CLEAR"))

    def __init__(self, store, size_i=0, book_name=None, wake=None, dirs=None, sync=False,
                 live=False):
        super().__init__()
        self.live = bool(live)           # suggest as you type (MORE); else on Enter / Tab / LIST
        self.list_for = None             # the query the matches were asked for
        self.store = store
        self.size_i = size_i if 0 <= size_i < len(textview.SIZES) else 0
        self.wake_ev = wake or threading.Event()
        self.sync = sync                 # previews: parse and search in the foreground
        self.dirs = dirs
        self.reader = ArticleScreen(self)
        self.query = ""
        self.rows = []                   # [(kind, path, title)]
        self.rows_for = None
        self.sel = 0
        self.top = 0
        self.book = None
        self.zims = []
        self.error = None
        self._scan_at = 0.0
        self._typed = ("", 0.0)          # (query, when it last changed): search once typing pauses
        self._bad = set()                # files the helper couldn't open
        self.scan(book_name)

    # ---- files ----

    def scan(self, prefer=None):
        self._scan_at = time.monotonic()
        if not HAVE_LIBZIM:
            self.error = "libzim"
            return
        self.zims = find_zims(self.dirs)
        if self.book and self.book.path in self.zims:
            return
        good = [p for p in self.zims if p not in self._bad]
        pick = [p for p in good if os.path.basename(p) == prefer] or good
        self._set_book(self._open(pick[0]) if pick else None)

    def _open(self, path):
        """Opening a big file takes the helper 10-16 s; the screen stays live meanwhile."""
        log.info("opening %s", path)
        if self.sync:
            return SyncBook(path)
        return RemoteBook(path, self.wake_ev)

    def _set_book(self, book):
        if self.book is not None and self.book is not book:
            self.book.close()
        self.book = book
        self.query, self.rows, self.rows_for, self.sel, self.top = "", [], None, 0, 0
        self._logged_ready = False

    def _check_book(self):
        b = self.book
        if b.ready and not self._logged_ready:
            self._logged_ready = True
            self.error = None
            log.info("opened %s (%d articles)", b.path, b.count)
        elif b.error:
            log.error("can't open %s: %s", b.path, b.error)
            self.error = "%s: %s" % (b.name, b.error)
            self._bad.add(b.path)
            self._set_book(None)
            self.scan()

    def ready(self):
        if self.book is not None and self.book.ready:
            return True
        self.toast("STILL OPENING THE FILE…")
        return False

    def choose_book(self, path):
        if self.book is not None and self.book.path == path:
            self.pop_all()
            return
        self.pop_all()
        self._bad.discard(path)
        self._set_book(self._open(path))
        self.save_setting("book", self.book.name)
        self.toast("OPENING: %s" % self.book.title)

    def shutdown(self):
        super().shutdown()
        if self.book is not None:
            self.book.close()

    def about(self):
        b = self.book
        self.toast("%s: %s ARTICLES, %s" % (b.title, format(b.count, ","), size_text(b.size)))

    def key(self, k):
        # A bug in one action shouldn't close the app: log it and say so.
        try:
            super().key(k)
        except Exception:
            log.exception("key %s", k)
            self.toast("SORRY: THAT FAILED")

    # ---- text size ----

    @property
    def text_size(self):
        return textview.SIZES[self.size_i]

    def step_size(self, step):
        order = sorted(textview.SIZES)
        i = order.index(self.text_size)
        i = (i + step) % len(order)
        self.size_i = textview.SIZES.index(order[i])
        self.save_setting("size", self.size_i)

    # ---- opening ----

    def open_article(self, path, **kw):
        if not self.ready():
            return
        if self.reader not in self.stack:
            self.reader.hist = []
            if self.reader.open(path, **kw):
                self.push(self.reader)
        else:
            self.reader.open(path, **kw)

    def random_article(self):
        if not self.ready():
            return
        got = self.book.random()
        if not got:
            self.toast("NO ARTICLE FOUND")
        else:
            while self.stack and self.stack[-1] is not self.reader:
                self.stack.pop()
            self.open_article(got[0])

    def main_page(self):
        if not self.ready():
            return
        p = self.book.main_path()
        if p:
            while self.stack and self.stack[-1] is not self.reader:
                self.stack.pop()
            self.open_article(p)

    def ask(self, q):
        if not self.ready():
            return
        scr = AnswerScreen(q)
        self.push(scr)
        self.book.submit(("ask", scr), "answer", q)
        r = self.book.take()               # previews: done already
        if r:
            scr.result = r[1] if isinstance(r[1], dict) else False

    # ---- search ----

    MIN_CHARS = 2                       # one letter matches far too much (35 s on Wikipedia)
    PAUSE = 0.25                        # search once typing pauses this long

    def _refresh(self):
        q = self.query.strip()
        if not q:                         # the recent list (it changes as you read)
            rows = [("r", r["path"], r["title"])
                    for r in self.store.for_book(self.store.recent, self.book.name)[:20]]
            if self.rows_for != "" or rows != self.rows:
                self.rows, self.rows_for = rows, ""
                self.sel = self.top = 0
                self.book.cancel()
            return
        if self.rows_for == q or not self.book.ready:
            return
        if not self._wanted(q):          # matches only when asked for
            if self.rows or self.book.busy("search"):
                self.book.cancel()
                self.rows, self.sel, self.top = [], 0, 0
            self.rows_for = None
            return
        if len(q) < self.MIN_CHARS:
            self.book.cancel()
            self.rows, self.rows_for, self.sel, self.top = [], q, 0, 0
            return
        t = time.monotonic()
        if self._typed[0] != q:
            self._typed = (q, t)
        if self.live and not self.sync and t - self._typed[1] < self.PAUSE:
            return
        self.rows_for = q
        self.sel = self.top = 0
        self.book.submit(("search", q), "search", q)

    def _wanted(self, q):
        return self.live or self.list_for == q

    def searching(self):
        q = self.query.strip()
        return (bool(q) and self._wanted(q) and len(q) >= self.MIN_CHARS
                and (self.rows_for != q or self.book.busy("search")))

    def show_matches(self):
        """The LIST soft key / Tab: title matches for what's typed."""
        q = self.query.strip()
        if not q or not self.ready():
            return
        if len(q) < self.MIN_CHARS:
            self.toast("TYPE AT LEAST %d LETTERS" % self.MIN_CHARS)
            return
        if self.list_for != q:
            self.list_for, self.rows_for = q, None

    def toggle_live(self):
        self.live = not self.live
        self.save_setting("live", self.live)

    def _set_rows(self, q, rows):
        if answer.is_question(q):
            rows = [("ask", None, q)] + list(rows)
        self.rows = rows
        self.sel = min(self.sel, max(0, len(rows) - 1))

    def update(self, st):
        if self.book is not None:
            self._check_book()
        r = self.book.take() if self.book is not None else None
        if r:
            (kind, tag), value = r
            if kind == "search" and tag == self.query.strip() and not isinstance(value, Exception):
                self._set_rows(tag, value)
            elif kind == "ask":
                tag.result = value if isinstance(value, dict) else False
        if self.book is None and time.monotonic() - self._scan_at > 5:
            self.scan()                   # a file copied in while we wait shows up by itself
        if self.book is not None and not self.stack:
            self._refresh()

    def busy(self):
        b = self.book
        return b is not None and (not b.ready or b.busy() or self.searching())

    def wants_text(self):
        if self.stack:
            return super().wants_text()
        return self.book is not None

    # ---- home: keys ----

    def home_softkeys(self, st):
        if self.book is None:
            return [None, None, ("SCAN", None, lambda a: a._rescan()), None, None]
        ask = self.rows and self.rows[min(self.sel, len(self.rows) - 1)][0] == "ask"
        return [("RAND", None, lambda a: a.random_article()),
                ("LIST", None, lambda a: a.show_matches()),
                ("ASK" if ask else "GO", None, "ok"),
                ("", MARK_ON, lambda a: a.push(MarksScreen())),
                ("MORE", None, lambda a: a.push(MoreScreen()))]

    def _rescan(self):
        self.scan()
        if self.book is None:
            self.toast("NO .ZIM FILE FOUND")

    def home_key(self, k):
        if self.book is None:
            super().home_key(k)
            return
        if k.startswith("ch:"):
            if len(self.query) < 80:
                self.query += k[3:]
            return
        if k == "del":
            self.query = self.query[:-1]
        elif k == "fdel":
            self.query = ""
        elif k == "up":
            self.sel = max(0, self.sel - 1)
        elif k == "down":
            self.sel = min(max(0, len(self.rows) - 1), self.sel + 1)
        elif k == "ok":
            self._open_row()
        elif k == "back" and self.query:
            self.query = ""
        elif k == "tab":
            self.show_matches()
        elif k in ("left", "right", "home", "end", "caps"):
            pass
        else:
            super().home_key(k)

    def _open_row(self):
        q = self.query.strip()
        if q and not self.ready():
            return
        if q and self.searching():
            self.toast("STILL SEARCHING…")    # Enter before the results came in
            return
        if q and not (self.rows and self.rows_for == q):
            # No list on screen: straight to the article with that title (~20 ms),
            # else the matches.
            if answer.is_question(q):
                self.ask(q)
                return
            hit = self.book.exact(q)
            if hit:
                self.open_article(hit[0][0])
            elif len(q) >= self.MIN_CHARS and not self._wanted(q):
                self.show_matches()
            else:
                self.toast("NOTHING FOUND")
            return
        if not self.rows:
            if q and answer.is_question(q):
                self.ask(q)
            elif q:
                self.toast("NOTHING FOUND")
            return
        kind, path, title = self.rows[min(self.sel, len(self.rows) - 1)]
        if kind == "ask":
            self.ask(title)
        elif kind == "r":
            self.open_article(path, block=self.store.place(self.book.name, path))
        else:
            self.open_article(path)

    # ---- home: drawing ----

    def draw_home(self, c, st):
        if self.book is None:
            self.draw_empty(c)
            return
        f = Fonts(self.text_size)
        box_h = 12                                 # logical px
        c.sunken(0, 0, W, box_h)
        row_h = (f.lh + 4 + 1) // 2                # logical px per result row
        list_top = box_h + 2
        n = max(1, (AH() - list_top) // row_h)
        if self.sel < self.top:
            self.top = self.sel
        elif self.sel >= self.top + n:
            self.top = self.sel - n + 1
        shown = self.rows[self.top:self.top + n]
        for i, (kind, path, title) in enumerate(shown):
            if self.top + i == self.sel:
                c.pressed(0, list_top + i * row_h - 1, W - 4, row_h, ORANGE, d=1)
        searching = self.searching() and len(self.query.strip()) >= self.MIN_CHARS
        opening = not self.book.ready
        if opening:
            searching = True
        if searching:
            draw_spinner(c, W - 8, box_h // 2, r=3)
        img = native_layer(c)
        # The box: what's typed, and a cursor.
        ty = (box_h * SCALE - f.lh) // 2
        if self.query:
            shown_q = self.query
            while shown_q and f.n.getlength(shown_q) > PX_W - 40:
                shown_q = shown_q[1:]
            draw_text(img, 6, ty, shown_q, WHITE, f.n)
            cx = 6 + int(f.n.getlength(shown_q)) + 1
        else:
            draw_text(img, 6, ty, fit("Search " + self.book.title, PX_W - 40, f.n), DIM, f.n)
            cx = 5
        img.paste(ORANGE, (cx, ty + 1, cx + 2, ty + f.lh - 1))
        y0 = list_top * SCALE
        if opening and not self.rows:
            msg = "Opening %s (%s)…" % (self.book.title, size_text(self.book.size))
            draw_text(img, (PX_W - int(f.n.getlength(fit(msg, PX_W - 8, f.n)))) // 2, y0 + 30,
                      fit(msg, PX_W - 8, f.n), MID, f.n)
            return
        q = self.query.strip()
        if q and not self.rows and not searching:
            if self.live and len(q) < self.MIN_CHARS:
                draw_text(img, 6, y0 + 4, "Keep typing…", MID, f.n)
                return
            if not self._wanted(q):
                verb = "answer" if answer.is_question(q) else "open"
                y = paragraph(img, 6, y0 + 4, "Enter: %s “%s”" % (verb, q), f, PX_W - 12,
                              max_lines=2)
                paragraph(img, 6, y + 2, "LIST or Tab: matching titles", f, PX_W - 12, "m")
                return
        if not self.query.strip() and not self.rows:
            msg = "%s · %s articles" % (self.book.title, format(self.book.count, ","))
            draw_text(img, (PX_W - int(f.n.getlength(msg))) // 2, y0 + 30, msg, MID, f.n)
            return
        if not self.rows and self.query.strip() and not searching:
            draw_text(img, 6, y0 + 4, "No matches", MID, f.n)
            return
        for i, (kind, path, title) in enumerate(shown):
            sel = self.top + i == self.sel
            y = y0 + i * row_h * SCALE + (row_h * SCALE - f.lh) // 2 - 1
            x = 6
            fg = BLACK if sel else (MID if kind == "f" else WHITE)
            if kind == "ask":
                draw_text(img, x, y, "?", BLACK if sel else ORANGE, f.b)
                x += int(f.b.getlength("? ")) + 1
                title = "Quick answer: " + title
            elif kind == "r":
                draw_text(img, x, y, "↺", BLACK if sel else DIM, f.n)
                x += int(f.n.getlength("↺ ")) + 1
            draw_text(img, x, y, fit(title, PX_W - x - 10, f.n), fg, f.n)
        if len(self.rows) > n:                    # more below / above
            h = AH() * SCALE - y0
            th = max(8, h * n // len(self.rows))
            tpos = y0 + (h - th) * self.top // max(1, len(self.rows) - n)
            img.paste(ORANGE, (PX_W - 3, tpos, PX_W - 1, tpos + th))

    def draw_empty(self, c):
        c.bitmap(3, 3, BOOK, ORANGE, scale=2)
        img = native_layer(c)
        f = Fonts(11)
        x = 64
        if self.error == "libzim":
            draw_text(img, x, 6, "Wiki needs python3-libzim", ORANGE, f.h3)
            paragraph(img, x, 28, "Install it with: sudo apt install python3-libzim", f, PX_W - x - 4)
            return
        draw_text(img, x, 6, "No Wikipedia file yet", ORANGE, f.h3)
        y = paragraph(img, x, 28, "Copy a Kiwix .zim file into ~/wiki on this device "
                      "(or /srv/wiki). It shows up here by itself.", f, PX_W - x - 4)
        y = paragraph(img, x, y + 5, "Get one from download.kiwix.org/zim/wikipedia: "
                      "wikipedia_en_all_nopic is all of English Wikipedia without pictures "
                      "(about 49 GB).", f, PX_W - x - 4, "m")
        if self.error:
            paragraph(img, x, y + 4, self.error, f, PX_W - x - 4, "m", max_lines=2)
