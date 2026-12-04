"""(Copied from ../files (Filer); keep in step with it until it moves into flipkit.)

A one-line text box in a dialog, for names.

  TextEntry(title, text, on_done, validate=None, cursor=None)

It rolls down like flipkit's Confirm. While it's open the app's key reader is
in typing mode (the screen sets wants_text): every printable key types, the
real arrows (fn+F/X/Z/C... the driver's KEY_LEFT/RIGHT) move the cursor,
Backspace deletes, Enter is OK, Esc cancels. Plain 4-8 type digits, so the
soft keys move to fn+4..8 and the bar says so.

on_done(app, text) runs after the dialog closes; validate(text) returns an
error to show under the box (and keeps it open), or None.

Only uses the screen protocol (draw / key / busy / softkeys / modal) plus
wants_text, so it can move into flipkit as is (with casefont and keys.py).
"""

from flipkit import icons
from flipkit.anim import now, since
from flipkit.gfx import BLACK, DIM, H, HI, MID, ORANGE, RED, SH, W, WHITE, Canvas
from flipkit.ui import AH, FLASH, UNFOLD

from . import casefont

CAPS_ICON = ["..#..", ".#.#.", "#...#", "##.##", ".#.#.", ".###."]


class TextEntry:
    modal = True
    wants_text = True
    keep_awake = True
    MAX = 255

    def __init__(self, title, text="", on_done=None, validate=None, cursor=None, hint=None):
        self.title = title
        self.text = text
        self.on_done = on_done
        self.validate = validate
        self.hint = hint
        self.cur = len(text) if cursor is None else max(0, min(len(text), cursor))
        self.scroll = 0            # pixels of text hidden off the left of the box
        self.caps = False
        self.error = None
        self.t0 = now()
        self.typed_at = now()      # the cursor stays solid while typing
        self.flash_t0 = -1e9

    # ---- screen protocol --------------------------------------------------------

    def busy(self):
        return since(self.t0) < UNFOLD or since(self.flash_t0) < FLASH

    def ambient(self):
        return True                # the cursor blinks

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("CLR", None, "clear"),
                ("", CAPS_ICON, "caps"), ("DEL", None, "del"), ("OK", None, "ok")]

    def key(self, app, k):
        self.typed_at = now()
        if k.startswith("ch:"):
            ch = k[3:]
            if self.caps and ch.isalpha():
                ch = ch.swapcase()
            if len(self.text) < self.MAX:
                self.text = self.text[:self.cur] + ch + self.text[self.cur:]
                self.cur += 1
            self.error = None
        elif k == "del":
            if self.cur:
                self.text = self.text[:self.cur - 1] + self.text[self.cur:]
                self.cur -= 1
            self.error = None
        elif k == "fdel":
            self.text = self.text[:self.cur] + self.text[self.cur + 1:]
        elif k == "left":
            self.cur = max(0, self.cur - 1)
        elif k == "right":
            self.cur = min(len(self.text), self.cur + 1)
        elif k in ("home", "up"):
            self.cur = 0
        elif k in ("end", "down"):
            self.cur = len(self.text)
        elif k == "clear":
            self.text, self.cur, self.error = "", 0, None
        elif k == "caps":
            self.caps = not self.caps
        elif k == "ok":
            self.flash_t0 = now()
            err = self.validate(self.text) if self.validate else None
            if err:
                self.error = err
                return
            app.pop()
            if self.on_done:
                self.on_done(app, self.text)
        elif k == "back":
            app.pop()

    # ---- drawing ------------------------------------------------------------------

    def draw(self, app, c, st):
        w, h = W - 12, 56
        x, y = (W - w) // 2, max(0, (AH() - h) // 2 - 2)
        c.raised(x, y, w, h, BLACK, ORANGE, SH)
        c.text(x + 6, y + 5, self.title, WHITE)
        if self.caps:
            c.text(x + w - 6, y + 5, "CAPS", ORANGE, align="right")

        # The box: a well the text scrolls inside, keeping the cursor in view.
        bx, by, bw, bh = x + 5, y + 15, w - 10, 13
        c.sunken(bx, by, bw, bh)
        inner = bw - 6
        cx = casefont.width(self.text[:self.cur]) + (1 if self.cur else 0)
        if cx - self.scroll > inner - 1:
            self.scroll = cx - inner + 1
        elif cx - self.scroll < 0:
            self.scroll = max(0, cx - inner // 3)
        tmp = Canvas()
        casefont.text(tmp, 0, 0, self.text, WHITE)
        crop = tmp.img.crop((self.scroll, 0, self.scroll + inner, 8))
        c.img.paste(crop, (bx + 3, by + 3))
        # Cursor: solid while typing, then blinking.
        blink = since(self.typed_at) < 0.6 or int(now() * 2.5) % 2 == 0
        if blink:
            c.vline(bx + 3 + cx - self.scroll - (1 if self.cur else 0), by + 2, 9, HI)
        if self.scroll > 0:
            c.vline(bx + 1, by + 2, bh - 4, DIM)           # more text off to the left
        if casefont.width(self.text) - self.scroll > inner:
            c.vline(bx + bw - 2, by + 2, bh - 4, DIM)      # ...or to the right

        if self.error:
            c.text(W // 2, by + bh + 4, self.error, RED, align="center")
        else:
            c.text(W // 2, by + bh + 4, self.hint or "ENTER OK  ESC CANCEL", MID, align="center")
        c.text(W // 2, y + h - 12, "FN+4-8: KEYS BELOW", DIM, align="center")

        # Rolling down, like Confirm.
        p = min(1.0, since(self.t0) / UNFOLD)
        if p < 1:
            edge = y + max(1, int(round((h + 2) * p)))
            c.fill(0, edge, W, H - edge, BLACK)
            c.hline(x, edge - 1, w, HI)
