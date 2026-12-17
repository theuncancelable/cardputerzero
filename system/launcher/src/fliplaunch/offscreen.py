"""The "powered off" screen, left on the LCD after a power-off.

    python3 -m fliplaunch.offscreen OUT.fb      (build-deb.sh, at package time)

The CardputerZero can't cut its own power: after `systemctl poweroff` the
board stays on until the switch is slid off, the LCD keeps its last picture
and the backlight goes fully on. So the last picture should say what happened.
It shows, without words, a dim power symbol and the red power switch
beside the screen sliding left (off), then right (on). This renders it once, as raw RGB565 for the 320x170 panel; the shutdown hook
/usr/lib/systemd/system-shutdown/fliplaunch-off copies it to the framebuffer
after every service has stopped (the home screen clears the screen when it
stops, so it can't be drawn from there).
"""

import sys

from flipkit import gfx
from flipkit.gfx import DIM, MID, RED, Canvas

PANEL = (320, 170)


ARROW = [                       # 9x7, pointing right
    ".....#...",
    "......#..",
    "########.",
    "#########",
    "########.",
    "......#..",
    ".....#...",
]
SW_W, SW_H = 16, 16            # the switch's square well; the knob slides left/right
KNOB_W = 5                     # a thin upright knob


def power_icon(c, cx, cy, r, color):
    """The power symbol: a ring open at the top, a bar through the gap."""
    c.d.arc((cx - r, cy - r, cx + r, cy + r), -60, 240, fill=color, width=2)
    c.fill(cx - 1, cy - r - 2, 2, r + 1, color)


def switch(c, x, y, on):
    """The power switch beside the screen: a thin red knob in a square well,
    right is on, left is off."""
    c.sunken(x, y, SW_W, SW_H)
    kx = x + SW_W - KNOB_W - 1 if on else x + 1
    c.raised(kx, y + 1, KNOB_W - 1, SW_H - 3, RED, d=1)


def draw(c):
    # The power symbol, dim (it's off); under it, how to start again: slide
    # the switch left (off), then right (on).
    cx = gfx.W // 2
    power_icon(c, cx, 24, 13, DIM)
    gap, aw = 5, len(ARROW[0])
    total = 3 * SW_W + 2 * (aw + 2 * gap)
    x, y = cx - total // 2, 52
    for i, on in enumerate((True, False, True)):
        switch(c, x, y, on)
        x += SW_W
        if i < 2:
            c.bitmap(x + gap, y + (SW_H - len(ARROW)) // 2, ARROW, MID)
            x += aw + 2 * gap


def render():
    """The frame as raw little-endian RGB565 bytes, the panel's own format."""
    import numpy as np

    c = Canvas()
    draw(c)
    a = np.asarray(gfx.panel_image(c, PANEL[0] // gfx.PANEL_W), dtype=np.uint16)
    assert a.shape[1::-1] == PANEL, a.shape
    px = ((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)
    return px.astype("<u2").tobytes()


def main(argv):
    if len(argv) != 2:
        print("usage: python3 -m fliplaunch.offscreen OUT.fb", file=sys.stderr)
        return 2
    with open(argv[1], "wb") as f:
        f.write(render())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
