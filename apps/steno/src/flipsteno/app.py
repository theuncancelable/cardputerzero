"""Steno: practise Typey Type's steno course with a steno keyboard.

Screens: home (continue, the four categories, progress, settings, about),
lesson lists by category and subcategory, the practice screen, results.

The practice screen's words and the typed text are DejaVu Sans at the panel's
native resolution, 1-bit (a photo layer drawn in the kit's palette, so themes
remap it); everything else is the kit's pixel art.
"""

import time

from PIL import Image, ImageDraw

from flipkit import icons
from flipkit.gfx import (BLACK, DIM, DROP, GREEN, KEY, MID, ORANGE, RED, SCALE, W, WHITE, fit,
                         text_width)
from flipkit.ui import AH, App, Confirm, ListScreen

from . import diagram
from .fonts import font, length
from .course import MEMORISED, Session, simple

CREDIT = "Lessons: Typey Type by DiDoesDigital"

KEYS = ["#...#", "#####", "#...#", "#####", "#...#"]          # steno keys
BOOK = ["###.###", "#..#..#", "#..#..#", "#..#..#", "###.###"]
STAR = ["..#..", "#####", ".###.", ".#.#."]
CHART = [".....#", "...#.#", ".#.#.#", ".#.#.#", "######"]

HINT_MODES = ("always", "miss", "never")
HINT_LABEL = {"always": "ALWAYS", "miss": "AFTER A MISS", "never": "NEVER"}
WORD_LIMITS = (15, 45, 100, 0)
REPEATS = (1, 3, 5)
DEFAULTS = {"hints": "always", "words": 45, "reps": 3, "case": False, "scores": True}

def pct(x):
    return "--" if x is None else "%d%%" % int(round(x * 100))


# ---- practice ------------------------------------------------------------------

# Layout in canvas px (the panel shows them 2x). The canvas's usable height is
# AH() (71): a header line, the word, what's typed, then the strokes.
HEAD_LINE = 8              # under the header: a line that fills with progress
WORD = (10, 26)            # the current word (coloured as it's typed) and the next ones
NATIVE = WORD[0]           # from here down to the soft keys: drawn at native resolution
HINT_Y = 27                # the strokes: the diagram as big as fits, and the outline
WORD_SIZES = (22, 18, 15, 12)


class Practice:
    modal = False
    HELP = (("STENO", "TYPE THE WORD SHOWN"),
            ("UNDO", "STENO UNDO WORKS"),
            ("5", "SHOW THE STROKES"),
            ("6", "SKIP THIS WORD"),
            ("7", "START OVER"),
            ("ESC", "STOP (PROGRESS KEPT)"))

    def __init__(self, app, lesson, start=None):
        self.lesson = lesson
        p = app.progress.lesson(lesson.id)
        self.start = p.get("start", 0) if start is None else start
        self.peek = False           # the HINT key showed this word's strokes
        self.new(app)

    def new(self, app):
        s = app.settings
        reps = 1 if self.lesson.meta["cat"] == "Stories" else s["reps"]
        self.s = Session(self.lesson, self.start, s["words"], reps, s["case"], app.clock)
        self.peek = False

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("HINT", None, self.hint), ("SKIP", None, self.skip),
                ("REDO", None, self.restart), None]

    def busy(self):
        return self.s.pending is not None            # a matched word is about to count

    def tick(self, app):
        if self.s.settle() is not None:
            self.peek = False
            self._check_done(app)

    # ---- keys ----
    def hint(self, app):
        self.peek = not self.peek

    def skip(self, app):
        self.s.skip()
        self.peek = False
        self._check_done(app)

    def restart(self, app):
        if self.s.results:
            app.progress.record(self.s)
        self.new(app)

    def key(self, app, k):
        if k.startswith("steno:"):
            if k == "steno:del":
                self.s.backspace()
            elif self.s.type(k[6:]) is not None:
                self.peek = False
                self._check_done(app)
            elif self.s.pending is not None:
                self.tick(app)                       # SETTLE may be up already
        elif k == "back":
            if self.s.results:
                app.progress.record(self.s)
            app.pop()
        elif k != "other":
            app.overlay.show("FN+H FOR HELP", 2)

    def _check_done(self, app):
        if self.s.done:
            seen, mem = app.progress.record(self.s)
            app.stack.pop()
            app.push(Results(self.lesson, self.s, seen, mem))

    # ---- drawing ----
    def show_hint(self, app):
        mode = app.settings["hints"]
        return self.peek or mode == "always" or (mode == "miss" and self.s.missed)

    @property
    def TITLE(self):
        return simple(self.lesson.title).upper()   # Fn+H shows which lesson this is

    def draw(self, app, c, st):
        s = self.s
        if s.done:
            return
        # Header: how far through, the scores; under it a line that fills up.
        c.text(0, 0, "%d/%d" % (s.pos + 1, len(s.order)), MID)
        if not app.steno_connected():
            c.text(W, 0, "NO STENO KEYBOARD", RED, align="right")
        elif app.settings["scores"]:
            c.text(W, 0, "%d WPM  %s" % (s.wpm(), pct(s.accuracy())), MID, align="right")
        c.hline(0, HEAD_LINE, W, DROP)
        c.hline(0, HEAD_LINE, int(round(W * s.pos / max(1, len(s.order)))), ORANGE)

        # Native layer: the words, the typed text, the strokes.
        y0 = NATIVE
        img = Image.new("RGB", (W * SCALE, (AH() - y0) * SCALE), BLACK)
        d = ImageDraw.Draw(img)
        d.fontmode = "1"
        self._draw_words(d, (WORD[1] - y0) * SCALE - 7)
        hy, hh = (HINT_Y - y0) * SCALE, (AH() - HINT_Y) * SCALE
        outline = s.item()[1]
        if self.show_hint(app):
            self._draw_hint(d, hy, hh, outline)
        elif app.settings["hints"] == "miss":
            d.text((W * SCALE // 2, hy + hh // 2), "Strokes show on a miss", font=font(13),
                   fill=DIM, anchor="mm")
        c.photo = (img, (0, y0 * SCALE))
        c.photo_real = False                     # palette colours: the theme remaps them
        c.over = []

    def _draw_words(self, d, base):
        """The current word as big as fits, each letter coloured as it's typed
        (monkeytype style: white when right, red when wrong, extra letters red
        after it, a caret where the next one goes); the next words after it."""
        s, x0, maxw = self.s, 6, W * SCALE - 6
        marks, extra, caret = s.marks()
        cur = s.item()[0]
        for size in WORD_SIZES:
            fb = font(size, True)
            if length(fb, cur + extra) <= maxw - x0:
                break
        x, caret_x = x0, None
        colour = {"ok": WHITE, "bad": RED, "todo": MID}
        for i, (ch, st) in enumerate(marks):
            if i == caret:
                caret_x = x
            d.text((x, base), ch, font=fb, fill=colour[st], anchor="ls")
            x += length(fb, cur[:i + 1]) - length(fb, cur[:i])      # kerning-free advance
        if extra:
            d.text((x, base), extra, font=fb, fill=RED, anchor="ls")
            x += length(fb, extra)
        if caret_x is None:
            caret_x = x
        top = base - int(fb.size * 0.78)
        d.rectangle((caret_x - 1, top, caret_x, base + 3), fill=ORANGE)
        x += 14
        f = font(14)
        i = 1
        while x < maxw:
            nxt = s.item(i)
            if nxt is None:
                break
            d.text((x, base), nxt[0], font=f, fill=DIM, anchor="ls")
            x += length(f, nxt[0] + " ") + 4
            i += 1

    def _draw_hint(self, d, y, h, outline):
        """A diagram of each stroke of the Lapwing outline on the EcoSteno's
        layout, no outline text: one stroke big with its letters, more small,
        two at a time and "+N" for the rest (native px: y, h the area's rows)."""
        x0, full = 4, W * SCALE - 4
        ks = diagram.strokes(outline)
        if not ks:
            # No Lapwing outline, or one that isn't steno keys: say so instead.
            diagram.draw_outline(d, x0, y, full - x0, h, outline or "No Lapwing outline",
                                 color=ORANGE if outline else DIM)
            return
        if len(ks) == 1:
            bw, bh = diagram.size(True)
            diagram.draw(d, x0 + (full - x0 - bw) // 2, y + (h - bh) // 2, ks[0], big=True)
            return
        w, sh = diagram.size(False)
        gap = 14
        step = w + gap
        shown = ks[:max(1, (full - x0 + gap) // step)]
        top = y + (h - sh) // 2
        for i, k in enumerate(shown):
            diagram.draw(d, x0 + i * step, top, k)
            if i:                                  # a stroke boundary, like the "/"
                lx = x0 + i * step - gap // 2
                d.line((lx, top + 4, lx, top + sh - 4), fill=DIM)
        if len(shown) < len(ks):
            d.text((full, y + h - 2), "+%d" % (len(ks) - len(shown)), font=font(14, True),
                   fill=MID, anchor="rd")


class Results:
    modal = False
    TITLE = "RESULTS"
    HELP = (("5", "SAME WORDS AGAIN"), ("6", "NEXT WORDS / LESSON"), ("F X", "SCROLL THE MISSES"))

    def __init__(self, lesson, session, seen, mem):
        self.lesson, self.s, self.seen, self.mem = lesson, session, seen, mem
        self.top = 0

    def busy(self):
        return False

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("REDO", None, self.again), ("NEXT", None, self.next),
                None, None]

    def again(self, app):
        app.stack.pop()
        app.push(Practice(app, self.lesson, self.s.start))

    def next(self, app):
        p = app.progress.lesson(self.lesson.id)
        start = p.get("start", 0)
        if start > 0:                                # more of this lesson to go
            app.stack.pop()
            app.push(Practice(app, self.lesson, start))
            return
        nxt = self.lesson.meta.get("next")
        if nxt and nxt in app.course.by_id:
            app.stack.pop()
            app.open_lesson(nxt)
        else:
            app.toast("LAST LESSON")

    def key(self, app, k):
        if k == "back":
            app.pop()
        elif k in ("up", "down"):
            n = len(self.miss_lines())
            self.top = max(0, min(max(0, n - 2), self.top + (1 if k == "down" else -1)))
        elif k.startswith("steno:"):
            pass
        elif k != "other":
            app.overlay.show("FN+H FOR HELP", 2)

    def miss_lines(self):
        """The missed words, wrapped to the screen's width."""
        lines, cur = [], ""
        for w, _ in self.s.misses():
            w = simple(w)
            test = (cur + "  " + w) if cur else w
            if cur and text_width(test, 1, True) > W:
                lines.append(cur)
                cur = w
            else:
                cur = test
        if cur:
            lines.append(cur)
        return lines

    def draw(self, app, c, st):
        s = self.s
        c.text(0, 0, fit(simple(self.lesson.title), W, keep_case=True), ORANGE, keep_case=True)
        c.hline(0, 8, W, DROP)
        # Two big numbers: speed and accuracy.
        secs = int(s.elapsed())
        cols = (("WPM", str(s.wpm())), ("ACCURACY", pct(s.accuracy())))
        for i, (label, val) in enumerate(cols):
            cx = W // 4 + i * W // 2
            c.text(cx, 12, val, WHITE, scale=2, align="center")
            c.text(cx, 28, label, MID, align="center")
        misses = s.misses()
        words = sum(1 for r in s.results if r[2])
        bits = ["%d WORDS" % words, "%d:%02d" % (secs // 60, secs % 60), "+%d SEEN" % self.seen]
        if self.mem:
            bits.append("+%d MEMORISED" % self.mem)
        line = "  ".join(bits)
        if text_width(line) > W:
            line = " ".join(bits)
        c.text(W // 2, 38, fit(line, W), DIM, align="center")
        c.hline(0, 46, W, DROP)
        if not misses:
            c.text(W // 2, 55, "NO MISSES", GREEN, align="center")
            return
        c.text(0, 49, "MISSED", MID)
        lines = self.miss_lines()
        for n, line in enumerate(lines[self.top:self.top + 2]):
            c.text(0, 57 + n * 8, fit(line, W, keep_case=True), WHITE, keep_case=True)
        if len(lines) > 2:
            c.text(W, 49, "%d/%d" % (min(self.top + 2, len(lines)), len(lines)), DIM, align="right")


# ---- browsing ------------------------------------------------------------------

def lesson_value(app, m):
    p = app.progress.lesson(m["id"])
    if not p:
        return "%d" % m["n"]
    if p.get("done") and not p.get("start"):
        return "DONE"
    if p.get("start"):
        return "%d%%" % int(100 * p["start"] / max(1, m["n"]))
    return "%d/%d" % (p.get("seen", 0), p.get("words", m["n"]))


class Lessons(ListScreen):
    KEEP_CASE = True
    HELP = (("F X", "CHOOSE A LESSON"), ("OK", "PRACTISE"), ("8", "START IT FROM THE TOP"))

    def __init__(self, cat, subcat=None, sel_id=None):
        super().__init__()
        self.cat, self.subcat = cat, subcat
        self.TITLE = simple(subcat or cat).upper()
        self.sel_id = sel_id

    def items(self, app, st):
        ls = app.course.in_group(self.cat, self.subcat)
        if self.sel_id:
            self.sel = next((i for i, m in enumerate(ls) if m["id"] == self.sel_id), 0)
            self.sel_id = None
        return [(None, simple(m["title"]), lesson_value(app, m),
                 lambda a, lid=m["id"]: a.open_lesson(lid)) for m in ls]

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("GO", None, "ok"),
                ("", icons.ARROW_DOWN, "down"), ("TOP", None, self.from_top)]

    def from_top(self, app):
        ls = app.course.in_group(self.cat, self.subcat)
        if ls:
            m = ls[min(self.sel, len(ls) - 1)]
            app.open_lesson(m["id"], start=0)


class Groups(ListScreen):
    KEEP_CASE = True
    HELP = (("F X", "CHOOSE"), ("OK", "OPEN"))

    def __init__(self, cat):
        super().__init__()
        self.cat = cat
        self.TITLE = cat.upper()

    def items(self, app, st):
        return [(BOOK, simple(name), str(n), lambda a, s=name: a.push(Lessons(self.cat, s)))
                for name, n in app.course.subcategories(self.cat)]


class Choice(ListScreen):
    """A setting's choices: OK picks one."""

    def __init__(self, title, key, values, label):
        super().__init__()
        self.TITLE, self.k, self.values, self.label = title, key, values, label

    def items(self, app, st):
        cur = app.settings[self.k]
        if self.sel == 0 and cur in self.values:
            self.sel = self.values.index(cur) if not getattr(self, "_moved", False) else self.sel
        return [(icons.CHECK if v == cur else None, self.label(v), None,
                 lambda a, v=v: self._pick(a, v)) for v in self.values]

    def key(self, app, k):
        if k in ("up", "down"):
            self._moved = True
        super().key(app, k)

    def _pick(self, app, v):
        app.set_setting(self.k, v)
        app.pop()


class SettingsScreen(ListScreen):
    TITLE = "SETTINGS"
    HELP = (("F X", "CHOOSE"), ("OK", "CHANGE"))

    def items(self, app, st):
        s = app.settings
        words = lambda v: "ALL" if not v else str(v)
        return [
            (None, "STROKE HINTS", HINT_LABEL[s["hints"]],
             lambda a: a.push(Choice("STROKE HINTS", "hints", HINT_MODES, HINT_LABEL.get))),
            (None, "WORDS EACH TIME", words(s["words"]),
             lambda a: a.push(Choice("WORDS EACH TIME", "words", WORD_LIMITS, words))),
            (None, "REPEAT THEM", "%dX" % s["reps"],
             lambda a: a.push(Choice("REPEAT THEM", "reps", REPEATS, lambda v: "%d TIMES" % v
                                     if v > 1 else "ONCE"))),
            (None, "CASE SENSITIVE", "ON" if s["case"] else "OFF",
             lambda a: a.set_setting("case", not a.settings["case"])),
            (None, "SCORES WHILE TYPING", "ON" if s["scores"] else "OFF",
             lambda a: a.set_setting("scores", not a.settings["scores"])),
            (None, "RESET ALL PROGRESS", None, lambda a: a.push(Confirm(
                "RESET ALL PROGRESS?", "EVERY LESSON AND WORD COUNT", lambda b: b.reset()))),
        ]


class ProgressScreen:
    modal = False
    TITLE = "PROGRESS"
    HELP = (("SEEN", "TYPED RIGHT 1-%d TIMES" % (MEMORISED - 1)),
            ("MEMORISED", "TYPED RIGHT %d+ TIMES" % MEMORISED))

    def busy(self):
        return False

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), None, None, None, None]

    def key(self, app, k):
        if k == "back":
            app.pop()

    def draw(self, app, c, st):
        seen, mem = app.progress.counts()
        ls = app.progress.d["lessons"]
        for i, (val, label) in enumerate(((seen, "SEEN"), (mem, "MEMORISED"))):
            cx = W // 4 + i * W // 2
            c.text(cx, 2, str(val), WHITE, scale=2, align="center")
            c.text(cx, 18, label, MID, align="center")
        c.hline(0, 27, W, DROP)
        best = max([p.get("best_wpm", 0) for p in ls.values()] or [0])
        rows = (("LESSONS STARTED", str(len(ls))),
                ("LESSONS FINISHED", str(sum(1 for p in ls.values() if p.get("done")))),
                ("BEST SPEED", "%d WPM" % best))
        for n, (label, val) in enumerate(rows):
            y = 31 + n * 10
            c.text(0, y, label, MID)
            c.text(W, y, val, WHITE, align="right")
        last = app.course.by_id.get(app.progress.last)
        if last:
            c.text(0, 62, "LAST", DIM)
            c.text(text_width("LAST") + 6, 62, fit(simple(last["title"]), W - text_width("LAST") - 6,
                                                   keep_case=True), MID, keep_case=True)


class About:
    modal = False
    TITLE = "ABOUT"
    HELP = ()
    LINES = ("STENO PRACTICE",
             "Lessons from Typey Type for Stenographers",
             "by Di Does Digital (didoesdigital.com), GPL-2.0.",
             "Stroke hints: Lapwing theory by Aerick",
             "(lapwing.aerick.ca), MIT, and Emily's symbols.",
             "Diagrams: the Nolltronics EcoSteno layout.")

    def busy(self):
        return False

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), None, None, None, None]

    def key(self, app, k):
        if k == "back":
            app.pop()

    def draw(self, app, c, st):
        c.text(0, 0, self.LINES[0], ORANGE)
        c.hline(0, 9, W, DROP)
        img = Image.new("RGB", (W * SCALE, (AH() - 12) * SCALE), BLACK)
        d = ImageDraw.Draw(img)
        d.fontmode = "1"
        f = font(12)
        for n, line in enumerate(self.LINES[1:]):
            d.text((4, 2 + n * 16 + 6 * (n // 2)), line, font=f,
                   fill=WHITE if n < 2 else MID if n < 4 else DIM)
        c.photo = (img, (0, 12 * SCALE))
        c.photo_real = False
        c.over = []


# ---- the app -------------------------------------------------------------------

class Home(ListScreen):
    KEEP_CASE = True


class Steno(App):
    TITLE = "STENO"
    HELP = (("F X", "CHOOSE"), ("OK", "OPEN"), ("STENO KB", "PRACTICE ONLY"),
            ("HINTS", "LAPWING THEORY"))

    def __init__(self, course, progress, clock=time.monotonic, steno=None):
        super().__init__()
        self.course, self.progress, self.clock = course, progress, clock
        self.steno = steno                       # the key reader (knows the steno keyboard)
        self.settings.update(DEFAULTS)
        self.home = Home()
        self.home.items = self.home_items

    def steno_connected(self):
        return bool(self.steno and self.steno.connected)

    # ---- home ----
    def home_items(self, app, st):
        out = []
        last = self.progress.last
        if last in self.course.by_id:
            m = self.course.by_id[last]
            out.append((icons.PLAY, "CONTINUE", simple(m["title"]), lambda a: a.open_lesson(last)))
        elif self.course.ok:
            first = self.course.lessons[0]
            out.append((icons.PLAY, "START", first["title"],
                        lambda a: a.open_lesson(first["id"])))
        for cat, n in self.course.categories():
            if self.course.subcategories(cat):
                fn = lambda a, c=cat: a.push(Groups(c))
            else:
                fn = lambda a, c=cat: a.push(Lessons(c))
            out.append((BOOK, cat, str(n), fn))
        seen, mem = self.progress.counts()
        out.append((CHART, "Progress", "%d SEEN" % (seen + mem), lambda a: a.push(ProgressScreen())))
        out.append((icons.GEAR, "Settings", None, lambda a: a.push(SettingsScreen())))
        out.append((icons.INFO, "About", None, lambda a: a.push(About())))
        return out

    def draw_home(self, c, st):
        if not self.course.ok:
            c.text(W // 2, 24, "NO LESSONS", ORANGE, align="center")
            c.text(W // 2, 38, "THE COURSE DATA IS MISSING", MID, align="center")
            return
        self.home.draw(self, c, st)

    def home_softkeys(self, st):
        return self.home.softkeys(self, st)

    def home_key(self, k):
        if k in ("up", "down", "ok"):
            self.home.key(self, k)
        else:
            super().home_key(k)

    def busy(self):
        return self.home.busy()

    def ambient(self, st, screen):
        return screen is None and self.home.ambient()

    # ---- keys ----
    def press(self, k):
        if str(k).startswith("steno:"):
            # The steno keyboard types only into the practice field, and a word
            # typed with the screen dimmed or off isn't lost.
            self.wake()
            top = self.stack[-1] if self.stack else None
            if isinstance(top, (Practice, Results)):
                self.overlay.dismiss()
                top.key(self, k)
            return
        super().press(k)

    def update(self, st):
        top = self.stack[-1] if self.stack else None
        if isinstance(top, Practice):
            top.tick(self)

    # ---- actions ----
    def open_lesson(self, lid, start=None):
        try:
            lesson = self.course.open(lid)
        except (OSError, KeyError, ValueError):
            self.toast("CAN'T OPEN THAT LESSON")
            return
        self.push(Practice(self, lesson, start))

    def reset(self):
        self.progress.d = {"met": {}, "lessons": {}}
        self.progress.save()
        self.toast("PROGRESS RESET")
