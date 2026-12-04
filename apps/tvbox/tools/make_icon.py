"""Draw the launcher icon: 100x100, like the other APPLaunch icons (and A1 Panel's).

50x50 pixel art with the app's own bevels, doubled with nearest-neighbour
scaling so it stays sharp: a little TV with antennas and a play button.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from PIL import Image, ImageDraw  # noqa: E402

from tvbox.gfx import BLACK, DROP, HI, KEY, ORANGE, RED, SH, WHITE, Canvas  # noqa: E402

S = 50
c = Canvas()

# Tile: raised, dark face, lit orange top-left edge, shaded bottom-right.
c.fill(0, 0, S, S, BLACK)
c.raised(1, 1, S - 3, S - 3, KEY, ORANGE, SH, d=2)
c.box(3, 3, S - 7, S - 7, DROP)

# Antennas.
c.d.line((17, 8, 23, 13), fill=ORANGE)
c.d.line((31, 8, 25, 13), fill=ORANGE)
c.fill(16, 7, 2, 2, HI)
c.fill(31, 7, 2, 2, HI)

# The TV: raised orange cabinet, sunken black screen.
c.raised(7, 14, 34, 24, ORANGE, HI, SH, d=2)
c.sunken(10, 17, 28, 18)
# Red play tile on the screen.
c.fill(17, 20, 14, 12, RED)
c.hline(18, 19, 12, RED)
c.hline(18, 32, 12, RED)
c.d.polygon([(22, 22), (22, 29), (27, 25)], fill=WHITE)
# Feet.
c.fill(12, 40, 4, 2, SH)
c.fill(32, 40, 4, 2, SH)

art = c.img.crop((0, 0, S, S)).convert("RGBA")
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 2, S - 2), radius=7, fill=255)
art.putalpha(mask)

img = art.resize((S * 2, S * 2), Image.NEAREST)
out = os.path.join(os.path.dirname(__file__), "..", "packaging", "icon.png")
img.save(out)
print("wrote", out, img.size)
