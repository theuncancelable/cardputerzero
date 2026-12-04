"""Reading text at the panel's native resolution: DejaVu Sans drawn 1-bit.

The kit's 5x7 font at 2x fits ~25 letters a line: fine for menus, too few to
read an article. Here text is drawn straight at 320x170 (as the Terminal
does), ~55 letters by ~10 lines, and laid on top of the kit's pixel art
through the canvas's photo layer.
"""

import os
import re

from PIL import Image, ImageDraw, ImageFont

from flipkit.gfx import BLACK, DIM, MID, ORANGE, SCALE, WHITE, W

FONT_DIRS = (os.environ.get("FLIPWIKI_FONTS", ""), "/usr/share/fonts/truetype/dejavu")
SIZES = (11, 12, 10, 14)            # text sizes the size key steps through (first: default)
LINK = (255, 150, 60)
SEL_BG = ORANGE
COLORS = {"n": WHITE, "b": WHITE, "l": LINK, "m": MID, "h": ORANGE}

_fonts = {}


def _font_file(bold):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for d in FONT_DIRS:
        if d and os.path.exists(os.path.join(d, name)):
            return os.path.join(d, name)
    return None


def font(size, bold=False):
    key = (size, bold)
    if key not in _fonts:
        path = _font_file(bold)
        _fonts[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default()
    return _fonts[key]


class Fonts:
    """The fonts for one text size."""

    def __init__(self, size):
        self.size = size
        self.n = font(size)
        self.b = font(size, True)
        self.h2 = font(size + 3, True)
        self.h3 = font(size + 1, True)
        asc, desc = self.n.getmetrics()
        self.asc = asc
        self.lh = asc + desc + 1                # line height
        self._w = {}

    def get(self, style, level=0):
        if style == "h":
            return self.h2 if level <= 2 else self.h3 if level == 3 else self.b
        return self.b if style == "b" else self.n

    def width(self, text, style="n", level=0):
        key = (text, style, level)
        w = self._w.get(key)
        if w is None:
            if len(self._w) > 20000:
                self._w.clear()
            w = self._w[key] = self.get(style, level).getlength(text)
        return w


def draw_text(img, x, y, text, color, f):
    """1-bit text (no smoothing) at x, top y."""
    d = ImageDraw.Draw(img)
    d.fontmode = "1"
    d.text((x, y), text, font=f, fill=color)


def fit(text, max_w, f):
    if f.getlength(text) <= max_w:
        return text
    while text and f.getlength(text + "…") > max_w:
        text = text[:-1]
    return text + "…"


_TOKEN = re.compile(r"\S+\s*|\s+")


class Line:
    __slots__ = ("y", "h", "runs", "block", "kind", "level", "base", "pad", "rule")

    def __init__(self, y, h, runs, block, kind, level, base, pad=0, rule=False):
        self.y, self.h, self.runs, self.block = y, h, runs, block
        self.kind, self.level, self.base = kind, level, base
        self.pad, self.rule = pad, rule          # text drawn pad px down; a rule along the bottom


IB_KINDS = ("ibh", "fact", "ibv")              # the infobox: drawn with a bar down its left
IB_X = 7                                      # its text starts here


def _tokens(runs, style=None):
    return [(t, style or st, link) for text, st, link in runs for t in _TOKEN.findall(text)]


def _wrap(toks, x0, right, fonts, hang=None, level=0):
    """Tokens -> rows of (x, text, style, link) between x0 and right."""
    hang = x0 if hang is None else hang
    x, cur, rows = x0, [], []
    for t, st, link in toks:
        w = fonts.width(t.rstrip(), st, level)
        if cur and x + w > right:
            rows.append(cur)
            cur, x = [], hang
            if not t.strip() or (st == "m" and t.strip() == "·"):
                continue                # no space or list dot at the start of a line
        if w > right - hang:                            # one very long word: break it
            piece = ""
            for ch in t:
                if x + fonts.width(piece + ch, st, level) > right and piece:
                    cur.append((x, piece, st, link))
                    rows.append(cur)
                    cur, x, piece = [], hang, ""
                piece += ch
            t = piece
        cur.append((x, t, st, link))
        x += fonts.width(t, st, level)
    if cur:
        rows.append(cur)
    out = []
    for r in rows:
        merged = []
        for x, t, st, link in r:
            if merged and merged[-1][2] == st and merged[-1][3] == link:
                px, pt, _, _ = merged[-1]
                merged[-1] = (px, pt + t, st, link)
            else:
                merged.append((x, t, st, link))
        out.append([(int(x), t.rstrip() if i == len(merged) - 1 else t, st, link)
                    for i, (x, t, st, link) in enumerate(merged)])
    return out


def _wrap_infobox(block, bi, fonts, width, y):
    """Key facts: headers, and fields as label | value columns, all inside a bar."""
    kind, runs, extra = block
    lines = []
    if kind == "ibend":
        return lines, y + fonts.lh // 2
    if kind == "ibh":
        title = extra == 1
        level = 3 if title else 4
        f = fonts.get("h", level)
        asc, desc = f.getmetrics()
        pad = 2 if title else 4
        rows = _wrap(_tokens(runs, "h"), IB_X, width, fonts, level=level)
        for i, r in enumerate(rows):
            top = pad if i == 0 else 0
            last = i == len(rows) - 1
            h = asc + desc + 1 + top + (3 if last else 0)
            lines.append(Line(y, h, r, bi, kind, level, asc, pad=top, rule=last and not title))
            y += h
        return lines, y
    if kind == "ibv":
        style = "m" if extra == "m" else None
        rows = _wrap(_tokens(runs, style), IB_X, width, fonts)
    else:                                           # a field
        label, sub = extra
        col = max(64, int(width * 0.32))
        lx = IB_X + (6 if sub else 0)
        lrows = _wrap(_tokens([(label, "m", -1)]), lx, IB_X + col - 6, fonts)
        vrows = _wrap(_tokens(runs), IB_X + col, width, fonts)
        rows = [(lrows[i] if i < len(lrows) else []) + (vrows[i] if i < len(vrows) else [])
                for i in range(max(len(lrows), len(vrows)))]
    for i, r in enumerate(rows):
        h = fonts.lh + (2 if i == len(rows) - 1 else 0)
        lines.append(Line(y, h, r, bi, kind, 0, fonts.asc))
        y += h
    return lines, y


def wrap_block(block, bi, fonts, width, y):
    """A text block -> Lines starting at y. Returns (lines, next y)."""
    kind, runs, extra = block
    if kind in IB_KINDS or kind == "ibend":
        return _wrap_infobox(block, bi, fonts, width, y)
    lines = []
    if kind == "h":
        level = extra
        f = fonts.get("h", level)
        asc, desc = f.getmetrics()
        y += fonts.lh // 2 if bi else 0               # room above a heading
        text = runs[0][0]
        words = _TOKEN.findall(text)
        cur, x = "", 0
        rows = []
        for wd in words:
            w = f.getlength(wd.rstrip())
            if cur and x + w > width:
                rows.append(cur.rstrip())
                cur, x = "", 0
            cur += wd
            x += f.getlength(wd)
        rows.append(cur.rstrip())
        h = asc + desc + 1
        for r in rows:
            lines.append(Line(y, h, [(0, r, "h", -1)], bi, "h", level, asc))
            y += h
        if level <= 2:
            y += 3                                     # room for the rule under it
        return lines, y + 1
    indent = 0
    if kind == "li":
        indent = 9 * min(extra, 4)
    hang = indent
    style_default = "m" if kind in ("dim", "end") else None
    # Tokens: (text, style, link), split on spaces, kept with their trailing space.
    toks = []
    for text, style, link in runs:
        st = style_default or style
        for t in _TOKEN.findall(text):
            toks.append((t, st, link))
    if kind == "li" and toks and toks[0][1] == "m":
        # The bullet sits in the margin; wrapped lines line up with the text.
        bw = fonts.width(toks[0][0], "m")
        hang = indent + int(bw)
    x = indent
    cur = []
    rows = []
    for t, st, link in toks:
        w = fonts.width(t.rstrip(), st)
        if cur and x + w > width:
            rows.append(cur)
            cur, x = [], hang
            if not t.strip():
                continue
        if w > width - hang:                            # one very long word: break it
            piece = ""
            for ch in t:
                if x + fonts.width(piece + ch, st) > width and piece:
                    cur.append((x, piece, st, link))
                    rows.append(cur)
                    cur, x, piece = [], hang, ""
                piece += ch
            t = piece
        cur.append((x, t, st, link))
        x += fonts.width(t, st)
    if cur:
        rows.append(cur)
    for r in rows:
        merged = []
        for x, t, st, link in r:
            if merged and merged[-1][2] == st and merged[-1][3] == link:
                px, pt, _, _ = merged[-1]
                merged[-1] = (px, pt + t, st, link)
            else:
                merged.append((x, t, st, link))
        merged = [(int(x), t.rstrip() if i == len(merged) - 1 else t, st, link)
                  for i, (x, t, st, link) in enumerate(merged)]
        lines.append(Line(y, fonts.lh, merged, bi, kind, 0, fonts.asc))
        y += fonts.lh
    gap = 2 if kind == "li" else fonts.lh // 3
    return lines, y + gap


def render_line(line, fonts, width, sel_link=-1):
    """The picture of one line (RGB, width x line height)."""
    img = Image.new("RGB", (width, line.h), BLACK)
    d = ImageDraw.Draw(img)
    d.fontmode = "1"
    if line.kind in IB_KINDS:
        d.rectangle((0, 0, 1, line.h - 1), fill=DIM)
        if line.rule:
            d.line((IB_X, line.h - 2, width - 1, line.h - 2), fill=DIM)
    for x, t, st, link in line.runs:
        f = fonts.get(st, line.level)
        color = COLORS.get(st, WHITE)
        if link >= 0 and link == sel_link:
            w = int(f.getlength(t.rstrip()))
            d.rectangle((x - 1, line.pad, x + w, line.pad + fonts.lh - 1), fill=SEL_BG)
            color = BLACK
        d.text((x, line.pad), t, font=f, fill=color)
    return img


PX_W = W * SCALE        # 308: the safe area's width at native resolution
