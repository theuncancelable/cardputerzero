"""Draw the launcher icon: 100x100, like the other APPLaunch icons.

Drawn as 50x50 pixel art with the app's own font, icons and bevels, then
doubled with nearest-neighbour scaling so it stays sharp. The launcher scales
icons itself, and a smaller source gets upscaled and looks blurry.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from PIL import Image, ImageDraw  # noqa: E402

from a1panel import icons  # noqa: E402
from a1panel.gfx import (BLACK, DIM, DROP, HI, KEY, ORANGE, SH, WHITE, Canvas,  # noqa: E402
                         _mask)

S = 50          # pixel-art size; the PNG is 2x
c = Canvas()

# Tile: raised, dark face, lit orange top-left edge, shaded bottom-right.
c.fill(0, 0, S, S, BLACK)
c.raised(1, 1, S - 3, S - 3, KEY, ORANGE, SH, d=2)
c.box(3, 3, S - 7, S - 7, DROP)

# "A1" and the nozzle.
c.text(8, 8, "A1", WHITE, scale=2)
c.d.bitmap((28, 9), _mask(icons.NOZZLE, 2), fill=ORANGE)
c.fill(34, 19, 2, 2, HI)                                  # a drop of filament

# Progress bar: raised orange fill in a sunken track.
c.sunken(7, 25, S - 16, 7)
done = int((S - 18) * 0.62)
c.fill(8, 26, done, 5, ORANGE)
c.hline(8, 26, done, HI)
c.hline(8, 30, done, SH)
c.dither(8 + done, 26, S - 18 - done, 5, DIM)

# The bed: a thick raised plate (heat waves turn to noise at icon size).
c.raised(7, 36, S - 17, 5, ORANGE, HI, SH)

art = c.img.crop((0, 0, S, S)).convert("RGBA")

# Rounded corners, stepped like the rest of the pixel art.
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 2, S - 2), radius=7, fill=255)
art.putalpha(mask)

img = art.resize((S * 2, S * 2), Image.NEAREST)
out = os.path.join(os.path.dirname(__file__), "..", "packaging", "icon.png")
img.save(out)
print("wrote", out, img.size)
