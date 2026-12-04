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
MID = (210, 96, 16)       # secondary text: values, details

# Depth: light comes from the top-left.
HI = (255, 186, 124)      # lit edge of an orange surface
SH = (150, 60, 4)         # shaded edge of an orange surface
DROP = (58, 24, 2)        # shadow cast on the black background
KEY = (42, 19, 3)         # face of an unselected key
KEY_HI = (112, 52, 10)    # lit edge of an unselected key
KEY_SH = (20, 9, 1)       # shaded edge of an unselected key

# Glass theme: frosted dark tiles (neutral greys) and one blue accent.
FROST = (17, 18, 22)      # a key or row
FROST_CARD = (22, 23, 28) # a banner or dialog, floating a little higher
FROST_LIT = (34, 36, 44)  # a key on its way down
FROST_EDGE = (30, 32, 38) # its outline
FROST_TOP = (58, 61, 70)  # the hairline of light along its top
PILL = (44, 128, 245)     # the selected key
PILL_UP = (70, 152, 255)  # its lit upper half
PILL_TOP = (150, 198, 255)  # light on its top edge
PILL_LOW = (30, 100, 205)   # its darker bottom
PILL_EDGE = (20, 58, 120)   # the glass edge it stands on
SLAB = (40, 43, 52)       # the dark glass edge a tile stands on

_glyph_cache = {}
_bitmap_cache = {}

# Layout checking (flipkit.lint): when on, each Canvas notes where its text went
# and which boxes it had to stay in. Off on the device, where it costs nothing.
TRACE = False


_PAINT = (0, 0, 0, 0, "paint", 0, False)


def _glass():
    from . import theme
    return theme.name() == "glass"      # what covered text that no region owns


class _Region:
    """with c.region(...): text drawn inside must fit this box (see Canvas.region)."""
    __slots__ = ("c", "r")

    def __init__(self, c, r):
        self.c, self.r = c, r

    def __enter__(self):
        if self.c.marks is not None:
            self.c._regions.append(self.r)
        return self

    def __exit__(self, *exc):
        if self.c.marks is not None:
            self.c._regions.pop()


def _mask(rows, scale):
    w, h = max(len(r) for r in rows), len(rows)     # ragged rows: pad on the right
    img = Image.new("1", (w, h), 0)
    px = img.load()
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c == "#":
                px[x, y] = 1
    if scale != 1:
        img = img.resize((w * scale, h * scale), Image.NEAREST)
    return img


def _glyph_mask(ch, scale, keep_case=False):
    key = (ch, scale, keep_case)
    if key not in _glyph_cache:
        _glyph_cache[key] = _mask(font.glyph(ch, keep_case), scale)
    return _glyph_cache[key]


def compose(canvas, scale=SCALE):
    """The canvas scaled up, with its photo layer (if any) placed on top. -> numpy RGB array."""
    import numpy as np

    from . import theme
    a = np.asarray(theme.apply_canvas(canvas), dtype=np.uint8)
    if scale > 1:
        a = a.repeat(scale, axis=0).repeat(scale, axis=1)
    if canvas.photo is not None:
        photo, (px, py) = canvas.photo
        if not canvas.photo_real:                 # drawn text, not a picture: themed too
            photo = theme.apply(photo)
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
    from . import theme
    panel = Image.new("RGB", (PANEL_W * scale, PANEL_H * scale), theme.bg())
    panel.paste(art, ((PANEL_W - W) // 2 * scale, (PANEL_H - H) // 2 * scale))
    return panel


def _mix(a, b):
    return tuple((x + y) // 2 for x, y in zip(a, b))


def lerp(a, b, t):
    """Blend colour a toward b (t = 0..1)."""
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def text_width(s, scale=1, keep_case=False):
    if not s:
        return 0
    return (sum(len(font.glyph(c, keep_case)[0]) + font.SPACING for c in s) * scale
            - font.SPACING * scale)


def fit(s, max_w, scale=1, keep_case=False):
    """Shorten s with '~' so it fits in max_w pixels."""
    s = s if keep_case else s.upper()
    if text_width(s, scale, keep_case) <= max_w:
        return s
    while s and text_width(s + "~", scale, keep_case) > max_w:
        s = s[:-1]
    return s + "~"


def fit_middle(s, max_w, keep_case=True):
    """Shorten s from the middle, so its end (e.g. a file extension) stays visible."""
    s = s if keep_case else s.upper()
    if text_width(s, 1, keep_case) <= max_w:
        return s
    head, tail = s[:len(s) // 2], s[len(s) // 2:]
    while head and tail and text_width(head + "~" + tail, 1, keep_case) > max_w:
        if len(head) >= len(tail):
            head = head[:-1]
        else:
            tail = tail[1:]
    return head + "~" + tail


class Canvas:
    def __init__(self):
        self.img = Image.new("RGB", (W, H), BLACK)
        self.d = ImageDraw.Draw(self.img)
        self._checker = _mask(["#." * (W // 2 + 1), ".#" * (W // 2 + 1)] * (H // 2 + 1), 1)
        self._stripes = None
        # A full-resolution photo (the camera), shown above the pixel art except
        # inside the `over` rectangles (logical px), where the pixel art stays on top.
        self.photo = None          # (PIL image at SCALE x, (x, y) in scaled px)
        self.photo_real = False    # True: a real picture (camera), which themes leave alone
        self.keep = []             # (x, y, mask): pixels already in their final colours (icons)
        self.over = []
        self.marks = [] if TRACE else None    # text drawn, for flipkit.lint
        self._regions = []

    def region(self, x, y, w, h, name, pad=1, report_covered=False):
        """Declare a box that the text drawn inside it must fit, keeping pad px
        clear of its edges. Only used by flipkit.lint; free when it's off.
        report_covered: text this box's fills paint over is a fault (the
        soft-key bar hiding a screen's text), not just something underneath."""
        return _Region(self, (x, y, w, h, name, pad, report_covered))

    def _mark(self, x, y, w, h, s):
        self.marks.append({"s": s, "box": (x, y, x + w, y + h),
                           "region": self._regions[-1] if self._regions else None,
                           "regions": tuple(r[4] for r in self._regions), "under": None})

    def _cover(self, x, y, w, h):
        """A fill painted over earlier text: it's hidden now (a banner, the bar)."""
        reg = self._regions[-1] if self._regions else None
        for m in self.marks:
            if m["under"] is None and (reg is None or reg is not m["region"]):
                x0, y0, x1, y1 = m["box"]
                if x0 < x + w and x < x1 and y0 < y + h and y < y1:
                    m["under"] = reg or _PAINT

    def keep_over_photo(self, x, y, w, h):
        self.over.append((x, y, w, h))

    def clear(self, color=BLACK):
        self.d.rectangle((0, 0, W - 1, H - 1), fill=color)
        if self.marks is not None:
            self.marks.clear()

    def keep_colors(self, x, y, mask):
        """The pixels under mask (L, at x, y) are final: themes don't recolour them
        (an icon drawn in the theme's own colours). Later fills over them undo it."""
        self.keep.append((x, y, mask))

    def fill(self, x, y, w, h, color):
        if w > 0 and h > 0:
            self.d.rectangle((x, y, x + w - 1, y + h - 1), fill=color)
            if self.keep:
                self._unkeep(x, y, w, h)
            if self.marks is not None:
                self._cover(x, y, w, h)

    def _unkeep(self, x, y, w, h):
        for i, (kx, ky, m) in enumerate(self.keep):
            if kx < x + w and x < kx + m.width and ky < y + h and y < ky + m.height:
                m = m.copy()
                m.paste(0, (x - kx, y - ky, x - kx + w, y - ky + h))
                self.keep[i] = (kx, ky, m)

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
        if _glass():
            return self._glass_panel(x, y, w, h, face, hi, d)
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
        if _glass():
            return self._glass_pill(x, y, w, h, d)
        x, y = x + d, y + d                             # sunk into its own shadow
        self.fill(x, y, w, h, face)
        self.hline(x, y, w, sh)                         # inner shadow under the top edge...
        self.vline(x, y, h, sh)                         # ...and the left edge
        for i in range(1, d + 1):
            self.hline(x + 1, y + i, w - 1, _mix(face, sh) if i == 1 else _mix(face, _mix(face, sh)))
        if d > 1:                                       # light catching the far edges
            self.hline(x + 1, y + h - 1, w - 1, HI)
            self.vline(x + w - 1, y + 1, h - 1, HI)

    # ---- glass (theme "glass"): frosted dark tiles -------------------------
    # No bevels, no drop shadows: a surface is a flat near-black tile with soft
    # corners and a hairline of light along its top. The theme turns the ink
    # white and grey (flipkit.theme); the selected key is the only colour, a
    # flat blue pill.

    def _glass_panel(self, x, y, w, h, face, hi, d):
        accent = hi not in (KEY_HI, HI, ORANGE) and max(hi) - min(hi) > 60   # a banner's colour
        lit = face not in (BLACK, KEY) and face[0] > KEY[0]                    # key_anim, on its way down
        body = FROST_LIT if lit else (FROST_CARD if face == BLACK else FROST)
        # Thickness: the tile stands on a dark glass edge, d px deep (it sinks into it when pressed).
        for i in range(1, d + 1):
            edge = lerp(SLAB, BLACK, (i - 1) / max(1, d))
            self.hline(x + 1, y + h - 1 + i, w - 2 + (1 if i < d else 0), edge)
            self.vline(x + w - 1 + i, y + i + 1, h - 2, lerp(edge, BLACK, 0.3))
        # Light from above: lighter at the top, darker at the bottom.
        self.fill(x, y, w, h, body)
        third = max(1, (h - 2) // 3)
        self.fill(x + 1, y + 1, w - 2, third, lerp(body, FROST_TOP, 0.28))
        self.fill(x + 1, y + h - 1 - third, w - 2, third, lerp(body, BLACK, 0.35))
        self.box(x, y, w, h, lerp(hi, BLACK, 0.45) if accent else FROST_EDGE)
        self.hline(x + 2, y, w - 4, lerp(hi, WHITE, 0.2) if accent else FROST_TOP)   # light on the edge
        self.vline(x, y + 2, max(1, h // 2 - 2), lerp(FROST_TOP, body, 0.4))
        self._round(x, y, w, h)

    def _glass_pill(self, x, y, w, h, d):
        """The selected key: the same raised tile as the others (it doesn't sink),
        lit blue from above, on a blue-tinted glass edge."""
        for i in range(1, d + 1):
            edge = lerp(PILL_EDGE, BLACK, (i - 1) / max(1, d))
            self.hline(x + 1, y + h - 1 + i, w - 2 + (1 if i < d else 0), edge)
            self.vline(x + w - 1 + i, y + i + 1, h - 2, lerp(edge, BLACK, 0.3))
        self.fill(x, y, w, h, PILL)
        self.fill(x + 1, y + 1, w - 2, max(1, (h - 2) // 2), PILL_UP)
        self.hline(x + 2, y, w - 4, PILL_TOP)                       # light on the top edge
        self.hline(x + 1, y + h - 1, w - 2, PILL_LOW)
        self._round(x, y, w, h)

    def _round(self, x, y, w, h):
        """Soft corners: the corner pixels go back to the background."""
        for px, py in ((x, y), (x + w - 1, y), (x, y + h - 1), (x + w - 1, y + h - 1)):
            self.point(px, py, BLACK)

    def point(self, x, y, color):
        self.d.point((x, y), fill=color)

    def key(self, x, y, w, h, down, face_up=None, face_down=ORANGE, d=1):
        """A key in a row of keys: dark when up, orange and sunk in when down.

        Returns how far the label should move (d when pressed, else 0).
        """
        if _glass():                                    # glass keys light up, they don't sink
            if down:
                self._glass_pill(x, y, w, h, d)
            else:
                self.raised(x, y, w, h, face_up or KEY, KEY_HI, KEY_SH, d=d)
            return 0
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
        if _glass():                                    # lights up in place, no sinking
            if p >= 0.5:
                self._glass_pill(x, y, w, h, d)
            else:
                self.raised(x, y, w, h, lerp(KEY, ORANGE, p), KEY_HI, KEY_SH, d=d)
            return 0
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

    def label_width(self, icon, s, scale=1, gap=3, keep_case=False):
        s = str(s)
        w = text_width(s if keep_case else s.upper(), scale, keep_case)
        return w + (len(icon[0]) + gap if icon else 0)

    def label(self, x, y, icon, s, color, scale=1, icon_color=None, gap=3, align="left",
              keep_case=False):
        """Icon + text on one line, the icon centred on the text's height."""
        total = self.label_width(icon, s, scale, gap, keep_case)
        if align == "right":
            x -= total
        elif align == "center":
            x -= total // 2
        if icon:
            self.bitmap(x, y + (font.HEIGHT * scale - len(icon)) // 2, icon, icon_color or color)
            x += len(icon[0]) + gap
        self.text(x, y, s, color, scale, keep_case=keep_case)
        return total

    def text(self, x, y, s, color, scale=1, align="left", keep_case=False):
        """Draw s (upper-cased, unless keep_case: then lowercase has its own glyphs)."""
        s = str(s) if keep_case else str(s).upper()
        w = text_width(s, scale, keep_case)
        if align == "center":
            x -= w // 2
        elif align == "right":
            x -= w
        x0, gh = x, 0
        for ch in s:
            m = _glyph_mask(ch, scale, keep_case)
            self.d.bitmap((x, y), m, fill=color)
            x += m.width + font.SPACING * scale
            gh = max(gh, m.height)
        if self.marks is not None and s.strip():
            self._mark(x0, y, w, gh, s)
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
        self.dark = False             # off() drew black and nothing since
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
        from . import theme
        r, g, b = theme.bg()
        if (r, g, b) != (0, 0, 0):                # the border round the safe area
            one = ([((g >> 2) << 5 | (b >> 3)) & 255, (r >> 3) << 3 | (g >> 5)] if self.bpp == 16
                   else [b, g, r, 0])
            row = np.array(one * self.width, dtype=np.uint8)
            out[:, :row.size] = row
        rows = px.view(np.uint8).reshape(h, -1)
        ox = (self.width - w) // 2 * (self.bpp // 8)
        oy = (self.height - h) // 2
        out[oy:oy + h, ox:ox + rows.shape[1]] = rows
        return out

    def show(self, canvas):
        np = self.np
        import time
        out = self._pixels(canvas)
        self.dark = False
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

    def off(self):
        """Screen off: black pixels (the backlight can't go fully dark). The
        next show() after this sends a whole frame."""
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
