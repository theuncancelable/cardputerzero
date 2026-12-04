"""Save the Cardputer's LCD (RGB565 framebuffer) as a PNG: lcdshot.py out.png"""
import sys
import numpy as np
from PIL import Image
name = "fb0"
w, h = (int(v) for v in open("/sys/class/graphics/%s/virtual_size" % name).read().split(","))
stride = int(open("/sys/class/graphics/%s/stride" % name).read())
raw = np.frombuffer(open("/dev/" + name, "rb").read(stride * h), dtype="<u2").reshape(h, stride // 2)[:, :w]
r = ((raw >> 11) & 0x1F) << 3
g = ((raw >> 5) & 0x3F) << 2
b = (raw & 0x1F) << 3
Image.fromarray(np.dstack([r, g, b]).astype(np.uint8)).resize((w * 2, h * 2), Image.NEAREST).save(sys.argv[1])
