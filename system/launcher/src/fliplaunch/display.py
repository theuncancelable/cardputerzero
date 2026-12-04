"""Drawing a flipkit Canvas on the framebuffer without numpy.

The launcher stays resident while apps run, so it keeps its memory small:
importing numpy alone costs ~15 MB and ~0.7 s of start-up on the CM0. This
does flipkit's FramebufferDisplay job (scale 2x, RGB565, write only the rows
that changed) with Pillow's C routines instead.
"""

import os

from PIL import Image, ImageChops

from flipkit import theme
from flipkit.gfx import BLACK, H, PANEL_H, PANEL_W, SCALE, W

# RGB565 split into its two bytes, each built from two channels whose bits don't overlap.
_R_HI = [v & 0xF8 for v in range(256)]
_G_HI = [v >> 5 for v in range(256)]
_G_LO = [(v << 3) & 0xE0 for v in range(256)]
_B_LO = [v >> 3 for v in range(256)]
FULL_EVERY = 30.0          # seconds between whole-frame refreshes while awake


def compose(canvas, hires=None, scale=SCALE):
    """The canvas at full resolution, with its photo layer and any hi-res icons on top."""
    img = theme.apply_canvas(canvas).resize((W * scale, H * scale), Image.NEAREST)
    if canvas.photo is not None:
        art = img.copy()
        photo, pos = canvas.photo
        if not canvas.photo_real:
            photo = theme.apply(photo)
        img.paste(photo.convert("RGB"), pos)
        for x, y, w, h in canvas.over:
            box = (x * scale, y * scale, (x + w) * scale, (y + h) * scale)
            img.paste(art.crop(box), box[:2])
    for layer in hires or ():                # photo-style icons, in their final colours
        img.paste(*layer)                     # (image, pos) or (image, pos, mask)
    return img


def panel_image(canvas, hires=None, scale=SCALE):
    """The whole panel as the device shows it (safe area centred): previews."""
    panel = Image.new("RGB", (PANEL_W * scale, PANEL_H * scale), theme.bg())
    panel.paste(compose(canvas, hires, scale), ((PANEL_W - W) // 2 * scale, (PANEL_H - H) // 2 * scale))
    return panel


def rgb565(img):
    r, g, b = img.split()
    hi = ImageChops.add(r.point(_R_HI), g.point(_G_HI))
    lo = ImageChops.add(g.point(_G_LO), b.point(_B_LO))
    return Image.merge("LA", (lo, hi)).tobytes()          # little-endian 16-bit pixels


class Display:
    def __init__(self, dev=None):
        dev = dev or os.environ.get("APPLAUNCH_LINUX_FBDEV_DEVICE") or "/dev/fb0"
        name = os.path.basename(os.path.realpath(dev))      # /dev/fb_lcd -> fb0 for sysfs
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
        self.scale = max(1, min(self.width // PANEL_W, self.height // PANEL_H))
        self.fb = open(dev, "r+b", buffering=0)
        self.prev = None
        self.last_full = 0.0

    def invalidate(self):
        """Something else drew on the screen (an app): send the next frame whole."""
        self.prev = None

    def _rows(self, canvas, hires):
        panel = Image.new("RGB", (self.width, self.height), theme.bg())
        art = compose(canvas, hires, self.scale)
        panel.paste(art, ((self.width - art.width) // 2, (self.height - art.height) // 2))
        if self.bpp == 16:
            data = rgb565(panel)
        else:
            data = panel.tobytes("raw", "BGRX")
        row = self.width * self.bpp // 8
        pad = bytes(self.stride - row)
        return [data[y * row:(y + 1) * row] + pad for y in range(self.height)]

    def show(self, canvas, hires=None):
        import time
        rows = self._rows(canvas, hires)
        if self.prev is None or time.monotonic() - self.last_full > FULL_EVERY:
            # Whole frame now and then: something else (the boot console, a crashed
            # app) may have drawn on the panel behind our back.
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

    def clear(self):
        self.fb.seek(0)
        self.fb.write(bytes(self.stride * self.height))
        self.prev = None

    def close(self):
        self.fb.close()
