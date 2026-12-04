"""Build the CardputerZero's firmware boot picture (CP0, style 9 in styles.py).

  python3 make.py                 -> splash.bin + preview.png
  scp splash.bin user@<device>:/tmp/ && ssh user@<device> \
    'sudo cp /tmp/splash.bin /boot/firmware/CardputerZero_splash_custom.bin'

The firmware shows it from power-on until Linux's LCD driver loads (~14 s).
Only the pixel bytes of M5's file (m5-original.bin) are replaced; the panel
setup commands stay as they are. Restore M5's: copy m5-original.bin instead
(the device also keeps /boot/firmware/CardputerZero_splash_custom.bin.m5-original).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "flipkit"))
sys.path.insert(0, HERE)

import splashbin  # noqa: E402
from flipkit.gfx import Canvas, panel_image  # noqa: E402

import styles  # noqa: E402

c = Canvas()
styles.s9_split(c)                        # chosen 2026-11-29: CP orange, 0 white, underline

land = panel_image(c)                     # 320x170, as you see it
land.resize((640, 340), 0).save(os.path.join(HERE, "preview.png"))
base = open(os.path.join(HERE, "m5-original.bin"), "rb").read()
out = splashbin.encode(base, land.rotate(90, expand=True))   # panel is 170x320 native
open(os.path.join(HERE, "splash.bin"), "wb").write(out)
print("wrote splash.bin and preview.png")
