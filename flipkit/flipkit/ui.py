"""Screens and widgets in the Flipper / MK4S pixel-art style, drawn on the
W x H safe-area canvas (2x on the device).

Depth: light comes from the top-left. Keys are raised (lit top-left edge,
shaded bottom-right edge, drop shadow); the selected key is pressed in.

Animation: screens wipe in and out under a lit edge, dialogs unfold from a
line, keys sink and spring back, banners open from their centre line. The
panel has no tearing sync, so every animation changes only a band of rows
per frame. The app only draws fast while something moves (App.frame_interval).

No permanent header or toolbar: the one permanent element is the soft-key
bar along the bottom, five labels above the physical keys 4-8.

An app subclasses App and fills in the hooks (state, update, draw_home,
home_key, home_softkeys); its other screens are objects with
draw(app, c, st), key(app, k), busy(), softkeys(app, st) and modal.
"""

import math
import time

from . import anim, icons
from .anim import Tween, ease_out, now, since
from .device import NoDevice
from .gfx import (BLACK, DIM, DROP, GREEN, H, HI, KEY, KEY_HI, KEY_SH, MID, ORANGE, RED, SCALE, SH,
                  W, WHITE, Canvas, compose, fit, lerp, text_width)

# ---- soft-key bar ----
# Five labels along the bottom, each sitting right above one of the number keys
# 4-8 under the screen (measured from the device: ~28 logical px apart, centred).
SOFTKEYS = True
BAR_H = 10            # 9px keys + 1px shadow
SLOT = 28             # distance between the physical keys, in canvas px
SOFT_W = 26           # width of one soft key


def AH():
    """Height available to a screen's content (above the soft-key bar)."""
    return H - BAR_H if SOFTKEYS else H


def set_softkeys(on):
    global SOFTKEYS
    SOFTKEYS = bool(on)


# Animation timings (seconds). The panel tears on big full-screen motion (SPI,
# no sync), so animations are chosen to change only a few rows per frame:
# wipes instead of slides, a dialog that unfolds from a line, instant scroll.
WIPE = 0.20        # screen push / pop
UNFOLD = 0.18      # dialog rolling down from its top edge
PRESS = 0.09       # key sinking / springing back
FLASH = 0.15       # key lighting up when activated

HINT_SECONDS = 3.5
TOAST_SECONDS = 2.5
ALERT_SECONDS = 10      # something happened that the user should see
DIM_AFTER = 30          # the backlight dims this long before sleep (or halfway, if sooner)
DIM_LEVEL = 0.2


def wrap(s, max_w, max_lines=2):
    """Split s into at most max_lines lines that fit max_w pixels."""
    lines, cur = [], ""
    for word in s.upper().split():
        test = (cur + " " + word).strip()
        if text_width(test) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines - 1] + [" ".join(lines[max_lines - 1:])]
    return [fit(line, max_w) for line in lines]


def _leave(app, screen):
    if hasattr(screen, "on_exit"):
        screen.on_exit(app)


class Overlay:
    """A banner in the middle of the screen for a moment: unfolds from its
    centre line, holds, folds back. Any key dismisses it early.

    "TITLE: DETAIL" texts get the title in the message colour and the detail
    under it in white; a short text with no detail is drawn twice as big.
    """

    OPEN = 0.14       # unfolding / folding back

    def __init__(self):
        self.text = ""
        self.color = ORANGE
        self.icon = None
        self.until = 0.0
        self.t_in = -1e9
        # Optional: () -> (top, bottom) rows the banner is centred in,
        # e.g. the gap between a screen's header lines and its footer.
        self.band = None

    def show(self, text, seconds, color=ORANGE, icon=None):
        if not self.visible or now() > self.until:   # unfold, unless it's already open
            self.t_in = now()
        self.text, self.color, self.icon = text, color, icon
        self.until = now() + seconds

    def dismiss(self):
        if now() < self.until:
            self.until = now()

    @property
    def visible(self):
        return now() < self.until + self.OPEN

    @property
    def moving(self):
        t = now()
        return t - self.t_in < self.OPEN or self.until <= t < self.until + self.OPEN

    def _layout(self):
        pad, w = 5, W - 14
        iw = 14 + 7 if self.icon else 0
        tw = w - 2 * pad - iw
        title, _, detail = self.text.partition(": ")
        if not detail and text_width(title, 2) <= tw:
            lines = [(title, 2, self.color)]
        else:
            lines = [(t, 1, self.color) for t in wrap(title, tw, 2)]
            lines += [(t, 1, WHITE) for t in wrap(detail, tw, 2)] if detail else []
        text_h = sum(14 if s == 2 else 7 for _, s, _ in lines) + 4 * (len(lines) - 1)
        h = max(text_h, 14 if self.icon else 0) + 2 * pad + 2
        return w, h, pad, iw, lines, text_h

    def _draw_card(self, c, x, y, w, h, pad, iw, lines, text_h):
        x0, y0, x1, y1 = self._clear(x, y, w, h)
        with c.region(x, y, w, h, "banner", pad=2):
            c.fill(x0, y0, x1 - x0, y1 - y0, BLACK)          # a black margin round the card
            sh = lerp(self.color, BLACK, 0.6)
            c.raised(x, y, w, h, BLACK, self.color, sh, d=2)
            c.hline(x + 1, y + 1, w - 2, lerp(self.color, BLACK, 0.75))   # soft inner bevel
            inner = h - 2
            if self.icon:
                ih = len(self.icon) * 2
                c.bitmap(x + pad, y + 1 + (inner - ih) // 2, self.icon, self.color, scale=2)
            tx, ty = x + pad + iw, y + 1 + (inner - text_h) // 2
            for t, scale, color in lines:
                c.text(tx, ty, t, color, scale)
                ty += (14 if scale == 2 else 7) + 4

    def _top(self, h):
        if self.band:
            top, bottom = self.band()
            return (top + bottom - (h + 2)) // 2
        return (AH() - (h + 2)) // 2

    MARGIN = 3        # black px kept round the card (it has a 2px shadow right/below)

    def _clear(self, x, y, w, h):
        """The rectangle blacked out behind the card: the card, its shadow and a
        small margin. Only this, so the screen around a banner stays visible."""
        m = self.MARGIN
        return max(0, x - m), max(0, y - m), min(W, x + w + 2 + m), min(AH(), y + h + 2 + m)

    def draw(self, c):
        """Draw it; returns the rectangle it covers (for keeping it over the camera)."""
        w, h, pad, iw, lines, text_h = self._layout()
        x, y = (W - w) // 2, self._top(h)
        shown = ease_out(since(self.t_in) / self.OPEN)
        if now() > self.until:
            shown *= 1 - ease_out((now() - self.until) / self.OPEN)
        x0, y0, x1, y1 = self._clear(x, y, w, h)
        if shown >= 1:
            self._draw_card(c, x, y, w, h, pad, iw, lines, text_h)
            return (x0, y0, x1 - x0, y1 - y0)
        # Unfolding: only a band around the centre line, opening up and down,
        # with lit edges at the fold, so few rows change per frame.
        tmp = Canvas()
        tmp.img.paste(c.img)
        self._draw_card(tmp, x, y, w, h, pad, iw, lines, text_h)
        strip = y1 - y0
        band = max(2, int(round(strip * shown)))
        top = y0 + (strip - band) // 2
        c.img.paste(tmp.img.crop((x0, top, x1, top + band)), (x0, top))
        if band < strip - 2:                             # lit fold edges while it opens
            c.hline(x, top, w, self.color)
            c.hline(x, top + band - 1, w, self.color)
        return (x0, top, x1 - x0, band)


class App:
    """The screen stack, soft keys, banner, sleep and frame pacing.

    Subclass it and fill in the hooks below; run it with flipkit.run.run(app).
    """

    TITLE = "HELP"                             # heading of the Fn+H help screen
    # Fn+H help: (keys, what they do) rows for the home screen. A screen can set
    # its own HELP the same way; the kit adds the common rows (4-8, ESC, Fn+H).
    # Keys are not announced anywhere else: no start-up banner, no key lists.
    HELP = ()
    HINTS = None                               # legacy: banner for an unused key (prefer HELP)
    START_HINT = None                          # legacy: banner at start-up (don't: use HELP)
    KEEP_BANNER = ()                           # actions that don't put the banner away
                                               # (e.g. volume keys whose banner shows the level)

    def __init__(self):
        self.stack = []               # pushed screens (menus, dialogs)
        self.overlay = Overlay()
        self.quit = False
        self.trans = None             # running screen transition
        self._wipe_cache = (None, None, None)   # (start, top, bottom) pictures during a wipe
        self._interval = anim.IDLE
        self._esc_at = 0.0
        self._soft_hit = (None, -1e9)   # which soft key was pressed, and when
        self.save_setting = lambda key, value: None   # set by the app runner
        self.device = NoDevice()      # backlight, battery, speaker (set by the app runner)
        self.settings = {"sleep": 120, "alert_sound": True}
        self.last_input = time.monotonic()
        if self.START_HINT:
            self.overlay.show(self.START_HINT if SOFTKEYS else (self.HINTS or self.START_HINT), 4)

    # ---- hooks for the app --------------------------------------------------

    def state(self):
        """The app's data, passed to every draw (None if it doesn't need one)."""
        return None

    def update(self, st):
        """Once per frame, before drawing: notice changes, raise alerts."""

    def draw_home(self, c, st):
        """The screen under the stack."""

    def home_key(self, k):
        """A key on the home screen. ESC twice quits; anything unknown points to Fn+H."""
        if k == "back":
            if now() - self._esc_at < 2:
                self.quit = True
            else:
                self._esc_at = now()
                self.overlay.show("ESC AGAIN TO EXIT", 2)
        elif self.HELP or not self.HINTS:
            self.overlay.show("FN+H FOR HELP", 2)
        else:
            self.overlay.show(self.HINTS, HINT_SECONDS)

    def home_softkeys(self, st):
        return [None, None, None, None, None]

    def busy(self):
        """True while the home screen animates (draws at full speed)."""
        return False

    def ambient(self, st, screen):
        """True for calm live animations (8 fps instead of 1)."""
        return False

    # ---- navigation (animated) ------------------------------------------------

    def push(self, screen):
        old = list(self.stack)
        self.stack.append(screen)
        if hasattr(screen, "on_enter"):
            screen.on_enter(self)
        if not screen.modal:          # dialogs animate themselves (they roll down)
            self.trans = ("push", old, now())

    def pop(self):
        old = list(self.stack)
        _leave(self, self.stack.pop())
        if not old[-1].modal:
            self.trans = ("pop", old, now())

    def pop_all(self):
        old = list(self.stack)
        while self.stack:
            _leave(self, self.stack.pop())
        self.trans = ("pop", [s for s in old if not s.modal], now())

    def shutdown(self):
        """Leaving the app: let open screens clean up (e.g. switch a camera back off)."""
        while self.stack:
            _leave(self, self.stack.pop())

    # ---- soft keys ------------------------------------------------------------

    def softkeys(self):
        """The five soft keys for whatever is on screen: (label, icon, action) or None.
        An action is a key name or a function of the app."""
        st = self.state()
        if self.stack:
            fn = getattr(self.stack[-1], "softkeys", None)
            return fn(self, st) if fn else [("", icons.BACK, "back"), None, None, None, None]
        return self.home_softkeys(st)

    def set_setting(self, key, value):
        self.settings[key] = value
        self.save_setting(key, value)

    # ---- sleep ----------------------------------------------------------------

    def backlight_level(self):
        """1 normally, dimmed after a while without keys, 0 (off) after the
        sleep time. A screen with keep_awake = True keeps it on."""
        after = self.settings.get("sleep", 120)
        screen = self.stack[-1] if self.stack else None
        if not after or getattr(screen, "keep_awake", False):
            return 1.0
        idle = time.monotonic() - self.last_input
        if idle >= after:
            return 0.0
        if idle >= min(DIM_AFTER, after / 2):
            return DIM_LEVEL
        return 1.0

    def wake(self):
        self.last_input = time.monotonic()

    def press(self, k):
        """A key from the keyboard. If the screen was off, it only wakes it."""
        off = self.backlight_level() == 0
        self.wake()
        if not off:
            self.ui_sound(k)
            self.key(k)

    # A UI sound for each kind of key (flipkit.sound; its volume is shared by every
    # app, set in the launcher). An app can quiet some with its own dict.
    KEY_SOUNDS = {"up": "move", "down": "move", "left": "move", "right": "move",
                  "plus": "move", "minus": "move",
                  "ok": "ok", "s0": "ok", "s1": "ok", "s2": "ok", "s3": "ok", "s4": "ok",
                  "help": "ok", "back": "back", "del": "type", "fdel": "type"}

    def ui_sound(self, k):
        name = self.KEY_SOUNDS.get(str(k)) or ("type" if str(k).startswith("ch:") else None)
        if name:
            from . import sound
            sound.play(name)

    # ---- messages -------------------------------------------------------------

    def toast(self, text, color=ORANGE, icon=None):
        self.overlay.show(text, TOAST_SECONDS, color, icon)
        from . import sound
        sound.play("toast")

    def alert(self, text, color, icon, chime=None):
        """Something happened: wake the screen, say it, chime ("done", "alert", "error")."""
        self.wake()
        self.overlay.show(text, ALERT_SECONDS, color, icon)
        if chime and self.settings.get("alert_sound", True):
            self.device.speaker.chime(chime)

    # ---- input --------------------------------------------------------------

    def key(self, k):
        if k not in self.KEEP_BANNER:
            self.overlay.dismiss()        # any key puts the banner away
        top = self.stack[-1] if self.stack else None
        if k == "help":                   # Fn+H, from anywhere: open or close the help
            if isinstance(top, HelpScreen):
                self.pop()
            else:
                self.push(HelpScreen(getattr(top, "TITLE", None) or self.TITLE, self.help_rows(top)))
            return
        # A screen with raw_keys (a text box) gets the number keys as digits.
        if (SOFTKEYS and k in ("s0", "s1", "s2", "s3", "s4")
                and not getattr(top, "raw_keys", False)):
            i = int(k[1])
            item = self.softkeys()[i]
            if item:
                self._soft_hit = (i, now())
                action = item[2]
                if callable(action):
                    action(self)
                else:
                    self.key(action)
            return
        if self.stack:
            self.stack[-1].key(self, k)
            return
        self.home_key(k)

    def wants_text(self):
        """True while the top screen is a text box (sets wants_text): the key reader
        then sends typed characters ("ch:x") and the soft keys move to Fn+4-8."""
        top = self.stack[-1] if self.stack else None
        return bool(getattr(top, "wants_text", False))

    def help_rows(self, screen=None):
        """What the help screen lists for this screen: its own rows, then the common ones."""
        rows = list(getattr(screen, "HELP", ()) if screen else self.HELP)
        if SOFTKEYS:
            typing = screen is not None and (getattr(screen, "wants_text", False)
                                             or getattr(screen, "raw_keys", False))
            # In a text box 4-8 type digits; the soft keys are on Fn+4-8 there.
            rows.append(("FN+4-8" if typing else "4-8", "SOFT KEYS"))
        rows.append(("ESC", "BACK" if screen else "TWICE TO QUIT"))
        rows.append(("FN+H", "THIS HELP"))
        return rows

    # ---- drawing --------------------------------------------------------------

    def _view(self, stack, st):
        c = Canvas()
        screen = stack[-1] if stack else None
        if screen:
            screen.draw(self, c, st)
        else:
            self.draw_home(c, st)
        return c

    def render(self):
        st = self.state()
        self.update(st)
        moving = False

        if self.trans and since(self.trans[2]) < WIPE:
            # A wipe, not a slide: neither screen moves, a lit edge sweeps across
            # and reveals the new one. Each frame only changes the band of rows the
            # edge passed over, which reaches the panel fast enough not to tear.
            kind, old, t0 = self.trans
            p = min(1.0, since(t0) / WIPE)              # constant speed: even bands per frame
            a = self._view(old, st)                     # the screen we're leaving
            b = self._view(self.stack, st)              # the one we're going to
            if kind == "push":                          # new screen comes down over the old
                top, bottom, edge = b, a, int(round(H * p))
            else:                                       # back: the old screen rolls up
                top, bottom, edge = a, b, int(round(H * (1 - p)))
            c = bottom
            if edge > 0:
                if top.photo is not None or bottom.photo is not None:
                    # A picture (camera, plate) moves with its own screen: put both
                    # screens together at full resolution and cut them at the edge.
                    # Both stay still for the 0.2 s, so compose them once per wipe.
                    import numpy as np
                    from PIL import Image
                    if self._wipe_cache[0] != t0:
                        self._wipe_cache = (t0, compose(top), compose(bottom))
                    _, top_px, bottom_px = self._wipe_cache
                    whole = bottom_px.copy()
                    whole[:edge * SCALE] = top_px[:edge * SCALE]
                    c.photo = (Image.fromarray(np.ascontiguousarray(whole[:AH() * SCALE])), (0, 0))
                    c.photo_real = True               # both halves are themed already
                    c.over = []
                c.img.paste(top.img.crop((0, 0, W, edge)), (0, 0))
                c.hline(0, edge - 1, W, HI)             # lit leading edge...
                c.hline(0, edge, W, DROP)               # ...casting a shadow
                if c.photo is not None:
                    c.keep_over_photo(0, edge - 1, W, 2)
            moving = True
        else:
            self.trans = None
            self._wipe_cache = (None, None, None)
            c = self._view(self.stack, st)


        screen = self.stack[-1] if self.stack else None
        if self.overlay.visible and not (screen and screen.modal):
            rect = self.overlay.draw(c)
            if c.photo is not None:
                c.keep_over_photo(*rect)          # the banner goes over a photo
        bar_text = getattr(screen, "bar_text", None)
        if SOFTKEYS and bar_text:
            # A screen using the number keys itself shows a hint where the keys go.
            with c.region(0, H - BAR_H, W, BAR_H, "soft-key bar", pad=0, report_covered=True):
                c.fill(0, H - BAR_H, W, BAR_H, BLACK)
                c.hline(0, H - BAR_H, W, DROP)
                c.text(W // 2, H - BAR_H + 2, fit(bar_text(self, st), W), MID, align="center")
        elif SOFTKEYS:
            draw_softkeys(c, self.softkeys(), self._soft_hit)
            moving = moving or since(self._soft_hit[1]) < FLASH

        # How soon the next frame is needed.
        moving = (moving or self.overlay.moving or self.busy()
                  or bool(screen and screen.busy()))
        if self.backlight_level() == 0:
            self._interval = 2.0          # screen off: only new data or a key matter
        elif moving:
            self._interval = anim.FAST
        elif self.ambient(st, screen) or (screen and getattr(screen, "ambient", None)
                                          and screen.ambient()):
            self._interval = anim.AMBIENT
        else:
            self._interval = anim.IDLE
        return c

    @property
    def frame_interval(self):
        return self._interval


# ---- widgets -----------------------------------------------------------------

def draw_softkeys(c, items, hit):
    """The thin bar of five raised mini-keys, each above its physical key (4-8)."""
    from . import theme
    plain = theme.plain_softkeys()
    y = H - BAR_H
    with c.region(0, y, W, BAR_H, "soft-key bar", pad=0, report_covered=True):
        c.fill(0, y, W, BAR_H, BLACK)
        for i, item in enumerate(items[:5]):
            if not item:
                continue
            label, icon, _ = item
            cx = W // 2 + (i - 2) * SLOT
            x = cx - SOFT_W // 2
            down = hit[0] == i and since(hit[1]) < FLASH
            if plain and not down:
                o = 0                                       # just the label (inverted theme)
            else:
                o = c.key(x, y, SOFT_W, BAR_H - 1, down, d=1)
            fg = BLACK if down else ORANGE
            with c.region(x + o, y + o, SOFT_W, BAR_H - 1, "soft key %d" % (i + 4)):
                if icon and label:
                    room = SOFT_W - 2 - len(icon[0]) - 2
                    if text_width(label.upper()) <= room:
                        c.label(cx + o, y + 1 + o, icon, label, fg, gap=2, align="center")
                    else:                                   # no room for both: the label wins
                        c.text(cx + o, y + 1 + o, fit(label, SOFT_W - 2), fg, align="center")
                elif icon:
                    c.bitmap(cx - len(icon[0]) // 2 + o, y + (BAR_H - 1 - len(icon)) // 2 + o, icon, fg)
                else:
                    c.text(cx + o, y + 1 + o, fit(label, SOFT_W - 2), fg, align="center")



_strip_masks = {}
MARQUEE_SPEED = 16        # logical px per second, in 2 px steps (8 fps: chunky like the rest)
MARQUEE_PAUSE = 1.2       # s held at each end


def marquee(c, x, y, w, s, color, t, keep_case=False):
    """Text too long for w px, scrolling left and back with a pause at each end.
    t: seconds since it started (e.g. since the row was selected)."""
    from PIL import Image
    from . import font
    from .gfx import _glyph_mask
    s = str(s) if keep_case else str(s).upper()
    m = _strip_masks.get((s, keep_case))
    if m is None:
        m = Image.new("1", (text_width(s, 1, keep_case) + 1, font.HEIGHT + (1 if keep_case else 0)), 0)
        px = 0
        for ch in s:
            g = _glyph_mask(ch, 1, keep_case)
            m.paste(g, (px, 0))
            px += g.width + font.SPACING
        if len(_strip_masks) > 64:
            _strip_masks.clear()
        _strip_masks[(s, keep_case)] = m
    over = m.width - w
    run = over / MARQUEE_SPEED
    p = t % (2 * (MARQUEE_PAUSE + run))
    if p < MARQUEE_PAUSE:
        off = 0
    elif p < MARQUEE_PAUSE + run:
        off = (p - MARQUEE_PAUSE) * MARQUEE_SPEED
    elif p < 2 * MARQUEE_PAUSE + run:
        off = over
    else:
        off = over - (p - 2 * MARQUEE_PAUSE - run) * MARQUEE_SPEED
    off = max(0, min(over, int(off) // 2 * 2))
    c.d.bitmap((x, y), m.crop((off, 0, off + w, font.HEIGHT)), fill=color)
    if c.marks is not None:
        c._mark(x, y, w, font.HEIGHT, s)          # it scrolls: only its window counts


def draw_spinner(c, cx, cy, r=6):
    """Eight dots around a circle, the bright one going round with a fading tail."""
    head = int(now() * 10) % 8
    for i in range(8):
        a = i * math.pi / 4 - math.pi / 2
        x, y = cx + int(round(r * math.cos(a))), cy + int(round(r * math.sin(a)))
        age = (head - i) % 8
        color = lerp(ORANGE, DIM, min(1.0, age / 4)) if age < 5 else DROP
        c.fill(x - 1, y - 1, 2, 2, color)



class ListScreen:
    """Full-screen list of keys. The selected one is pressed in; moving the
    selection lets the old key spring back up while the new one sinks.
    Scrolling jumps a row at a time: a smooth scroll would move every row on
    the screen each frame, which tears."""

    modal = False
    KEY_H = 13        # thick keys so the bevel can be 2px deep
    DEPTH = 2
    ROW = KEY_H + DEPTH + 1   # key + shadow + 1px gap = 16, five rows on screen
    KEEP_CASE = False         # True: labels drawn as given (file names), not upper-cased

    def __init__(self):
        self.sel = 0
        self.top = 0
        self.levels = {}              # item index -> Tween of how pressed it is (0-1)
        self.flash_t0 = -1e9
        self._mq = (None, 0.0)        # (selected row, since when): a long name scrolls
        self._mq_on = False

    def items(self, app, st):
        return []   # (icon, label, value, on_select); on_select None: nothing to do

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("OK", None, "ok"), ("", icons.ARROW_DOWN, "down"), None]

    def busy(self):
        return since(self.flash_t0) < FLASH or any(t.busy for t in self.levels.values())

    def ambient(self):
        """A name too long for its key scrolls sideways while selected (8 fps)."""
        return self._mq_on

    def key(self, app, k):
        items = self.items(app, app.state())
        if k == "back":
            app.pop()
        elif not items:
            return
        elif k == "up":
            self.sel = (self.sel - 1) % len(items)
        elif k == "down":
            self.sel = (self.sel + 1) % len(items)
        elif k == "ok":
            self.flash_t0 = now()
            fn = items[min(self.sel, len(items) - 1)][3]
            if fn:
                fn(app)

    def _level(self, i):
        t = self.levels.get(i)
        if t is None:
            t = self.levels[i] = Tween(1.0 if i == self.sel else 0.0, PRESS)
        t.set(1.0 if i == self.sel else 0.0)
        return t.get()

    def draw(self, app, c, st):
        items = self.items(app, st)
        self._mq_on = False
        if not items:
            return
        self.sel = min(self.sel, len(items) - 1)
        rows = (AH() + 1) // self.ROW
        scroll = len(items) > rows
        key_w = (W - 6 if scroll else W) - self.DEPTH  # leave room for the key's shadow
        old_top = self.top
        if self.sel < self.top:
            self.top = self.sel
        elif self.sel >= self.top + rows:
            self.top = self.sel - rows + 1
        if self.top != old_top:
            # Press states belong to screen rows while the list scrolls: the key
            # that lands in the pressed key's row stays pressed, instead of the
            # old item springing up one row higher and the new one sinking.
            d = self.top - old_top
            self.levels = {i + d: t for i, t in self.levels.items()}
        top_f = self.top
        flash = 1 - since(self.flash_t0) / FLASH if since(self.flash_t0) < FLASH else 0.0

        first = self.top
        for i in range(first, min(len(items), first + rows)):
            icon, label, value, _ = items[i]
            y = (i - first) * self.ROW
            p = self._level(i)
            o = c.key_anim(0, y, key_w, self.KEY_H, p, d=self.DEPTH,
                           flash=flash if i == self.sel else 0.0)
            fg = BLACK if p >= 0.5 else ORANGE
            ty = y + (self.KEY_H - 7) // 2 + o          # text centred in the key
            row = c.region(o, y + o, key_w, self.KEY_H, "list row", pad=2)
            row.__enter__()
            if icon:
                c.bitmap(5 + o, y + (self.KEY_H - len(icon)) // 2 + o, icon, fg)
            kc = self.KEEP_CASE
            lab = str(label) if kc else str(label).upper()
            if value:
                # The value takes what the label doesn't need, but never more than
                # half the key from a label that's too long, so neither is squeezed out.
                room = key_w - 22
                value = fit(str(value), room - 6 - min(text_width(lab, 1, kc), room // 2))
            vw = text_width(value) + 6 if value else 0
            lw = key_w - 17 - 5 - vw                    # room left beside the value
            if i == self.sel and text_width(lab, 1, kc) > lw:
                if self._mq[0] != i:
                    self._mq = (i, now())
                marquee(c, 17 + o, ty, lw, label, fg, since(self._mq[1]), keep_case=kc)
                self._mq_on = True
            else:
                c.text(17 + o, ty, fit(lab, lw, keep_case=kc), fg, keep_case=kc)
            if value:
                c.text(key_w - 5 + o, ty, value, BLACK if p >= 0.5 else MID, align="right")
            row.__exit__()
        if scroll:
            c.sunken(W - 4, 0, 4, AH())
            th = max(8, (AH() - 2) * rows // len(items))
            ty = 1 + int((AH() - 2 - th) * top_f / max(1, len(items) - rows))
            c.raised(W - 3, ty, 2, th - 1, ORANGE)


class Confirm:
    """Raised dialog with NO / YES keys. It rolls down from its top edge under a
    lit line, so each frame only changes the band of rows just above the line
    (the driver merges all changed rows into one block, so growing from the
    middle would resend the whole dialog every frame). NO is selected first;
    arrows switch, OK presses."""

    modal = True
    SENT_TEXT = None      # banner to show after YES (e.g. "SENDING...")
    CLOSE_ALL = True      # YES closes every screen (back home); False: just this dialog
    HELP = (("Z C", "NO / YES"), ("OK", "CHOOSE"), ("4 8", "NO / YES"))

    def __init__(self, title, detail, on_yes):
        self.title, self.detail, self.on_yes = title, detail, on_yes
        self.yes = False
        self.t0 = now()
        self.levels = [Tween(1.0, PRESS), Tween(0.0, PRESS)]   # NO, YES
        self.flash_t0 = -1e9

    def busy(self):
        return (since(self.t0) < UNFOLD or since(self.flash_t0) < FLASH
                or any(t.busy for t in self.levels))

    def softkeys(self, app, st):
        def yes(a):
            self.yes = True
            self.key(a, "ok")
        return [("NO", None, "back"), None, None, None, ("YES", None, yes)]

    def key(self, app, k):
        if k in ("left", "right", "up", "down"):
            self.yes = not self.yes
        elif k == "ok":
            self.flash_t0 = now()
            if self.yes:
                if self.CLOSE_ALL:
                    app.pop_all()
                else:
                    app.pop()
                self.on_yes(app)
                if self.SENT_TEXT:
                    app.toast(self.SENT_TEXT)
            else:
                app.pop()
        elif k == "back":
            app.pop()

    def draw(self, app, c, st):
        w, h = W - 24, 56
        x, y = (W - w) // 2, (AH() - h) // 2
        self._draw_dialog(c, x, y, w, h)
        # Rolling down: hide everything below a lit edge that moves down at a steady speed.
        p = min(1.0, since(self.t0) / UNFOLD)
        if p < 1:
            edge = y + max(1, int(round((h + 2) * p)))
            c.fill(0, edge, W, H - edge, BLACK)
            c.hline(x, edge - 1, w, HI)

    def _draw_dialog(self, c, x, y, w, h):
        c.raised(x, y, w, h, BLACK, ORANGE, SH)
        with c.region(x, y, w, h, "dialog", pad=3):
            c.text(W // 2, y + 7, fit(self.title, w - 8), WHITE, align="center")
            c.text(W // 2, y + 18, fit(self.detail, w - 8), MID, align="center")
        # Two keys along the bottom; the selected one is pressed in.
        bw, bh, d = (w - 20) // 2, 13, 2
        by = y + h - bh - d - 6
        flash = 1 - since(self.flash_t0) / FLASH if since(self.flash_t0) < FLASH else 0.0
        for i, label in enumerate(("NO", "YES")):
            selected = self.yes == (i == 1)
            self.levels[i].set(1.0 if selected else 0.0)
            p = self.levels[i].get()
            bx = x + 6 + i * (bw + 6)
            o = c.key_anim(bx, by, bw, bh, p, d=d, flash=flash if selected else 0.0)
            with c.region(bx + o, by + o, bw, bh, "dialog key"):
                c.text(bx + bw // 2 + o, by + (bh - 7) // 2 + o, label,
                       BLACK if p >= 0.5 else ORANGE, align="center")


class HelpScreen:
    """Fn+H: the keys for the screen it was opened from. Fn+H, ESC or OK closes it."""

    modal = False
    ROW = 11
    TOP = 12
    GAP = 6           # clear rows above the soft-key bar

    def __init__(self, title, rows):
        self.title, self.rows, self.top = title, list(rows), 0

    def busy(self):
        return False

    def _fit(self):
        return max(1, (AH() - self.TOP - self.GAP + 2) // self.ROW)

    def softkeys(self, app, st):
        more = len(self.rows) > self._fit()
        return [("", icons.BACK, "back"),
                ("", icons.ARROW_UP, "up") if more else None, None,
                ("", icons.ARROW_DOWN, "down") if more else None, None]

    def key(self, app, k):
        if k in ("back", "ok", "help"):
            app.pop()
        elif k == "up":
            self.top = max(0, self.top - 1)
        elif k == "down":
            self.top = max(0, min(len(self.rows) - self._fit(), self.top + 1))

    def draw(self, app, c, st):
        c.text(0, 0, fit(self.title, W - text_width("FN+H") - 6), ORANGE)
        c.text(W, 0, "FN+H", DIM, align="right")
        c.hline(0, 9, W, DROP)
        kw = min(54, max(text_width(str(k).upper()) for k, _ in self.rows) + 8) if self.rows else 20
        n = self._fit()
        scroll = len(self.rows) > n
        right = W - (5 if scroll else 0)
        y = self.TOP
        for keys, what in self.rows[self.top:self.top + n]:
            c.raised(0, y - 1, kw, 9, KEY, KEY_HI, KEY_SH)        # the key, as a little raised cap
            with c.region(0, y - 1, kw, 9, "help key cap", pad=0):
                c.text(kw // 2, y, fit(str(keys), kw - 4), ORANGE, align="center")
            c.text(kw + 5, y, fit(str(what), right - kw - 5), WHITE)
            y += self.ROW
        if scroll:
            h = AH() - self.TOP
            c.sunken(W - 3, self.TOP - 1, 3, h)
            th = max(6, h * n // len(self.rows))
            ty = self.TOP - 1 + (h - th) * self.top // max(1, len(self.rows) - n)
            c.fill(W - 2, ty + 1, 1, th - 2, ORANGE)
