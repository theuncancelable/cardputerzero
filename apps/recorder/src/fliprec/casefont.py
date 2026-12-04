"""(Copied from ../files (Filer); keep in step with it until it moves into flipkit.)

Case-preserving text on a flipkit Canvas.

flipkit's font is uppercase-only and Canvas.text() upper-cases everything,
which is fine for labels but not for file names, where case matters. This adds
lowercase glyphs in the same 5x7 style (with a one-row descender for g j p q y)
and draws strings as they are. Accented letters fall back to their base letter.

Candidate for flipkit: font.LOWER + Canvas.text(..., keep_case=True).
"""

import unicodedata

from flipkit import font
from flipkit.gfx import _mask

LOWER = {
    "a": [".....", ".....", ".###.", "....#", ".####", "#...#", ".####", "....."],
    "b": ["#....", "#....", "####.", "#...#", "#...#", "#...#", "####.", "....."],
    "c": [".....", ".....", ".####", "#....", "#....", "#....", ".####", "....."],
    "d": ["....#", "....#", ".####", "#...#", "#...#", "#...#", ".####", "....."],
    "e": [".....", ".....", ".###.", "#...#", "#####", "#....", ".###.", "....."],
    "f": ["..##", ".#..", "###.", ".#..", ".#..", ".#..", ".#..", "...."],
    "g": [".....", ".....", ".####", "#...#", "#...#", ".####", "....#", ".###."],
    "h": ["#....", "#....", "####.", "#...#", "#...#", "#...#", "#...#", "....."],
    "i": [".#.", "...", "##.", ".#.", ".#.", ".#.", "###", "..."],
    "j": ["..#", "...", ".##", "..#", "..#", "..#", "..#", "##."],
    "k": ["#...", "#...", "#..#", "#.#.", "##..", "#.#.", "#..#", "...."],
    "l": ["##.", ".#.", ".#.", ".#.", ".#.", ".#.", "###", "..."],
    "m": [".....", ".....", "##.#.", "#.#.#", "#.#.#", "#.#.#", "#.#.#", "....."],
    "n": [".....", ".....", "####.", "#...#", "#...#", "#...#", "#...#", "....."],
    "o": [".....", ".....", ".###.", "#...#", "#...#", "#...#", ".###.", "....."],
    "p": [".....", ".....", "####.", "#...#", "#...#", "####.", "#....", "#...."],
    "q": [".....", ".....", ".####", "#...#", "#...#", ".####", "....#", "....#"],
    "r": [".....", ".....", "#.##.", "##..#", "#....", "#....", "#....", "....."],
    "s": [".....", ".....", ".####", "#....", ".###.", "....#", "####.", "....."],
    "t": [".#..", ".#..", "###.", ".#..", ".#..", ".#..", "..##", "...."],
    "u": [".....", ".....", "#...#", "#...#", "#...#", "#...#", ".####", "....."],
    "v": [".....", ".....", "#...#", "#...#", "#...#", ".#.#.", "..#..", "....."],
    "w": [".....", ".....", "#...#", "#...#", "#.#.#", "#.#.#", ".#.#.", "....."],
    "x": [".....", ".....", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "....."],
    "y": [".....", ".....", "#...#", "#...#", "#...#", ".####", "....#", ".###."],
    "z": [".....", ".....", "#####", "...#.", "..#..", ".#...", "#####", "....."],
    "{": ["..#", ".#.", ".#.", "#..", ".#.", ".#.", "..#"],
    "}": ["#..", ".#.", ".#.", "..#", ".#.", ".#.", "#.."],
    "\\": ["#....", "#....", ".#...", "..#..", "...#.", "....#", "....#"],
    "^": ["..#..", ".#.#.", "#...#", ".....", ".....", ".....", "....."],
    "$": ["..#..", ".####", "#.#..", ".###.", "..#.#", "####.", "..#.."],
    "`": ["#.", ".#", "..", "..", "..", "..", ".."],
}

_masks = {}


def glyph(ch):
    g = LOWER.get(ch)
    if g is not None:
        return g
    if ch in font.GLYPHS:
        return font.GLYPHS[ch]
    base = unicodedata.normalize("NFKD", ch)[:1]     # é -> e, Ü -> U
    if base and base != ch and (base in LOWER or base in font.GLYPHS):
        return glyph(base)
    return font.GLYPHS["?"]


def char_width(ch):
    return len(glyph(ch)[0])


def width(s):
    if not s:
        return 0
    return sum(char_width(ch) + font.SPACING for ch in s) - font.SPACING


def fit(s, max_w):
    """Shorten s with '~' so it fits in max_w pixels (case kept)."""
    if width(s) <= max_w:
        return s
    while s and width(s + "~") > max_w:
        s = s[:-1]
    return s + "~"


def fit_middle(s, max_w):
    """Shorten from the middle so the end (often the extension) stays visible."""
    if width(s) <= max_w:
        return s
    head, tail = s[:len(s) // 2], s[len(s) // 2:]
    while head and tail and width(head + "~" + tail) > max_w:
        if len(head) >= len(tail):
            head = head[:-1]
        else:
            tail = tail[1:]
    return head + "~" + tail


def text(c, x, y, s, color, align="left"):
    """Draw s on canvas c without upper-casing it. Returns the width."""
    w = width(s)
    if align == "center":
        x -= w // 2
    elif align == "right":
        x -= w
    for ch in s:
        m = _masks.get(ch)
        if m is None:
            m = _masks[ch] = _mask(glyph(ch), 1)
        c.d.bitmap((x, y), m, fill=color)
        x += m.width + font.SPACING
    return w
