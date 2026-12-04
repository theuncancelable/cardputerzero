"""Apps' own icons (from their .desktop Icon= files), never recoloured.

The user's own apps have hand-drawn glyphs (customicons) drawn in the theme's
colours or their own colour; every other app (store apps, M5's, ZeroDesk)
always shows its real icon, crisp at the panel's full resolution.

- "small": 20x20 canvas px (pixel art scaled by a whole factor stays crisp)
- "full":  40x40, the panel's real resolution, drawn over the pixel art
Both RGBA: the icon's own transparency lets the key show through.
"""

import hashlib
import logging
import os

from PIL import Image

from flipkit.gfx import SCALE

SIZE = 20                       # canvas px
STYLES = ("theme", "color")     # Settings > Icons: how the user's own apps are drawn
OLD_STYLES = {"orange": "theme", "photo": "theme", "original": "theme"}   # older versions' names

log = logging.getLogger("fliplaunch.icons")


def _load(path):
    im = Image.open(path)
    im.draft("RGB", (128, 128))          # JPEGs decode smaller; PNGs ignore it
    return im.convert("RGBA")


def _scale(im, n):
    """To n x n: by a whole factor with NEAREST when it's pixel art at a multiple
    of n (crisp, no new colours), else smoothly."""
    if im.size == (n, n):
        return im
    if im.width == im.height and (im.width % n == 0 or n % im.width == 0):
        return im.resize((n, n), Image.NEAREST)
    return im.resize((n, n), Image.LANCZOS)


def convert(path, kind):
    return _scale(_load(path), SIZE * SCALE if kind == "full" else SIZE)


class IconCache:
    def __init__(self, cache_dir):
        self.dir = cache_dir
        self.mem = {}

    def get(self, path, style):
        """The app's own icon (PIL RGBA, kind "small" or "full"), or None."""
        if not path:
            return None
        key = (path, style)
        if key in self.mem:
            return self.mem[key]
        img = None
        try:
            st = os.stat(path)
            h = hashlib.sha1(("%s|%d|%d|%s|3" % (path, st.st_mtime_ns, st.st_size, style))
                             .encode()).hexdigest()[:20]
            cached = os.path.join(self.dir, h + ".png")
            try:
                img = Image.open(cached).convert("RGBA")
            except OSError:
                img = convert(path, style)
                try:
                    os.makedirs(self.dir, exist_ok=True)
                    img.save(cached)
                except OSError as e:
                    log.info("icon cache: %s", e)
        except Exception as e:                  # a broken icon must not break the launcher
            log.info("icon %s: %s", path, e)
            img = None
        if len(self.mem) > 200:
            self.mem.clear()
        self.mem[key] = img
        return img
