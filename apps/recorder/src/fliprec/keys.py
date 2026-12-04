"""(Copied from ../files (Filer); keep in step with it until it moves into flipkit.)

Keyboard input with a typing mode, for text boxes.

flipkit.keys turns keys into navigation actions only (F/X/Z/C are arrows, 4-8
are the soft keys, Backspace is back). A text box needs the characters
instead, so this reader has two modes, picked per frame by text_mode():

  normal  flipkit's actions, plus fn+4..8 (F4..F8) as the soft keys too
  typing  "ch:<c>" for every printable key (shift and the sym layer applied),
          "del" for Backspace, "fdel" for Delete, "home"/"end"; the real arrow
          keys (fn+F/X/Z/C) still move, Enter is "ok", Esc is "back", and the
          soft keys are fn+4..8, since plain 4..8 now type digits

The Cardputer's keyboard driver sends its sym-layer symbols with odd key codes
(e.g. 26 for '!'); the device's own table for them is
/usr/share/keymaps/tca8418_keypad_m5stack_keymap.map, read here, with a
built-in copy as a fallback.

Candidate for flipkit: Keys(text_mode=callable) with this typing table.
"""

import logging
import os
import select
import time

try:
    import evdev
    from evdev import ecodes as e
except ImportError:          # previews on a Mac
    evdev = e = None

from flipkit import keys as fk

log = logging.getLogger("fliprec.keys")

KEYMAP_FILE = "/usr/share/keymaps/tca8418_keypad_m5stack_keymap.map"

# The device's sym-layer codes (from the file above, Nov 2026).
SYM_DEFAULT = {
    26: "!", 27: "@", 39: "#", 40: "$", 41: "%", 43: "^", 51: "&", 52: "*", 53: "(", 94: ")",
    55: "~", 69: "`", 70: "_", 71: "-", 72: "+", 73: "=", 74: "[", 75: "]", 76: "{", 77: "}",
    79: ";", 80: ":", 81: "'", 82: '"', 83: "<", 85: ">", 86: "\\", 89: "|", 90: ",", 91: ".",
    92: "/", 93: "?",
}
SYMBOL_NAMES = {
    "exclam": "!", "at": "@", "numbersign": "#", "dollar": "$", "percent": "%", "asciicircum": "^",
    "ampersand": "&", "asterisk": "*", "parenleft": "(", "parenright": ")", "asciitilde": "~",
    "grave": "`", "underscore": "_", "minus": "-", "plus": "+", "equal": "=", "bracketleft": "[",
    "bracketright": "]", "braceleft": "{", "braceright": "}", "semicolon": ";", "colon": ":",
    "apostrophe": "'", "quotedbl": '"', "less": "<", "greater": ">", "backslash": "\\", "bar": "|",
    "comma": ",", "period": ".", "slash": "/", "question": "?", "space": " ",
}


def load_sym_map(path=KEYMAP_FILE):
    out = {}
    try:
        with open(path) as f:
            for line in f:
                line = line.split("#", 1)[0].split()
                if len(line) == 4 and line[0] == "keycode" and line[2] == "=":
                    ch = SYMBOL_NAMES.get(line[3]) or (line[3] if len(line[3]) == 1 else None)
                    if ch and line[1].isdigit():
                        out[int(line[1])] = ch
    except OSError:
        pass
    return out or dict(SYM_DEFAULT)


# (plain, shifted) for the ordinary keys, US layout as printed on the keys.
PLAIN = {}
if e is not None:
    for c in "abcdefghijklmnopqrstuvwxyz":
        PLAIN[getattr(e, "KEY_" + c.upper())] = (c, c.upper())
    for c, s in zip("1234567890", "!@#$%^&*()"):
        PLAIN[getattr(e, "KEY_" + c)] = (c, s)
    for code, pair in ((e.KEY_MINUS, "-_"), (e.KEY_EQUAL, "=+"), (e.KEY_LEFTBRACE, "[{"),
                       (e.KEY_RIGHTBRACE, "]}"), (e.KEY_BACKSLASH, "\\|"),
                       (e.KEY_SEMICOLON, ";:"), (e.KEY_APOSTROPHE, "'\""), (e.KEY_GRAVE, "`~"),
                       (e.KEY_COMMA, ",<"), (e.KEY_DOT, ".>"), (e.KEY_SLASH, "/?"),
                       (e.KEY_SPACE, "  ")):
        PLAIN[code] = (pair[0], pair[1])

    TYPING = {
        e.KEY_UP: "up", e.KEY_DOWN: "down", e.KEY_LEFT: "left", e.KEY_RIGHT: "right",
        e.KEY_ENTER: "ok", e.KEY_KPENTER: "ok", e.KEY_ESC: "back",
        e.KEY_BACKSPACE: "del", e.KEY_DELETE: "fdel", e.KEY_HOME: "home", e.KEY_END: "end",
        e.KEY_CAPSLOCK: "caps", e.KEY_TAB: "tab",
    }
    FN_SOFT = {e.KEY_F4: "s0", e.KEY_F5: "s1", e.KEY_F6: "s2", e.KEY_F7: "s3", e.KEY_F8: "s4"}
    SHIFT = {e.KEY_LEFTSHIFT, e.KEY_RIGHTSHIFT}
    CTRL_ALT = {e.KEY_LEFTCTRL, e.KEY_RIGHTCTRL, e.KEY_LEFTALT, e.KEY_RIGHTALT,
                e.KEY_LEFTMETA, e.KEY_RIGHTMETA}
else:
    TYPING = FN_SOFT = {}
    SHIFT = CTRL_ALT = set()


def translate(code, typing, shift=False, sym=None):
    """One key press -> an action string (or None)."""
    sym = SYM_DEFAULT if sym is None else sym
    if code in FN_SOFT:
        return FN_SOFT[code]
    if typing:
        if code in TYPING:
            return TYPING[code]
        if code in sym:
            return "ch:" + sym[code]
        if code in PLAIN:
            return "ch:" + PLAIN[code][1 if shift else 0]
        return None
    return fk.BASE.get(code, "other")


class Keys:
    """Like flipkit.keys.Keys, with typing mode when text_mode() is true."""

    def __init__(self, text_mode=lambda: False, extra=None):
        self.text_mode = text_mode
        self.extra = extra or {}
        self.sym = load_sym_map()
        self.devices = fk.open_keyboards()
        self._scan_at = time.monotonic() + fk.RESCAN
        self._last_press = {}
        self._held = set()
        self.rep = fk.Repeater()          # the keyboard sends no repeats: see flipkit.keys

    def read(self, timeout):
        now = time.monotonic()
        if now >= self._scan_at:                     # keyboards plugged in since
            self._scan_at = now + fk.RESCAN
            self.devices.extend(fk.open_keyboards({d.path for d in self.devices}))
        if not self.devices:
            select.select([], [], [], min(timeout, fk.RESCAN))
            return []
        ready, _, _ = select.select(self.devices, [], [], min(timeout, self.rep.wait()))
        out = []
        for d in ready:
            try:
                for ev in d.read():
                    if ev.type != e.EV_KEY:
                        continue
                    if ev.code in SHIFT or ev.code in CTRL_ALT:
                        (self._held.add if ev.value else self._held.discard)(ev.code)
                        continue
                    if ev.value == 0:
                        self.rep.release(d.path, ev.code)
                        continue
                    if ev.value == 2:
                        continue                      # repeats come from self.rep
                    typing = self.text_mode()
                    if ev.value == 1:
                        t = time.monotonic()
                        gap = t - self._last_press.get((d.path, ev.code), -1)
                        self._last_press[(d.path, ev.code)] = t
                        # The keyboard chip can report one press twice. While typing,
                        # double letters are real ("ll"), so only drop very fast repeats.
                        if gap < (0.03 if typing else fk.DEBOUNCE):
                            log.info("key %s again after %.0f ms: bounce",
                                     e.KEY.get(ev.code, ev.code), gap * 1000)
                            continue
                    if not typing and ev.code in self.extra:
                        action = self.extra[ev.code]
                    else:
                        action = translate(ev.code, typing, bool(self._held & SHIFT), self.sym)
                    if action is None:
                        continue
                    if self._held & CTRL_ALT and action.startswith("ch:"):
                        continue
                    out.append(action)
                    self.rep.press(d.path, ev.code, action,
                                   action in fk.REPEATABLE or action.startswith("ch:")
                                   or action in ("del", "fdel"))
            except BlockingIOError:
                pass
            except OSError as err:                   # unplugged: drop it, don't spin on it
                fk.drop_device(self.devices, d, err)
                self.rep.release(d.path, None)
        return out + self.rep.due()

    def close(self):
        for d in self.devices:
            d.close()


def run(app, wake=None, extra=None):
    """flipkit.run.run, with these keys (typing mode follows app.text_mode())."""
    import signal
    import threading

    from flipkit.device import Device
    from flipkit.gfx import FramebufferDisplay

    wake = wake or threading.Event()
    display = FramebufferDisplay()
    keys = Keys(app.text_mode, extra)
    device = Device()
    app.device = device
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    next_frame = 0.0
    try:
        while not stop.is_set() and not app.quit:
            wait = max(0.0, next_frame - time.monotonic())
            pressed = keys.read(min(wait, 0.25))
            for k in pressed:
                app.press(k)
            if pressed or wake.is_set() or time.monotonic() >= next_frame:
                wake.clear()
                frame = app.render()
                level = app.backlight_level()
                device.backlight.set(level)
                if level > 0:
                    display.show(frame)
                else:
                    display.off()
                next_frame = time.monotonic() + app.frame_interval
    finally:
        device.backlight.restore()
        app.shutdown()
        display.close()
        keys.close()
        os.sync() if hasattr(os, "sync") else None
