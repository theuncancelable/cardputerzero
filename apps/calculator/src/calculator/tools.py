"""The calculator's extras: a unit converter, number bases, and tip & split.

Each is a small form: rows of keys, the selected one pressed in. Up/down
pick a row, left/right turn a picker row, typing edits the number in a
typed row (sums work: "12+3"). USE puts the result into the calculator.
"""

from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from flipkit import icons
from flipkit.gfx import BLACK, DIM, MID, ORANGE, W, text_width
from flipkit.ui import AH, ListScreen, fit

from .calc import CalcError, evaluate, format_number, to_store
from .units import KINDS, convert, lookup, shown

ROW_H = 12
GAP = 2


def number_text(q, max_w, scale=1):
    """q in as many digits as fit max_w pixels."""
    for n in range(20, 6, -1):
        text, exact = format_number(q, n)
        if text_width(text, scale) <= max_w:
            return text if exact else "≈" + text if text_width("≈" + text, scale) <= max_w else text
    return format_number(q, 7)[0]


def value_of(text):
    """A typed number (a sum is fine), or None."""
    try:
        v, _ = evaluate(text) if text.strip() else (None, True)
        return v
    except CalcError:
        return None


class Form:
    """Rows of (label, value text, kind): kind "type" (typed), "pick" (left/right) or "show"."""

    modal = False
    wants_text = True

    def __init__(self):
        self.sel = 0

    def busy(self):
        return False

    def rows(self, app):
        return []

    def draw_rows(self, c, rows, top=0):
        y = top
        for i, (label, value, kind) in enumerate(rows):
            down = i == self.sel and kind != "show"
            o = c.key(0, y, W - 1, ROW_H, down, d=1)
            fg = BLACK if down else ORANGE
            with c.region(0, y, W - 1, ROW_H, "row"):
                c.text(3 + o, y + 2 + o, label, fg if kind != "show" else MID)
                lw = text_width(label) + 8
                room = W - 6 - lw
                if kind == "pick":
                    c.text(W - 4 + o, y + 2 + o, "<" + fit(value, room - 12) + ">", fg, align="right")
                else:
                    text = value if text_width(value) <= room else "~" + value[-(room // 6 - 1):]
                    c.text(W - 4 + o, y + 2 + o, text, fg if kind != "show" else MID, align="right")
                    if kind == "type" and down:
                        c.fill(W - 3 + o, y + 1 + o, 1, 9, BLACK)      # the cursor at the end
            y += ROW_H + GAP
        return y

    def typed_row(self):
        return None

    def key(self, app, k):
        rows = self.rows(app)
        if k == "back":
            app.pop()
        elif k == "up":
            self.sel = (self.sel - 1) % len(rows)
            while rows[self.sel][2] == "show":
                self.sel = (self.sel - 1) % len(rows)
        elif k == "down":
            self.sel = (self.sel + 1) % len(rows)
            while rows[self.sel][2] == "show":
                self.sel = (self.sel + 1) % len(rows)
        elif k in ("left", "right"):
            self.turn(app, -1 if k == "left" else 1)
        elif k.startswith("ch:"):
            self.type(app, k[3:])
        elif k == "del":
            self.type(app, None)
        elif k == "fdel":
            self.type(app, "")
        elif k == "ok":
            self.use(app)

    def turn(self, app, d):
        pass

    def type(self, app, ch):
        """ch: a character, None for delete, "" for clear."""

    def use(self, app):
        pass


def _edit(text, ch, allowed="0123456789.+-*/()^%x "):
    if ch is None:
        return text[:-1]
    if ch == "":
        return ""
    ch = ch.lower()
    if ch in allowed and len(text) < 40:
        return text + ch
    return text


class UnitScreen(Form):
    TITLE = "UNIT CONVERTER"
    HELP = (("TYPE", "AMOUNT (SUMS OK)"), ("FN+F X", "PICK A ROW"), ("FN+Z C", "CHANGE IT"),
            ("FN+6", "SWAP"), ("ENTER", "USE IN CALCULATOR"), ("DEL", "DELETE"))

    def __init__(self, kind=0, amount="1"):
        super().__init__()
        self.kind = kind
        self.amount = amount
        self.src, self.dst = self._defaults()
        self.sel = 1

    def _defaults(self):
        units = KINDS[self.kind][1]
        pairs = {"LENGTH": ("mi", "km"), "MASS": ("lb", "kg"), "TEMP": ("f", "c"), "VOLUME": ("cup", "ml"),
                 "SPEED": ("mph", "km/h"), "DATA": ("gb", "mb"), "TIME": ("h", "min"), "AREA": ("acre", "m2"),
                 "ENERGY": ("kcal", "kj"), "PRESSURE": ("psi", "bar")}
        a, b = pairs.get(KINDS[self.kind][0], (units[0], units[1]))
        return units.index(a), units.index(b)

    def result(self):
        v = value_of(self.amount)
        if v is None:
            return None, None
        units = KINDS[self.kind][1]
        return v, convert(v, lookup(units[self.src]), lookup(units[self.dst]))

    def rows(self, app):
        units = KINDS[self.kind][1]
        v, r = self.result()
        out_text = "?" if r is None else number_text(r, 70)
        return [("KIND", KINDS[self.kind][0], "pick"),
                ("FROM " + shown(units[self.src]), self.amount or "0", "type"),
                ("TO", shown(units[self.dst]), "pick"),
                ("=", out_text, "show")]

    def draw(self, app, c, st):
        y = self.draw_rows(c, self.rows(app)[:3])
        units = KINDS[self.kind][1]
        v, r = self.result()
        if r is None:
            c.text(W // 2, y + 6, "TYPE AN AMOUNT", DIM, align="center")
            return
        unit = shown(units[self.dst])
        room = W - 6 - text_width(" " + unit, 2)
        text = number_text(r, room, 2)
        scale = 2
        if text_width(text + " " + unit, 2) > W - 4:
            scale, text = 1, number_text(r, W - 10 - text_width(" " + unit))
        c.text(W // 2, y + 2, text + " " + unit, ORANGE, scale=scale, align="center")
        one = convert(Fraction(1), lookup(units[self.src]), lookup(units[self.dst]))
        if KINDS[self.kind][0] != "TEMP":
            line = "1 %s = %s %s" % (shown(units[self.src]), number_text(one, 80), unit)
            c.text(W // 2, AH() - 9, fit(line, W - 4), DIM, align="center")

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("KIND", None, lambda a: self._kind(1)),
                ("SWAP", None, lambda a: self.swap()), ("USE", None, lambda a: self.use(a)), None]

    def _kind(self, d):
        self.kind = (self.kind + d) % len(KINDS)
        self.src, self.dst = self._defaults()

    def swap(self):
        self.src, self.dst = self.dst, self.src

    def turn(self, app, d):
        n = len(KINDS[self.kind][1])
        if self.sel == 0:
            self._kind(d)
        elif self.sel == 1:
            self.src = (self.src + d) % n
        elif self.sel == 2:
            self.dst = (self.dst + d) % n

    def type(self, app, ch):
        self.amount = _edit(self.amount, ch)

    def use(self, app):
        _, r = self.result()
        if r is not None:
            use_value(app, r)


class BaseScreen(Form):
    TITLE = "NUMBER BASES"
    HELP = (("FN+F X", "PICK THE BASE YOU TYPE IN"), ("TYPE", "THE NUMBER"), ("DEL", "DELETE"),
            ("ENTER", "USE IN CALCULATOR"))
    BASES = (("DEC", 10, "0123456789"), ("HEX", 16, "0123456789abcdef"), ("BIN", 2, "01"),
             ("OCT", 8, "01234567"))

    def __init__(self, n=255):
        super().__init__()
        self.n = n
        self.text = str(n)

    def rows(self, app):
        out = []
        for i, (name, base, _) in enumerate(self.BASES):
            out.append((name, self.text.upper() if i == self.sel else self._as(base), "type"))
        return out

    def _as(self, base):
        if self.n is None:
            return "?"
        n, sign = abs(self.n), "-" if self.n < 0 else ""
        if base == 10:
            return sign + str(n)
        digits = {16: "%X" % n, 8: "%o" % n, 2: bin(n)[2:]}[base]
        if base == 2:                                   # groups of four: 1111 1111
            digits = " ".join(digits[max(0, i - 4):i] for i in range(len(digits), 0, -4)[::-1])
        return sign + digits

    def draw(self, app, c, st):
        self.draw_rows(c, self.rows(app))

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("AC", None, lambda a: self.type(a, "")),
                ("", icons.ARROW_DOWN, "down"), ("USE", None, lambda a: self.use(a))]

    def key(self, app, k):
        if k in ("up", "down"):
            super().key(app, k)
            base = self.BASES[self.sel][1]
            self.text = "" if self.n is None else self._as(base).replace(" ", "").lower()
            return
        super().key(app, k)

    def type(self, app, ch):
        name, base, digits = self.BASES[self.sel]
        self.text = _edit(self.text, ch, digits + ("-" if not self.text else ""))
        t = self.text
        try:
            self.n = int(t, base) if t not in ("", "-") else None
        except ValueError:
            self.n = None

    def use(self, app):
        if self.n is not None:
            use_value(app, Fraction(self.n))


class TipScreen(Form):
    TITLE = "TIP & SPLIT"
    HELP = (("FN+F X", "PICK BILL, TIP OR PEOPLE"), ("TYPE", "THE NUMBER"), ("FN+5 6 7", "15% 18% 20%"),
            ("ENTER", "USE EACH IN CALCULATOR"))

    def __init__(self, bill="", tip="15", people="1"):
        super().__init__()
        self.f = [bill, tip, people]

    def numbers(self):
        bill, tip, people = (value_of(t) for t in self.f)
        if bill is None or tip is None or not people or people <= 0:
            return None
        t = bill * tip / 100
        total = bill + t
        return t, total, total / people

    def rows(self, app):
        return [("BILL", self.f[0] or "0", "type"), ("TIP %", self.f[1] or "0", "type"),
                ("PEOPLE", self.f[2] or "0", "type")]

    def draw(self, app, c, st):
        y = self.draw_rows(c, self.rows(app)) + 1
        r = self.numbers()
        if r is None:
            c.text(W // 2, y + 6, "TYPE THE BILL", DIM, align="center")
            return
        tip, total, each = (money(x) for x in r)
        c.text(3, y, "TIP " + tip, MID)
        c.text(W - 3, y, "TOTAL " + total, MID, align="right")
        label = "EACH " if value_of(self.f[2]) != 1 else "PAY "
        c.text(W // 2, y + 10, fit(label + each, W - 4, 2), ORANGE, scale=2, align="center")

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("15%", None, lambda a: self._tip("15")),
                ("18%", None, lambda a: self._tip("18")), ("20%", None, lambda a: self._tip("20")),
                ("USE", None, lambda a: self.use(a))]

    def _tip(self, t):
        self.f[1] = t

    def type(self, app, ch):
        self.f[self.sel] = _edit(self.f[self.sel], ch)

    def use(self, app):
        r = self.numbers()
        if r:
            use_value(app, Fraction(money(r[2])))


def money(q):
    """Two places, halves rounded up (as a till does)."""
    d = Decimal(q.numerator) / Decimal(q.denominator)
    return str(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def use_value(app, v):
    """Back to the calculator with v as the line (and as ANS)."""
    app.pop_all()
    text = format_number(v, 30)[0]
    exact = format_number(v, 30)[1]
    app.ans = v
    app._set(text if exact else "ans")
    app.save()


class Tools(ListScreen):
    TITLE = "TOOLS"
    HELP = (("F X", "MOVE"), ("ENTER", "OPEN"))

    def items(self, app, st):
        return [(icons.SLIDERS, "UNIT CONVERTER", "", lambda a: a.push(UnitScreen())),
                (icons.INFO, "NUMBER BASES", "", lambda a: a.push(BaseScreen())),
                (icons.BELL, "TIP & SPLIT", "", lambda a: a.push(TipScreen()))]


__all__ = ["Tools", "UnitScreen", "BaseScreen", "TipScreen", "money", "to_store"]
