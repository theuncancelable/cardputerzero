"""Steno outlines (Plover notation, e.g. "KPA/TPR", "-T", "1-D") and a
diagram of a stroke on the Nolltronics EcoSteno, the keys in it lit.

The EcoSteno's layout (nolltronics.com "Layer-Serial-Steno", and the
noll/ecosteno QMK keymap): two halves; a 4-segment number bar, each segment
two keys wide; a split S- and four star keys; the thumb keys under the
inner columns. The mode / symbol keys on the far left aren't steno keys:
they're drawn dark, for the shape.

       [ #  ][ #  ]                  [ #  ][ #  ]
    [ ][S][T][P][H][*]            [*][F][P][L][T][D]
    [ ][S][K][W][R][*]            [*][R][B][G][S][Z]
                [A][O]            [E][U]

A key on the board twice (S-, *, #) lights everywhere it is: any of them does it.
"""

from flipkit.gfx import BLACK, DIM, DROP, KEY, ORANGE

ORDER = "#STKPWHRAO*EUFRPBLGTSDZ"
RIGHT = ORDER.index("F")                     # where "-" jumps to
DIGITS = {"1": 1, "2": 2, "3": 4, "4": 6, "5": 8, "0": 9, "6": 13, "7": 15, "8": 17, "9": 19}

NUM, TOP, BOTTOM, THUMB = range(4)
L, R = 0, 1
# (steno key: index in ORDER, None for a non-steno key), half, column, row, columns wide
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
    (8, L, 4, THUMB, 1), (9, L, 5, THUMB, 1), (11, R, 0, THUMB, 1), (12, R, 1, THUMB, 1),
]

# Sizes in canvas px: key width and height, number-bar height, the width of the
# (non-steno) mode column, the gap between the halves, the gap above the thumbs.
BIG = dict(cw=7, ch=7, nh=3, mode=3, mid=6, thumb=0)       # letters on the keys
SMALL = dict(cw=4, ch=4, nh=2, mode=2, mid=3, thumb=0)
GAP = 10                                                   # between two strokes' diagrams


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
    out = [parse(s) for s in outline.split("/")]
    return None if any(k is None for k in out) else out


def _geometry(big):
    g = BIG if big else SMALL
    pitch = g["cw"] + 1
    rows = {NUM: 0, TOP: g["nh"] + 1}
    rows[BOTTOM] = rows[TOP] + g["ch"] + 1
    rows[THUMB] = rows[BOTTOM] + g["ch"] + 1 + g["thumb"]
    return g, pitch, rows


def _x(g, pitch, half, col):
    """Left edge of a column: the narrow mode column, five keys, the gap, six keys."""
    left = g["mode"] + 1
    if half == L:
        return 0 if col == 0 else left + (col - 1) * pitch
    return left + 5 * pitch + g["mid"] + col * pitch


def size(big):
    """(width, height) of a diagram in canvas px."""
    g, pitch, rows = _geometry(big)
    return _x(g, pitch, R, 6) - 1, rows[THUMB] + g["ch"]


def draw(c, x, y, keys, big=False):
    """One stroke's diagram with its top-left at (x, y). big: letters on the keys."""
    g, pitch, rows = _geometry(big)
    for k, half, col, row, wide in KEYS:
        kx = x + _x(g, pitch, half, col)
        ky = y + rows[row]
        kw = g["mode"] if k is None else wide * pitch - 1
        kh = g["nh"] if row == NUM else g["ch"]
        on = k is not None and k in keys
        c.fill(kx, ky, kw, kh, ORANGE if on else DROP if k is None else KEY)
        if big and k is not None and row != NUM:
            c.text(kx + 1, ky + (kh - 7) // 2, ORDER[k], BLACK if on else DIM)
