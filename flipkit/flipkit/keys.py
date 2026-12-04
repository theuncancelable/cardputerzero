"""Keyboard input from every evdev device that has keys (the built-in keyboard
and ZeroDesk's virtual one), turned into action names.

The shared map covers navigation and the soft-key bar; an app adds its own
letters with Keys(extra={e.KEY_P: "pause", ...}), which also overrides
the shared ones (e.g. an app that wants F/X for something else).

Each press is a Key: a str equal to its action ("ok", "s0", "other" for an
unmapped key), so `k == "ok"` works, plus `.term`, the text a terminal
would get for it (letters with Shift, symbols, "\\r", "\\x1b", arrows as
escape sequences, Ctrl+letter). A terminal reads .term; everything else
can ignore it.

Typing mode (Keys(text_mode=fn), on while fn() is true; flipkit.run passes
app.wants_text): every printable key is "ch:<c>" (Shift and the Sym layer
applied), Backspace "del", Delete "fdel", Home/End, Tab, CapsLock "caps";
the real arrows still move, Enter is "ok", Esc "back", Fn+H "help", and the
soft keys are Fn+4..8 (F4..F8), since plain 4..8 type digits.

The Sym layer: the keyboard driver sends its symbols with private key codes
(Sym+8 "*" is code 52, which Linux calls KEY_DOT). They're read from the
device's own table, KEYMAP_FILE, with a built-in copy as a fallback, and
always type their symbol. Outside typing mode they keep their old actions.
"""

import logging
import select
import time

try:
    import evdev
    from evdev import ecodes as e
except ImportError:          # previews on a Mac
    evdev = e = None

BASE = {} if e is None else {
    e.KEY_UP: "up", e.KEY_F: "up", e.KEY_SEMICOLON: "up",
    e.KEY_DOWN: "down", e.KEY_X: "down", e.KEY_DOT: "down",
    e.KEY_LEFT: "left", e.KEY_Z: "left", e.KEY_COMMA: "left",
    e.KEY_RIGHT: "right", e.KEY_C: "right", e.KEY_SLASH: "right",
    e.KEY_ENTER: "ok", e.KEY_KPENTER: "ok", e.KEY_SPACE: "ok",
    e.KEY_HELP: "help",            # Fn+H: the built-in help screen
    e.KEY_ESC: "back", e.KEY_BACKSPACE: "back", e.KEY_GRAVE: "back",
    e.KEY_EQUAL: "plus", e.KEY_KPPLUS: "plus", e.KEY_MINUS: "minus", e.KEY_KPMINUS: "minus",
    # The five keys right under the screen drive the soft-key bar (also Fn+4..8).
    e.KEY_4: "s0", e.KEY_5: "s1", e.KEY_6: "s2", e.KEY_7: "s3", e.KEY_8: "s4",
    e.KEY_F4: "s0", e.KEY_F5: "s1", e.KEY_F6: "s2", e.KEY_F7: "s3", e.KEY_F8: "s4",
}

KEYMAP_FILE = "/usr/share/keymaps/tca8418_keypad_m5stack_keymap.map"
SYM_DEFAULT = {      # the device's Sym-layer codes (from KEYMAP_FILE, Nov 2026)
    26: "!", 27: "@", 39: "#", 40: "$", 41: "%", 43: "^", 51: "&", 52: "*", 53: "(", 94: ")",
    55: "~", 69: "`", 70: "_", 71: "-", 72: "+", 73: "=", 74: "[", 75: "]", 76: "{", 77: "}",
    79: ";", 80: ":", 81: "'", 82: '"', 83: "<", 85: ">", 86: "\\", 89: "|", 90: ",", 91: ".",
    92: "/", 93: "?",
}
_SYMBOL_NAMES = {
    "exclam": "!", "at": "@", "numbersign": "#", "dollar": "$", "percent": "%", "asciicircum": "^",
    "ampersand": "&", "asterisk": "*", "parenleft": "(", "parenright": ")", "asciitilde": "~",
    "grave": "`", "underscore": "_", "minus": "-", "plus": "+", "equal": "=", "bracketleft": "[",
    "bracketright": "]", "braceleft": "{", "braceright": "}", "semicolon": ";", "colon": ":",
    "apostrophe": "'", "quotedbl": '"', "less": "<", "greater": ">", "backslash": "\\", "bar": "|",
    "comma": ",", "period": ".", "slash": "/", "question": "?",
}


def load_sym(path=KEYMAP_FILE):
    """{key code: symbol} for the Sym layer, from the device's keymap file."""
    out = {}
    try:
        with open(path) as f:
            for line in f:
                w = line.split("#", 1)[0].split()
                if len(w) == 4 and w[0] == "keycode" and w[2] == "=" and w[1].isdigit():
                    ch = _SYMBOL_NAMES.get(w[3]) or (w[3] if len(w[3]) == 1 else None)
                    if ch:
                        out[int(w[1])] = ch
    except OSError:
        pass
    return out or dict(SYM_DEFAULT)


SYM = load_sym()

REPEATABLE = {"up", "down", "left", "right", "plus", "minus"}

# The keyboard chip (TCA8418) can report one press as two in quick succession.
# A press is dropped as such a bounce only if it's the same key again within
# DEBOUNCE of releasing a press that was held at least HUMAN_HOLD, the way a
# finger holds a key. ZeroDesk types into the same keyboard device but holds
# each key ~5 ms, so its fast typing ("gonna": two n's ~18 ms apart) gets through.
DEBOUNCE = 0.08
HUMAN_HOLD = 0.015

# Key repeat. The built-in keyboard (TCA8418) sends no repeats of its own, so
# a held key repeats here: after REPEAT_DELAY, every REPEAT_RATE, and faster
# (REPEAT_FAST) once it's been held REPEAT_ACCEL. Only the last key pressed
# repeats, like any keyboard. Kernel repeats (value 2) are ignored, so a device
# that does send them doesn't repeat twice as fast.
REPEAT_DELAY = 0.40
REPEAT_RATE = 0.065
REPEAT_FAST = 0.035
REPEAT_ACCEL = 1.5
REPEAT_MAX = 30.0          # a release we never saw can't repeat forever

log = logging.getLogger("flipkit.keys")


class Repeater:
    """Software key repeat for one held key (see REPEAT_DELAY)."""

    def __init__(self):
        self.held = None           # (device, code, Key, down at, next repeat at)

    def press(self, dev, code, key, repeats):
        now = time.monotonic()
        self.held = (dev, code, key, now, now + REPEAT_DELAY) if repeats else None

    def release(self, dev, code):
        """code None: everything from that device (it's gone)."""
        if self.held and self.held[0] == dev and (code is None or self.held[1] == code):
            self.held = None

    def wait(self):
        """Seconds until the next repeat is due (a long time if none)."""
        if self.held is None:
            return 3600.0
        return max(0.0, self.held[4] - time.monotonic())

    def due(self):
        """The repeats due now: [] or [Key]."""
        if self.held is None:
            return []
        dev, code, key, down, at = self.held
        now = time.monotonic()
        if now < at:
            return []
        if now - down > REPEAT_MAX:
            self.held = None
            return []
        step = REPEAT_FAST if now - down >= REPEAT_ACCEL else REPEAT_RATE
        self.held = (dev, code, key, down, max(at + step, now))
        return [key]


class Key(str):
    """An action name (compares equal to it) that also knows what it types."""

    def __new__(cls, action, term=None, code=None):
        k = str.__new__(cls, action or "other")
        k.term = term
        k.code = code
        return k


# ---- what each key types (US layout, as printed on the Cardputer) -------------

_SHIFTED = dict(zip("1234567890-=[]\\;'`,./", "!@#$%^&*()_+{}|:\"~<>?"))
_CHARS, _SEQ, _SHIFT_SEQ = {}, {}, {}
if e is not None:
    _CHARS = {e.KEY_MINUS: "-", e.KEY_EQUAL: "=", e.KEY_LEFTBRACE: "[", e.KEY_RIGHTBRACE: "]",
              e.KEY_BACKSLASH: "\\", e.KEY_SEMICOLON: ";", e.KEY_APOSTROPHE: "'", e.KEY_GRAVE: "`",
              e.KEY_COMMA: ",", e.KEY_DOT: ".", e.KEY_SLASH: "/", e.KEY_SPACE: " ",
              e.KEY_KPASTERISK: "*", e.KEY_KPPLUS: "+", e.KEY_KPMINUS: "-", e.KEY_KPDOT: "."}
    for _i in range(10):
        _CHARS[getattr(e, "KEY_%d" % _i)] = str(_i)
    for _c in "abcdefghijklmnopqrstuvwxyz":
        _CHARS[getattr(e, "KEY_" + _c.upper())] = _c
    _SEQ = {e.KEY_UP: "\x1b[A", e.KEY_DOWN: "\x1b[B", e.KEY_RIGHT: "\x1b[C", e.KEY_LEFT: "\x1b[D",
            e.KEY_HOME: "\x1b[H", e.KEY_END: "\x1b[F", e.KEY_PAGEUP: "\x1b[5~",
            e.KEY_PAGEDOWN: "\x1b[6~", e.KEY_INSERT: "\x1b[2~", e.KEY_DELETE: "\x1b[3~",
            e.KEY_ENTER: "\r", e.KEY_KPENTER: "\r", e.KEY_TAB: "\t", e.KEY_BACKSPACE: "\x7f",
            e.KEY_ESC: "\x1b", e.KEY_F1: "\x1bOP", e.KEY_F2: "\x1bOQ", e.KEY_F3: "\x1bOR",
            e.KEY_F4: "\x1bOS"}
    _SHIFT_SEQ = {e.KEY_UP: "\x1b[1;2A", e.KEY_DOWN: "\x1b[1;2B", e.KEY_RIGHT: "\x1b[1;2C",
                  e.KEY_LEFT: "\x1b[1;2D", e.KEY_TAB: "\x1b[Z"}
    SHIFT = {e.KEY_LEFTSHIFT, e.KEY_RIGHTSHIFT}
    CTRL = {e.KEY_LEFTCTRL, e.KEY_RIGHTCTRL}
    ALT = {e.KEY_LEFTALT, e.KEY_RIGHTALT}
else:
    SHIFT = CTRL = ALT = set()


def term_of(code, shift=False, ctrl=False, alt=False):
    """The text a terminal would get for this key, or None."""
    if code in SYM and not ctrl:
        return ("\x1b" if alt else "") + SYM[code]
    if shift and code in _SHIFT_SEQ:
        return _SHIFT_SEQ[code]
    if code in _SEQ:
        return _SEQ[code]
    ch = _CHARS.get(code)
    if ch is None:
        return None
    if ctrl and ch.isalpha():
        t = chr(ord(ch) - 96)
    elif shift:
        t = ch.upper() if ch.isalpha() else _SHIFTED.get(ch, ch)
    else:
        t = ch
    return "\x1b" + t if alt else t


TYPING = {} if e is None else {
    e.KEY_UP: "up", e.KEY_DOWN: "down", e.KEY_LEFT: "left", e.KEY_RIGHT: "right",
    e.KEY_ENTER: "ok", e.KEY_KPENTER: "ok", e.KEY_ESC: "back", e.KEY_HELP: "help",
    e.KEY_BACKSPACE: "del", e.KEY_DELETE: "fdel", e.KEY_HOME: "home", e.KEY_END: "end",
    e.KEY_CAPSLOCK: "caps", e.KEY_TAB: "tab",
    e.KEY_F4: "s0", e.KEY_F5: "s1", e.KEY_F6: "s2", e.KEY_F7: "s3", e.KEY_F8: "s4",
}
TYPING_REPEAT = {"del", "fdel", "left", "right", "up", "down"}


def typed(code, term):
    """The typing-mode action for a key (None: ignore it)."""
    if code in TYPING:
        return TYPING[code]
    if term and len(term) == 1 and term.isprintable():
        return "ch:" + term
    return None


# Input devices come and go (a USB keyboard or headset unplugged, the USB port
# switching modes at boot). A vanished device's fd stays "readable" forever and
# every read fails, so it must be dropped, or select() never sleeps again and
# the app spins at 100% CPU. New keyboards are picked up every RESCAN seconds.
RESCAN = 3.0


def open_keyboards(known=()):
    """Every input device with keys that isn't open yet (paths in known)."""
    out = []
    for path in evdev.list_devices():
        if path in known:
            continue
        try:
            d = evdev.InputDevice(path)
            if e.EV_KEY in d.capabilities():
                out.append(d)
            else:
                d.close()
        except OSError:
            pass
    return out


def drop_device(devices, d, err):
    """Forget a device that's gone (its reads fail with ENODEV or similar)."""
    if d in devices:
        devices.remove(d)
        log.info("input device %s (%s) gone: %s", d.path, getattr(d, "name", "?"), err)
    try:
        d.close()
    except OSError:
        pass


class Keys:
    def __init__(self, extra=None, repeatable=(), text_mode=None):
        self.text_mode = text_mode or (lambda: False)
        self.keymap = {**BASE, **(extra or {})}     # evdev codes are ints: no dict(**kw)
        self.repeatable = REPEATABLE | set(repeatable)
        self.devices = open_keyboards()
        self._scan_at = time.monotonic() + RESCAN
        self._last = (None, None, -1.0, -1.0)   # last key: (device, code, down at, up at)
        self._held = set()                       # modifiers held
        self.rep = Repeater()

    def rescan(self):
        """Open keyboards plugged in since the last look (at most every RESCAN s)."""
        now = time.monotonic()
        if now >= self._scan_at:
            self._scan_at = now + RESCAN
            new = open_keyboards({d.path for d in self.devices})
            for d in new:
                log.info("input device %s (%s) added", d.path, d.name)
            self.devices.extend(new)

    def read(self, timeout):
        """Keys pressed within timeout seconds (Key("other") for unmapped ones)."""
        self.rescan()
        if not self.devices:
            select.select([], [], [], min(timeout, RESCAN))
            return []
        ready, _, _ = select.select(self.devices, [], [], min(timeout, self.rep.wait()))
        out = []
        for d in ready:
            try:
                for ev in d.read():
                    if ev.type != e.EV_KEY:
                        continue
                    if ev.code in SHIFT | CTRL | ALT:
                        (self._held.add if ev.value else self._held.discard)(ev.code)
                        continue
                    t = ev.timestamp()
                    if ev.value == 0:
                        self.rep.release(d.path, ev.code)
                        dev, code, down, _ = self._last
                        if dev == d.path and code == ev.code:
                            self._last = (dev, code, down, t)
                        continue
                    if ev.value == 2:
                        continue                 # repeats are ours (Repeater)
                    if ev.value == 1:
                        dev, code, down, up = self._last
                        self._last = (d.path, ev.code, t, -1.0)
                        if (dev == d.path and code == ev.code and up >= down >= 0
                                and up - down >= HUMAN_HOLD and t - up < DEBOUNCE):
                            log.info("key %s again %.0f ms after release: ignored as bounce",
                                     e.KEY.get(ev.code, ev.code), (t - up) * 1000)
                            continue
                        log.info("key %s (%s)", e.KEY.get(ev.code, ev.code), d.name)
                    term = term_of(ev.code, bool(self._held & SHIFT), bool(self._held & CTRL),
                                   bool(self._held & ALT))
                    if self.text_mode():
                        action = typed(ev.code, term)
                        if self._held & (CTRL | ALT) and action and action.startswith("ch:"):
                            action = None        # Ctrl/Alt+letter isn't text
                        if action:
                            k = Key(action, term, ev.code)
                            out.append(k)
                            self.rep.press(d.path, ev.code, k,
                                           action in TYPING_REPEAT or action.startswith("ch:"))
                        continue
                    action = self.keymap.get(ev.code)
                    if action in ("s0", "s1", "s2", "s3", "s4") and self._held & SHIFT:
                        action = None            # Shift+4 types "$": not a soft key
                    k = Key(action or "other", term, ev.code)
                    out.append(k)
                    self.rep.press(d.path, ev.code, k, bool(action) and action in self.repeatable)
            except BlockingIOError:
                pass
            except OSError as err:                   # unplugged: drop it, don't spin on it
                drop_device(self.devices, d, err)
                self.rep.release(d.path, None)
        return out + self.rep.due()

    def close(self):
        for d in self.devices:
            d.close()
