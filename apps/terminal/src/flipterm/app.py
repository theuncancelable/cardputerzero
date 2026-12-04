"""Terminal: bash on the CardputerZero, in the kit's look.

The home screen is the terminal itself, drawn at the panel's native 320 px
(53x18, or 40x12 / 26x9 in the bigger sizes) above the kit's soft-key bar.
Every key goes to the shell; Fn+H, the soft keys on Fn+4..8 and the dialogs
are the kit's.
"""

import time

from flipkit import icons
from flipkit.gfx import BLACK, H, SCALE, W, fit
from flipkit.ui import BAR_H, SLOT, SOFT_W, App, Confirm

from . import display as disp
from .glyphs import FONTS
from .keys import ctrl_of
from .term import Stream, TermScreen
from .view import TermView

TERM_H = disp.OY + (H - BAR_H) * SCALE        # panel rows above the soft-key bar: 146
KEEP_AWAKE = 30.0                             # s the screen stays on after output


def geometry(font):
    return disp.PW // font.cw, TERM_H // font.ch       # columns, rows


class TermApp(App):
    TITLE = "TERMINAL"
    HELP = (
        ("CTRL+KEY", "CONTROL CODES"),
        ("SYM+KEY", "SYMBOLS"),
        ("ESC", "TO THE SHELL"),
        ("FN+1-3", "F1-F3"),
        ("FN+9 0", "F9 F10"),
        ("FN+4", "CTRL FOR NEXT KEY"),
        ("FN+5", "ESC"),
        ("FN+6", "SCROLL BACK"),
        ("FN+7", "TEXT SIZE"),
        ("FN+8", "CLOSE TERMINAL"),
        ("EXIT", "CLOSES IT TOO"),
    )
    SCROLL_HELP = (
        ("UP DOWN", "ONE LINE"),
        ("FN+4 5", "PAGE UP / DOWN"),
        ("ESC FN+8", "BACK TO THE SHELL"),
        ("TYPING", "BACK, AND TYPES"),
    )

    def __init__(self, font=0):
        super().__init__()
        self.font_i = font if 0 <= font < len(FONTS) else 0
        cols, rows = geometry(FONTS[self.font_i])
        self.screen = TermScreen(cols, rows)
        self.stream = Stream(self.screen)
        self.view = TermView(disp.PW, TERM_H)
        self.view.set_font(FONTS[self.font_i], cols, rows)
        self.shell = None
        self.screen.reply = lambda s: self.shell and self.shell.write(s)
        self.scroll = 0               # lines looked back into the scrollback (0: live)
        self.ctrl = False             # sticky Ctrl from the soft key
        self.last_output = -1e9
        self.slept = False            # the screen went off: output doesn't turn it back on
        self.pending = False          # new output not drawn yet
        self.full = True              # redraw every row
        self._cursor = None           # (row, col) drawn last
        self._banner = None
        draw = self.overlay.draw

        def banner(c):
            self._banner = draw(c)
            return self._banner
        self.overlay.draw = banner

    # ---- the shell ----------------------------------------------------------

    def attach(self, shell):
        self.shell = shell

    def feed(self, data):
        before = len(self.screen.history)
        self.stream.feed(data)
        if self.scroll:              # looking back: keep the same lines in view
            added = len(self.screen.history) - before
            self.scroll = min(len(self.screen.history), self.scroll + max(0, added))
            self.full = True
        self.last_output = time.monotonic()
        self.pending = True

    def send(self, t):
        if t and self.shell:
            self.shell.write(t)

    # ---- size ---------------------------------------------------------------

    @property
    def font(self):
        return FONTS[self.font_i]

    def next_font(self, _app=None):
        self.font_i = (self.font_i + 1) % len(FONTS)
        cols, rows = geometry(self.font)
        self.screen.resize(rows, cols)
        self.view.set_font(self.font, cols, rows)
        if self.shell:
            self.shell.resize(rows, cols)
        self.full = True
        self.scroll = 0
        self.set_setting("size", self.font_i)
        self.toast("%d X %d" % (cols, rows))

    # ---- soft keys ------------------------------------------------------------

    def home_softkeys(self, st):
        if self.scroll:
            return [("", icons.ARROW_UP, lambda a: a.scroll_by(-self.page())),
                    ("", icons.ARROW_DOWN, lambda a: a.scroll_by(self.page())),
                    None, None,
                    ("", icons.BACK, lambda a: a.scroll_by(10 ** 9))]
        return [("CTRL", None, lambda a: a.toggle_ctrl()),
                ("ESC", None, lambda a: a.send("\x1b")),
                ("", icons.ARROW_UP, lambda a: a.scroll_by(-self.page())),
                ("FONT", None, self.next_font),
                ("", icons.BACK, lambda a: a.ask_exit())]

    def toggle_ctrl(self):
        self.ctrl = not self.ctrl

    def ask_exit(self):
        self.push(Confirm("CLOSE TERMINAL?", "THE SHELL WILL END",
                          lambda a: setattr(a, "quit", True)))

    def page(self):
        return max(1, self.screen.lines - 2)

    def scroll_by(self, n):
        """n < 0: further back. Scrolling to the bottom ends it."""
        old = self.scroll
        self.scroll = max(0, min(len(self.screen.history), self.scroll - n))
        if self.scroll != old:
            self.full = True

    # ---- keys -----------------------------------------------------------------

    def help_rows(self, screen=None):
        if screen is not None:
            return super().help_rows(screen)
        rows = list(self.SCROLL_HELP if self.scroll else self.HELP)
        rows.append(("FN+H", "THIS HELP"))
        return rows

    def wants_text(self):
        return not self.stack

    def home_key(self, k):
        t = k.term
        if self.scroll:
            if k == "up":
                return self.scroll_by(-1)
            if k == "down":
                return self.scroll_by(1)
            if t in ("\x1b[5~", "\x1b[5;2~"):
                return self.scroll_by(-self.page())
            if t in ("\x1b[6~", "\x1b[6;2~"):
                return self.scroll_by(self.page())
            self.scroll_by(10 ** 9)                 # back to the shell...
            if k == "back":
                return                              # ...and ESC stops there
        elif t == "\x1b[5;2~":                      # Shift+PgUp
            return self.scroll_by(-self.page())
        if t is None:
            return
        if self.ctrl:
            t = ctrl_of(t)
            self.ctrl = False
        self.send(t)

    def press(self, k):
        off = self.backlight_level() == 0
        self.wake()
        self.slept = False
        if not off:
            self.ui_sound(k)
            self.key(k)

    # ---- no wipes: the terminal is drawn outside the kit canvas ----------------

    def push(self, screen):
        super().push(screen)
        self.trans = None

    def pop(self):
        super().pop()
        self.trans = None
        self.full = True

    def pop_all(self):
        super().pop_all()
        self.trans = None
        self.full = True

    # ---- sleep ----------------------------------------------------------------

    def backlight_level(self):
        if not self.slept and time.monotonic() - self.last_output < KEEP_AWAKE:
            return 1.0
        level = super().backlight_level()
        if level == 0:
            self.slept = True
        return level

    def busy(self):
        return False

    # ---- drawing ----------------------------------------------------------------

    def render(self):
        self._banner = None
        c = super().render()
        if not self.stack:
            if self.ctrl:                           # the sticky Ctrl key stays pressed in
                y = H - BAR_H
                cx = W // 2 - 2 * SLOT
                o = c.key(cx - SOFT_W // 2, y, SOFT_W, BAR_H - 1, True, d=1)
                c.text(cx + o, y + 1 + o, fit("CTRL", SOFT_W - 2), BLACK, align="center")
            self.update_view()
        return c

    def picture(self, c):
        """The whole panel for canvas c."""
        if self.stack:
            return disp.panel(c)
        return disp.panel(c, self.view.img, [self._banner] if self._banner else [])

    def update_view(self):
        s, v = self.screen, self.view
        if self.scroll:
            if self.full or s.dirty:
                hist = s.history
                n = len(hist)
                start = n - self.scroll
                for y in range(s.lines):
                    i = start + y
                    v.draw_row(y, hist[i] if i < n else s.buffer[i - n])
                v.scrollbar(start, s.lines, n + s.lines)
                s.dirty.clear()
                self.full = False
                self._cursor = None
            return
        cur = None
        if not s.cursor.hidden:
            cur = (min(s.cursor.y, s.lines - 1), min(s.cursor.x, s.columns - 1))
        rows = set(range(s.lines)) if self.full else set(s.dirty)
        if cur != self._cursor:
            for p in (cur, self._cursor):
                if p is not None:
                    rows.add(p[0])
        for y in sorted(rows):
            if y < s.lines:
                v.draw_row(y, s.buffer[y], cur[1] if cur and cur[0] == y else None)
        s.dirty.clear()
        self._cursor = cur
        self.full = False
