"""Flipper Zero .ir files: read, write, and the saved remotes in ~/.local/share/flipir.

    Filetype: IR signals file
    Version: 1
    #
    name: Power
    type: parsed
    protocol: NEC
    address: 04 00 00 00
    command: 08 00 00 00
    #
    name: Vol_up
    type: raw
    frequency: 38000
    duty_cycle: 0.330000
    data: 9024 4512 ...

Address and command are four little-endian hex bytes. Library files (Flipper's
universal remotes) are the same with "Filetype: IR library file" and several
signals per name. Our remotes are stored in this format, so a saved remote can
go back to a Flipper, and an imported one is just a copy.
"""

import os
import re

from .irproto import DUTY, PROTOCOLS, Signal

DIR = os.path.expanduser("~/.local/share/flipir")
HEADER = "Filetype: IR signals file\nVersion: 1\n"


class Remote:
    def __init__(self, name, signals=None, path=None, builtin=False, skipped=0):
        self.name = name
        self.signals = list(signals or [])
        self.path = path
        self.builtin = builtin
        self.skipped = skipped        # signals in the file we can't send (other protocols)

    def buttons(self):
        """Button names in file order, each once (a library has many codes per name)."""
        seen, out = set(), []
        for s in self.signals:
            if s.name not in seen:
                seen.add(s.name)
                out.append(s.name)
        return out

    def codes(self, name):
        return [s for s in self.signals if s.name == name]


def _hex_bytes(v):
    v = int(v)
    return " ".join("%02X" % ((v >> (8 * i)) & 0xFF) for i in range(4))


def _from_hex(s):
    bs = [int(b, 16) for b in s.split()]
    return sum(b << (8 * i) for i, b in enumerate(bs))


def parse(text, name="REMOTE"):
    """A Remote from .ir text. Signals in protocols we can't send are counted, not kept."""
    sigs, skipped, cur = [], 0, None

    def finish(c):
        nonlocal skipped
        if not c or "name" not in c:
            return
        try:
            t = c.get("type", "parsed")
            if t == "raw":
                data = [int(float(x)) for x in c.get("data", "").split()]
                if not data:
                    raise ValueError
                sigs.append(Signal(c["name"], "RAW", frequency=int(float(c.get("frequency", 38000))),
                                   duty=float(c.get("duty_cycle", DUTY)), data=data))
            else:
                p = c.get("protocol", "")
                if p not in PROTOCOLS:
                    raise ValueError(p)
                sigs.append(Signal(c["name"], p, _from_hex(c.get("address", "0")),
                                   _from_hex(c.get("command", "0"))))
        except (ValueError, KeyError):
            skipped += 1

    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        k, _, v = line.partition(":")
        k, v = k.strip(), v.strip()
        if k == "name":
            finish(cur)
            cur = {"name": v}
        elif cur is not None:
            if k == "data" and "data" in cur:        # long raw signals: several data lines
                cur["data"] += " " + v
            else:
                cur[k] = v
    finish(cur)
    return Remote(name, sigs, skipped=skipped)


def dump(remote):
    out = [HEADER.rstrip("\n")]
    for s in remote.signals:
        out.append("# ")
        out.append("name: " + s.name)
        if s.raw:
            out += ["type: raw", "frequency: %d" % s.frequency, "duty_cycle: %.6f" % s.duty]
            for i in range(0, len(s.data), 512):
                out.append("data: " + " ".join(str(int(v)) for v in s.data[i:i + 512]))
        else:
            out += ["type: parsed", "protocol: " + s.protocol,
                    "address: " + _hex_bytes(s.address), "command: " + _hex_bytes(s.command)]
    return "\n".join(out) + "\n"


def load(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    r = parse(text, display_name(path))
    r.path = path
    return r


def display_name(path):
    return os.path.splitext(os.path.basename(path))[0].replace("_", " ")


def safe_file(name):
    s = re.sub(r"[^A-Za-z0-9 ._+-]", "", name).strip().replace(" ", "_")
    return s or "Remote"


def save(remote, folder=None):
    folder = folder or DIR
    """Write remote to the library (a new file if it has none) and return the path."""
    os.makedirs(folder, exist_ok=True)
    if not remote.path or os.path.dirname(remote.path) != folder:
        base = safe_file(remote.name)
        path, n = os.path.join(folder, base + ".ir"), 2
        while os.path.exists(path):
            path, n = os.path.join(folder, "%s_%d.ir" % (base, n)), n + 1
        remote.path = path
    tmp = remote.path + ".tmp"
    with open(tmp, "w") as f:
        f.write(dump(remote))
    os.replace(tmp, remote.path)
    return remote.path


def rename(remote, new, folder=None):
    folder = folder or DIR
    old = remote.path
    keep = old and os.path.basename(old) == safe_file(new) + ".ir"
    remote.name, remote.path = new, (old if keep else None)
    save(remote, folder)
    if old and old != remote.path and os.path.exists(old):
        os.remove(old)


def library(folder=None):
    folder = folder or DIR
    """Saved remotes, by name."""
    try:
        names = sorted(n for n in os.listdir(folder) if n.lower().endswith(".ir"))
    except OSError:
        return []
    out = []
    for n in names:
        try:
            out.append(load(os.path.join(folder, n)))
        except OSError:
            pass
    return sorted(out, key=lambda r: r.name.lower())


def free_name(base, folder=None):
    folder = folder or DIR
    taken = {r.name.upper() for r in library(folder)}
    n = 1
    while "%s %d" % (base, n) in taken:
        n += 1
    return "%s %d" % (base, n)
