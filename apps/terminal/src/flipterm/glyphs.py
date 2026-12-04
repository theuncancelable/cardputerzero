"""Cell fonts for the terminal, drawn at the panel's native resolution.

SMALL: 3x5 glyphs (lowercase 3x4 with a one-row descender) in a 4x6 cell:
80 columns x 24 rows. LARGE: the kit's own 5x7 font (lowercase with
descenders) in a 6x8 cell: 53 x 18. Line-drawing and block characters are
drawn to fill the cell, so boxes join up.
"""

import os
import unicodedata

from PIL import Image

from flipkit import font as kitfont

SMALL_GLYPHS = {
    " ": ["...", "...", "...", "...", "..."],
    "!": [".#.", ".#.", ".#.", "...", ".#."],
    '"': ["#.#", "#.#", "...", "...", "..."],
    "#": ["#.#", "###", "#.#", "###", "#.#"],
    "$": [".##", "##.", ".#.", ".##", "##."],
    "%": ["#.#", "..#", ".#.", "#..", "#.#"],
    "&": ["##.", "##.", "###", "#.#", ".##"],
    "'": [".#.", ".#.", "...", "...", "..."],
    "(": ["..#", ".#.", ".#.", ".#.", "..#"],
    ")": ["#..", ".#.", ".#.", ".#.", "#.."],
    "*": ["...", "#.#", ".#.", "#.#", "..."],
    "+": ["...", ".#.", "###", ".#.", "..."],
    ",": ["...", "...", "...", ".#.", "#.."],
    "-": ["...", "...", "###", "...", "..."],
    ".": ["...", "...", "...", "...", ".#."],
    "/": ["..#", "..#", ".#.", "#..", "#.."],
    "0": [".##", "#.#", "#.#", "#.#", "##."],
    "1": [".#.", "##.", ".#.", ".#.", "###"],
    "2": ["##.", "..#", ".#.", "#..", "###"],
    "3": ["##.", "..#", ".#.", "..#", "##."],
    "4": ["#.#", "#.#", "###", "..#", "..#"],
    "5": ["###", "#..", "##.", "..#", "##."],
    "6": [".##", "#..", "###", "#.#", "###"],
    "7": ["###", "..#", ".#.", "#..", "#.."],
    "8": ["###", "#.#", "###", "#.#", "###"],
    "9": ["###", "#.#", "###", "..#", "##."],
    ":": ["...", ".#.", "...", ".#.", "..."],
    ";": ["...", ".#.", "...", ".#.", "#.."],
    "<": ["..#", ".#.", "#..", ".#.", "..#"],
    "=": ["...", "###", "...", "###", "..."],
    ">": ["#..", ".#.", "..#", ".#.", "#.."],
    "?": ["##.", "..#", ".#.", "...", ".#."],
    "@": ["###", "#.#", "#.#", "#..", "###"],
    "A": [".#.", "#.#", "###", "#.#", "#.#"],
    "B": ["##.", "#.#", "##.", "#.#", "##."],
    "C": [".##", "#..", "#..", "#..", ".##"],
    "D": ["##.", "#.#", "#.#", "#.#", "##."],
    "E": ["###", "#..", "###", "#..", "###"],
    "F": ["###", "#..", "###", "#..", "#.."],
    "G": [".##", "#..", "#.#", "#.#", ".##"],
    "H": ["#.#", "#.#", "###", "#.#", "#.#"],
    "I": ["###", ".#.", ".#.", ".#.", "###"],
    "J": ["..#", "..#", "..#", "#.#", ".#."],
    "K": ["#.#", "#.#", "##.", "#.#", "#.#"],
    "L": ["#..", "#..", "#..", "#..", "###"],
    "M": ["#.#", "###", "###", "#.#", "#.#"],
    "N": ["##.", "#.#", "#.#", "#.#", "#.#"],
    "O": [".#.", "#.#", "#.#", "#.#", ".#."],
    "P": ["##.", "#.#", "##.", "#..", "#.."],
    "Q": [".#.", "#.#", "#.#", "###", ".##"],
    "R": ["##.", "#.#", "##.", "#.#", "#.#"],
    "S": [".##", "#..", ".#.", "..#", "##."],
    "T": ["###", ".#.", ".#.", ".#.", ".#."],
    "U": ["#.#", "#.#", "#.#", "#.#", "###"],
    "V": ["#.#", "#.#", "#.#", ".#.", ".#."],
    "W": ["#.#", "#.#", "###", "###", "#.#"],
    "X": ["#.#", "#.#", ".#.", "#.#", "#.#"],
    "Y": ["#.#", "#.#", ".#.", ".#.", ".#."],
    "Z": ["###", "..#", ".#.", "#..", "###"],
    "[": ["##.", "#..", "#..", "#..", "##."],
    "\\": ["#..", "#..", ".#.", "..#", "..#"],
    "]": [".##", "..#", "..#", "..#", ".##"],
    "^": [".#.", "#.#", "...", "...", "..."],
    "_": ["...", "...", "...", "...", "###"],
    "`": ["#..", ".#.", "...", "...", "..."],
    "a": ["...", "##.", ".##", "#.#", "###"],
    "b": ["#..", "##.", "#.#", "#.#", "##."],
    "c": ["...", ".##", "#..", "#..", ".##"],
    "d": ["..#", ".##", "#.#", "#.#", ".##"],
    "e": ["...", ".##", "#.#", "##.", ".##"],
    "f": ["..#", ".#.", "###", ".#.", ".#."],
    "g": ["...", ".##", "#.#", ".##", "..#", "##."],
    "h": ["#..", "##.", "#.#", "#.#", "#.#"],
    "i": [".#.", "...", "##.", ".#.", "###"],
    "j": ["..#", "...", "..#", "..#", "#.#", ".#."],
    "k": ["#..", "#.#", "##.", "##.", "#.#"],
    "l": ["##.", ".#.", ".#.", ".#.", "###"],
    "m": ["...", "###", "###", "#.#", "#.#"],
    "n": ["...", "##.", "#.#", "#.#", "#.#"],
    "o": ["...", ".#.", "#.#", "#.#", ".#."],
    "p": ["...", "##.", "#.#", "#.#", "##.", "#.."],
    "q": ["...", ".##", "#.#", "#.#", ".##", "..#"],
    "r": ["...", ".##", "#..", "#..", "#.."],
    "s": ["...", ".##", "##.", "..#", "##."],
    "t": [".#.", "###", ".#.", ".#.", "..#"],
    "u": ["...", "#.#", "#.#", "#.#", ".##"],
    "v": ["...", "#.#", "#.#", "#.#", ".#."],
    "w": ["...", "#.#", "#.#", "###", "###"],
    "x": ["...", "#.#", ".#.", ".#.", "#.#"],
    "y": ["...", "#.#", "#.#", ".##", "..#", "##."],
    "z": ["...", "###", ".##", "##.", "###"],
    "{": [".##", ".#.", "##.", ".#.", ".##"],
    "|": [".#.", ".#.", ".#.", ".#.", ".#."],
    "}": ["##.", ".#.", ".##", ".#.", "##."],
    "~": ["...", ".##", "##.", "...", "..."],
    "°": [".#.", "#.#", ".#.", "...", "..."],
    "·": ["...", "...", ".#.", "...", "..."],
    "…": ["...", "...", "...", "...", "#.#"],
    "←": ["...", ".#.", "###", ".#.", "..."],
}


class CellFont:
    def __init__(self, name, cw, ch, glyph_fn):
        self.name, self.cw, self.ch = name, cw, ch
        self._glyph = glyph_fn
        self._cache = {}

    def mask(self, c):
        """A mode-"1" cell-sized mask for character c (None: draws nothing)."""
        m = self._cache.get(c)
        if m is None and c not in self._cache:
            m = self._cache[c] = self._make(c)
        return m

    def _make(self, c):
        if not c or c == " ":
            return None
        drawn = _special(c, self.cw, self.ch)
        if drawn is not None:
            return drawn
        rows = self._glyph(c)
        if rows is None:
            base = unicodedata.normalize("NFKD", c)[:1]
            rows = self._glyph(base) if base and base != c else None
        if rows is None:
            rows = self._glyph("?")
        img = Image.new("1", (self.cw, self.ch), 0)
        px = img.load()
        gw = max(len(r) for r in rows)
        ox = max(0, (self.cw - 1 - gw) // 2) if gw < self.cw - 1 else 0
        for y, row in enumerate(rows[:self.ch]):
            for x, v in enumerate(row):
                if v == "#" and ox + x < self.cw:
                    px[ox + x, y] = 1
        return img


def _small(c):
    return SMALL_GLYPHS.get(c)


def _large(c):
    if c in kitfont.LOWER:
        return kitfont.LOWER[c]
    if c in kitfont.GLYPHS:
        return kitfont.GLYPHS[c]
    if c.upper() in kitfont.GLYPHS and c.isalpha() and c.isascii():
        return kitfont.GLYPHS[c.upper()]
    return None


TTF_PATHS = (os.environ.get("FLIPTERM_FONT", ""),
             "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")


class TTFFont:
    """DejaVu Sans Mono drawn 1-bit (no smoothing), in a fixed cell. Much easier
    to read on the 1.9" panel than the pixel fonts; box drawing stays drawn by hand."""

    def __init__(self, size, cw, ch, fallback):
        self.name = "%dPX" % size
        self.cw, self.ch = cw, ch
        self.fallback = fallback
        self.font = None
        for path in TTF_PATHS:
            if path and os.path.exists(path):
                from PIL import ImageFont
                self.font = ImageFont.truetype(path, size)
                break
        if self.font is not None:
            asc, desc = self.font.getmetrics()
            self.top = max(0, asc + desc - ch)      # trim unused rows above capitals
        self._cache = {}

    def mask(self, c):
        if c in self._cache:
            return self._cache[c]
        if not c or c == " ":
            m = None
        elif self.font is None:
            m = self.fallback.mask(c)
        else:
            m = _special(c, self.cw, self.ch)
            if m is None:
                from PIL import ImageDraw
                m = Image.new("1", (self.cw, self.ch), 0)
                d = ImageDraw.Draw(m)
                d.fontmode = "1"
                d.text((0, -self.top), c, font=self.font, fill=1)
        self._cache[c] = m
        return m


SMALL = CellFont("4X6", 4, 6, _small)
LARGE = CellFont("6X8", 6, 8, _large)       # only if the TTF is missing
# The sizes FONT cycles through, all DejaVu Sans Mono (the first is the default):
# 45x11, 40x10, 53x12. The pixel fonts were too small and blocky to read.
FONTS = (TTFFont(11, 7, 13, LARGE), TTFFont(12, 8, 14, LARGE), TTFFont(10, 6, 12, LARGE))


# ---- line drawing and blocks ----------------------------------------------------
# For each box-drawing character: which arms (up, down, left, right) it has.
_ARMS = {}


def _arms(chars, arms):
    for c in chars:
        _ARMS[c] = arms


_arms("─━═╌╍┄┅┈┉", "lr")
_arms("│┃║╎╏┆┇┊┋", "ud")
_arms("┌┍┎┏╒╓╔╭", "dr")
_arms("┐┑┒┓╕╖╗╮", "dl")
_arms("└┕┖┗╘╙╚╰", "ur")
_arms("┘┙┚┛╛╜╝╯", "ul")
_arms("├┝┞┟┠┡┢┣╞╟╠", "udr")
_arms("┤┥┦┧┨┩┪┫╡╢╣", "udl")
_arms("┬┭┮┯┰┱┲┳╤╥╦", "dlr")
_arms("┴┵┶┷┸┹┺┻╧╨╩", "ulr")
_arms("┼┽┾┿╀╁╂╃╄╅╆╇╈╉╊╋╪╫╬", "udlr")
_arms("╴╸", "l")
_arms("╶╺", "r")
_arms("╵╹", "u")
_arms("╷╻", "d")


def _special(c, cw, ch):
    """Box-drawing and block characters, filling the cell; None for anything else."""
    o = ord(c)
    if not (0x2500 <= o <= 0x259F or c in "■▪"):
        return None
    img = Image.new("1", (cw, ch), 0)
    px = img.load()
    mx, my = (cw - 1) // 2, (ch - 1) // 2

    def fill(x0, y0, x1, y1, pattern=None):
        for y in range(max(0, y0), min(ch, y1)):
            for x in range(max(0, x0), min(cw, x1)):
                if pattern is None or pattern(x, y):
                    px[x, y] = 1

    arms = _ARMS.get(c)
    if arms is not None:
        if "u" in arms:
            fill(mx, 0, mx + 1, my + 1)
        if "d" in arms:
            fill(mx, my, mx + 1, ch)
        if "l" in arms:
            fill(0, my, mx + 1, my + 1)
        if "r" in arms:
            fill(mx, my, cw, my + 1)
        return img
    if c == "█":
        fill(0, 0, cw, ch)
    elif c == "▀":
        fill(0, 0, cw, ch // 2)
    elif c == "▄":
        fill(0, ch // 2, cw, ch)
    elif c == "▌":
        fill(0, 0, cw // 2, ch)
    elif c == "▐":
        fill(cw // 2, 0, cw, ch)
    elif "▁" <= c <= "▇":                       # lower eighths
        n = o - 0x2580
        fill(0, ch - max(1, round(ch * n / 8)), cw, ch)
    elif "▉" <= c <= "▏":                       # left eighths
        n = 8 - (o - 0x2588)
        fill(0, 0, max(1, round(cw * n / 8)), ch)
    elif c == "░":
        fill(0, 0, cw, ch, lambda x, y: x % 2 == 0 and y % 2 == 0)
    elif c == "▒":
        fill(0, 0, cw, ch, lambda x, y: (x + y) % 2 == 0)
    elif c == "▓":
        fill(0, 0, cw, ch, lambda x, y: not (x % 2 == 1 and y % 2 == 1))
    elif c in "■▪":
        fill(0, 1, cw - 1, ch - 1)
    else:
        return None
    return img
