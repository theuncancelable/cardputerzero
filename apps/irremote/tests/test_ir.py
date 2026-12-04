import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from flipir import builtin, irfile, irproto  # noqa: E402
from flipir.irproto import Signal  # noqa: E402


def jitter(frame, rnd, pct=0.12):
    return [max(1, int(v * (1 + rnd.uniform(-pct, pct)))) for v in frame]


class RoundTrip(unittest.TestCase):
    def test_every_protocol(self):
        rnd = random.Random(1)
        for p, (ab, cb) in irproto.WIDTHS.items():
            for _ in range(40):
                a = rnd.randrange(1 << ab)
                c = rnd.randrange(1 << cb)
                if p == "RC5X":
                    c |= 0x40
                if p == "NECext" and (a & 0xFF) ^ (a >> 8) == 0xFF and (c & 0xFF) ^ (c >> 8) == 0xFF:
                    continue                          # would read back as plain NEC
                for tog in (0, 1):
                    enc = irproto.encode(Signal("x", p, a, c), tog)
                    for frame, gap in irproto.frames_of(enc):
                        self.assertEqual(len(frame) % 2, 1, p)
                        got = irproto.decode(jitter(frame, rnd))
                        self.assertEqual((got.protocol, got.address, got.command), (p, a, c),
                                         "%s a=%x c=%x t=%d" % (p, a, c, tog))

    def test_known_nec_frame(self):
        # LG power, 0x20DF10EF on the wire (address 04, command 08)
        f = irproto.encode(Signal("p", "NEC", 0x04, 0x08))[2][0]
        bits = [1 if f[3 + 2 * i] > 1000 else 0 for i in range(32)]
        v = sum(b << (31 - i) for i, b in enumerate(bits))
        self.assertEqual(v, 0x20DF10EF)

    def test_samsung_power(self):
        f = irproto.encode(Signal("p", "Samsung32", 0x07, 0x02))[2][0]
        bits = [1 if f[3 + 2 * i] > 1000 else 0 for i in range(32)]
        v = sum(b << (31 - i) for i, b in enumerate(bits))
        self.assertEqual(v, 0xE0E040BF)

    def test_unknown_is_raw(self):
        d = [3456, 1728] + [432, 432] * 48 + [432]
        s = irproto.decode(d)
        self.assertTrue(s.raw)
        self.assertEqual(len(s.data) % 2, 1)
        self.assertTrue(irproto.is_repeat([9000, 2250, 560]))

    def test_raw_split(self):
        data = ([9000, 4500] + [560, 560] * 32 + [560, 40000]) * 12
        data = data[:-1]
        enc = irproto.encode(Signal("r", "RAW", data=data))
        frames = irproto.frames_of(enc)
        self.assertGreater(len(frames), 1)
        n = 0
        for f, gap in frames:
            self.assertEqual(len(f) % 2, 1)
            self.assertLessEqual(sum(f), 500000)
            n += len(f) + (1 if gap else 0)
        self.assertEqual(n, len(data))


class Files(unittest.TestCase):
    SAMPLE = """Filetype: IR signals file
Version: 1
#
name: Power
type: parsed
protocol: NECext
address: 00 7F 00 00
command: 15 EA 00 00
#
name: Vol_up
type: raw
frequency: 38000
duty_cycle: 0.330000
data: 9000 4500 560 560
data: 560 1690 560
#
name: Odd
type: parsed
protocol: Kaseikyo
address: 41 54 32 00
command: 05 00 00 00
"""

    def test_parse_dump(self):
        r = irfile.parse(self.SAMPLE, "TV")
        self.assertEqual(r.buttons(), ["Power", "Vol_up"])
        self.assertEqual(r.skipped, 1)
        p = r.signals[0]
        self.assertEqual((p.protocol, p.address, p.command), ("NECext", 0x7F00, 0xEA15))
        self.assertEqual(r.signals[1].data, [9000, 4500, 560, 560, 560, 1690, 560])
        r2 = irfile.parse(irfile.dump(r))
        self.assertEqual([(s.name, s.protocol, s.address, s.command, s.data) for s in r2.signals],
                         [(s.name, s.protocol, s.address, s.command, s.data) for s in r.signals])

    def test_library(self):
        d = tempfile.mkdtemp()
        r = irfile.Remote("Living room TV", [Signal("Power", "NEC", 4, 8)])
        irfile.save(r, d)
        self.assertTrue(r.path.endswith("Living_room_TV.ir"))
        lib = irfile.library(d)
        self.assertEqual([x.name for x in lib], ["Living room TV"])
        irfile.rename(lib[0], "Bedroom", d)
        self.assertEqual(os.listdir(d), ["Bedroom.ir"])
        self.assertEqual(irfile.free_name("REMOTE", d), "REMOTE 1")

    def test_builtin_sends(self):
        for r in builtin.remotes():
            for s in r.signals:
                irproto.encode(s)


if __name__ == "__main__":
    unittest.main()
