"""Draw the launcher icon: 100x100, pixel art at 50x50 doubled (like A1 Panel's)."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from PIL import Image, ImageDraw  # noqa: E402

from musicplayer import icons  # noqa: E402
from musicplayer.gfx import BLACK, DIM, DROP, HI, KEY, ORANGE, SH, WHITE, Canvas, _mask  # noqa: E402

S = 50
c = Canvas()
c.fill(0, 0, S, S, BLACK)
c.raised(1, 1, S - 3, S - 3, KEY, ORANGE, SH, d=2)
c.box(3, 3, S - 7, S - 7, DROP)

# A big beamed note, with a lit edge.
c.d.bitmap((9, 7), _mask(icons.NOTE, 3), fill=ORANGE)
c.hline(15, 7, 15, HI)

# Equaliser bars on the right, and a progress track along the bottom.
for i, h in enumerate((6, 11, 8, 14)):
    c.fill(33 + i * 3, 29 - h, 2, h, HI if i == 3 else ORANGE)
c.sunken(7, 33, S - 16, 7)
done = int((S - 18) * 0.45)
c.fill(8, 34, done, 5, ORANGE)
c.hline(8, 34, done, HI)
c.hline(8, 38, done, SH)
c.dither(8 + done, 34, S - 18 - done, 5, DIM)

art = c.img.crop((0, 0, S, S)).convert("RGBA")
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 2, S - 2), radius=7, fill=255)
art.putalpha(mask)
img = art.resize((S * 2, S * 2), Image.NEAREST)
out = os.path.join(os.path.dirname(__file__), "..", "packaging", "icon.png")
img.save(out)
print("wrote", out, img.size)
