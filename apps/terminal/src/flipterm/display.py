"""The whole 320x170 panel: the kit's 2x canvas, with the terminal drawn over its
top at native resolution. Only the rows that changed are sent (the SPI panel
tears on big writes), and without numpy, like the launcher."""

import os

from PIL import Image, ImageChops

from flipkit import theme
from flipkit.gfx import BLACK, H, PANEL_H, PANEL_W, SCALE, W

PW, PH = PANEL_W * SCALE, PANEL_H * SCALE          # 320 x 170
OX, OY = (PANEL_W - W) // 2 * SCALE, (PANEL_H - H) // 2 * SCALE   # the kit's safe area
FULL_EVERY = 30.0

_R_HI = [v & 0xF8 for v in range(256)]
_G_HI = [v >> 5 for v in range(256)]
_G_LO = [(v << 3) & 0xE0 for v in range(256)]
_B_LO = [v >> 3 for v in range(256)]


def panel(canvas, term=None, keep=()):
    """The panel picture: the kit canvas at 2x, the terminal image at (0, 0) over it,
    and the kit's art again inside the `keep` rectangles (logical px: banners)."""
    bg = theme.bg()
    out = Image.new("RGB", (PW, PH), bg)
    art = theme.apply_canvas(canvas).resize((W * SCALE, H * SCALE), Image.NEAREST)
    out.paste(art, (OX, OY))
    if term is not None:
        out.paste(term, (0, 0))
        for x, y, w, h in keep:
            box = (x * SCALE, y * SCALE, (x + w) * SCALE, (y + h) * SCALE)
            out.paste(art.crop(box), (OX + box[0], OY + box[1]))
            if x <= 0 and x + w >= W:          # a full-width strip: clear the margins too
                out.paste(bg, (0, OY + box[1], OX, OY + box[3]))
                out.paste(bg, (OX + W * SCALE, OY + box[1], PW, OY + box[3]))
    return out


def rgb565(img):
    r, g, b = img.split()
    hi = ImageChops.add(r.point(_R_HI), g.point(_G_HI))
    lo = ImageChops.add(g.point(_G_LO), b.point(_B_LO))
    return Image.merge("LA", (lo, hi)).tobytes()


class Display:
    def __init__(self, dev=None):
        dev = dev or os.environ.get("APPLAUNCH_LINUX_FBDEV_DEVICE") or "/dev/fb0"
        name = os.path.basename(os.path.realpath(dev))
        sysfs = "/sys/class/graphics/%s/" % name
        with open(sysfs + "virtual_size") as f:
            self.width, self.height = (int(v) for v in f.read().strip().split(","))
        with open(sysfs + "bits_per_pixel") as f:
            self.bpp = int(f.read().strip())
        try:
            with open(sysfs + "stride") as f:
                self.stride = int(f.read().strip())
        except OSError:
            self.stride = self.width * self.bpp // 8
        self.fb = open(dev, "r+b", buffering=0)
        self.prev = None
        self.last_full = 0.0
        self.dark = False
        self.rows_written = 0

    def _rows(self, img):
        if img.size != (self.width, self.height):
            p = Image.new("RGB", (self.width, self.height), theme.bg())
            p.paste(img, ((self.width - img.width) // 2, (self.height - img.height) // 2))
            img = p
        data = rgb565(img) if self.bpp == 16 else img.tobytes("raw", "BGRX")
        row = self.width * self.bpp // 8
        pad = bytes(self.stride - row)
        return [data[y * row:(y + 1) * row] + pad for y in range(self.height)]

    def show(self, img):
        import time
        rows = self._rows(img)
        self.dark = False
        if self.prev is None or time.monotonic() - self.last_full > FULL_EVERY:
            y0, y1 = 0, self.height
            self.last_full = time.monotonic()
        else:
            changed = [y for y in range(self.height) if rows[y] != self.prev[y]]
            if not changed:
                return
            y0, y1 = changed[0], changed[-1] + 1
        self.fb.seek(y0 * self.stride)
        self.fb.write(b"".join(rows[y0:y1]))
        self.prev = rows
        self.rows_written += y1 - y0

    def off(self):
        if self.dark:
            return
        self.fb.seek(0)
        self.fb.write(bytes(self.stride * self.height))
        self.prev = None
        self.dark = True

    def close(self):
        try:
            self.fb.seek(0)
            self.fb.write(bytes(self.stride * self.height))
        finally:
            self.fb.close()
