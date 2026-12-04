"""Backends for the extra settings pages the stock launcher has: system update,
ADB debug, Bluetooth, clock and RTC, battery details, system info.

Everything here either reads files or runs the same tools the stock launcher
uses (its updater units, its cardputer-adb helper, bluetoothctl, timedatectl,
hwclock). Slow calls are made from background threads by the UI.
"""

import logging
import os
import re
import shutil
import subprocess
import threading
import time

from .system import _read, cmd

log = logging.getLogger("fliplaunch.devices")

# ---- system update (the stock launcher's own updater units) -------------------

UPDATE_STATE = "/var/lib/applaunch-updater"
APT_UNIT = "applaunch-apt-update.service"
APPS_UNIT = "applaunch-apps-updater.service"
LAUNCHER_UNIT = "applaunch-updater.service"


def start_unit(unit):
    """Start one of the updater units (a polkit rule lets the sudo group start
    exactly these). --no-block: we follow its state ourselves."""
    return cmd(["systemctl", "start", "--no-block", unit], 15, sudo_retry=True)


def stop_unit(unit):
    return cmd(["systemctl", "stop", "--no-block", unit], 15, sudo_retry=True)


def unit_state(unit):
    """'active' / 'activating' while it runs, else 'inactive' or 'failed'."""
    rc, out = cmd(["systemctl", "show", "-p", "ActiveState", "--value", unit], 5)
    return out.strip() if rc == 0 else "unknown"


def update_status(name):
    """The updater's own status line ('status' or 'apps-status'), or ''."""
    return _read(os.path.join(UPDATE_STATE, name)) or ""


def apps_status_text(s):
    """apps-status -> short words. e.g. 'checking:2:9:pkg:0:0' -> 'CHECKING 2/9'."""
    if not s:
        return ""
    p = s.split(":")
    if p[0] in ("checking", "downloading", "installing") and len(p) >= 3:
        return "%s %s/%s" % (p[0].upper(), p[1], p[2])
    if p[0] == "succeeded":
        body = s.split(":", 1)[1] if ":" in s else ""
        upd = re.search(r"updated=([^|]*)", body)
        fail = re.search(r"failed=(.*)", body)
        nu = len([x for x in (upd.group(1) if upd else "").split(",") if x])
        nf = len([x for x in (fail.group(1) if fail else "").split(",") if x])
        return "%d UPDATED" % nu + (" %d ERR" % nf if nf else "")
    if p[0] == "failed":
        return "FAILED: " + (p[1] if len(p) > 1 else "").upper()
    return p[0].upper()


def upgradable():
    """Debian packages with a newer version in the (already refreshed) index."""
    rc, out = cmd(["apt", "list", "--upgradable"], 60)
    if rc != 0:
        return None
    return [l.split("/")[0] for l in out.splitlines() if "/" in l and "[upgradable" in l]


# ---- ADB debug (M5's cardputer-adb helper) ------------------------------------

ADB = "/usr/share/APPLaunch/adb/cardputer-adb"
ADB_REBOOT, ADB_NO_HOST = 10, 11


def adb_available():
    return os.access(ADB, os.X_OK)


def adb_status():
    """{'peripheral': bool, 'running': bool, 'enabled': bool, 'hosts': int}."""
    rc, out = cmd(["sudo", "-n", ADB, "status"], 20)
    kv = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
    if rc != 0 or "adbd" not in kv:
        return None
    return {"peripheral": kv.get("peripheral") == "yes",
            "running": kv.get("adbd") == "active",
            "enabled": kv.get("enabled") == "enabled",
            "hosts": int(kv.get("authorizations", "0") or 0)}


def adb_set(on):
    """Like the stock toggle ('set 1' / 'set 0'). -> (rc, output, reboot needed).
    The helper may edit config.txt (USB peripheral/host mode) and then asks for
    a reboot; 'set' returns 0 for that, so we compare peripheral mode before and
    after to know."""
    before = adb_status()
    rc, out = cmd(["sudo", "-n", ADB, "set", "1" if on else "0"], 300)
    after = adb_status()
    reboot = "reboot required" in out.lower() or "after reboot" in out.lower()
    if before and after and on and not after["running"] and rc == 0:
        reboot = True
    return rc, out, reboot


def adb_forget_hosts():
    return cmd(["sudo", "-n", ADB, "clear-authorizations"], 30)


# ---- Bluetooth (bluetoothctl) --------------------------------------------------

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x01|\x02|\r")


def _bt(*args, timeout=15):
    return cmd(["bluetoothctl"] + list(args), timeout)


def bt_show():
    """{'powered', 'discoverable', 'alias'} or None (no adapter)."""
    rc, out = _bt("show")
    if rc != 0 or "Controller" not in out:
        return None
    info = {}
    for l in out.splitlines():
        k, _, v = l.strip().partition(": ")
        info[k] = v
    return {"powered": info.get("Powered") == "yes",
            "discoverable": info.get("Discoverable") == "yes",
            "alias": info.get("Alias", "")}


def bt_power(on):
    return _bt("power", "on" if on else "off")


def bt_alias(name):
    return _bt("system-alias", name)


def _devices(*filt):
    rc, out = _bt("devices", *filt)
    res = []
    for l in out.splitlines() if rc == 0 else []:
        p = l.split(" ", 2)
        if len(p) >= 2 and p[0] == "Device":
            name = p[2] if len(p) > 2 else p[1]
            if re.fullmatch(r"([0-9A-F]{2}-){5}[0-9A-F]{2}", name):
                name = ""                           # no name: BlueZ shows the address
            res.append((p[1], name))
    return res


def bt_devices():
    """[(mac, name, paired, connected)]: paired first, then ones seen in a scan."""
    paired = dict(_devices("Paired"))
    conn = {m for m, _ in _devices("Connected")}
    rows = [(m, n or m, True, m in conn) for m, n in paired.items()]
    rows += [(m, n, False, m in conn) for m, n in _devices() if m not in paired and n]
    rows.sort(key=lambda r: (not r[3], not r[2], r[1].lower()))
    return rows


def bt_scan(seconds=10):
    _bt("--timeout", str(seconds), "scan", "on", timeout=seconds + 10)


def bt_connect(mac):
    return _bt("connect", mac, timeout=30)


def bt_disconnect(mac):
    return _bt("disconnect", mac, timeout=20)


def bt_forget(mac):
    return _bt("remove", mac, timeout=20)


class Pairing:
    """Pair with one device through an interactive bluetoothctl, so PIN and
    passkey questions can be answered on the screen.

    on_event(kind, value) is called from a thread with:
      'passkey', '123456'  type this on the other device (a keyboard)
      'confirm', '123456'  check it matches, then answer(True/False)
      'pin', None          enter a PIN: answer('0000')
      'passkey_in', None   enter the other device's passkey: answer('123456')
      'done', (ok, message)
    """

    def __init__(self, mac, on_event):
        self.mac, self.on_event = mac, on_event
        self.p = None
        self.finished = False
        threading.Thread(target=self._run, daemon=True).start()

    def _send(self, line):
        try:
            self.p.stdin.write(line + "\n")
            self.p.stdin.flush()
        except (OSError, ValueError):
            pass

    def answer(self, value):
        if value is True:
            self._send("yes")
        elif value is False or value is None:
            self._send("no")
        else:
            self._send(str(value))

    def cancel(self):
        if not self.finished:
            self._send("cancel-pairing " + self.mac)
            self._finish(False, "CANCELLED")

    def _finish(self, ok, msg):
        if self.finished:
            return
        self.finished = True
        self._send("quit")
        try:
            self.p.wait(timeout=3)
        except Exception:
            try:
                self.p.kill()
            except Exception:
                pass
        self.on_event("done", (ok, msg))

    def _run(self):
        try:
            self.p = subprocess.Popen(["bluetoothctl"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, text=True, bufsize=1)
        except OSError as e:
            self.finished = True
            self.on_event("done", (False, str(e)))
            return
        for line in ("agent KeyboardDisplay", "default-agent", "pairable on",
                     "pair " + self.mac):
            self._send(line)
        deadline = time.monotonic() + 90
        timer = threading.Timer(90, lambda: self._finish(False, "TIMED OUT"))
        timer.daemon = True
        timer.start()
        try:
            for raw in self.p.stdout:
                line = _ANSI.sub("", raw).strip()
                if not line or self.finished:
                    if self.finished:
                        break
                    continue
                m = re.search(r"Confirm passkey (\d+)", line)
                if m:
                    self.on_event("confirm", m.group(1))
                    continue
                m = re.search(r"Passkey: (\d+)", line)
                if m:
                    self.on_event("passkey", m.group(1))
                    continue
                if "Enter PIN code" in line:
                    self.on_event("pin", None)
                elif "Enter passkey" in line:
                    self.on_event("passkey_in", None)
                elif "Pairing successful" in line:
                    _bt("trust", self.mac)
                    self._finish(True, "PAIRED")
                    rc, _ = bt_connect(self.mac)
                elif "Failed to pair" in line or "not available" in line:
                    reason = line.split(":", 1)[-1].strip().split(".")[-1] or "FAILED"
                    self._finish(False, reason.upper()[:40])
                if time.monotonic() > deadline:
                    break
        finally:
            timer.cancel()
            self._finish(False, "STOPPED")


# ---- clock and RTC ---------------------------------------------------------------

def clock():
    """{'tz', 'ntp', 'synced', 'rtc_local'} from timedatectl."""
    rc, out = cmd(["timedatectl", "show"], 10)
    kv = dict(l.split("=", 1) for l in out.splitlines() if "=" in l) if rc == 0 else {}
    return {"tz": kv.get("Timezone", ""), "ntp": kv.get("NTP") == "yes",
            "synced": kv.get("NTPSynchronized") == "yes", "rtc_local": kv.get("LocalRTC") == "yes"}


def set_ntp(on):
    return cmd(["timedatectl", "set-ntp", "true" if on else "false"], 20, sudo_retry=True)


def set_timezone(tz):
    return cmd(["timedatectl", "set-timezone", tz], 20, sudo_retry=True)


def set_time(text):
    """'YYYY-MM-DD HH:MM' (automatic time must be off)."""
    return cmd(["timedatectl", "set-time", text + (":00" if text.count(":") == 1 else "")],
               20, sudo_retry=True)


def timezones():
    rc, out = cmd(["timedatectl", "list-timezones"], 20)
    return out.split() if rc == 0 else []


RTC = "/sys/class/rtc/rtc0"


def rtc_time():
    """The battery-backed clock's reading (UTC), 'YYYY-MM-DD HH:MM:SS', or None."""
    d, t = _read(RTC + "/date"), _read(RTC + "/time")
    return "%s %s" % (d, t) if d and t else None


def rtc_from_system():
    return cmd(["sudo", "-n", "hwclock", "--systohc", "--utc"], 20)


def system_from_rtc():
    return cmd(["sudo", "-n", "hwclock", "--hctosys", "--utc"], 20)


# ---- battery details --------------------------------------------------------------

def battery_details(path):
    """Fuel gauge readings as [(label, value)]."""
    if not path:
        return []

    def num(name, scale=1.0):
        v = _read(os.path.join(path, name))
        try:
            return int(v) / scale
        except (TypeError, ValueError):
            return None

    rows = []
    cap = num("capacity")
    status = (_read(path + "/status") or "").upper()
    rows.append(("CHARGE", "%d%%" % cap if cap is not None else "--"))
    rows.append(("STATE", status or "--"))
    v = num("voltage_now", 1e6)
    rows.append(("VOLTAGE", "%.2f V" % v if v is not None else "--"))
    a = num("current_now", 1e3)
    rows.append(("CURRENT", "%+d MA" % a if a is not None else "--"))
    if v is not None and a is not None:
        rows.append(("POWER", "%.2f W" % (v * a / 1000.0)))
    t = num("temp", 10.0)
    rows.append(("TEMPERATURE", "%.1f C" % t if t is not None else "--"))
    full, design = num("charge_full", 1e3), num("charge_full_design", 1e3)
    if full:
        rows.append(("CAPACITY", "%d MAH" % full))
    if full and design:
        rows.append(("WEAR", "%d%% OF NEW" % round(100 * full / design)))
    cyc = num("cycle_count")
    if cyc is not None:
        rows.append(("CYCLES", "%d" % cyc))
    rows.append(("HEALTH", (_read(path + "/health") or "--").upper()))
    for name, label in (("time_to_empty_now", "EMPTY IN"), ("time_to_full_now", "FULL IN")):
        s = num(name)
        if s:
            rows.append((label, "%d H %02d MIN" % (s // 3600, s % 3600 // 60)))
    return rows


# ---- system info ----------------------------------------------------------------

def system_info():
    rows = []
    model = (_read("/proc/device-tree/model") or "").replace("\x00", "")
    model = model.replace("Raspberry Pi Compute Module ", "PI CM").replace("Raspberry Pi ", "PI ")
    rows.append(("MODEL", model.upper() or "--"))
    os_name = ""
    for l in (_read("/etc/os-release") or "").splitlines():
        if l.startswith("PRETTY_NAME="):
            os_name = l.split("=", 1)[1].strip('"')
    rows.append(("DEBIAN", (_read("/etc/debian_version") or "--")
                  + (" " + os_name.split("(")[-1].rstrip(")") if "(" in os_name else "")))
    rows.append(("KERNEL", os.uname().release.split("+")[0]))
    rows.append(("HOSTNAME", os.uname().nodename))
    up = float((_read("/proc/uptime") or "0").split()[0])
    d, h, m = int(up // 86400), int(up % 86400 // 3600), int(up % 3600 // 60)
    rows.append(("UPTIME", ("%d D " % d if d else "") + "%d H %02d MIN" % (h, m)))
    mem = {}
    for l in (_read("/proc/meminfo") or "").splitlines():
        k, _, v = l.partition(":")
        mem[k] = int(v.split()[0]) if v.split() else 0
    if mem.get("MemTotal"):
        rows.append(("MEMORY", "%d/%d MB FREE" % (mem.get("MemAvailable", 0) // 1024,
                                                    mem["MemTotal"] // 1024)))
    try:
        du = shutil.disk_usage("/")
        rows.append(("STORAGE", "%.1f/%.0f GB FREE" % (du.free / 1e9, du.total / 1e9)))
    except OSError:
        pass
    rc, out = cmd(["hostname", "-I"], 5)
    ips = out.split() if rc == 0 else []
    rows.append(("IP", " ".join(i for i in ips if ":" not in i)[:40] or "NONE"))
    return rows
