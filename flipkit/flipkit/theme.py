"""Colour themes for every flipkit app.

Apps draw in the kit's normal palette (gfx: BLACK, ORANGE, WHITE...); the
theme swaps colours once, when a finished frame goes to the screen. So every
app follows the theme without changing a line, including high-resolution
layers (launcher icons, TrueType text). A real photo (camera, picture viewer)
sets canvas.photo_real and is left alone.

  orange    the normal look: orange ink on black
  inverted  Flipper style: black ink on an orange background, keys outlined,
            soft keys as plain labels
  glass     frosted dark tiles with soft corners and a hairline of light, white
            and grey text, one blue accent for the selected key

The choice lives in ~/.config/flipkit/theme (one word), so all apps share it;
each app notices a change within a second. FLIPKIT_THEME overrides it
(previews, uicheck).
"""

import os
import time

from PIL import Image, ImageChops

PATH = os.path.expanduser("~/.config/flipkit/theme")
NAMES = ("orange", "inverted", "glass")
CHOICES = ("orange", "inverted", "glass")   # offered in Settings
LABELS = {"orange": "ORANGE", "inverted": "INVERTED", "glass": "GLASS"}

_ORANGE = (255, 122, 24)
_LO = 0.299 * 255 + 0.587 * 122 + 0.114 * 24          # brightness of ORANGE

# Inverted, tuned by hand: each colour of the kit's palette -> its new role.
INVERTED = {
    (0, 0, 0): _ORANGE,               # BLACK background -> orange
    (255, 122, 24): (0, 0, 0),        # ORANGE ink -> black
    (255, 238, 220): (0, 0, 0),       # WHITE emphasis -> black
    (210, 96, 16): (96, 38, 0),       # MID secondary text -> dark brown
    (128, 56, 10): (178, 78, 8),      # DIM -> darker orange, still visible
    (58, 24, 2): (205, 92, 14),       # DROP shadow on the background -> deeper orange
    (42, 19, 3): _ORANGE,             # KEY face -> flat, same as the background...
    (112, 52, 10): (0, 0, 0),         # KEY_HI edge -> ...with a black outline
    (20, 9, 1): (0, 0, 0),            # KEY_SH edge -> black outline
    (255, 186, 124): (70, 34, 8),     # HI lit edge of an ink surface
    (150, 60, 4): (0, 0, 0),          # SH shaded edge
    (255, 64, 48): (165, 0, 0),       # RED
    (120, 220, 90): (0, 82, 12),      # GREEN
}


def _by_brightness(c):
    """Dark -> orange, orange and brighter -> black; red and green stay red and green."""
    r, g, b = c[:3]
    if b > 30 and r > 180 and g < 110:
        return (150, 0, 0)
    if g > r:
        return (0, 85, 15)
    v = min(1.0, max(0.0, (0.299 * r + 0.587 * g + 0.114 * b) / _LO))
    return tuple(int(round(x * (1 - v))) for x in _ORANGE)


def _inverted(c):
    return INVERTED.get(c[:3]) or _by_brightness(c)


_EQ = [[255 if i == v else 0 for i in range(256)] for v in range(256)]   # point() tables

# Glass: the ink turns white and grey; the brown structure colours vanish into
# the frosted tiles that gfx draws in this theme (Canvas._glass_panel).
GLASS = {
    (255, 122, 24): (232, 236, 242),  # ORANGE ink -> soft white
    (255, 238, 220): (255, 255, 255), # WHITE emphasis -> pure white
    (210, 96, 16): (128, 134, 146),   # MID secondary -> grey
    (128, 56, 10): (66, 70, 80),      # DIM -> dark grey
    (58, 24, 2): (0, 0, 0),           # DROP shadow -> none
    (42, 19, 3): (17, 18, 22),        # KEY face -> frost
    (112, 52, 10): (30, 32, 38),      # KEY_HI edge -> tile outline
    (20, 9, 1): (30, 32, 38),         # KEY_SH edge -> tile outline
    (255, 186, 124): (200, 205, 214), # HI -> light grey
    (150, 60, 4): (90, 94, 104),      # SH -> grey
}


def _glass(c):
    """Warm ink -> neutral grey of the same weight; red, green, blue and greys stay."""
    c = c[:3]
    d = GLASS.get(c)
    if d is not None:
        return d
    r, g, b = c
    if (b > 30 and r > 180 and g < 110) or g > r or b >= r - 12:
        return c
    v = min(1.0, (0.299 * r + 0.587 * g + 0.114 * b) / _LO)
    k = int(round(232 * v))
    return (k, k + int(4 * v), k + int(10 * v))


MAPS = {"orange": None, "inverted": _inverted, "glass": _glass}

_state = {"name": None, "checked": -1e9, "mtime": None}
_cache = {}           # theme -> {colour: colour}


def name():
    """The current theme (re-read from its file at most once a second)."""
    env = os.environ.get("FLIPKIT_THEME")
    if env:
        return env if env in MAPS else "orange"
    t = time.monotonic()
    if t - _state["checked"] >= 1.0:
        _state["checked"] = t
        try:
            m = os.stat(PATH).st_mtime
        except OSError:
            m = None
        if m != _state["mtime"] or _state["name"] is None:
            _state["mtime"] = m
            try:
                with open(PATH) as f:
                    n = f.read().strip()
            except OSError:
                n = "orange"
            _state["name"] = n if n in MAPS else "orange"
    return _state["name"]


def set_theme(n):
    """Save the theme for every app (they pick it up within a second)."""
    if n not in MAPS:
        raise ValueError(n)
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        f.write(n + "\n")
    os.replace(tmp, PATH)
    _state["checked"] = -1e9


def plain_softkeys():
    """Soft keys as plain labels (no key boxes) in this theme."""
    return name() in ("inverted", "glass")


def color(c):
    """One colour as the current theme shows it."""
    fn = MAPS.get(name())
    return tuple(c) if fn is None else fn(tuple(c))


def bg():
    return color((0, 0, 0))


_recent = {}         # (theme, size, content hash) -> themed image: unchanged frames are free


def apply(img, static=False):
    """img (RGB) as the current theme shows it. The same image when nothing changes.
    static: the image never changes (an icon), so its themed copy is kept on it."""
    n = name()
    fn = MAPS.get(n)
    if fn is None:
        return img
    memo = getattr(img, "_flipkit_theme", None) if static else None
    if memo is not None and memo[0] == n:
        return memo[1]
    if img.mode != "RGB":
        img = img.convert("RGB")
    key = (n, img.size, hash(img.tobytes()))
    out = _recent.get(key)
    if out is None:
        out = _swap(img, fn, _cache.setdefault(n, {}))
        if len(_recent) > 16:
            _recent.pop(next(iter(_recent)))
        _recent[key] = out
    if static:
        img._flipkit_theme = (n, out)
    return out


def apply_canvas(canvas):
    """A Canvas's pixel art as the theme shows it, except the pixels it keeps
    (Canvas.keep_colors: icons already drawn in this theme's own colours)."""
    img = apply(canvas.img)
    keep = getattr(canvas, "keep", None)
    if keep and img is not canvas.img:
        img = img.copy()
        for x, y, m in keep:
            img.paste(canvas.img.crop((x, y, x + m.width, y + m.height)), (x, y), m)
    return img


def _lookup(c, fn, cmap):
    d = cmap.get(c)
    if d is None:
        d = cmap[c] = fn(c)
    return d


def _swap(img, fn, cmap):
    np = _numpy() if img.width * img.height > 20000 else None
    if np is not None:
        # Big layers (native-resolution text): one table lookup over the unique colours.
        a = np.asarray(img)
        k = (a[..., 0].astype(np.uint32) << 16) | (a[..., 1].astype(np.uint32) << 8) | a[..., 2]
        u, inv = np.unique(k.ravel(), return_inverse=True)
        lut = np.array([_lookup((int(v) >> 16, (int(v) >> 8) & 255, int(v) & 255), fn, cmap)
                        for v in u], dtype=np.uint8)
        return Image.fromarray(lut[inv].reshape(a.shape))
    colors = img.getcolors(256)
    if colors is None:
        # Many colours and no numpy: pixel by pixel.
        out = Image.new("RGB", img.size)
        out.putdata([_lookup(c, fn, cmap) for c in img.getdata()])
        return out
    # Few colours (the pixel-art canvas): one exact mask per colour, all in C.
    out = img.copy()
    chans = img.split()
    for _, c in colors:
        d = _lookup(c, fn, cmap)
        if d == c:
            continue
        m = None
        for ch, v in zip(chans, c):
            k = ch.point(_EQ[v])
            m = k if m is None else ImageChops.multiply(m, k)
        out.paste(d, (0, 0) + img.size, m)
    return out


def _numpy():
    """numpy if this process already uses it (the launcher stays without: 15 MB)."""
    import sys
    return sys.modules.get("numpy")
