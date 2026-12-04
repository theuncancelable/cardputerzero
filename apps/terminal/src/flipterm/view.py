"""Drawing the emulator's cells at the panel's native resolution, one row at a time.

Colours: the eight ANSI colours become the kit's warm palette (yellow is the
kit's orange, red and green its own), plain text is the kit's white and bold
plain text its orange. Reverse video on plain text is black on orange, the
kit's "selected" look (nano's title bar, less's prompt). 256-colour and
true-colour values pass through as they are.
"""

from PIL import Image, ImageDraw

from flipkit.gfx import BLACK, DIM, GREEN, HI, ORANGE, RED, WHITE

# name: (normal, bright)
ANSI = {
    "black": ((64, 40, 24), (128, 96, 72)),
    "red": ((230, 56, 40), RED),
    "green": ((96, 196, 72), GREEN),
    "brown": (ORANGE, HI),
    "yellow": (ORANGE, HI),
    "blue": ((92, 132, 245), (140, 176, 255)),
    "magenta": ((214, 92, 190), (244, 146, 226)),
    "cyan": ((64, 190, 196), (124, 232, 232)),
    "white": ((205, 192, 180), WHITE),
}
ORDER = ("black", "red", "green", "brown", "blue", "magenta", "cyan", "white")
BG_ANSI = {"black": BLACK, **{k: v[0] for k, v in ANSI.items() if k != "black"}}
FG_DEFAULT = WHITE
FG_BOLD = ORANGE
CURSOR = ORANGE

# pyte reports the 256-colour palette's first 16 entries as these hex strings.
_XTERM16 = ["000000", "cd0000", "00cd00", "cdcd00", "0000ee", "cd00cd", "00cdcd", "e5e5e5",
            "7f7f7f", "ff0000", "00ff00", "ffff00", "5c5cff", "ff00ff", "00ffff", "ffffff"]
HEX16 = {h: (ORDER[i % 8], i >= 8) for i, h in enumerate(_XTERM16)}


def _hex(h):
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except (ValueError, IndexError):
        return None


_color_cache = {}


def colors(ch):
    """(fg, bg) RGB for a pyte Char."""
    key = (ch.fg, ch.bg, ch.bold, ch.reverse)
    got = _color_cache.get(key)
    if got is not None:
        return got
    fg_default = ch.fg == "default"
    bg_default = ch.bg == "default"
    if fg_default:
        fg = FG_BOLD if ch.bold else FG_DEFAULT
    elif ch.fg in ANSI:
        fg = ANSI[ch.fg][1 if ch.bold else 0]
    elif ch.fg in HEX16:
        name, bright = HEX16[ch.fg]
        fg = ANSI[name][1 if bright or ch.bold else 0]
    else:
        fg = _hex(ch.fg) or FG_DEFAULT
    if bg_default:
        bg = BLACK
    elif ch.bg in BG_ANSI:
        bg = BG_ANSI[ch.bg]
    elif ch.bg in HEX16:
        name, bright = HEX16[ch.bg]
        bg = BG_ANSI[name] if not bright else ANSI[name][1]
    else:
        bg = _hex(ch.bg) or BLACK
    if ch.reverse:
        if fg_default and bg_default:
            fg, bg = BLACK, ORANGE
        else:
            fg, bg = bg, fg
    if len(_color_cache) > 4096:
        _color_cache.clear()
    _color_cache[key] = (fg, bg)
    return fg, bg


class TermView:
    """The terminal's picture (w x h px), redrawn row by row."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = Image.new("RGB", (w, h), BLACK)
        self.d = ImageDraw.Draw(self.img)
        self.font = None
        self.ox = self.oy = 0
        self.drawn_rows = 0          # stats

    def set_font(self, font, cols, rows):
        self.font = font
        self.cols, self.rows = cols, rows
        self.ox = (self.w - cols * font.cw) // 2
        self.oy = (self.h - rows * font.ch) // 2
        self.d.rectangle((0, 0, self.w - 1, self.h - 1), fill=BLACK)

    def draw_row(self, y, line, cursor_x=None):
        """Row y of the grid from a pyte line (dict x -> Char); cursor_x: block cursor there."""
        f, d = self.font, self.d
        cw, chh = f.cw, f.ch
        py = self.oy + y * chh
        x0 = self.ox
        d.rectangle((0, py, self.w - 1, py + chh - 1), fill=BLACK)
        default = line.default if hasattr(line, "default") else None
        # Background runs first, then the glyphs over them.
        run_start, run_bg = 0, BLACK
        cells = []
        for x in range(self.cols):
            ch = line.get(x, default) if default is not None else line.get(x)
            if ch is None:
                fg, bg, data, under = FG_DEFAULT, BLACK, " ", False
            else:
                fg, bg = colors(ch)
                data, under = ch.data, ch.underscore
            if x == cursor_x:
                fg, bg = BLACK, CURSOR
            if bg != run_bg:
                if run_bg != BLACK and x > run_start:
                    d.rectangle((x0 + run_start * cw, py, x0 + x * cw - 1, py + chh - 1),
                                fill=run_bg)
                run_start, run_bg = x, bg
            if data and data != " ":
                cells.append((x, data, fg))
            if under:
                d.line((x0 + x * cw, py + chh - 1, x0 + x * cw + cw - 1, py + chh - 1), fill=fg)
        if run_bg != BLACK:
            d.rectangle((x0 + run_start * cw, py, x0 + self.cols * cw - 1, py + chh - 1),
                        fill=run_bg)
        for x, data, fg in cells:
            m = f.mask(data[0])
            if m is not None:
                d.bitmap((x0 + x * cw, py), m, fill=fg)
        self.drawn_rows += 1

    def scrollbar(self, top, shown, total):
        """A thin bar on the right edge while looking back through the scrollback."""
        x = self.w - 1
        self.d.line((x, 0, x, self.h - 1), fill=BLACK)
        if total <= shown:
            return
        h = max(4, self.h * shown // total)
        y = (self.h - h) * top // max(1, total - shown)
        self.d.line((x, y, x, y + h - 1), fill=ORANGE)
        self.d.point((x, 0), fill=DIM)
