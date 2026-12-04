"""Save the CardputerZero's screen (/dev/fb0, RGB565) as a PNG. Run on the device:
    python3 fbshot.py out.png
"""
import sys

import numpy as np
from PIL import Image

sysfs = "/sys/class/graphics/fb0/"
w, h = (int(v) for v in open(sysfs + "virtual_size").read().split(","))
stride = int(open(sysfs + "stride").read())
raw = np.frombuffer(open("/dev/fb0", "rb").read(stride * h), dtype="<u2").reshape(h, stride // 2)[:, :w]
r = ((raw >> 11) & 0x1F) << 3
g = ((raw >> 5) & 0x3F) << 2
b = (raw & 0x1F) << 3
Image.fromarray(np.dstack([r, g, b]).astype(np.uint8)).save(sys.argv[1] if len(sys.argv) > 1 else "fb.png")
