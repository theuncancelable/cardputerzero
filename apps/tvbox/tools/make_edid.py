"""Write an EDID for a generic HDMI TV: 1280x720@60 (preferred) and 1920x1080@60,
with a CEA-861 extension declaring HDMI, stereo LPCM audio and CEC address 1.0.0.0.

For HDMI ports whose DDC line doesn't work (the EDID can't be read): without
one, the kernel falls back to 1024x768 DVI, which many TVs won't show, and
sends no audio. Load it at runtime (gone after a reboot):

  sudo sh -c 'cat edid.bin > /sys/kernel/debug/dri/0/HDMI-A-1/edid_override'
  sudo sh -c 'echo detect > /sys/class/drm/card0-HDMI-A-1/status'

Usage: make_edid.py > edid.bin   (--dvi for the plain 1.3 block used for benchmarks)
"""
import struct
import sys


def dtd(clock_khz, ha, hb, hso, hsw, va, vb, vso, vsw, hmm=885, vmm=498):
    c = clock_khz // 10
    return bytes([
        c & 0xFF, c >> 8,
        ha & 0xFF, hb & 0xFF, ((ha >> 8) << 4) | (hb >> 8),
        va & 0xFF, vb & 0xFF, ((va >> 8) << 4) | (vb >> 8),
        hso & 0xFF, hsw & 0xFF, ((vso & 0xF) << 4) | (vsw & 0xF),
        ((hso >> 8) << 6) | ((hsw >> 8) << 4) | ((vso >> 4) << 2) | (vsw >> 4),
        hmm & 0xFF, vmm & 0xFF, ((hmm >> 8) << 4) | (vmm >> 8),
        0, 0, 0x1E])          # non-interlaced, digital separate sync +/+


def text(tag, s):
    return bytes([0, 0, 0, tag, 0]) + (s.encode()[:12] + b"\n").ljust(13, b" ")


DTD_720 = dtd(74250, 1280, 370, 110, 40, 720, 30, 5, 5)
DTD_1080 = dtd(148500, 1920, 280, 88, 44, 1080, 45, 4, 5)
dvi = "--dvi" in sys.argv

e = bytearray(b"\x00\xff\xff\xff\xff\xff\xff\x00")
e += struct.pack(">H", (ord("T") - 64) << 10 | (ord("V") - 64) << 5 | (ord("B") - 64))  # maker "TVB"
e += struct.pack("<HI", 1, 1) + bytes([1, 36, 1, 3])     # product, serial, week 1, 2026, EDID 1.3
e += bytes([0x80, 89, 50, 0x78, 0x0A])                   # digital, 89x50 cm, gamma 2.2
e += bytes([0xEE, 0x91, 0xA3, 0x54, 0x4C, 0x99, 0x26, 0x0F, 0x50, 0x54])
e += bytes([0, 0, 0])                                    # no established timings
e += bytes([0x81, 0xC0, 0xD1, 0xC0]) + b"\x01\x01" * 6   # standard: 1280x720@60, 1920x1080@60
e += (DTD_1080 + DTD_720) if dvi else (DTD_720 + DTD_1080)
e += text(0xFC, "TVBOX BENCH" if dvi else "TVBOX HDMI TV")
e += bytes([0, 0, 0, 0xFD, 0, 24, 75, 15, 80, 16, 0, 10]) + b"      "
e += bytes([0 if dvi else 1])                            # extension blocks
e += bytes([(-sum(e)) & 0xFF])
assert len(e) == 128

if not dvi:
    blocks = bytearray()
    blocks += bytes([(2 << 5) | 5, 0x84, 16, 19, 31, 3])     # video: 720p60 (native), 1080p60, 720p50, 1080p50, 480p
    blocks += bytes([(1 << 5) | 3, 0x09, 0x07, 0x07])        # audio: LPCM 2ch, 32/44.1/48 kHz, 16/20/24 bit
    blocks += bytes([(4 << 5) | 3, 0x01, 0x00, 0x00])        # speakers: front left/right
    blocks += bytes([(3 << 5) | 5, 0x03, 0x0C, 0x00, 0x10, 0x00])   # HDMI VSDB, CEC physical address 1.0.0.0
    x = bytearray([0x02, 0x03, 4 + len(blocks), 0x40 | 0x30 | 1])  # basic audio, YCbCr, 1 native DTD
    x += blocks + DTD_720
    x += bytes(127 - len(x))
    x += bytes([(-sum(x)) & 0xFF])
    assert len(x) == 128
    e += x
sys.stdout.buffer.write(bytes(e))
