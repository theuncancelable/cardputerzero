"""Keyboard input from every evdev device that has keys (built-in keyboard and ZeroDesk).

Each press comes back as a Key: an action name for navigation (up, ok, back,
s0-s4 for the soft-key bar...) and, for keys that type something, the
character. Screens with a text field use .char; everything else uses .action.
"""

import logging
import select
import time
from dataclasses import dataclass

try:
    import evdev
    from evdev import ecodes as e
except ImportError:          # a Mac, for --preview: only Key and make() are needed
    evdev = e = None


@dataclass
class Key:
    action: str           # navigation action, soft key, "char", or "tv" (TV remote; .char = what)
    char: str = ""        # what the key types, if anything
    nav: str = ""         # the navigation meaning of a letter key (f/x/z/c, space, 4-8)

    def __eq__(self, other):
        if isinstance(other, str):
            return self.action == other
        return NotImplemented

    __hash__ = None


def make(action):
    """A Key for an action name (soft keys, previews and tests)."""
    return Key(action)


log = logging.getLogger("tvbox.keys")


def _tables():
    global NAV, LETTER_NAV, SOFT, CHARS, SHIFTED, SHIFT_KEYS, TV, TV_DEVICE
    # Navigation. The letters are where the arrows sit on the fn layer: depending
    # on the layer the keyboard sends KEY_UP or the letter itself.
    NAV = {
        e.KEY_UP: "up", e.KEY_DOWN: "down", e.KEY_LEFT: "left", e.KEY_RIGHT: "right",
        e.KEY_ENTER: "ok", e.KEY_KPENTER: "ok",
        e.KEY_ESC: "back", e.KEY_GRAVE: "back",
        e.KEY_BACKSPACE: "del", e.KEY_DELETE: "del",
        e.KEY_TAB: "tab",
        e.KEY_PLAYPAUSE: "pause", e.KEY_NEXTSONG: "next", e.KEY_PREVIOUSSONG: "prev",
        e.KEY_VOLUMEUP: "volup", e.KEY_VOLUMEDOWN: "voldown",
    }
    # Letters that double as arrows when no text field has focus.
    LETTER_NAV = {e.KEY_F: "up", e.KEY_X: "down", e.KEY_Z: "left", e.KEY_C: "right",
                  e.KEY_SEMICOLON: "up", e.KEY_DOT: "down", e.KEY_COMMA: "left", e.KEY_SLASH: "right",
                  e.KEY_SPACE: "ok"}
    # The five keys right under the screen drive the soft-key bar.
    SOFT = {e.KEY_4: "s0", e.KEY_5: "s1", e.KEY_6: "s2", e.KEY_7: "s3", e.KEY_8: "s4"}

    CHARS = {}
    for _c in "abcdefghijklmnopqrstuvwxyz":
        CHARS[getattr(e, "KEY_" + _c.upper())] = _c
    for _c in "0123456789":
        CHARS[getattr(e, "KEY_" + _c)] = _c
    CHARS.update({e.KEY_SPACE: " ", e.KEY_MINUS: "-", e.KEY_EQUAL: "=", e.KEY_DOT: ".",
                  e.KEY_COMMA: ",", e.KEY_SLASH: "/", e.KEY_SEMICOLON: ";", e.KEY_APOSTROPHE: "'",
                  e.KEY_LEFTBRACE: "[", e.KEY_RIGHTBRACE: "]", e.KEY_BACKSLASH: "\\"})
    SHIFTED = {"1": "!", "2": "@", "3": "#", "4": "$", "5": "%", "6": "^", "7": "&", "8": "*",
               "9": "(", "0": ")", "-": "_", "=": "+", "'": '"', ";": ":", "/": "?", ",": "<", ".": ">"}
    SHIFT_KEYS = {e.KEY_LEFTSHIFT, e.KEY_RIGHTSHIFT}
    # The TV's remote, over HDMI-CEC: the kernel's rc-cec keymap on the "vc4-hdmi"
    # input device. These always drive playback, whatever the LCD shows.
    TV_DEVICE = "vc4-hdmi"
    TV = {
        e.KEY_OK: "pause", e.KEY_SELECT: "pause", e.KEY_ENTER: "pause", e.KEY_PLAYPAUSE: "pause",
        e.KEY_PLAY: "play", e.KEY_PAUSE: "pausing", e.KEY_STOP: "stop",
        e.KEY_LEFT: "back10", e.KEY_RIGHT: "fwd10", e.KEY_UP: "fwd60", e.KEY_DOWN: "back60",
        e.KEY_REWIND: "back30", e.KEY_FASTFORWARD: "fwd30",
        e.KEY_NEXT: "next", e.KEY_NEXTSONG: "next", e.KEY_CHANNELUP: "next",
        e.KEY_PREVIOUS: "prev", e.KEY_PREVIOUSSONG: "prev", e.KEY_CHANNELDOWN: "prev",
        e.KEY_EXIT: "osd", e.KEY_BACK: "osd", e.KEY_INFO: "osd",
    }


if e is not None:
    _tables()

REPEATABLE = {"up", "down", "left", "right", "del", "volup", "voldown"}

# The keyboard chip (TCA8418) can report one press as two in quick succession.
DEBOUNCE = 0.12


class Keys:
    def __init__(self):
        self.devices = []
        for path in evdev.list_devices():
            try:
                d = evdev.InputDevice(path)
                if e.EV_KEY in d.capabilities():
                    self.devices.append(d)
                else:
                    d.close()
            except OSError:
                pass
        self._last_press = {}
        self.shift = False
        # Off while a text field has focus: ZeroDesk types a whole string within
        # milliseconds, and debouncing would eat every repeated letter.
        self.debounce = DEBOUNCE

    def read(self, timeout):
        """Return the Keys pressed within timeout seconds."""
        if not self.devices:
            select.select([], [], [], timeout)
            return []
        ready, _, _ = select.select(self.devices, [], [], timeout)
        out = []
        for d in ready:
            try:
                for ev in d.read():
                    if ev.type != e.EV_KEY:
                        continue
                    if ev.code in SHIFT_KEYS:
                        self.shift = ev.value != 0
                        continue
                    if ev.value == 0:
                        continue
                    if ev.value == 1:
                        t = time.monotonic()
                        gap = t - self._last_press.get((d.path, ev.code), -1)
                        self._last_press[(d.path, ev.code)] = t
                        if gap < self.debounce:
                            continue
                    if d.name == TV_DEVICE:
                        name = TV.get(ev.code)
                        if name and (ev.value == 1 or name in ("back10", "fwd10")):
                            log.info("tv key %s", e.KEY.get(ev.code, ev.code))
                            out.append(Key("tv", name))
                        continue
                    k = self._translate(ev.code)
                    if k is None:
                        continue
                    if ev.value == 2 and k.action not in REPEATABLE and k.action != "char":
                        continue
                    out.append(k)
            except (BlockingIOError, OSError):
                pass
        return out

    def _translate(self, code):
        if code in NAV:
            return Key(NAV[code])
        ch = CHARS.get(code)
        if ch is not None:
            if self.shift:
                ch = SHIFTED.get(ch, ch.upper())
            soft = SOFT.get(code, "")
            return Key("char", ch, LETTER_NAV.get(code, soft))
        log.info("unmapped key %s", e.KEY.get(code, code))
        return None

    def close(self):
        for d in self.devices:
            d.close()
