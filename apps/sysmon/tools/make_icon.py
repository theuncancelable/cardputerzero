"""Draw packaging/icon.png (48x48): a CPU graph and level bars, 2x pixels."""
import os
from PIL import Image, ImageDraw

O, D, K, H = (255, 122, 24), (128, 56, 10), (42, 19, 3), (255, 186, 124)
img = Image.new("RGB", (24, 24), (0, 0, 0))
d = ImageDraw.Draw(img)
d.rectangle((1, 1, 22, 22), outline=D)
d.line((1, 1, 22, 1), fill=H); d.line((1, 1, 1, 22), fill=H)
vals = [3, 4, 3, 5, 7, 6, 9, 11, 8, 6, 7, 5, 4, 6, 8, 7, 5, 4]
for i, v in enumerate(vals):
    x = 3 + i
    d.line((x, 14 - v + 1, x, 14), fill=D)
    d.point((x, 14 - v), fill=O)
for i, v in enumerate([0.7, 0.4, 0.9, 0.5]):
    x = 3 + i * 5
    d.rectangle((x, 17, x + 3, 20), fill=K)
    d.rectangle((x, 20 - int(round(3 * v)), x + 3, 20), fill=O)
out = os.path.join(os.path.dirname(__file__), "..", "packaging", "icon.png")
img.resize((48, 48), Image.NEAREST).save(out)
