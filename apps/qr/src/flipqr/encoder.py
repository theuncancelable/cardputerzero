"""A compact QR encoder: byte mode (UTF-8), error correction level M, versions
1-15 (up to 412 bytes). Pure Python, no dependencies, so the device, the Mac
and the UI checks all draw the very same codes. ISO/IEC 18004.

    version, rows = encode("text")       # rows of bools, True = dark, no quiet zone
"""

# Level M, per version: (EC codewords per block, [(blocks, data codewords per block), ...])
BLOCKS_M = {
    1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]),
    5: (24, [(2, 43)]), 6: (16, [(4, 27)]), 7: (18, [(4, 31)]),
    8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]), 10: (26, [(4, 43), (1, 44)]),
    11: (30, [(1, 50), (4, 51)]), 12: (22, [(6, 36), (2, 37)]), 13: (22, [(8, 37), (1, 38)]),
    14: (24, [(4, 40), (5, 41)]), 15: (24, [(5, 41), (5, 42)]),
}
ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38],
         8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50], 11: [6, 30, 54], 12: [6, 32, 58],
         13: [6, 34, 62], 14: [6, 26, 46, 66], 15: [6, 26, 48, 70]}
MAX_VERSION = 15
EC_M_BITS = 0          # level M in the format information

# ---- Reed-Solomon over GF(256), polynomial 0x11D ----------------------------------

EXP = [0] * 512
LOG = [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def _mul(a, b):
    return 0 if a == 0 or b == 0 else EXP[LOG[a] + LOG[b]]


def _generator(n):
    g = [1]
    for i in range(n):
        g = [a ^ _mul(b, EXP[i]) for a, b in zip(g + [0], [0] + g)]
    return g


def _ec(data, n):
    g = _generator(n)
    rem = list(data) + [0] * n
    for i in range(len(data)):
        c = rem[i]
        if c:
            for j in range(1, n + 1):
                rem[i + j] ^= _mul(g[j], c)
    return rem[len(data):]


# ---- data -----------------------------------------------------------------------------

def capacity(version):
    return sum(n * k for n, k in BLOCKS_M[version][1])


def _codewords(data, version):
    count_bits = 8 if version < 10 else 16
    cap = capacity(version) * 8
    bits = [0, 1, 0, 0] + [(len(data) >> i) & 1 for i in range(count_bits - 1, -1, -1)]
    for byte in data:
        bits += [(byte >> i) & 1 for i in range(7, -1, -1)]
    bits += [0] * min(4, cap - len(bits))              # terminator
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(words) < cap // 8:
        words.append(pad)
        pad ^= 0xEC ^ 0x11
    # Split into blocks, add each block's error correction, interleave.
    ecn, groups = BLOCKS_M[version]
    blocks, i = [], 0
    for count, size in groups:
        for _ in range(count):
            blocks.append(words[i:i + size])
            i += size
    ecs = [_ec(b, ecn) for b in blocks]
    out = []
    for j in range(max(len(b) for b in blocks)):
        out += [b[j] for b in blocks if j < len(b)]
    for j in range(ecn):
        out += [e[j] for e in ecs]
    return out


def pick_version(n_bytes):
    for v in range(1, MAX_VERSION + 1):
        need = 4 + (8 if v < 10 else 16) + 8 * n_bytes
        if need <= capacity(v) * 8:
            return v
    return None


# ---- the symbol -------------------------------------------------------------------------

def _bch(value, poly, bits):
    rem = value << (bits - 1)
    top = poly.bit_length() - 1
    for i in range(rem.bit_length() - 1, top - 1, -1):
        if rem >> i & 1:
            rem ^= poly << (i - top)
    return rem


class _Symbol:
    def __init__(self, version):
        self.v = version
        self.n = n = 17 + 4 * version
        self.m = [[False] * n for _ in range(n)]
        self.fn = [[False] * n for _ in range(n)]     # function modules (not data)
        self._functions()

    def set(self, r, c, dark, fn=True):
        self.m[r][c] = dark
        if fn:
            self.fn[r][c] = True

    def _functions(self):
        n = self.n
        for i in range(n):                                # timing
            self.set(6, i, i % 2 == 0)
            self.set(i, 6, i % 2 == 0)
        for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):  # finders + separators
            for dr in range(-1, 8):
                for dc in range(-1, 8):
                    r, c = r0 + dr, c0 + dc
                    if 0 <= r < n and 0 <= c < n:
                        d = max(abs(dr - 3), abs(dc - 3))
                        self.set(r, c, d != 2 and d != 4)
        pos = ALIGN[self.v]
        for r in pos:                                     # alignment
            for c in pos:
                if (r, c) in ((6, 6), (6, pos[-1]), (pos[-1], 6)):
                    continue
                for dr in range(-2, 3):
                    for dc in range(-2, 3):
                        self.set(r + dr, c + dc, max(abs(dr), abs(dc)) != 1)
        self._format(0)                                   # reserve; real bits later
        if self.v >= 7:
            bits = self.v << 12 | _bch(self.v, 0x1F25, 13)
            for i in range(18):
                a, b = n - 11 + i % 3, i // 3
                self.set(b, a, bool(bits >> i & 1))
                self.set(a, b, bool(bits >> i & 1))

    def _format(self, mask):
        n = self.n
        data = EC_M_BITS << 3 | mask
        bits = (data << 10 | _bch(data, 0x537, 11)) ^ 0x5412
        bit = [bool(bits >> i & 1) for i in range(15)]
        for i in range(6):
            self.set(i, 8, bit[i])
        self.set(7, 8, bit[6])
        self.set(8, 8, bit[7])
        self.set(8, 7, bit[8])
        for i in range(9, 15):
            self.set(8, 14 - i, bit[i])
        for i in range(8):
            self.set(8, n - 1 - i, bit[i])
        for i in range(8, 15):
            self.set(n - 15 + i, 8, bit[i])
        self.set(n - 8, 8, True)                          # the dark module

    def place(self, words):
        n, i, total = self.n, 0, len(words) * 8
        right = n - 1
        while right >= 1:
            if right == 6:
                right = 5
            upward = (right + 1) & 2 == 0
            for vert in range(n):
                r = n - 1 - vert if upward else vert
                for j in (0, 1):
                    c = right - j
                    if not self.fn[r][c]:
                        dark = i < total and bool(words[i >> 3] >> (7 - (i & 7)) & 1)
                        self.m[r][c] = dark
                        i += 1
            right -= 2


MASKS = [
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
]

_FINDER_A = [True, False, True, True, True, False, True, False, False, False, False]
_FINDER_B = _FINDER_A[::-1]


def _penalty(m):
    n = len(m)
    score = 0
    lines = m + [list(col) for col in zip(*m)]
    for line in lines:
        run, prev = 0, None
        for v in line:
            if v == prev:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run, prev = 1, v
        if run >= 5:
            score += run - 2
        for i in range(n - 10):
            seg = line[i:i + 11]
            if seg == _FINDER_A or seg == _FINDER_B:
                score += 40
    for r in range(n - 1):
        for c in range(n - 1):
            v = m[r][c]
            if v == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1]:
                score += 3
    dark = sum(map(sum, m))
    score += 10 * (abs(dark * 20 - n * n * 10) // (n * n))
    return score


def encode(text, mask=None):
    """-> (version, rows of bools). Raises ValueError if it's too long for version 15."""
    data = text.encode("utf-8") if isinstance(text, str) else bytes(text)
    version = pick_version(len(data))
    if version is None:
        raise ValueError("too long for a version %d code" % MAX_VERSION)
    words = _codewords(data, version)
    best = None
    for k in range(8) if mask is None else (mask,):
        s = _Symbol(version)
        s.place(words)
        f = MASKS[k]
        for r in range(s.n):
            row, fnr = s.m[r], s.fn[r]
            for c in range(s.n):
                if not fnr[c] and f(r, c):
                    row[c] = not row[c]
        s._format(k)
        p = _penalty(s.m) if mask is None else 0
        if best is None or p < best[0]:
            best = (p, s.m)
    return version, best[1]
