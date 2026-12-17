"""Steno outlines (Plover notation, e.g. "KPA/TPR", "-T", "1-D") and a
diagram of a stroke on the Nolltronics EcoSteno, the keys in it lit.

The EcoSteno's layout (nolltronics.com "Layer-Serial-Steno", the noll/ecosteno
QMK keymap, and the board itself: its vowel keys sit half a key further out
than the layer diagram shows). Two halves; a 4-segment number bar, each segment
two keys wide; a split S- and four star keys; the mode / symbol keys on the far
left aren't steno keys and are drawn dark, for the shape.

       [ #  ][ #  ]                  [ #  ][ #  ]
    [ ][S][T][P][H][*]            [*][F][P][L][T][D]
    [ ][S][K][W][R][*]            [*][R][B][G][S][Z]
              [A][O]                [E][U]

A key on the board twice (S-, *, #) lights everywhere it is: any of them does it.

Drawn with PIL at the panel's native resolution (not the 2x pixel canvas):
square keys, DejaVu letters, 1-bit, palette colours only.
"""

from flipkit.gfx import BLACK, DROP, KEY, KEY_HI, MID, ORANGE

from .fonts import font, length

ORDER = "#STKPWHRAO*EUFRPBLGTSDZ"
RIGHT = ORDER.index("F")                     # where "-" jumps to
DIGITS = {"1": 1, "2": 2, "3": 4, "4": 6, "5": 8, "0": 9, "6": 13, "7": 15, "8": 17, "9": 19}

NUM, TOP, BOTTOM, THUMB = range(4)
L, R = 0, 1
# (steno key: index in ORDER, None for a non-steno key), half, column, row, columns wide.
# Left columns: 0 mode/symbol, 1 S, 2 T K, 3 P W, 4 H R, 5 *. Right: 0 *, 1 F R ... 5 D Z.
KEYS = [
    (0, L, 1, NUM, 2), (0, L, 3, NUM, 2), (0, R, 1, NUM, 2), (0, R, 3, NUM, 2),
    (None, L, 0, TOP, 1), (1, L, 1, TOP, 1), (2, L, 2, TOP, 1), (4, L, 3, TOP, 1),
    (6, L, 4, TOP, 1), (10, L, 5, TOP, 1),
    (None, L, 0, BOTTOM, 1), (1, L, 1, BOTTOM, 1), (3, L, 2, BOTTOM, 1), (5, L, 3, BOTTOM, 1),
    (7, L, 4, BOTTOM, 1), (10, L, 5, BOTTOM, 1),
    (10, R, 0, TOP, 1), (13, R, 1, TOP, 1), (15, R, 2, TOP, 1), (17, R, 3, TOP, 1),
    (19, R, 4, TOP, 1), (21, R, 5, TOP, 1),
    (10, R, 0, BOTTOM, 1), (14, R, 1, BOTTOM, 1), (16, R, 2, BOTTOM, 1), (18, R, 3, BOTTOM, 1),
    (20, R, 4, BOTTOM, 1), (22, R, 5, BOTTOM, 1),
    # The thumbs: half a key out from the inner columns.
    (8, L, 3.5, THUMB, 1), (9, L, 4.5, THUMB, 1), (11, R, 0.5, THUMB, 1), (12, R, 1.5, THUMB, 1),
]

# Sizes in native px: key width and height, gap, number-bar height, the mode
# column's width, the gap between the halves, letter size.
BIG = dict(kw=22, kh=22, gap=3, nh=10, mode=8, mid=12, text=16)
SMALL = dict(kw=9, kh=14, gap=2, nh=6, mode=4, mid=6, text=0)


def parse(stroke):
    """The set of keys (indexes into ORDER) in one stroke, or None if it isn't steno."""
    keys, i = set(), 0
    for ch in stroke:
        if ch == "-":
            i = max(i, RIGHT)
            continue
        if ch in DIGITS:
            k = DIGITS[ch]
            if k < i:
                return None
            keys.update((0, k))
            i = k + 1
            continue
        k = ORDER.find(ch, i)
        if k < 0:
            return None
        keys.add(k)
        i = k + 1
    return keys or None


def strokes(outline):
    """[set of keys] for each stroke of an outline, or None if any isn't steno."""
    if not outline:
        return None
    out = [parse(s) for s in outline.split("/")]
    return None if any(k is None for k in out) else out


def _x(g, half, col):
    """Left edge of a column (fractional for the thumbs)."""
    pitch = g["kw"] + g["gap"]
    left = g["mode"] + g["gap"]
    if half == L:
        return 0 if col == 0 else left + (col - 1) * pitch
    return left + 5 * pitch - g["gap"] + g["mid"] + col * pitch


def _y(g, row):
    step = g["kh"] + g["gap"]
    return {NUM: 0, TOP: g["nh"] + g["gap"], BOTTOM: g["nh"] + g["gap"] + step,
            THUMB: g["nh"] + g["gap"] + 2 * step}[row]


def size(big):
    """(width, height) of a diagram in native px."""
    g = BIG if big else SMALL
    return int(_x(g, R, 6) - g["gap"]), _y(g, THUMB) + g["kh"]


def draw(d, x, y, keys, big=False):
    """One stroke's diagram on an ImageDraw d, top-left at native (x, y)."""
    g = BIG if big else SMALL
    f = font(g["text"], True) if g["text"] else None
    for k, half, col, row, wide in KEYS:
        kx = x + int(round(_x(g, half, col)))
        ky = y + _y(g, row)
        kw = g["mode"] if k is None else wide * (g["kw"] + g["gap"]) - g["gap"]
        kh = g["nh"] if row == NUM else g["kh"]
        on = k is not None and k in keys
        if k is None:
            d.rectangle((kx, ky, kx + kw - 1, ky + kh - 1), fill=DROP)
            continue
        d.rectangle((kx, ky, kx + kw - 1, ky + kh - 1), fill=ORANGE if on else KEY,
                    outline=None if on else KEY_HI)
        if f and row != NUM:
            ch = ORDER[k]
            d.text((kx + kw / 2, ky + kh / 2 + 1), ch, font=f, fill=BLACK if on else MID,
                   anchor="mm")


def corner(big=True):
    """(x, y, w, h) of the free space beside the right thumb keys, under the
    right half: where the outline goes (native px, from the diagram's top-left)."""
    g = BIG if big else SMALL
    x = int(_x(g, R, 2.5)) + 6
    return x, _y(g, THUMB), size(big)[0] - x, g["kh"]


def draw_outline(d, x, y, w, h, outline, sizes=(26, 22, 18, 15, 13, 11), color=ORANGE):
    """The outline as text, as big as fits in w x h, vertically centred."""
    for size_ in sizes:
        f = font(size_, True)
        if length(f, outline) <= w and size_ <= h:
            break
    while len(outline) > 1 and length(f, outline) > w:
        outline = outline[:-2] + "\u2026"
    d.text((x, y + h / 2), outline, font=f, fill=color, anchor="lm")


