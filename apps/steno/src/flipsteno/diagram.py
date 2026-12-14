"""Steno outlines (Plover notation, e.g. "KPA/TPR", "-T", "1-D") and the
steno-layout diagram of a stroke: the American steno keyboard drawn as
pixel keys, the ones in the stroke lit.

    #  (number bar)
    S T P H * F P L T D
    S K W R * R B G S Z
        A O   E U
"""

from flipkit.gfx import BLACK, DIM, KEY, ORANGE

ORDER = "#STKPWHRAO*EUFRPBLGTSDZ"
RIGHT = ORDER.index("F")                     # where "-" jumps to
DIGITS = {"1": 1, "2": 2, "3": 4, "4": 6, "5": 8, "0": 9, "6": 13, "7": 15, "8": 17, "9": 19}

# Each key's place: index in ORDER -> (column, row, rows tall); row 2 is the vowels.
PLACE = {1: (0, 0, 2), 2: (1, 0, 1), 3: (1, 1, 1), 4: (2, 0, 1), 5: (2, 1, 1), 6: (3, 0, 1),
         7: (3, 1, 1), 10: (4, 0, 2), 13: (5, 0, 1), 14: (5, 1, 1), 15: (6, 0, 1), 16: (6, 1, 1),
         17: (7, 0, 1), 18: (7, 1, 1), 19: (8, 0, 1), 20: (8, 1, 1), 21: (9, 0, 1), 22: (9, 1, 1),
         8: (2, 2, 1), 9: (3, 2, 1), 11: (5, 2, 1), 12: (6, 2, 1)}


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
    """[set of keys] for each stroke of an outline ("" for an unreadable one: None)."""
    out = [parse(s) for s in outline.split("/")]
    return None if any(k is None for k in out) else out


def size(big):
    """(width, height) of a diagram in canvas px."""
    cw, ch = (7, 7) if big else (5, 5)
    return 10 * (cw + 1) - 1, 3 + 3 * (ch + 1) - 1


def draw(c, x, y, keys, big=False):
    """One stroke's diagram with its top-left at (x, y). big: letters on the keys."""
    cw, ch = (7, 7) if big else (5, 5)
    w, _ = size(big)
    c.fill(x, y, w, 2, ORANGE if 0 in keys else KEY)           # number bar
    top = y + 3
    for k, (col, row, tall) in PLACE.items():
        on = k in keys
        kx, ky = x + col * (cw + 1), top + row * (ch + 1)
        kh = tall * (ch + 1) - 1
        c.fill(kx, ky, cw, kh, ORANGE if on else KEY)
        if big:
            c.text(kx + 1, ky + (kh - 7) // 2, ORDER[k], BLACK if on else DIM)
