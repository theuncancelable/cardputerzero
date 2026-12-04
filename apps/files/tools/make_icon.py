"""Draw the launcher icon: 100x100 like the other APPLaunch icons, drawn as
50x50 pixel art with the kit's bevels and doubled with nearest-neighbour."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from PIL import Image, ImageDraw  # noqa: E402

from flipkit.gfx import BLACK, DIM, DROP, HI, KEY, ORANGE, SH, WHITE, Canvas  # noqa: E402

S = 50
c = Canvas()
c.fill(0, 0, S, S, BLACK)
c.raised(1, 1, S - 3, S - 3, KEY, ORANGE, SH, d=2)
c.box(3, 3, S - 7, S - 7, DROP)

# A folder: tab, back, a sheet of paper sticking out, raised front.
c.raised(9, 12, 12, 5, ORANGE, HI, SH)                  # tab
c.fill(9, 15, 31, 22, SH)                               # back of the folder
c.raised(14, 10, 20, 16, WHITE, HI, DIM)                # paper
for y in (14, 17, 20):
    c.hline(17, y, 13, DIM)
c.raised(8, 21, 33, 18, ORANGE, HI, SH, d=2)            # front
c.hline(12, 25, 25, HI)

art = c.img.crop((0, 0, S, S)).convert("RGBA")
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 2, S - 2), radius=7, fill=255)
art.putalpha(mask)
img = art.resize((S * 2, S * 2), Image.NEAREST)
out = os.path.join(os.path.dirname(__file__), "..", "packaging", "icon.png")
img.save(out)
print("wrote", out, img.size)
