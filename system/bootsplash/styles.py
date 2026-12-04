"""CP0 boot screen candidates. python3 styles.py -> styles/*.png + styles-sheet.png"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "flipkit"))
from PIL import Image, ImageDraw  # noqa: E402
from flipkit.gfx import (BLACK, DIM, DROP, HI, KEY, KEY_HI, KEY_SH, MID, ORANGE, SH, WHITE, W, H,  # noqa: E402
                         Canvas, panel_image, text_width)

T = "CP0"


def big(c, s, scale, color, y=None, dx=0):
    th = 7 * scale
    y = (H - th) // 2 if y is None else y
    c.text(W // 2 + dx, y, s, color, scale=scale, align="center")
    return y, th


def s1_plain(c):                      # big orange letters, nothing else
    big(c, T, 7, ORANGE)


def s2_shadow(c):                     # orange with a deep pixel extrusion (3D)
    y = (H - 42) // 2 - 2
    for i in range(4, 0, -1):
        c.text(W // 2 + i, y + i, T, DROP if i > 1 else SH, scale=6, align="center")
    c.text(W // 2, y, T, ORANGE, scale=6, align="center")


def s3_key(c):                        # a raised orange key, like a Flipper button
    tw = text_width(T, 5)
    w, h = tw + 22, 35 + 18
    x, y = (W - w) // 2, (H - h) // 2 - 1
    c.raised(x, y, w, h, ORANGE, HI, SH, d=3)
    c.text(W // 2, y + 9, T, BLACK, scale=5, align="center")


def s4_white_bar(c):                  # white letters over an orange bar
    y, th = big(c, T, 6, WHITE, y=18)
    c.fill(W // 2 - 50, y + th + 6, 100, 3, ORANGE)
    c.hline(W // 2 - 50, y + th + 9, 100, DROP)


def s5_prompt(c):                     # terminal: > CP0_
    s = "> " + T
    tw = text_width(s + "_", 4)
    x = (W - tw) // 2
    y = (H - 28) // 2
    x2 = x + c.text(x, y, "> ", MID, scale=4)
    x3 = x2 + c.text(x2, y, T, ORANGE, scale=4)
    c.fill(x3 + 4, y + 24, 18, 4, ORANGE)        # cursor block


def s6_inverse(c):                    # full orange screen, black letters
    c.fill(0, 0, W, H, ORANGE)
    big(c, T, 7, BLACK)


def s7_outline(c):                    # hollow orange outline letters
    y = (H - 42) // 2
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)):
        c.text(W // 2 + dx, y + dy, T, ORANGE, scale=6, align="center")
    c.text(W // 2, y, T, BLACK, scale=6, align="center")


def s8_framed(c):                     # small CP0 inside a thin frame with corner ticks
    c.box(8, 8, W - 16, H - 16, DIM)
    for x, y in ((8, 8), (W - 12, 8), (8, H - 12), (W - 12, H - 12)):
        c.fill(x, y, 4, 4, ORANGE)
    big(c, T, 5, ORANGE)


def s9_split(c):                      # CP in orange, 0 in white, with a lit underline
    scale, y = 7, (H - 49) // 2 - 3
    tcp, t0 = text_width("CP", scale), text_width("0", scale)
    gap = scale
    x = (W - (tcp + gap + t0)) // 2
    c.text(x, y, "CP", ORANGE, scale=scale)
    c.text(x + tcp + gap, y, "0", WHITE, scale=scale)
    c.hline(x, y + 49 + 5, tcp + gap + t0, ORANGE)
    c.hline(x, y + 49 + 6, tcp + gap + t0, DROP)


STYLES = [s1_plain, s2_shadow, s3_key, s4_white_bar, s5_prompt, s6_inverse, s7_outline, s8_framed, s9_split]

if __name__ == "__main__":
    out = os.path.join(HERE, "styles")
    os.makedirs(out, exist_ok=True)
    tiles = []
    for i, fn in enumerate(STYLES, 1):
        c = Canvas()
        fn(c)
        img = panel_image(c)
        img.save(os.path.join(out, "%d-%s.png" % (i, fn.__name__.split("_", 1)[1])))
        tiles.append((i, img))
    tw, th = tiles[0][1].size
    sheet = Image.new("RGB", (3 * (tw + 12) + 12, 3 * (th + 30) + 12), (40, 40, 40))
    d = ImageDraw.Draw(sheet)
    for k, (i, img) in enumerate(tiles):
        x, y = 12 + (k % 3) * (tw + 12), 12 + (k // 3) * (th + 30)
        sheet.paste(img, (x, y + 18))
        d.text((x, y + 2), "%d" % i, fill=(255, 255, 255))
    sheet = sheet.resize((sheet.width * 3 // 2, sheet.height * 3 // 2), Image.NEAREST)
    sheet.save(os.path.join(HERE, "styles-sheet.png"))
    print("wrote", len(tiles), "styles")
