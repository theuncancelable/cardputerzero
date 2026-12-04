"""Read / rewrite the pixels of a Raspberry Pi firmware 'SPLASH ASM' file for the
CardputerZero ST7789 (170x320 native, rows of RGB565 big-endian)."""
import struct
from PIL import Image

NW, NH = 170, 320

def chunks(d):
    """Offsets (start of pixel bytes, count) of every pixel row, in order."""
    i = d.index(b'\x10\x00\x00', 250)        # first RAMWR command after the init block
    out = []
    while i < len(d) and len(out) < NH:
        op, flag, n = d[i], d[i+1:i+3], struct.unpack('<H', d[i+3:i+5])[0]
        assert op == 0x10, (i, d[i:i+8].hex())
        p = i + 5
        if flag == b'\x00\x00' and d[p] == 0x2c:   # RAMWR: command byte then pixels
            out.append((p + 1, n - 1))
        elif flag == b'\x00\x01':                  # data continuation: pixels only
            out.append((p, n))
        else:
            raise ValueError((i, d[i:i+8].hex()))
        i = p + n
    assert len(out) == NH and all(c == NW * 2 for _, c in out), (len(out),)
    return out, i

def decode(d):
    rows, _ = chunks(d)
    img = Image.new('RGB', (NW, NH))
    px = img.load()
    for y, (p, n) in enumerate(rows):
        for x in range(NW):
            v = (d[p + 2*x] << 8) | d[p + 2*x + 1]
            px[x, y] = (((v >> 11) & 31) * 255 // 31, ((v >> 5) & 63) * 255 // 63, (v & 31) * 255 // 31)
    return img

def encode(d, img):
    assert img.size == (NW, NH)
    rows, _ = chunks(d)
    out = bytearray(d)
    px = img.convert('RGB').load()
    for y, (p, n) in enumerate(rows):
        for x in range(NW):
            r, g, b = px[x, y]
            v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
            out[p + 2*x], out[p + 2*x + 1] = v >> 8, v & 255
    return bytes(out)
