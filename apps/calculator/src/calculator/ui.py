"""Calculator screens on flipkit.

Home: a sunken "LCD" well with the expression (up to two lines, with the
cursor and the brackets that will be closed for you shown dim) and the
result under it, big. While you type, the result is a dim preview; after
= (enter) it lights up. The last two sums sit under the well.

Questions in words or with letters ("solve x^2 = 4", "5 miles in km") go
to SymPy in a worker process (brain.py, smart.py) when the exact evaluator
can't read them; a spinner shows while it works and ESC cancels. Their
answers open on the Answer screen.

Keys: digits, letters, space and sym symbols type; enter works it out; del
deletes, ESC clears (twice more to quit), fn+Z/C move the cursor, fn+F/X
recall earlier lines, tab opens the history. Soft keys are on fn+4..fn+8.
"""

import re
from fractions import Fraction

from flipkit import font, icons  # noqa: F401  (font: glyph widths)
from flipkit.anim import now
from flipkit.gfx import BLACK, DIM, MID, ORANGE, RED, W, WHITE, text_width
from flipkit.ui import AH, App, Confirm, ListScreen, draw_spinner, fit

from .brain import Brain
from .calc import CalcError, evaluate, format_number, from_store, missing_parens, to_store

SHOW = {"*": "×", "/": "÷"}          # internal character -> what's drawn (one for one)
OPERATORS = "+-*/^!%"
HISTORY_MAX = 100

WELL_H = 47
PAD = 4
LINE_W = W - 2 * PAD


def shown(expr):
    return "".join(SHOW.get(ch, ch) for ch in expr)


def wrap_chars(s, max_w):
    """Split s into lines of at most max_w pixels, by character (sums have no spaces)."""
    lines, start, w = [], 0, 0
    for i, ch in enumerate(s):
        cw = len(font.glyph(ch.upper())[0]) + font.SPACING
        if w + cw - font.SPACING > max_w and i > start:
            lines.append((start, i))
            start, w = i, 0
        w += cw
    lines.append((start, len(s)))
    return lines


def fit_number(q, max_w):
    """(text, scale, exact): as many digits as fit at scale 2, drawn at scale 3
    when that same text fits too (so big digits never cost precision)."""
    for n in range(24, 6, -1):
        text, exact = format_number(q, n)
        if text_width(text, 2) <= max_w:
            return text, (3 if text_width(text, 3) <= max_w else 2), exact
    text, exact = format_number(q, 7)
    return text, 2, exact


# Errors from the exact evaluator that are about the maths, not about reading
# it: these show at once instead of going to SymPy.
FINAL_ERRORS = ("DIVIDE BY ZERO", "TOO BIG", "NOT A REAL", "LOG OF ZERO", "UNDEFINED", "OUT OF RANGE",
                "FACTORIAL", "MATH ERROR")


def wordy(text):
    """Is this a question for SymPy (letters beyond the calculator's own names, or =)?"""
    rest = re.sub(r"sqrt|asin|acos|atan|sin|cos|tan|abs|ln|log|pi|ans|e|x", "", text.lower())
    return bool(re.search(r"[a-z=,<>?]", rest)) or "=" in text or bool(re.search(r"[a-z]{2,}", text.lower()))


class Calculator(App):
    TITLE = "CALCULATOR"
    HELP = (
        ("ENTER", "WORK IT OUT"),
        ("SYM+T R", "+ -"),
        ("SYM+8 N", "× ÷"),
        ("SYM+9 0", "( )"),
        ("SYM+6 5 1", "^ % !"),
        ("SYM+B Y", ". ="),
        ("X", "TIMES, OR A VARIABLE"),
        ("WORDS", "SOLVE X^2=4"),
        ("", "DERIVATIVE OF SIN X"),
        ("", "INTEGRATE X^2 FROM 0 TO 3"),
        ("", "LIMIT SIN X/X AS X TO 0"),
        ("", "FACTOR, EXPAND, SIMPLIFY"),
        ("", "5 MILES IN KM, 100 F TO C"),
        ("", "15% OF 80, IS 97 PRIME"),
        ("", "GCD OF 12 AND 18, MEAN OF ..."),
        ("FN+4", "( ) OPEN OR CLOSE"),
        ("FN+5 6", "√, ANS"),
        ("FN+7 / TAB", "HISTORY"),
        ("FN+8", "TOOLS: UNITS, BASES, TIP"),
        ("DEL", "DELETE"),
        ("FN+Z C", "MOVE CURSOR"),
        ("FN+F X", "EARLIER LINES"),
    )

    def __init__(self, settings=None, brain=None):
        super().__init__()
        self.store = settings                   # flipkit.run.Settings, or None in previews
        self.brain = brain or Brain()
        saved = settings.load() if settings else {}
        self.history = []                       # [(expr, value or None, summary or None)], oldest first
        for item in saved.get("history", []):
            try:
                value = from_store(item[1]) if item[1] else None
                summary = item[2] if len(item) > 2 else None
                self.history.append((item[0], value, summary))
            except (ValueError, ZeroDivisionError, IndexError, TypeError):
                pass
        try:
            self.ans = from_store(saved.get("ans", "0"))
        except (ValueError, ZeroDivisionError):
            self.ans = Fraction(0)
        self.expr = ""
        self.cur = 0
        self.done = None                        # (value, exact, Answer or None) once worked out
        self.asking = None                      # the question SymPy is working on
        self.recall = None                      # index into history while browsing with up/down
        self.preview = None
        self.overlay.band = lambda: (0, WELL_H)  # banners over the well, history stays visible

    # ---- editing ----------------------------------------------------------

    def _changed(self):
        self.recall = None
        try:
            v, exact = evaluate(self.expr, self.ans)
            self.preview = None if v is None else (v, exact)
        except CalcError:
            self.preview = None

    def _set(self, expr, cur=None):
        self.expr = expr
        self.cur = len(expr) if cur is None else cur
        self.done = None
        self._changed()

    def insert(self, s):
        if self.asking:
            return
        if s.isalpha() or s == "=":
            self.brain.warm()                  # load SymPy while they type the question
        if self.done is not None:
            # After a result: an operator carries on from it, anything else starts afresh.
            carry = s[0] in OPERATORS and self.done[0] is not None
            self._set("ans" if carry else "")
            if s == " ":
                return
        self._set(self.expr[:self.cur] + s + self.expr[self.cur:], self.cur + len(s))

    def paren(self):
        """One key for both brackets: closes one if that makes sense, else opens."""
        before = self.expr[:self.cur].rstrip()
        if (self.done is None and missing_parens(before) > 0 and before
                and (before[-1].isalnum() or before[-1] in ").!%π")):
            self.insert(")")
        else:
            self.insert("(")

    def backspace(self):
        if self.done is not None:              # back to editing the sum
            self.done = None
            self._changed()
            return
        if self.cur > 0:
            self._set(self.expr[:self.cur - 1] + self.expr[self.cur:], self.cur - 1)

    def clear(self):
        self._set("")

    def move(self, d):
        if self.done is not None:
            self.done = None
        self.cur = max(0, min(len(self.expr), self.cur + d))

    def browse(self, d):
        """fn+F / fn+X: step through earlier sums, like a shell."""
        if not self.history:
            return
        i = len(self.history) if self.recall is None else self.recall
        i = max(0, min(len(self.history), i + d))
        expr = self.history[i][0] if i < len(self.history) else ""
        self._set(expr)
        self.recall = i

    def error(self, text):
        title, _, detail = str(text).partition(": ")
        self.alert(title + (": " + detail.upper() if detail else ""), RED, icons.WARN)

    def equals(self):
        text = self.expr.strip()
        if text.endswith("=") and text.count("=") == 1:
            text = text[:-1].strip()           # "2+3=" like a pocket calculator
        if not text or self.asking:
            return
        if self.done is not None:
            if self.done[2] is not None:
                self.push(AnswerScreen(self.done[2]))     # enter again: show the answer
            return
        try:
            v, exact = evaluate(text, self.ans)
        except CalcError as err:
            if wordy(text) and not str(err).startswith(FINAL_ERRORS):
                self.asking = text
                self.brain.ask(text, self.ans)
            else:
                self.error(err)
            return
        if v is None:
            return
        expr = text + ")" * missing_parens(text)
        self._finish(expr, v, exact, None)

    def _finish(self, expr, value, exact, answer):
        self.expr, self.cur = expr, len(expr)
        self.done = (value, exact, answer)
        if value is not None:
            self.ans = value
        summary = answer.summary() if answer else None
        if not self.history or self.history[-1][0] != expr:
            self.history.append((expr, value, summary))
            del self.history[:-HISTORY_MAX]
        self.save()

    def update(self, st):
        if not self.asking:
            return
        r = self.brain.poll()
        if r is None:
            return
        text, self.asking = self.asking, None
        kind, payload = r
        if kind == "err":
            self.error(payload)
            return
        self._finish(text, payload.value, False, payload)
        self.push(AnswerScreen(payload))

    def cancel(self):
        self.brain.cancel()
        self.asking = None
        self.toast("CANCELLED")

    def help_rows(self, screen=None):
        # 4-8 type digits here: the soft keys are on fn+4..8
        rows = super().help_rows(screen)
        if screen is None:                   # home types, so 4-8 are digits there
            rows = [("FN+4-8", "SOFT KEYS") if r == ("4-8", "SOFT KEYS") else r for r in rows]
        return rows

    def wants_text(self):
        """The home screen is a text box too (the kit only asks screens on the stack)."""
        return not self.stack or super().wants_text()

    def ambient(self, st, screen):
        return bool(self.asking)               # spinner at 8 fps while SymPy works

    def shutdown(self):
        super().shutdown()
        self.brain.close()

    def save(self):
        if self.store:
            try:
                self.store.save("history", [[x, to_store(v) if v is not None else None, s]
                                            for x, v, s in self.history])
                self.store.save("ans", to_store(self.ans))
            except OSError:
                pass

    def clear_history(self):
        self.history = []
        self.save()
        self.toast("HISTORY CLEARED")

    def open_history(self):
        if self.history:
            self.push(History())
        else:
            self.toast("NO SUMS YET")

    # ---- flipkit hooks ----------------------------------------------------

    def home_key(self, k):
        if self.asking:
            if k == "back":
                self.cancel()
            return
        if k.startswith("ch:"):
            self.insert(k[3:])
        elif k == "ok":
            self.equals()
        elif k == "del":
            self.backspace()
        elif k == "fdel":
            self.clear()
        elif k == "left":
            self.move(-1)
        elif k == "right":
            self.move(1)
        elif k == "up":
            self.browse(-1)
        elif k == "down":
            self.browse(1)
        elif k == "tab":
            self.open_history()
        elif k == "back" and (self.expr or self.done):
            self.clear()                       # ESC clears first; ESC ESC on empty quits
        else:
            super().home_key(k)

    def home_softkeys(self, st):
        return [("( )", None, lambda a: a.paren()),
                ("√", None, lambda a: a.insert("√")),
                ("ANS", None, lambda a: a.insert("ans")),
                ("", icons.CLOCK, lambda a: a.open_history()),
                ("", icons.GEAR, lambda a: a.open_tools())]

    def open_tools(self):
        from .tools import Tools
        self.push(Tools())

    def draw_home(self, c, st):
        c.sunken(0, 0, W, WELL_H)
        self._draw_expr(c)
        self._draw_result(c)
        self._draw_history(c)

    def _draw_expr(self, c):
        text = shown(self.expr)
        editing = self.done is None
        ghost = ")" * missing_parens(self.expr) if editing else ""
        if not editing:
            text += " ="
        whole = text + ghost
        lines = wrap_chars(whole, LINE_W)
        # show the line with the cursor (the last line after =) and the one above it
        at = max(i for i, (a, _) in enumerate(lines) if a <= self.cur) if editing else len(lines) - 1
        first = max(0, at - 1)
        for row, (a, b) in enumerate(lines[first:first + 2]):
            y = 4 + row * 10
            c.text(PAD, y, whole[a:min(b, len(text))], WHITE if editing else MID)
            if b > len(text):                          # brackets that will be closed for you
                gx = PAD + text_width(whole[a:len(text)].upper()) + (font.SPACING if len(text) > a else 0)
                c.text(gx, y, whole[max(a, len(text)):b], DIM)
            if editing and first + row == at:
                tw = text_width(whole[a:self.cur].upper())
                c.fill(PAD + tw if self.cur > a else PAD - 2, y - 1, 1, 9, ORANGE)
        if first > 0:
            c.text(W - PAD, 4, "~", DIM, align="right")   # more above

    def _draw_result(self, c):
        if self.asking:
            draw_spinner(c, W - PAD - 8, 33)
            c.text(W - PAD - 20, 30, "THINKING" if self.brain.ready or self.brain.inline else "LOADING ALGEBRA",
                   DIM, align="right")
            return
        if self.done is not None and self.done[2] is not None:
            self._draw_answer(c, self.done[2])
            return
        val = self.done[:2] if self.done else self.preview
        if val is None:
            if not self.expr:
                c.text(W - PAD - 1, 24, "0", DIM, scale=3, align="right")
            elif wordy(self.expr):
                c.text(W - PAD, 32, "ENTER TO ASK", DIM, align="right")
            return
        v, exact_calc = val
        mark_w = 8
        text, scale, exact_fmt = fit_number(v, LINE_W - mark_w)
        lit = self.done is not None
        y = 24 if scale == 3 else 28
        c.text(W - PAD - 1, y, text, ORANGE if lit else DIM, scale=scale, align="right")
        exact = exact_calc and exact_fmt
        c.text(PAD, 30, "=" if exact else "≈", MID if lit else DIM)

    def _draw_answer(self, c, answer):
        """A SymPy answer in the well: the first row as big as fits, +N for more."""
        text = answer.rows[0][0]
        more = len(answer.rows) - 1
        if text_width(text, 2) <= LINE_W:
            c.text(W - PAD - 1, 27, text, ORANGE, scale=2, align="right")
        else:
            lines = wrap_chars(text, LINE_W)[:2]
            for i, (a, b) in enumerate(lines):
                c.text(W - PAD, 26 + i * 9, text[a:b], ORANGE, align="right")
        if more:
            c.text(PAD, 38, "+%d MORE" % more, DIM)

    def _draw_history(self, c):
        items = self.history[:-1] if self.done is not None else self.history
        for row, (expr, v, summary) in enumerate(reversed(items[-2:])):
            y = WELL_H + 4 + row * 10
            value = summary if summary else format_number(v, 12)[0]
            value = fit(value, 70)
            vw = text_width(value)
            c.text(W - 2, y, value, MID, align="right")
            c.text(2, y, fit(shown(expr), W - 2 - vw - 10) + " =", DIM)


class History(ListScreen):
    """Earlier sums, newest first. OK puts one back to edit."""

    TITLE = "HISTORY"
    HELP = (("F X", "MOVE"), ("ENTER", "EDIT IT AGAIN"), ("8", "CLEAR ALL"), ("TAB", "CLOSE"))

    def items(self, app, st):
        out = []
        for i in range(len(app.history) - 1, -1, -1):
            expr, v, summary = app.history[i]
            value = fit(summary, 60) if summary else format_number(v, 10)[0]
            label = fit(shown(expr), W - 6 - 17 - text_width(value) - 8)
            out.append((None, label, value, (lambda a, i=i: self.use(a, i))))
        return out

    def use(self, app, i):
        app.pop()
        app._set(app.history[i][0])

    def softkeys(self, app, st):
        n = len(app.history)
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("EDIT", None, "ok"),
                ("", icons.ARROW_DOWN, "down"),
                ("CLR", None, lambda a: a.push(Confirm("CLEAR HISTORY?", "ALL %d SUMS" % n,
                                                       lambda a: a.clear_history())))]

    def key(self, app, k):
        if k == "tab":
            app.pop()
        elif k in ("up", "down", "ok", "back"):
            super().key(app, k)


class AnswerScreen:
    """A SymPy answer in full: how the question was read, then each result
    (with its decimal value under it when it isn't a plain number).
    fn+F/X scroll; typing starts the next question."""

    modal = False
    wants_text = True                  # typing starts the next question
    TITLE = "ANSWER"
    HELP = (("FN+F X", "SCROLL"), ("ENTER", "BACK"), ("TYPING", "NEXT QUESTION"), ("TAB", "HISTORY"))

    def __init__(self, answer):
        self.answer = answer
        self.scroll = 0

    def busy(self):
        return False

    def _lines(self):
        """[(text, color, scale, align)] for the body."""
        rows = self.answer.rows
        if len(rows) == 1 and text_width(rows[0][0], 2) <= W - 4:
            out = [(rows[0][0], ORANGE, 2, "center")]
            if rows[0][1]:
                out.append((rows[0][1], MID, 1, "center"))
            return out
        out = []
        for text, approx in rows:
            for a, b in wrap_chars(text, W - 6):
                out.append((text[a:b], WHITE, 1, "left"))
            if approx:
                out.append((approx, MID, 1, "right"))
        return out

    def _title(self):
        t = self.answer.title
        return [t[a:b] for a, b in wrap_chars(t, W - 6)][:2]

    def draw(self, app, c, st):
        title = self._title()
        y = 2
        for line in title:
            c.text(3, y, line, MID)
            y += 9
        c.hline(0, y, W, DIM)
        top = y + 3
        lines = self._lines()
        heights = [16 if sc == 2 else 9 for _, _, sc, _ in lines]
        room = AH() - top - 1
        fits = 0
        total = 0
        for h in heights[self.scroll:]:
            if total + h > room:
                break
            total += h
            fits += 1
        self.page = max(1, fits)
        if len(lines) == 1 or (lines and lines[0][2] == 2):
            top = top + max(0, (room - total) // 2)          # a single answer sits in the middle
        y = top
        for text, color, sc, align in lines[self.scroll:self.scroll + fits]:
            x = {"left": 3, "right": W - 3, "center": W // 2}[align]
            c.text(x, y, text, color, scale=sc, align=align)
            y += 16 if sc == 2 else 9
        if self.scroll > 0:
            c.text(W - 2, top - 2, "^", DIM, align="right")
        if self.scroll + fits < len(lines):
            c.text(W - 2, AH() - 8, "…", DIM, align="right")
        self.max_scroll = max(0, len(lines) - fits)

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), None,
                ("", icons.ARROW_DOWN, "down"), ("", icons.CLOCK, "tab")]

    def key(self, app, k):
        if k in ("back", "ok"):
            app.pop()
        elif k == "up":
            self.scroll = max(0, self.scroll - 1)
        elif k == "down":
            self.scroll = min(getattr(self, "max_scroll", 0), self.scroll + 1)
        elif k == "tab":
            app.pop()
            app.open_history()
        elif k.startswith("ch:") or k == "del":
            app.pop()                      # start the next question straight away
            app.key(k)
