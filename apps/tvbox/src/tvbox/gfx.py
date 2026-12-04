"""A pixel canvas shown at 2x on the Cardputer's 320x170 screen.

The panel is 160x85 logical pixels; the UI draws into a smaller centered
safe area (W x H) so nothing sits right against the bezel.
"""

import os

from PIL import Image, ImageDraw

from . import font

PANEL_W, PANEL_H = 160, 85
W, H = 154, 81
SCALE = 2

BLACK = (0, 0, 0)
ORANGE = (255, 122, 24)
WHITE = (255, 238, 220)
DIM = (128, 56, 10)
RED = (255, 64, 48)
GREEN = (120, 220, 90)

# Depth: light comes from the top-left.
HI = (255, 186, 124)      # lit edge of an orange surface
SH = (150, 60, 4)         # shaded edge of an orange surface
DROP = (58, 24, 2)        # shadow cast on the black background
KEY = (42, 19, 3)         # face of an unselected key
KEY_HI = (112, 52, 10)    # lit edge of an unselected key
KEY_SH = (20, 9, 1)       # shaded edge of an unselected key

_glyph_cache = {}
_bitmap_cache = {}


def _mask(rows, scale):
    w, h = len(rows[0]), len(rows)
    img = Image.new("1", (w, h), 0)
    px = img.load()
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c == "#":
                px[x, y] = 1
    if scale != 1:
        img = img.resize((w * scale, h * scale), Image.NEAREST)
    return img


def _glyph_mask(ch, scale):
    key = (ch, scale)
    if key not in _glyph_cache:
        _glyph_cache[key] = _mask(font.glyph(ch), scale)
    return _glyph_cache[key]


def compose(canvas, scale=SCALE):
    """The canvas scaled up, with its photo layer (if any) placed on top. -> numpy RGB array."""
    import numpy as np

    a = np.asarray(canvas.img, dtype=np.uint8)
    if scale > 1:
        a = a.repeat(scale, axis=0).repeat(scale, axis=1)
    if canvas.photo is not None:
        photo, (px, py) = canvas.photo
        p = np.asarray(photo.convert("RGB"), dtype=np.uint8)
        art = a
        a = a.copy()
        h = min(p.shape[0], a.shape[0] - py)
        w = min(p.shape[1], a.shape[1] - px)
        a[py:py + h, px:px + w] = p[:h, :w]
        for x, y, ow, oh in canvas.over:
            a[y * scale:(y + oh) * scale, x * scale:(x + ow) * scale] = \
                art[y * scale:(y + oh) * scale, x * scale:(x + ow) * scale]
    return a


def panel_image(canvas, scale=SCALE):
    """The whole panel as the device shows it (safe area centred), for previews."""
    art = Image.fromarray(compose(canvas, scale))
    panel = Image.new("RGB", (PANEL_W * scale, PANEL_H * scale))
    panel.paste(art, ((PANEL_W - W) // 2 * scale, (PANEL_H - H) // 2 * scale))
    return panel


def _mix(a, b):
    return tuple((x + y) // 2 for x, y in zip(a, b))


def lerp(a, b, t):
    """Blend colour a toward b (t = 0..1)."""
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def text_width(s, scale=1):
    if not s:
        return 0
    return sum(len(font.glyph(c)[0]) + font.SPACING for c in s) * scale - font.SPACING * scale


def fit(s, max_w, scale=1):
    """Shorten s with '~' so it fits in max_w pixels."""
    s = s.upper()
    if text_width(s, scale) <= max_w:
        return s
    while s and text_width(s + "~", scale) > max_w:
        s = s[:-1]
    return s + "~"


class Canvas:
    def __init__(self):
        self.img = Image.new("RGB", (W, H), BLACK)
        self.d = ImageDraw.Draw(self.img)
        self._checker = _mask(["#." * (W // 2 + 1), ".#" * (W // 2 + 1)] * (H // 2 + 1), 1)
        self._stripes = None
        # A full-resolution photo (the camera), shown above the pixel art except
        # inside the `over` rectangles (logical px), where the pixel art stays on top.
        self.photo = None          # (PIL image at SCALE x, (x, y) in scaled px)
        self.over = []

    def keep_over_photo(self, x, y, w, h):
        self.over.append((x, y, w, h))

    def clear(self, color=BLACK):
        self.d.rectangle((0, 0, W - 1, H - 1), fill=color)

    def fill(self, x, y, w, h, color):
        if w > 0 and h > 0:
            self.d.rectangle((x, y, x + w - 1, y + h - 1), fill=color)

    def box(self, x, y, w, h, color):
        if w > 0 and h > 0:
            self.d.rectangle((x, y, x + w - 1, y + h - 1), outline=color)

    def hline(self, x, y, w, color):
        self.d.line((x, y, x + w - 1, y), fill=color)

    def vline(self, x, y, h, color):
        self.d.line((x, y, x, y + h - 1), fill=color)

    def dots(self, x, y, w, color, gap=2):
        for xx in range(x, x + w, gap):
            self.d.point((xx, y), fill=color)

    def dither(self, x, y, w, h, color):
        """Checkerboard fill: the 1-bit way to draw a lighter shade."""
        if w > 0 and h > 0:
            m = self._checker.crop(((x + y) % 2, 0, (x + y) % 2 + w, h))
            self.d.bitmap((x, y), m, fill=color)

    def bitmap(self, x, y, rows, color, scale=1):
        key = (tuple(rows), scale)
        if key not in _bitmap_cache:
            _bitmap_cache[key] = _mask(rows, scale)
        self.d.bitmap((x, y), _bitmap_cache[key], fill=color)
        return len(rows[0]) * scale

    # ---- depth --------------------------------------------------------------
    # A raised surface of depth d takes up (w+d) x (h+d): the extra pixels are
    # its shadow. A pressed one sinks d pixels into that space, so the two swap
    # without moving anything around them; callers shift the label by the
    # offset key() returns.

    def raised(self, x, y, w, h, face, hi=None, sh=None, d=1):
        hi, sh = hi or HI, sh or SH
        for i in range(1, d + 1):                       # cast shadow, down-right
            self.hline(x + i, y + h - 1 + i, w, DROP)
            self.vline(x + w - 1 + i, y + i, h, DROP)
        self.fill(x, y, w, h, face)
        self.hline(x, y, w, hi)                         # lit top and left edges
        self.vline(x, y, h, hi)
        self.vline(x + w - 1, y, h, sh)                 # shaded right edge
        self.hline(x, y + h - 1, w, sh)                 # shaded bottom edge, d thick
        for i in range(1, d):
            self.hline(x + 1, y + h - 1 - i, w - 2, _mix(face, sh))

    def pressed(self, x, y, w, h, face, sh=None, d=1):
        sh = sh or SH
        x, y = x + d, y + d                             # sunk into its own shadow
        self.fill(x, y, w, h, face)
        self.hline(x, y, w, sh)                         # inner shadow under the top edge...
        self.vline(x, y, h, sh)                         # ...and the left edge
        for i in range(1, d + 1):
            self.hline(x + 1, y + i, w - 1, _mix(face, sh) if i == 1 else _mix(face, _mix(face, sh)))
        if d > 1:                                       # light catching the far edges
            self.hline(x + 1, y + h - 1, w - 1, HI)
            self.vline(x + w - 1, y + 1, h - 1, HI)

    def key(self, x, y, w, h, down, face_up=None, face_down=ORANGE, d=1):
        """A key in a row of keys: dark when up, orange and sunk in when down.

        Returns how far the label should move (d when pressed, else 0).
        """
        if down:
            self.pressed(x, y, w, h, face_down, d=d)
        else:
            self.raised(x, y, w, h, face_up or KEY, KEY_HI, KEY_SH, d=d)
        return d if down else 0

    def key_anim(self, x, y, w, h, p, d=2, flash=0.0):
        """A key part-way between up (p=0) and pressed (p=1), for animating the press.

        flash (0-1) brightens the face, for the moment a key is activated.
        Returns how far the label should move.
        """
        off = int(round(p * d))
        face = lerp(KEY, ORANGE, p)
        if flash:
            face = lerp(face, HI, flash)
        if p < 0.5:
            self.raised(x + off, y + off, w, h, face, lerp(KEY_HI, HI, p), KEY_SH, d=d - off)
        else:
            self.pressed(x, y, w, h, face, d=off)
        return off

    def stripes(self, x, y, w, h, color, phase):
        """Diagonal stripes that move with phase: the 'working' look for a progress track."""
        if w <= 0 or h <= 0:
            return
        if self._stripes is None:
            rows = ["".join("#" if (xx + yy) % 6 < 2 else "." for xx in range(W + 12))
                    for yy in range(8)]
            self._stripes = _mask(rows, 1)
        ox = (-phase) % 6
        self.d.bitmap((x, y), self._stripes.crop((ox, 0, ox + w, h)), fill=color)

    def sunken(self, x, y, w, h, face=BLACK):
        """A well cut into the surface: shadow top-left, lit edge bottom-right."""
        self.fill(x, y, w, h, face)
        self.hline(x, y, w, DROP)
        self.vline(x, y, h, DROP)
        self.hline(x, y + h - 1, w, DIM)
        self.vline(x + w - 1, y, h, DIM)

    # ---- text -----------------------------------------------------------------

    def label_width(self, icon, s, scale=1, gap=3):
        w = text_width(str(s).upper(), scale)
        return w + (len(icon[0]) + gap if icon else 0)

    def label(self, x, y, icon, s, color, scale=1, icon_color=None, gap=3, align="left"):
        """Icon + text on one line, the icon centred on the text's height."""
        total = self.label_width(icon, s, scale, gap)
        if align == "right":
            x -= total
        elif align == "center":
            x -= total // 2
        if icon:
            self.bitmap(x, y + (font.HEIGHT * scale - len(icon)) // 2, icon, icon_color or color)
            x += len(icon[0]) + gap
        self.text(x, y, s, color, scale)
        return total

    def text(self, x, y, s, color, scale=1, align="left"):
        s = str(s).upper()
        w = text_width(s, scale)
        if align == "center":
            x -= w // 2
        elif align == "right":
            x -= w
        for ch in s:
            m = _glyph_mask(ch, scale)
            self.d.bitmap((x, y), m, fill=color)
            x += m.width + font.SPACING * scale
        return w


class FramebufferDisplay:
    """Writes a Canvas to the Linux framebuffer, scaled up to the panel size.

    Only the rows that changed since the last frame are written. The panel is
    fed over SPI with no tearing sync, so a full frame takes ~25 ms to arrive
    and shows a diagonal tear while it does; a band of a few rows arrives in a
    millisecond or two and doesn't visibly tear. The kernel driver sends just
    the rows a write touches.
    """

    def __init__(self, dev=None):
        import numpy as np

        self.np = np
        dev = dev or os.environ.get("APPLAUNCH_LINUX_FBDEV_DEVICE") or "/dev/fb0"
        # APPLaunch passes /dev/fb_lcd, a symlink; sysfs only knows the real name (fb0).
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
        self.scale = max(1, min(self.width // PANEL_W, self.height // PANEL_H))
        self.fb = open(dev, "r+b", buffering=0)
        self.prev = None              # last frame written, to find changed rows
        self.last_full = 0.0
        self.rows_written = 0         # stats, for measuring
        self.frames_written = 0

    def _pixels(self, canvas):
        np = self.np
        a = compose(canvas, self.scale).astype(np.uint16)
        h, w = a.shape[:2]
        if self.bpp == 16:
            px = ((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)
            px = px.astype("<u2")
        else:
            px = np.zeros((h, w, 4), dtype=np.uint8)
            px[..., 0] = a[..., 2]
            px[..., 1] = a[..., 1]
            px[..., 2] = a[..., 0]
        out = np.zeros((self.height, self.stride), dtype=np.uint8)
        rows = px.view(np.uint8).reshape(h, -1)
        ox = (self.width - w) // 2 * (self.bpp // 8)
        oy = (self.height - h) // 2
        out[oy:oy + h, ox:ox + rows.shape[1]] = rows
        return out

    def show(self, canvas):
        np = self.np
        import time
        out = self._pixels(canvas)
        if self.prev is None or time.monotonic() - self.last_full > 60:
            # A full frame now and then, in case anything else drew on the screen.
            y0, y1 = 0, self.height
            self.last_full = time.monotonic()
        else:
            changed = np.flatnonzero((out != self.prev).any(axis=1))
            if not len(changed):
                return                  # nothing moved: send nothing
            y0, y1 = int(changed[0]), int(changed[-1]) + 1
        self.fb.seek(y0 * self.stride)
        self.fb.write(out[y0:y1].tobytes())
        self.prev = out
        self.rows_written += y1 - y0
        self.frames_written += 1

    def close(self):
        try:
            self.fb.seek(0)
            self.fb.write(bytes(self.stride * self.height))
        finally:
            self.fb.close()
