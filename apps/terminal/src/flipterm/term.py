"""The emulator (pyte, with scrollback and the alternate screen) and the shell's pty."""

import collections
import logging
import os
import re

import pyte
from pyte.screens import StaticDefaultDict

log = logging.getLogger("flipterm")

HISTORY = 1000                 # lines of scrollback
ALT_MODES = (1049 << 5, 1047 << 5, 47 << 5)    # pyte shifts private modes by 5


def _tolerant(fn):
    """pyte 0.8 passes private=True to any CSI handler after "CSI ?"; most don't take it."""
    def call(*args, **kwargs):
        if kwargs.get("private"):
            try:
                return fn(*args, **kwargs)
            except TypeError:
                return None              # a private variant pyte doesn't know: ignore it
        return fn(*args, **kwargs)
    return call


# xterm's "CSI > ..." / "CSI = ..." / "CSI < ..." sequences (vim's modifyOtherKeys,
# secondary device attributes, mouse reports): pyte 0.8 skips the ">" and would run
# the rest as a plain sequence ("CSI > 4;2 m" would turn underline on), so drop them.
_XTERM_PRIVATE = re.compile(rb"\x1b\[[<=>][0-9;:]*[ -/]*[@-~]")
_PARTIAL = re.compile(rb"\x1b(\[[<=>?0-9;:]*[ -/]*)?$")


class Stream:
    """pyte.ByteStream with the filter above, safe across chunk boundaries, and a
    parser that survives a bad sequence instead of dying with the app."""

    def __init__(self, screen):
        self.screen = screen
        self.stream = pyte.ByteStream(screen)
        self.tail = b""

    def feed(self, data):
        data = self.tail + data
        self.tail = b""
        m = _PARTIAL.search(data[-24:]) if b"\x1b" in data[-24:] else None
        if m:
            cut = len(data) - 24 + m.start() if len(data) > 24 else m.start()
            data, self.tail = data[:cut], data[cut:]
        data = _XTERM_PRIVATE.sub(b"", data)
        try:
            self.stream.feed(data)
        except Exception:
            log.exception("emulator error; parser reset")
            st = self.stream
            st._parser = st._parser_fsm()
            st._taking_plain_text = next(st._parser)


class TermScreen(pyte.Screen):
    """A pyte screen that keeps lines scrolled off the top, and switches to an
    alternate screen for full-screen programs (vim, htop, less) so the shell's
    screen comes back when they exit."""

    def __init__(self, columns, lines):
        self.history = collections.deque(maxlen=HISTORY)
        self.alt = None            # the saved main screen while the alternate one is up
        self.reply = lambda s: None
        super().__init__(columns, lines)
        for name in set(pyte.Stream.csi.values()):
            setattr(self, name, _tolerant(getattr(self, name)))

    # ---- scrollback ----
    def index(self):
        top, bottom = self.margins or (0, self.lines - 1)
        if (self.cursor.y == bottom and top == 0 and bottom == self.lines - 1
                and self.alt is None):
            self.history.append(self.buffer[0])   # index() drops this line object
        super().index()

    # ---- alternate screen ----
    def set_mode(self, *modes, **kwargs):
        if kwargs.get("private") and self.alt is None:
            shifted = [m << 5 for m in modes]
            if any(m in ALT_MODES for m in shifted):
                if 1049 in modes:
                    self.save_cursor()
                self.alt = self._copy()
                self.buffer.clear()
                self.dirty.update(range(self.lines))
        super().set_mode(*modes, **kwargs)

    def reset_mode(self, *modes, **kwargs):
        if kwargs.get("private") and self.alt is not None:
            shifted = [m << 5 for m in modes]
            if any(m in ALT_MODES for m in shifted):
                saved, self.alt = self.alt, None
                self.buffer.clear()
                for y, line in saved.items():
                    if y < self.lines:
                        self.buffer[y] = line
                if 1049 in modes:
                    self.restore_cursor()
                self.dirty.update(range(self.lines))
        super().reset_mode(*modes, **kwargs)

    def _copy(self):
        out = {}
        for y, line in self.buffer.items():
            nl = StaticDefaultDict(line.default)
            nl.update(line)
            out[y] = nl
        return out

    # ---- size ----
    def resize(self, lines=None, columns=None):
        """Resize keeping the cursor's line on screen: lines that no longer fit
        above it go to the scrollback (pyte would drop them from the top)."""
        lines, columns = lines or self.lines, columns or self.columns
        if (lines, columns) == (self.lines, self.columns):
            return
        k = max(0, self.cursor.y + 1 - lines)
        if self.alt is None:
            for y in range(k):
                self.history.append(self.buffer[y])
        kept = {y - k: self.buffer[y] for y in range(k, k + lines) if y in self.buffer}
        self.buffer.clear()
        self.buffer.update(kept)
        if columns < self.columns:
            for line in self.buffer.values():
                for x in range(columns, self.columns):
                    line.pop(x, None)
        self.cursor.y -= k
        self.lines, self.columns = lines, columns
        self.margins = None
        self.tabstops = set(range(8, columns, 8))
        self.ensure_hbounds()
        self.ensure_vbounds()
        self.dirty.update(range(lines))

    def write_process_input(self, data):
        self.reply(data)          # answers to queries (device attributes, cursor position)


class Shell:
    """bash in a pty."""

    def __init__(self, rows, cols, argv=None):
        from ptyprocess import PtyProcess

        env = dict(os.environ)
        for k in ("PYTHONPATH", "COLUMNS", "LINES", "COLORTERM"):
            env.pop(k, None)
        env["TERM"] = "xterm-256color"
        env.setdefault("LANG", "C.UTF-8")
        env.setdefault("SHELL", "/bin/bash")
        home = env.get("HOME") or os.path.expanduser("~")
        self.proc = PtyProcess.spawn(argv or ["/bin/bash", "-l", "-i"], cwd=home, env=env,
                                     dimensions=(rows, cols))
        self.fd = self.proc.fd
        os.set_blocking(self.fd, False)
        self.alive = True

    def fileno(self):
        return self.fd

    def read(self, n=4096):
        """Bytes from the shell (b"" if none right now); sets alive=False at the end."""
        try:
            data = os.read(self.fd, n)
        except BlockingIOError:
            return b""
        except OSError:            # EIO: the shell has gone
            self.alive = False
            return b""
        if not data:
            self.alive = False
        return data

    def write(self, s):
        if not self.alive or not s:
            return
        data = s.encode("utf-8") if isinstance(s, str) else s
        while data:
            try:
                n = os.write(self.fd, data)
                data = data[n:]
            except BlockingIOError:
                import select
                select.select([], [self.fd], [], 0.2)
            except OSError:
                self.alive = False
                return

    def resize(self, rows, cols):
        try:
            self.proc.setwinsize(rows, cols)
        except OSError:
            pass

    def close(self):
        try:
            if self.proc.isalive():
                self.proc.terminate(force=True)
        except Exception:
            pass
