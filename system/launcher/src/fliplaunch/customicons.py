"""Hand-drawn 20x20 icons, used instead of an app's own icon (the user's apps,
M5's and the third-party ones in appicons/art.py).

Keyed by the app's Exec line. The art is letters, not colours (. ground,
d drop shadow, m dim, o shape, h lit edge, s shaded edge, w detail), so each
theme gets its own deliberately recoloured version, and the "colour" style
gives every app its own colour. Either way the result is final: the launcher
keeps these pixels out of the theme's colour swap (Canvas.keep).
"""

from PIL import Image

from flipkit.gfx import BLACK, DIM, DROP, HI, ORANGE, SCALE, SH, WHITE, lerp

# The art lives in appicons/art.py (one style for every app); iconart.py is
# generated from it by appicons/build.py --install.
from .iconart import ART, HUE  # noqa: E402

# letter -> colour per theme; None = see-through (the key's own face shows).
PALETTES = {
    "orange": {".": BLACK, "d": DROP, "m": DIM, "o": ORANGE, "h": HI, "s": SH, "w": WHITE},
    # Black shapes on an orange tile, a brown lit edge, cream details.
    "inverted": {".": ORANGE, "d": (205, 92, 14), "m": (150, 66, 8), "o": BLACK,
                 "h": (96, 48, 12), "s": BLACK, "w": (255, 226, 190)},
    # Silver shapes straight on the frosted key, one blue detail.
    "glass": {".": None, "d": (9, 9, 11), "m": (90, 94, 104), "o": (206, 211, 220),
              "h": (250, 251, 253), "s": (118, 124, 138), "w": (60, 142, 255)},
}
# Glass's selected key is blue: white shapes, a dark detail.
GLASS_LIT = {".": None, "d": None, "m": (150, 190, 245), "o": (255, 255, 255),
             "h": (255, 255, 255), "s": (190, 214, 250), "w": (10, 36, 90)}

_cache = {}


def palette(exec_line, style, theme, lit=False):
    pal = dict(GLASS_LIT if theme == "glass" and lit else PALETTES.get(theme, PALETTES["orange"]))
    if style == "color":
        hue = HUE.get(exec_line)
        if hue is not None:
            pal.update({"o": hue, "h": lerp(hue, WHITE, 0.45), "s": lerp(hue, BLACK, 0.4),
                        "m": lerp(hue, BLACK, 0.6), "w": (255, 255, 255)})
            if theme == "inverted":                 # colours pop on black, not on orange
                pal.update({".": BLACK, "d": DROP})
    return pal


def get(exec_line, style, theme="orange", lit=False, full=False):
    """(image, mask) of the hand-drawn icon for this app, or None.

    style "theme" (the theme's colours) or "color" (the app's own colour).
    20x20, or 40x40 with full; the mask covers the pixels to draw (not the
    see-through ground) and those keep their colours in every theme."""
    rows = ART.get(exec_line)
    if rows is None:
        return None
    key = (exec_line, style, theme, lit, full)
    if key not in _cache:
        pal = palette(exec_line, style, theme, lit)
        img = Image.new("RGB", (len(rows[0]), len(rows)), BLACK)
        mask = Image.new("L", img.size, 0)
        px, mx = img.load(), mask.load()
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                col = pal.get(ch, BLACK)
                if col is not None:
                    px[x, y] = col
                    mx[x, y] = 255
        if full:
            img = img.resize((img.width * SCALE, img.height * SCALE), Image.NEAREST)
            mask = mask.resize(img.size, Image.NEAREST)
        _cache[key] = (img, mask)
    return _cache[key]
