"""Keyboard for a terminal: every key becomes the bytes a terminal sends.

The kit's typing reader drops Ctrl/Alt+letter (they aren't text); a shell needs
them, so this reader is the kit's (same devices, Sym table, bounce filter) with
terminal translation for everything. Each press is a flipkit Key whose action
the kit's screens understand (help, s0-s4 on Fn+4..8, arrows, ok, back, ...)
and whose .term is what the shell gets.
"""

import logging

from flipkit import keys as kk
from flipkit.keys import Key

e = kk.e
log = logging.getLogger("flipterm.keys")

SOFT = {} if e is None else {e.KEY_F4: "s0", e.KEY_F5: "s1", e.KEY_F6: "s2", e.KEY_F7: "s3",
                             e.KEY_F8: "s4"}
MOD_SUFFIX = {"A", "B", "C", "D", "H", "F"}       # CSI 1;m X keys
EXTRA_SEQ = {} if e is None else {
    e.KEY_F5: "\x1b[15~", e.KEY_F6: "\x1b[17~", e.KEY_F7: "\x1b[18~", e.KEY_F8: "\x1b[19~",
    e.KEY_F9: "\x1b[20~", e.KEY_F10: "\x1b[21~", e.KEY_F11: "\x1b[23~", e.KEY_F12: "\x1b[24~",
}
_CTRL_PUNCT = {"@": "\x00", " ": "\x00", "2": "\x00", "[": "\x1b", "3": "\x1b", "\\": "\x1c",
               "4": "\x1c", "]": "\x1d", "5": "\x1d", "^": "\x1e", "6": "\x1e", "_": "\x1f",
               "7": "\x1f", "-": "\x1f", "/": "\x1f", "?": "\x7f", "8": "\x7f"}


def ctrl_of(t):
    """What Ctrl+<t> sends (t: what the key sends alone)."""
    if t and len(t) == 1:
        c = t
        if c.isalpha() and c.isascii():
            return chr(ord(c.lower()) - 96)
        return _CTRL_PUNCT.get(c, c)
    return with_modifier(t, 5)


def with_modifier(t, m):
    """Arrows/Home/End with a modifier: ESC [ A -> ESC [ 1 ; m A (xterm)."""
    if t and t.startswith("\x1b[") and len(t) == 3 and t[2] in MOD_SUFFIX:
        return "\x1b[1;%d%s" % (m, t[2])
    if t and t.startswith("\x1b[") and t.endswith("~"):
        return t[:-1] + ";%d~" % m
    return t


def term_bytes(code, shift, ctrl, alt):
    """The bytes for one key with the modifiers held."""
    if code in EXTRA_SEQ:
        t = EXTRA_SEQ[code]
    else:
        t = kk.term_of(code, shift, False, False)
    if t is None:
        return None
    if ctrl:
        t = ctrl_of(t)
    if alt:
        if len(t) == 1:
            t = "\x1b" + t
        else:
            t = with_modifier(t, 3)
    return t


def action_of(code, term):
    if code in SOFT:
        return SOFT[code]
    a = kk.typed(code, term)
    if a is None:
        return "other"
    return a


class TermKeys(kk.Keys):
    """kit.Keys' devices, read for a terminal. Call events(dev) for a device
    that select() says is ready (the app's loop also waits on the pty)."""

    def __init__(self):
        super().__init__()

    def events(self, d):
        out = []
        try:
            for ev in d.read():
                if ev.type != e.EV_KEY:
                    continue
                if ev.code in kk.SHIFT | kk.CTRL | kk.ALT:
                    (self._held.add if ev.value else self._held.discard)(ev.code)
                    continue
                t = ev.timestamp()
                if ev.value == 0:
                    self.rep.release(d.path, ev.code)
                    dev, code, down, _ = self._last
                    if dev == d.path and code == ev.code:
                        self._last = (dev, code, down, t)
                    continue
                if ev.value == 1:
                    dev, code, down, up = self._last
                    self._last = (d.path, ev.code, t, -1.0)
                    if (dev == d.path and code == ev.code and up >= down >= 0
                            and up - down >= kk.HUMAN_HOLD and t - up < kk.DEBOUNCE):
                        continue                      # the keyboard chip's double report
                term = term_bytes(ev.code, bool(self._held & kk.SHIFT),
                                  bool(self._held & kk.CTRL), bool(self._held & kk.ALT))
                if ev.value == 2:
                    continue                          # repeats come from kk.Repeater
                action = action_of(ev.code, term)
                if self._held & (kk.CTRL | kk.ALT) and action.startswith("ch:"):
                    action = "other"
                k = Key(action, term, ev.code)
                out.append(k)
                # Held, everything that types repeats (like any terminal); help and soft keys don't.
                self.rep.press(d.path, ev.code, k,
                               action != "help" and action not in SOFT.values())
        except BlockingIOError:
            pass
        except OSError as err:                       # unplugged: drop it (see kk.RESCAN)
            kk.drop_device(self.devices, d, err)
            self.rep.release(d.path, None)
        return out
