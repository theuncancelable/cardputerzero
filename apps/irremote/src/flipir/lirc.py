"""The board's IR hardware through the kernel's LIRC interface (no lircd, no root).

CardputerZero: config.txt loads gpio-ir (receiver on GPIO13, /dev/lirc1, rc
driver gpio_ir_recv) and gpio-ir-tx (LED on GPIO12, /dev/lirc0). The devices
are found by their features, not their numbers. Both are group "video", which
the user is in.

Receiving reads mode2 samples (pulse/space/timeout words) from our own file
handle, so another program reading the receiver (M5's IR apps) doesn't take
them from us, and we never change the kernel's decoder settings.
Sending writes the timings; the kernel bit-bangs the carrier and returns when
the signal is out.
"""

import array
import fcntl
import glob
import os
import select
import struct
import time

from . import irproto

# linux/lirc.h
GET_FEATURES = 0x80046900
SET_SEND_CARRIER = 0x40046913
SET_SEND_DUTY_CYCLE = 0x40046915
SET_REC_MODE = 0x40046912
CAN_SEND_PULSE = 0x00000002
CAN_REC_MODE2 = 0x00040000
MODE_MODE2 = 0x00000004
PULSE, SPACE, FREQ, TIMEOUT, OVERFLOW = 0x01, 0x00, 0x02, 0x03, 0x04

FRAME_END = 15000          # µs of silence that ends a frame (the kernel's timeout is ~12.7 ms)


def features(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        buf = array.array("I", [0])
        fcntl.ioctl(fd, GET_FEATURES, buf, True)
        return buf[0]
    except OSError:
        return None
    finally:
        os.close(fd)


def find():
    """(tx path or None, rx path or None)."""
    tx = rx = None
    for p in sorted(glob.glob("/dev/lirc*")):
        f = features(p)
        if f is None:
            continue
        if f & CAN_SEND_PULSE and not tx:
            tx = p
        if f & CAN_REC_MODE2 and not rx:
            rx = p
    return tx, rx


class Receiver:
    """Frames of timings from the receiver. poll() never blocks for long."""

    def __init__(self, path):
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            fcntl.ioctl(self.fd, SET_REC_MODE, struct.pack("I", MODE_MODE2))
        except OSError:
            pass
        self.cur = []
        self.last = 0.0
        self._drain()

    def _drain(self):
        try:
            while os.read(self.fd, 4096):
                pass
        except BlockingIOError:
            pass
        except OSError:
            pass
        self.cur = []

    def fileno(self):
        return self.fd

    def poll(self, timeout=0.0):
        """Finished frames (lists of timings, mark first) since the last call."""
        out = []
        r, _, _ = select.select([self.fd], [], [], timeout)
        if r:
            try:
                data = os.read(self.fd, 4096)
            except BlockingIOError:
                data = b""
            for (w,) in struct.iter_unpack("I", data[:len(data) // 4 * 4]):
                kind, v = w >> 24, w & 0xFFFFFF
                if kind == PULSE:
                    self.last = time.monotonic()
                    if len(self.cur) % 2 == 1:           # two marks in a row: join them
                        self.cur[-1] += v
                    else:
                        self.cur.append(v)
                elif kind == SPACE:
                    if not self.cur:
                        continue                         # idle before the first mark
                    if v >= FRAME_END:
                        out.append(self.cur)
                        self.cur = []
                    elif len(self.cur) % 2 == 0:
                        self.cur[-1] += v
                    else:
                        self.cur.append(v)
                elif kind in (TIMEOUT, OVERFLOW):
                    if self.cur:
                        out.append(self.cur)
                    self.cur = []
        elif self.cur and time.monotonic() - self.last > 0.1:   # no timeout word came
            out.append(self.cur)
            self.cur = []
        for f in out:
            if len(f) % 2 == 0:
                f.pop()                                  # ends on a mark
        return [f for f in out if len(f) >= 3]

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class Sender:
    def __init__(self, path):
        self.path = path

    def send(self, sig, toggle=0):
        """Send one signal (with the repeats its protocol needs). Blocks until it's out.
        Raises irproto.Unsupported or OSError."""
        enc = irproto.encode(sig, toggle)
        carrier, duty = enc[0], enc[1]
        fd = os.open(self.path, os.O_WRONLY)
        try:
            for ioc, val in ((SET_SEND_CARRIER, int(carrier)),
                             (SET_SEND_DUTY_CYCLE, max(1, min(99, int(round(duty * 100)))))):
                try:
                    fcntl.ioctl(fd, ioc, struct.pack("I", val))
                except OSError:
                    pass
            for frame, gap in irproto.frames_of(enc):
                os.write(fd, array.array("I", frame).tobytes())
                if gap:
                    time.sleep(gap / 1e6)
        finally:
            os.close(fd)
