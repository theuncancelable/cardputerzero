"""Two keyboards: the CardputerZero's own keys drive the app, the steno
keyboard only types into the practice field.

The steno keyboard (a Nolltronics EcoSteno in word-output mode, or any USB
keyboard) translates on its own and sends finished words as ordinary USB HID
keystrokes: letters, Shift, space, punctuation, and Backspace for steno undo.
It's told apart from the built-in keyboard (tca8418, no USB) and ZeroDesk's
virtual one by being a USB device with letter keys, or by its name
(STENO_NAMES). It's grabbed, so nothing else sees what it types, and read
here without the kit's key map, debounce or repeat: its letters are text,
never arrows or soft keys.

Its keystrokes reach the app as Key("steno:<char>") and Key("steno:del").
"""

import logging
import select
import time

from flipkit import keys as fk

try:
    from evdev import ecodes as e
except ImportError:          # previews on a Mac
    e = None

log = logging.getLogger("flipsteno.input")

STENO_NAMES = ("ecosteno", "nolltronics", "steno", "javelin", "georgi")
NOT_STENO = ("tca8418", "zerodesk", "gpio_ir", "vc4-hdmi", "headphone")

# US layout, as a steno engine types it.
_SHIFTED = dict(zip("1234567890-=[]\\;'`,./", "!@#$%^&*()_+{}|:\"~<>?"))
CHARS, SHIFT, DELETE = {}, set(), set()
if e is not None:
    CHARS = {e.KEY_MINUS: "-", e.KEY_EQUAL: "=", e.KEY_LEFTBRACE: "[", e.KEY_RIGHTBRACE: "]",
             e.KEY_BACKSLASH: "\\", e.KEY_SEMICOLON: ";", e.KEY_APOSTROPHE: "'", e.KEY_GRAVE: "`",
             e.KEY_COMMA: ",", e.KEY_DOT: ".", e.KEY_SLASH: "/", e.KEY_SPACE: " ",
             e.KEY_TAB: " ", e.KEY_ENTER: " ", e.KEY_KPENTER: " ",
             e.KEY_KPASTERISK: "*", e.KEY_KPPLUS: "+", e.KEY_KPMINUS: "-", e.KEY_KPDOT: ".",
             e.KEY_KPSLASH: "/"}
    for _i in range(10):
        CHARS[getattr(e, "KEY_%d" % _i)] = str(_i)
        CHARS[getattr(e, "KEY_KP%d" % _i)] = str(_i)
    for _c in "abcdefghijklmnopqrstuvwxyz":
        CHARS[getattr(e, "KEY_" + _c.upper())] = _c
    SHIFT = {e.KEY_LEFTSHIFT, e.KEY_RIGHTSHIFT}
    DELETE = {e.KEY_BACKSPACE}


def char_of(code, shift, caps=False):
    ch = CHARS.get(code)
    if ch is None:
        return None
    if ch.isalpha():
        return ch.upper() if shift != caps else ch
    return _SHIFTED.get(ch, ch) if shift else ch


def is_steno(dev):
    """A keyboard to read as steno: named like one, or any USB keyboard with letters."""
    name = (dev.name or "").lower()
    if any(n in name for n in NOT_STENO):
        return False
    if any(n in name for n in STENO_NAMES):
        return True
    phys = (getattr(dev, "phys", "") or "").lower()
    if "usb" not in phys:
        return False
    try:
        caps = dev.capabilities().get(e.EV_KEY, [])
    except OSError:
        return False
    return e.KEY_A in caps and e.KEY_Z in caps and e.KEY_SPACE in caps


class _UIKeys(fk.Keys):
    """The kit's reader for the built-in keyboard, never reopening a steno one."""

    def __init__(self, owner, *a, **kw):
        self.owner = owner
        super().__init__(*a, **kw)

    def rescan(self):
        now = time.monotonic()
        if now >= self._scan_at:
            self._scan_at = now + fk.RESCAN
            known = {d.path for d in self.devices} | {d.path for d in self.owner.steno}
            new = fk.open_keyboards(known)
            for d in new:
                log.info("input device %s (%s, %s) added", d.path, d.name, d.phys)
            self.devices.extend(new)


class Input:
    """run(app, keys=Input(...)): the kit's keys plus steno text."""

    def __init__(self, keymap=None, repeatable=()):
        self.steno = []
        self.shift = set()
        self.caps = False
        self.ui = _UIKeys(self, keymap, repeatable)
        self._split()

    @property
    def connected(self):
        return bool(self.steno)

    def name(self):
        return self.steno[0].name if self.steno else ""

    def _split(self):
        for d in list(self.ui.devices):
            if is_steno(d):
                self.ui.devices.remove(d)
                try:
                    d.grab()                 # what it types goes nowhere else
                except OSError as err:
                    log.info("can't grab %s: %s", d.path, err)
                self.steno.append(d)
                log.info("steno keyboard %s (%s, %s)", d.path, d.name, d.phys)

    def read(self, timeout):
        self.ui.rescan()
        self._split()
        devs = self.ui.devices + self.steno
        wait = min(timeout, self.ui.rep.wait(), fk.RESCAN)
        if devs:
            ready, _, _ = select.select(devs, [], [], wait)
        else:
            select.select([], [], [], wait)
            ready = []
        out = []
        if any(d in self.ui.devices for d in ready) or self.ui.rep.wait() == 0:
            out += self.ui.read(0)
        for d in ready:
            if d in self.steno:
                out += self._read_steno(d)
        return out

    def _read_steno(self, d):
        out, t0, t1 = [], None, None
        try:
            for ev in d.read():
                if ev.type != e.EV_KEY:
                    continue
                t1 = ev.timestamp()
                t0 = t0 or t1
                if ev.code in SHIFT:
                    (self.shift.add if ev.value else self.shift.discard)(ev.code)
                    continue
                if ev.value != 1:
                    continue                     # releases; repeats (a held key) aren't steno
                if ev.code == e.KEY_CAPSLOCK:
                    self.caps = not self.caps
                elif ev.code in DELETE:
                    out.append(fk.Key("steno:del", None, ev.code))
                else:
                    ch = char_of(ev.code, bool(self.shift), self.caps)
                    if ch:
                        out.append(fk.Key("steno:" + ch, ch, ev.code))
        except BlockingIOError:
            pass
        except OSError as err:                   # unplugged
            log.info("steno keyboard %s gone: %s", d.path, err)
            self.steno.remove(d)
            self.shift.clear()
            try:
                d.close()
            except OSError:
                pass
        if out:
            # What the steno keyboard sent and how fast: checks SETTLE against real timing.
            text = "".join("\u232b" if k == "steno:del" else k[6:] for k in out)
            log.info("steno %r: %d keys in %.0f ms", text, len(out), ((t1 or 0) - (t0 or 0)) * 1000)
        return out

    def close(self):
        for d in self.steno:
            try:
                d.ungrab()
            except OSError:
                pass
            d.close()
        self.ui.close()
