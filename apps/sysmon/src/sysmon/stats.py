"""Reading the system: CPU, memory, temperature, battery, Wi-Fi, processes,
systemd services. Everything comes from /proc and /sys except the Wi-Fi name
(nmcli) and services (systemctl). A Collector thread samples once a second
and wakes the UI; the screens say what extra they need (processes, services).
"""

import fcntl
import json
import logging
import os
import re
import signal
import socket
import struct
import subprocess
import threading
import time
from collections import deque

log = logging.getLogger("sysmon")

BATTERY = "/sys/class/power_supply/bq27220-0"
WIFI = "wlan0"
HISTORY = 72                  # CPU samples kept for the graph (one a second)
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
CLK_TCK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def _int(path):
    try:
        return int(_read(path))
    except (TypeError, ValueError):
        return None


# ---- CPU, memory, temperature ----------------------------------------------

class Cpu:
    """Total and per-core busy % from /proc/stat deltas."""

    def __init__(self):
        self.prev = None
        self.history = deque(maxlen=HISTORY)

    def sample(self):
        rows = []
        with open("/proc/stat") as f:
            for line in f:
                if not line.startswith("cpu"):
                    break
                v = [int(x) for x in line.split()[1:9]]
                rows.append((sum(v), v[3] + v[4]))        # all, idle + iowait
        out = None
        if self.prev and len(self.prev) == len(rows):
            out = []
            for (t0, i0), (t1, i1) in zip(self.prev, rows):
                dt = t1 - t0
                out.append(0.0 if dt <= 0 else max(0.0, min(100.0, 100.0 * (1 - (i1 - i0) / dt))))
            self.history.append(out[0])
        self.prev = rows
        return out                                        # [total, core0, core1, ...]


def read_mem():
    m = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                k, _, v = line.partition(":")
                m[k] = int(v.split()[0])                  # kB
    except OSError:
        return None
    total = m.get("MemTotal", 0)
    avail = m.get("MemAvailable", m.get("MemFree", 0))
    return {"total": total // 1024, "used": (total - avail) // 1024,
            "swap_total": m.get("SwapTotal", 0) // 1024,
            "swap_used": (m.get("SwapTotal", 0) - m.get("SwapFree", 0)) // 1024}


def read_temp():
    v = _int("/sys/class/thermal/thermal_zone0/temp")
    return v / 1000.0 if v is not None else None


def read_uptime():
    try:
        return float(_read("/proc/uptime").split()[0])
    except (AttributeError, ValueError, IndexError):
        return None


def read_load():
    try:
        return float(_read("/proc/loadavg").split()[0])
    except (AttributeError, ValueError, IndexError):
        return None


# ---- battery -----------------------------------------------------------------

class Battery:
    """bq27220 fuel gauge. current_now is negative while discharging (uA)."""

    def __init__(self, path=BATTERY):
        self.path = path
        self.currents = deque(maxlen=30)                  # mA, for a steadier time estimate

    def read(self):
        cap = _int(self.path + "/capacity")
        if cap is None:
            return None
        cur = _int(self.path + "/current_now")
        now = _int(self.path + "/charge_now")
        full = _int(self.path + "/charge_full")
        status = (_read(self.path + "/status") or "").lower()
        ma = cur / 1000.0 if cur is not None else None
        if ma is not None:
            self.currents.append(ma)
        avg = sum(self.currents) / len(self.currents) if self.currents else None
        eta = None                                        # seconds to empty / to full
        if avg is not None and abs(avg) > 5 and now and full:
            if avg < 0:
                eta = now / 1000.0 / -avg * 3600
            else:
                eta = max(0.0, full - now) / 1000.0 / avg * 3600
        return {"pct": cap, "ma": ma, "now": now // 1000 if now else None,
                "full": full // 1000 if full else None, "status": status, "eta": eta}


# ---- Wi-Fi ---------------------------------------------------------------------

def iface_ip(name):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            r = fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", name[:15].encode()))  # SIOCGIFADDR
            return socket.inet_ntoa(r[20:24])
        finally:
            s.close()
    except OSError:
        return None


def read_signal(name=WIFI):
    """dBm from /proc/net/wireless, or None when not associated."""
    try:
        with open("/proc/net/wireless") as f:
            for line in f.readlines()[2:]:
                p = line.split()
                if p and p[0].rstrip(":") == name and len(p) > 3:
                    dbm = float(p[3].rstrip("."))
                    return dbm - 256 if dbm > 0 else dbm
    except (OSError, ValueError):
        pass
    return None


def read_ssid():
    try:
        out = subprocess.run(["nmcli", "-t", "-f", "active,ssid", "dev", "wifi", "list", "--rescan", "no"],
                             capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in out.splitlines():
        if line.startswith("yes:"):
            return line[4:].replace("\\:", ":") or None
    return None


# ---- processes -------------------------------------------------------------------

# Never offered for ending: they keep the device running and reachable.
PROTECTED_PROCS = {"systemd", "sshd", "sshd-session", "networkmanager", "dbus-daemon", "dbus-broker",
                   "wpa_supplicant", "m5cardputerzero", "applaunch", "init"}
INTERPRETERS = {"python", "python3", "node", "sh", "bash", "dash", "perl"}


def _ancestors():
    """Our own process and everything above it (the launcher, ZeroDesk, ssh):
    ending one of those would take this app down with it."""
    out, pid = set(), os.getpid()
    while pid > 1 and pid not in out:
        out.add(pid)
        try:
            stat = _read("/proc/%d/stat" % pid)
            pid = int(stat[stat.rfind(")") + 2:].split()[1])
        except (TypeError, ValueError, IndexError):
            break
    return out | {1}


def _nice_name(comm, pid):
    """python3 -m a1panel -> A1PANEL (python3); plain name otherwise."""
    base = comm.split("/")[0]
    args = (_read("/proc/%d/cmdline" % pid) or "").split("\0")
    if len(comm) == 15 and args[0]:              # the kernel cut the name short
        name = os.path.basename(args[0]).split(":")[0] or comm
        return name[len("M5CardputerZero-"):] if name.startswith("M5CardputerZero-") else name
    if base.rstrip("0123456789.") not in INTERPRETERS:
        return comm
    for i, a in enumerate(args[1:], 1):
        if a == "-m" and i + 1 < len(args):
            return args[i + 1]
        if a == "-c":
            return comm
        if a and not a.startswith("-"):
            return os.path.basename(a)
    return comm


def protected_proc(p, mine=None):
    if p["pid"] in (mine if mine is not None else _ancestors()):
        return True
    c = p["comm"].lower()
    return c in PROTECTED_PROCS or c.startswith("systemd")


class Procs:
    def __init__(self):
        self.prev = {}
        self.prev_t = None
        self.uid = os.getuid() if hasattr(os, "getuid") else 0

    def sample(self, mem_total_mb):
        t = time.monotonic()
        dt = t - self.prev_t if self.prev_t else None
        cur, rows = {}, []
        mine = _ancestors()
        for d in os.listdir("/proc"):
            if not d.isdigit():
                continue
            pid = int(d)
            try:
                with open("/proc/%d/stat" % pid) as f:
                    stat = f.read()
                with open("/proc/%d/statm" % pid) as f:
                    rss = int(f.read().split()[1]) * PAGE / 1048576.0
                uid = os.stat("/proc/%d" % pid).st_uid
            except (OSError, ValueError, IndexError):
                continue
            if rss == 0:
                continue                                  # kernel thread
            comm = stat[stat.find("(") + 1:stat.rfind(")")]
            rest = stat[stat.rfind(")") + 2:].split()
            ticks = int(rest[11]) + int(rest[12])
            cur[pid] = ticks
            cpu = 100.0 * (ticks - self.prev[pid]) / (dt * CLK_TCK) if dt and pid in self.prev else 0.0
            p = {"pid": pid, "comm": comm, "name": _nice_name(comm, pid), "rss": rss,
                 "cpu": max(0.0, cpu), "uid": uid, "mine": uid == self.uid}
            p["protected"] = protected_proc(p, mine)
            rows.append(p)
        self.prev, self.prev_t = cur, t
        return rows


def end_process(p):
    """SIGTERM, with sudo for other users' processes. Returns (ok, message)."""
    pid = p["pid"]
    if protected_proc(p):
        return False, "PROTECTED"
    try:
        os.kill(pid, signal.SIGTERM)
        return True, "SENT STOP"
    except ProcessLookupError:
        return False, "ALREADY GONE"
    except PermissionError:
        pass
    try:
        r = subprocess.run(["sudo", "-n", "kill", "-TERM", str(pid)], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return False, "NO PERMISSION"
    return (True, "SENT STOP") if r.returncode == 0 else (False, "NO PERMISSION")


# ---- systemd services -------------------------------------------------------------

# Never offered for stopping: without them the device drops off the network,
# loses its launcher, or stops working at all.
PROTECTED_UNITS = {"ssh", "sshd", "networkmanager", "applaunch", "dbus", "dbus-broker",
                   "wpa_supplicant", "systemd"}
PROTECTED_PREFIXES = ("systemd-", "networkmanager-", "user@", "user-runtime-dir@", "dbus-")
UNIT_RE = re.compile(r"^[A-Za-z0-9@._:\\-]+\.service$")


def protected_unit(unit):
    n = unit.lower()
    if n.endswith(".service"):
        n = n[:-8]
    return n in PROTECTED_UNITS or n.startswith(PROTECTED_PREFIXES)


# Never listed: starting it opens a root shell on tty9.
HIDDEN_UNITS = {"debug-shell.service"}


def _busctl(method, sig, *args, timeout=10):
    out = subprocess.run(["busctl", "--system", "--json=short", "call", "org.freedesktop.systemd1",
                          "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager", method, sig]
                         + [str(a) for a in args], capture_output=True, text=True, timeout=timeout).stdout
    return json.loads(out)["data"][0]


def _unit_type(path, cache={}):
    """Type= from the unit file ([Service] section; drop-ins ignored)."""
    if path not in cache:
        t = "simple"
        try:
            with open(path) as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("Type="):
                        t = line[5:].strip()
        except OSError:
            pass
        cache[path] = t
    return cache[path]


def read_unit_files():
    """{unit: (enablement, type)} for installed services. Slow (systemd
    takes ~2 s to answer), so the screen reads it once when it opens."""
    files, templates = {}, {}
    for path, state in _busctl("ListUnitFilesByPatterns", "asas", 0, 1, "*.service", timeout=20):
        unit = os.path.basename(path)
        (templates if unit.endswith("@.service") else files)[unit] = (state, _unit_type(path))
    return files, templates


def read_services(unit_files):
    """Daemons worth listing: installed ones that can be enabled, plus any
    running or failed now. One-shot jobs (setup scripts, resizers, key
    generators) are left out: starting or stopping them makes no sense or
    does harm. Protected ones only show while running. Sorted running first."""
    files, templates = unit_files
    loaded = {}
    for u in _busctl("ListUnitsByPatterns", "asas", 0, 1, "*.service"):
        if u[2] == "loaded":
            loaded[u[0]] = {"unit": u[0], "desc": u[1], "active": u[3], "sub": u[4]}
    out = []
    for unit in set(loaded) | set(files):
        if unit in HIDDEN_UNITS:
            continue
        enabled, utype = files.get(unit) or templates.get(re.sub(r"@.*\.service$", "@.service", unit)) or ("", "simple")
        u = loaded.get(unit) or {"unit": unit, "desc": "", "active": "inactive", "sub": "dead"}
        running = u["active"] in ("active", "failed", "activating", "deactivating", "reloading")
        if utype == "oneshot" or u["sub"] == "exited" or not (running or enabled in ("enabled", "disabled")):
            continue
        u["enabled"] = enabled
        u["name"] = unit[:-8]
        u["protected"] = protected_unit(unit)
        if u["protected"] and not running:
            continue
        out.append(u)
    order = {"active": 0, "activating": 0, "deactivating": 0, "reloading": 0, "failed": 1}
    out.sort(key=lambda u: (order.get(u["active"], 2), u["name"].lower()))
    return out


def service_action(unit, action):
    """sudo systemctl start/stop UNIT. Returns (ok, message)."""
    if action not in ("start", "stop") or not UNIT_RE.match(unit):
        return False, "BAD REQUEST"
    if action == "stop" and protected_unit(unit):
        return False, "PROTECTED"
    try:
        r = subprocess.run(["sudo", "-n", "systemctl", action, unit], capture_output=True, text=True, timeout=45)
    except subprocess.TimeoutExpired:
        return False, "TIMED OUT"
    except OSError as ex:
        return False, str(ex)
    if r.returncode != 0:
        log.info("systemctl %s %s: %s", action, unit, r.stderr.strip())
        return False, (r.stderr.strip().splitlines() or ["FAILED"])[-1]
    return True, "STARTED" if action == "start" else "STOPPED"


# ---- the sampling thread --------------------------------------------------------------

class Collector(threading.Thread):
    """Samples once a second into .snap (a fresh dict each time, so the UI can
    read it without locks) and sets `wake`. Processes and services are only
    read while a screen asks for them (want), since they cost the most."""

    def __init__(self, wake):
        super().__init__(daemon=True)
        self.wake = wake
        self.kick = threading.Event()
        self.want = set()                         # {"procs", "services"}
        self.cpu, self.bat, self.procs = Cpu(), Battery(), Procs()
        self.ssid, self.ssid_at = None, -1e9
        self.ip, self.ip_at = None, -1e9
        self.services, self.services_at = None, -1e9
        self.unit_files = None
        self.proc_rows, self.procs_at = None, -1e9
        self.snap = {"ready": False}

    def refresh(self, what=None):
        """Read again now (after an action, or on opening a screen)."""
        if what == "services":
            self.services_at = -1e9
        elif what == "unit_files":
            self.unit_files = None
            self.services_at = -1e9
        elif what == "procs":
            self.procs_at = -1e9
        self.kick.set()

    def run(self):
        while True:
            t = time.monotonic()
            try:
                self.snap = self.sample(t)
            except Exception:
                log.exception("sample failed")
            self.wake.set()
            self.kick.wait(max(0.05, 1.0 - (time.monotonic() - t)))
            self.kick.clear()

    def sample(self, t):
        cores = self.cpu.sample()
        mem = read_mem()
        if t - self.ssid_at > 15:
            self.ssid, self.ssid_at = read_ssid(), t
        if t - self.ip_at > 5:
            self.ip, self.ip_at = iface_ip(WIFI), t
        if "procs" in self.want and t - self.procs_at > 2:
            self.proc_rows, self.procs_at = self.procs.sample(mem["total"] if mem else 1), t
        if "services" in self.want and t - self.services_at > 3:
            try:
                if self.unit_files is None:
                    self.unit_files = read_unit_files()
                self.services = read_services(self.unit_files)
            except (OSError, ValueError, KeyError, IndexError, subprocess.TimeoutExpired):
                log.exception("services")
                self.services = self.services or []
            self.services_at = time.monotonic()
        return {"ready": cores is not None, "cpu": cores, "history": list(self.cpu.history),
                "mem": mem, "temp": read_temp(), "bat": self.bat.read(),
                "ssid": self.ssid, "ip": self.ip, "dbm": read_signal(),
                "uptime": read_uptime(), "load": read_load(),
                "procs": self.proc_rows, "services": self.services}
