#!/usr/bin/env python3
"""Headless timing check: is the measured words-per-minute the one that's set?

Runs Reader through the kit's real frame loop (flipkit.run.run) with no
keyboard, no backlight and a display that does all the work of a real frame
(theme, compose, RGB565, changed-row diff) but writes nothing. It records
when each word reaches the "display" and compares that with the setting.

  PYTHONPATH=src python3 tools/timing.py [BOOK] [WPM ...]      (Mac or device)
"""

import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
if os.path.isdir("/usr/share/APPLaunch/apps/fliprsvp"):
    sys.path.insert(0, "/usr/share/APPLaunch/apps/fliprsvp")

import numpy as np  # noqa: E402

from flipkit import device, gfx, run as runmod  # noqa: E402
from flipkit.gfx import compose  # noqa: E402


class FakeKeys:
    def read(self, timeout):
        time.sleep(timeout)
        return []

    def close(self):
        pass


class FakeDisplay:
    """FramebufferDisplay's work without the framebuffer: 320x170 RGB565, row diff."""

    def __init__(self):
        self.prev, self.rows, self.frames, self.log = None, [], 0, []
        self.app = None

    def show(self, canvas):
        a = compose(canvas).astype(np.uint16)
        px = (((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)).astype("<u2")
        out = px.view(np.uint8).reshape(px.shape[0], -1)
        if self.prev is not None:
            ch = np.flatnonzero((out != self.prev).any(axis=1))
            if len(ch):
                self.rows.append(int(ch[-1] - ch[0] + 1))
                _ = out[ch[0]:ch[-1] + 1].tobytes()       # what would be written
        self.prev = out
        self.frames += 1
        r = self.app.stack[-1] if self.app and self.app.stack else None
        if r is not None and hasattr(r, "player"):
            if not self.log or self.log[-1][1] != r.player.pos:
                self.log.append((time.monotonic(), r.player.pos))

    def off(self):
        pass

    def close(self):
        pass


def measure(path, wpm, seconds):
    from fliprsvp.app import Reader, Reading
    from fliprsvp.books import load
    from fliprsvp.store import Library, State

    home = tempfile.mkdtemp()
    state = State(os.path.join(home, "state.json"))
    app = Reader(state, Library(state, home=home))
    book = load(path, cache=False)
    r = Reading(path, book, state, app.clock)
    r.player.seek(0)
    r.player.wpm = wpm
    app.stack.append(r)
    disp = FakeDisplay()
    disp.app = app
    gfx.FramebufferDisplay = lambda: disp
    device.Device = device.NoDevice
    stopper = threading.Timer(seconds, lambda: setattr(app, "quit", True))
    r.player.play(time.monotonic())
    stopper.start()
    runmod.run(app, keys=FakeKeys())
    stopper.cancel()

    log = disp.log[1:]                       # from the first word change on
    shown = [p for _, p in log]
    t = [x for x, _ in log]
    n = len(log) - 1
    elapsed = t[-1] - t[0]
    sched = sum(r.player.timing.duration(i, wpm) for i in shown[:-1])
    # Per-word error: when each word appeared vs. the ideal schedule from the first.
    err, ideal = [], t[0]
    for k in range(1, len(log)):
        ideal += r.player.timing.duration(shown[k - 1], wpm)
        err.append((t[k] - ideal) * 1000)
    skipped = sum(1 for a, b in zip(shown, shown[1:]) if b != a + 1)
    whole = len(book) >= 2 and shown[-1] >= len(book) - 1
    return {
        "wpm": wpm, "words": n, "elapsed": elapsed,
        "measured_wpm": n / elapsed * 60,
        "schedule_wpm": n / sched * 60,       # what the timing rules ask for over these words
        "timing_error_pct": (elapsed / sched - 1) * 100,
        "late_ms_mean": sum(err) / len(err), "late_ms_max": max(err),
        "skipped": skipped, "whole_book": whole,
        "rows_mean": sum(disp.rows) / max(1, len(disp.rows)), "rows_max": max(disp.rows or [0]),
        "frames": disp.frames,
    }


def main():
    args = sys.argv[1:]
    path = args.pop(0) if args and not args[0].isdigit() else None
    if path is None:
        from fliprsvp.store import SAMPLE_DIR
        path = os.path.join(SAMPLE_DIR, "welcome.md")
    speeds = [int(a) for a in args] or [300, 600, 1000]
    from fliprsvp.books import load
    n = len(load(path, cache=False))
    for wpm in speeds:
        secs = n / wpm * 60 + 2                    # the whole book, so the mean weight is exact
        m = measure(path, wpm, secs)
        print("set %4d WPM: %4d words in %6.2f s -> measured %6.1f WPM (rules over these words "
              "%6.1f, timing error %+.2f%%), late per word mean %+.1f ms max %+.1f ms, skipped %d, "
              "whole book %s, %d frames, rows/frame mean %.0f max %d"
              % (wpm, m["words"], m["elapsed"], m["measured_wpm"], m["schedule_wpm"],
                 m["timing_error_pct"], m["late_ms_mean"], m["late_ms_max"], m["skipped"],
                 m["whole_book"], m["frames"], m["rows_mean"], m["rows_max"]), flush=True)


if __name__ == "__main__":
    main()
