"""Draw packaging/icon.png (48x48): a pixel calculator in the flipkit colours."""

import os

from PIL import Image, ImageDraw

ORANGE, SH, HI, BLACK, DIM = (255, 122, 24), (150, 60, 4), (255, 186, 124), (0, 0, 0), (128, 56, 10)

img = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rectangle((4, 1, 19, 22), fill=ORANGE)                 # body
d.line((4, 1, 19, 1), fill=HI)
d.line((4, 1, 4, 22), fill=HI)
d.line((5, 22, 19, 22), fill=SH)
d.line((19, 2, 19, 22), fill=SH)
d.rectangle((6, 3, 17, 8), fill=BLACK)                   # screen
for x, y in ((14, 5), (15, 5), (16, 5), (14, 6), (16, 6), (14, 7), (15, 7), (16, 7)):   # a tiny 0
    d.point((x - 1, y - 1), fill=ORANGE)
for row in range(3):                                     # keys
    for col in range(3):
        x, y = 6 + col * 4, 11 + row * 4
        d.rectangle((x, y, x + 2, y + 2), fill=BLACK if (row, col) != (2, 2) else DIM)
img = img.resize((48, 48), Image.NEAREST)
img.save(os.path.join(os.path.dirname(__file__), "..", "packaging", "icon.png"))
