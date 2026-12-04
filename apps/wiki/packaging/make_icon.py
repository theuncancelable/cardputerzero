"""Render packaging/icon.png in the shared launcher style (appicons/build.py's render()).

The same GLYPH belongs in appicons/art.py as GLYPHS["flipwiki"] so fliplaunch draws it
too (see README)."""
import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tools", "appicons"))
import build  # noqa: E402  (appicons/build.py)
from flipkit.gfx import BLACK  # noqa: E402  (build put the kit on the path)

GLYPH = [          # magnifier over a white W: search the wiki
    "................",
    "...oooooo.......",
    "..oo....oo......",
    ".oo......oo.....",
    ".o.w.w.w..o.....",
    ".o.w.w.w..o.....",
    ".o.w.w.w..o.....",
    ".o..w.w...o.....",
    ".oo......oo.....",
    "..oo....oo......",
    "...oooooooo.....",
    "..........ooo...",
    "...........ooo..",
    "............ooo.",
    ".............oo.",
    "................",
]

if __name__ == "__main__":
    for r in GLYPH:
        assert len(r) == 16, r
    img = build.render(GLYPH).convert("RGBA")
    img.putdata([(0, 0, 0, 0) if p[:3] == BLACK else p for p in img.getdata()])
    img.resize((100, 100), Image.NEAREST).save(os.path.join(HERE, "icon.png"))
    print("wrote packaging/icon.png")
