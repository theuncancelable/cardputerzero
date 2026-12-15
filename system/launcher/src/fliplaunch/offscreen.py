"""The "powered off" screen, left on the LCD after a power-off.

    python3 -m fliplaunch.offscreen OUT.fb      (build-deb.sh, at package time)

The CardputerZero can't cut its own power: after `systemctl poweroff` the
board stays on until the switch is slid off, the LCD keeps its last picture
and the backlight goes fully on. So the last picture should say what happened.
This renders it once, as raw RGB565 for the 320x170 panel; the shutdown hook
/usr/lib/systemd/system-shutdown/fliplaunch-off copies it to the framebuffer
after every service has stopped (the home screen clears the screen when it
stops, so it can't be drawn from there).
"""

import sys

from flipkit import gfx
from flipkit.gfx import DIM, MID, ORANGE, Canvas

PANEL = (320, 170)


def draw(c):
    cx = gfx.W // 2
    c.text(cx, 20, "POWERED OFF", ORANGE, scale=2, align="center")
    c.hline(cx - 40, 38, 80, DIM)
    c.text(cx, 48, "SLIDE THE SWITCH", MID, align="center")
    c.text(cx, 58, "OFF, THEN ON TO START", MID, align="center")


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
