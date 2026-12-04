"""IR protocols, named and numbered the way Flipper Zero's .ir files do.

A signal is a Signal: either parsed (protocol, address, command) or raw
(frequency, duty cycle, timings). Timings are microseconds, mark first, marks
and spaces alternating; the receiver gives us the same after demodulation.

  encode(sig, toggle) -> (carrier Hz, duty, [frame, ...], gap µs between frames)
  decode(timings)     -> Signal (parsed if a protocol matches, else raw)

Stdlib only, so it runs and is tested on the Mac.
"""

from dataclasses import dataclass, field

DUTY = 0.33


@dataclass
class Signal:
    name: str = ""
    protocol: str = "RAW"            # "NEC", "NECext", "Samsung32", "SIRC", "SIRC15",
                                     # "SIRC20", "RC5", "RC5X", "RC6" or "RAW"
    address: int = 0
    command: int = 0
    frequency: int = 38000           # raw only
    duty: float = DUTY               # raw only
    data: list = field(default_factory=list)   # raw only

    @property
    def raw(self):
        return self.protocol == "RAW"

    def same_code(self, other):
        if self.raw or other.raw:
            return False
        return (self.protocol, self.address, self.command) == \
            (other.protocol, other.address, other.command)

    def describe(self):
        """('NEC', 'A 04  C 08') or ('RAW', '67 TIMINGS') for the screen."""
        if self.raw:
            return "RAW", "%d TIMINGS" % len(self.data)
        aw, cw = WIDTHS.get(self.protocol, (8, 8))
        return self.protocol.upper(), "A %0*X  C %0*X" % ((aw + 3) // 4, self.address,
                                                          (cw + 3) // 4, self.command)


# protocol: (address bits, command bits)
WIDTHS = {"NEC": (8, 8), "NECext": (16, 16), "Samsung32": (8, 8), "SIRC": (5, 7),
          "SIRC15": (8, 7), "SIRC20": (13, 7), "RC5": (5, 6), "RC5X": (5, 7), "RC6": (8, 8)}
PROTOCOLS = tuple(WIDTHS)


class Unsupported(ValueError):
    pass


# ---- encoding ---------------------------------------------------------------------

def _pulse_distance(header, mark, zero, one, value, nbits, end=True):
    """Marks of one length, data in the space after each (NEC, Samsung): LSB first."""
    out = list(header)
    for i in range(nbits):
        out += [mark, one if (value >> i) & 1 else zero]
    if end:
        out.append(mark)
    return out


def _from_levels(levels, unit):
    """[1, 1, 0, 1, ...] in units -> timings (mark first; leading/trailing spaces dropped)."""
    while levels and not levels[0]:
        levels = levels[1:]
    while levels and not levels[-1]:
        levels = levels[:-1]
    out, run, cur = [], 0, 1
    for lv in levels:
        if lv == cur:
            run += 1
        else:
            out.append(run * unit)
            cur, run = lv, 1
    out.append(run * unit)
    return out


def _sirc(addr, cmd, abits):
    out = [2400, 600]
    value = (cmd & 0x7F) | (addr << 7)
    for i in range(7 + abits):
        out += [1200 if (value >> i) & 1 else 600, 600]
    return out[:-1]


def encode(sig, toggle=0):
    """(carrier, duty, frames, gap): frames are odd-length timing lists, sent with
    gap µs of silence after each (repeats included)."""
    p, a, c = sig.protocol, sig.address, sig.command
    if p == "RAW":
        data = [max(1, int(round(v))) for v in sig.data]
        if len(data) % 2 == 0:
            data = data[:-1]                         # ends on a mark
        if not data:
            raise Unsupported("EMPTY RAW SIGNAL")
        return int(sig.frequency or 38000), sig.duty or DUTY, _split_raw(data), 0
    if p == "NEC":
        a, c = a & 0xFF, c & 0xFF
        v = a | (a ^ 0xFF) << 8 | c << 16 | (c ^ 0xFF) << 24
        return 38000, DUTY, [_pulse_distance([9000, 4500], 560, 560, 1690, v, 32)], 40000
    if p == "NECext":
        v = (a & 0xFFFF) | (c & 0xFFFF) << 16
        return 38000, DUTY, [_pulse_distance([9000, 4500], 560, 560, 1690, v, 32)], 40000
    if p == "Samsung32":
        a, c = a & 0xFF, c & 0xFF
        v = a | a << 8 | c << 16 | (c ^ 0xFF) << 24
        return 38000, DUTY, [_pulse_distance([4500, 4500], 550, 550, 1650, v, 32)], 46000
    if p in ("SIRC", "SIRC15", "SIRC20"):
        abits = WIDTHS[p][0]
        f = _sirc(a & ((1 << abits) - 1), c, abits)
        gap = 45000 - sum(f)                         # one frame every 45 ms
        return 40000, DUTY, [f, f, f], gap           # Sony sends at least three
    if p in ("RC5", "RC5X"):
        c7 = c & 0x7F if p == "RC5X" else c & 0x3F
        bits = [1, 0 if c7 & 0x40 else 1, toggle & 1]
        bits += [(a >> i) & 1 for i in range(4, -1, -1)]
        bits += [(c7 >> i) & 1 for i in range(5, -1, -1)]
        levels = []
        for b in bits:                               # Manchester: 1 = space then mark
            levels += [0, 1] if b else [1, 0]
        return 36000, DUTY, [_from_levels(levels, 889)], 90000
    if p == "RC6":
        levels = [1] * 6 + [0] * 2                   # leader: 6T mark, 2T space
        levels += [1, 0]                             # start bit
        levels += [0, 1] * 3                         # mode 0
        levels += [1, 1, 0, 0] if toggle & 1 else [0, 0, 1, 1]   # trailer bit, double width
        for b in [(a >> i) & 1 for i in range(7, -1, -1)] + [(c >> i) & 1 for i in range(7, -1, -1)]:
            levels += [1, 0] if b else [0, 1]
        return 36000, DUTY, [_from_levels(levels, 444)], 83000
    raise Unsupported("CAN'T SEND " + p.upper())


def _split_raw(data, limit=480000, most=1023):
    """A raw signal in pieces the kernel takes in one write (500 ms, 1024 values):
    cut at the longest spaces."""
    frames, cur, total = [], [], 0
    for i, v in enumerate(data):
        if cur and i % 2 == 0 and (total + v > limit or len(cur) + 2 > most):
            gap = cur.pop()                          # the space before this mark
            frames.append((cur, gap))
            cur, total = [], 0
        cur.append(v)
        total += v
    frames.append((cur, 0))
    return frames


def frames_of(enc):
    """[(timings, gap after), ...] for any encode() result."""
    carrier, duty, frames, gap = enc
    if frames and isinstance(frames[0], tuple):
        return frames
    return [(f, gap) for f in frames]


# ---- decoding ---------------------------------------------------------------------

def _near(v, target, tol=0.3):
    return abs(v - target) <= target * tol + 60


def _dist_bits(d, start, n, mark, zero, one):
    """Pulse-distance bits from d[start:] (LSB first) or None."""
    if len(d) < start + 2 * n + 1:
        return None
    v = 0
    for i in range(n):
        m, s = d[start + 2 * i], d[start + 2 * i + 1]
        if not _near(m, mark):
            return None
        if _near(s, one):
            v |= 1 << i
        elif not _near(s, zero):
            return None
    return v if _near(d[start + 2 * n], mark) else None


def _nec(d):
    if len(d) < 67 or not (_near(d[0], 9000, 0.2) and _near(d[1], 4500, 0.2)):
        return None
    v = _dist_bits(d, 2, 32, 560, 560, 1690)
    if v is None:
        return None
    b = [(v >> s) & 0xFF for s in (0, 8, 16, 24)]
    if b[0] ^ b[1] == 0xFF and b[2] ^ b[3] == 0xFF:
        return Signal(protocol="NEC", address=b[0], command=b[2])
    return Signal(protocol="NECext", address=v & 0xFFFF, command=v >> 16)


def _samsung(d):
    if len(d) < 67 or not (_near(d[0], 4500, 0.2) and _near(d[1], 4500, 0.2)):
        return None
    v = _dist_bits(d, 2, 32, 550, 550, 1650)
    if v is None:
        return None
    b = [(v >> s) & 0xFF for s in (0, 8, 16, 24)]
    if b[0] != b[1] or b[2] ^ b[3] != 0xFF:
        return None
    return Signal(protocol="Samsung32", address=b[0], command=b[2])


def _sirc_dec(d):
    if len(d) < 25 or not (_near(d[0], 2400, 0.2) and _near(d[1], 600)):
        return None
    marks = d[2::2]
    spaces = d[3::2]
    if any(not _near(s, 600) for s in spaces[:len(marks) - 1]):
        return None
    bits = []
    for m in marks:
        if _near(m, 1200, 0.25):
            bits.append(1)
        elif _near(m, 600):
            bits.append(0)
        else:
            return None
    n = len(bits)
    name = {12: "SIRC", 15: "SIRC15", 20: "SIRC20"}.get(n)
    if not name:
        return None
    v = sum(b << i for i, b in enumerate(bits))
    return Signal(protocol=name, address=v >> 7, command=v & 0x7F)


def _levels(d, unit, start=0):
    """Timings -> levels in whole units (None if a timing isn't 1-4 units)."""
    out, lv = [], 1
    for v in d[start:]:
        n = int(round(v / unit))
        if n < 1 or n > 4 or abs(v - n * unit) > unit * 0.45:
            return None
        out += [lv] * n
        lv ^= 1
    return out


def _rc5(d):
    if not d or not (_near(d[0], 889, 0.35) or _near(d[0], 1778, 0.3)):
        return None
    lv = _levels(d, 889)
    if lv is None:
        return None
    lv = [0] + lv                                    # the first half of S1 is idle
    lv += [0] * (28 - len(lv))
    if len(lv) != 28:
        return None
    bits = []
    for i in range(0, 28, 2):
        h1, h2 = lv[i], lv[i + 1]
        if h1 == h2:
            return None
        bits.append(1 if h2 else 0)
    if bits[0] != 1:
        return None
    a = sum(b << (4 - i) for i, b in enumerate(bits[3:8]))
    c = sum(b << (5 - i) for i, b in enumerate(bits[8:14]))
    if bits[1] == 0:
        return Signal(protocol="RC5X", address=a, command=c | 0x40)
    return Signal(protocol="RC5", address=a, command=c)


def _rc6(d):
    if len(d) < 10 or not (_near(d[0], 2666, 0.2) and _near(d[1], 889, 0.3)):
        return None
    lv = _levels(d, 444, 2)
    if lv is None:
        return None
    lv += [0] * (44 - len(lv))
    if len(lv) != 44:
        return None
    if lv[0:2] != [1, 0] or lv[2:8] != [0, 1] * 3:   # start bit 1, mode 0
        return None
    if lv[8] != lv[9] or lv[10] != lv[11] or lv[8] == lv[10]:
        return None
    bits = []
    for i in range(12, 44, 2):
        if lv[i] == lv[i + 1]:
            return None
        bits.append(lv[i])
    a = sum(b << (7 - i) for i, b in enumerate(bits[:8]))
    c = sum(b << (7 - i) for i, b in enumerate(bits[8:]))
    return Signal(protocol="RC6", address=a, command=c)


DECODERS = (_nec, _samsung, _sirc_dec, _rc6, _rc5)


def is_repeat(d):
    """An NEC repeat code (9 ms, 2.25 ms, a mark): says nothing on its own."""
    return len(d) <= 4 and len(d) >= 3 and _near(d[0], 9000, 0.2) and _near(d[1], 2250, 0.25)


def decode(d):
    """A Signal for one frame of timings: parsed if a protocol matches, else raw."""
    d = [int(v) for v in d]
    for fn in DECODERS:
        try:
            s = fn(d)
        except (IndexError, ValueError):
            s = None
        if s:
            return s
    if len(d) % 2 == 0:
        d = d[:-1]
    return Signal(protocol="RAW", frequency=38000, duty=DUTY, data=d)
