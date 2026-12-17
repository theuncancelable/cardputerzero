"""DejaVu Sans at the panel's native resolution, drawn 1-bit (crisp, and in
exact palette colours, so the themes can remap them)."""

import os

from PIL import ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIRS = (os.environ.get("FLIPSTENO_FONTS", ""), "/usr/share/fonts/truetype/dejavu",
             os.path.join(HERE, "..", "..", "..", "..", "tools", "uicheck", "fixtures", "fonts"))

_fonts = {}


def font(size, bold=False):
    key = (size, bold)
    if key not in _fonts:
        name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
        path = next((os.path.join(d, name) for d in FONT_DIRS
                     if d and os.path.exists(os.path.join(d, name))), None)
        _fonts[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default()
    return _fonts[key]


def length(f, s):
    """Advance of s drawn 1-bit (a little wider than the smooth metrics)."""
    try:
        return f.getlength(s, mode="1")
    except TypeError:
        return f.getlength(s)
