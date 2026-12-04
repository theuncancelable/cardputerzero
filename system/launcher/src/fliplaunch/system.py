"""The device's state and controls: Wi-Fi (nmcli), volume (PipeWire's wpctl),
backlight, power, and switching back to M5's stock launcher.

The status line only reads files (/proc, /sys) so the home screen never waits
on a subprocess; nmcli and wpctl run in background threads.
"""

import logging
import os
import subprocess
import threading
import time

from .apps import STOCK

BACKLIGHT = "/sys/class/backlight/backlight"
DROPIN = os.path.expanduser("~/.config/systemd/user/APPLaunch.service.d/fliplaunch.conf")

log = logging.getLogger("fliplaunch.system")


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def cmd(argv, timeout=20, sudo_retry=False):
    """Run argv -> (rc, output). With sudo_retry, a permission error is retried
    through passwordless sudo (NetworkManager's polkit rules may refuse a
    process that isn't in a login session)."""
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL, timeout=timeout, text=True)
        out = p.stdout.strip()
        if (sudo_retry and p.returncode != 0
                and ("not authorized" in out.lower() or "insufficient privileges" in out.lower())):
            return cmd(["sudo", "-n"] + argv, timeout)
        return p.returncode, out
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


def background(fn, *args, done=None):
    """Run fn(*args) in a thread; done(result) is called with what it returns."""
    def go():
        try:
            r = fn(*args)
        except Exception as e:
            log.exception("background %s", fn)
            r = e
        if done:
            done(r)
    threading.Thread(target=go, daemon=True).start()


# ---- status line (cheap reads) ----------------------------------------------

def wifi_link():
    """(connected, bars 0-4) from /proc/net/wireless."""
    txt = _read("/proc/net/wireless") or ""
    for line in txt.splitlines()[2:]:
        name, _, rest = line.partition(":")
        if name.strip().startswith("wl"):
            try:
                q = float(rest.split()[1].rstrip("."))
            except (IndexError, ValueError):
                q = 0
            return True, max(1, min(4, int(q / 70.0 * 4 + 0.5)))
    return False, 0


class Battery:
    """Charge and charging state from the fuel gauge, read every `every` seconds.

    flipkit's reader caches for 20 s; a home screen should follow plugging in.
    These are sysfs reads (the bq27xxx driver itself re-reads the chip at most
    every 5 s), so reading often costs nothing.
    """

    def __init__(self, every=2.0):
        self.every = every
        self.path = None
        base = "/sys/class/power_supply"
        try:
            for name in sorted(os.listdir(base)):
                if _read(os.path.join(base, name, "type")) == "Battery":
                    self.path = os.path.join(base, name)
                    break
        except OSError:
            pass
        self._at = -1e9
        self._val = (None, "")

    def read(self):
        """(percent or None, "CHARGING" / "FULL" / "")."""
        if self.path and time.monotonic() - self._at >= self.every:
            self._at = time.monotonic()
            pct = _read(self.path + "/capacity")
            status = (_read(self.path + "/status") or "").lower()
            self._val = (int(pct) if pct and pct.isdigit() else None,
                         "CHARGING" if status == "charging" else "FULL" if status == "full" else "")
        return self._val


# ---- backlight --------------------------------------------------------------

class Backlight:
    """The flipkit backlight interface (set(level) as a fraction, restore()),
    where 1.0 is the brightness chosen in Settings, not whatever was set at start."""

    def __init__(self, percent):
        self.max = int(_read(BACKLIGHT + "/max_brightness") or 0)
        self.percent = percent
        self.level = None

    def _write(self, value):
        try:
            with open(BACKLIGHT + "/brightness", "w") as f:
                f.write(str(value))
        except OSError as e:
            log.info("backlight: %s", e)

    def value(self, level):
        # 0 is not off on this board: it disables the PWM and the LED goes fully
        # on. 1 is the dimmest; "off" is that plus a black frame.
        if not self.max:
            return 0
        if level <= 0:
            return 1
        return max(1, int(round(self.max * self.percent / 100.0 * level)))

    def set(self, level, force=False):
        if level == self.level and not force:
            return
        self.level = level
        if self.max:
            self._write(self.value(level))

    def set_percent(self, percent):
        self.percent = max(5, min(100, percent))
        self.set(self.level if self.level is not None else 1.0, force=True)

    def restore(self):
        self.set(1.0, force=True)


def current_backlight_percent():
    mx = int(_read(BACKLIGHT + "/max_brightness") or 0)
    cur = int(_read(BACKLIGHT + "/brightness") or 0)
    if not mx or not cur:
        return 60
    return max(5, min(100, int(round(cur * 100.0 / mx))))


# ---- volume -----------------------------------------------------------------

SINK = "@DEFAULT_AUDIO_SINK@"


def volume():
    """(percent, muted) or (None, False)."""
    rc, out = cmd(["wpctl", "get-volume", SINK], 5)
    if rc != 0 or "Volume:" not in out:
        return None, False
    try:
        v = float(out.split("Volume:")[1].split()[0])
    except (IndexError, ValueError):
        return None, False
    return int(round(v * 100)), "MUTED" in out


def set_volume(percent):
    percent = max(0, min(100, percent))
    cmd(["wpctl", "set-volume", SINK, "%.2f" % (percent / 100.0)], 5)
    if percent > 0:
        cmd(["wpctl", "set-mute", SINK, "0"], 5)
    return volume()


def toggle_mute():
    cmd(["wpctl", "set-mute", SINK, "toggle"], 5)
    return volume()


# ---- Wi-Fi --------------------------------------------------------------------

def _split(line):
    """nmcli -t fields: ':' separated, '\\:' escaped."""
    out, cur, esc = [], "", False
    for ch in line:
        if esc:
            cur += ch
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return out


def wifi_radio():
    rc, out = cmd(["nmcli", "radio", "wifi"], 10)
    return out.strip() == "enabled" if rc == 0 else None


def set_wifi_radio(on):
    return cmd(["nmcli", "radio", "wifi", "on" if on else "off"], 15, sudo_retry=True)


def active_ssid():
    rc, out = cmd(["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi"], 10)
    for line in out.splitlines() if rc == 0 else []:
        f = _split(line)
        if len(f) >= 2 and f[0] == "yes":
            return f[1]
    return None


def wifi_scan(rescan=True):
    """[(ssid, signal %, security, in use)], strongest first, one row per name.
    security: "" open, "psk" a password, "eap" enterprise (802.1X: username + password)."""
    rc, out = cmd(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list",
                   "--rescan", "yes" if rescan else "no"], 30)
    best = {}
    for line in out.splitlines() if rc == 0 else []:
        f = _split(line)
        if len(f) < 4 or not f[1] or not f[1].isprintable() or not f[1].isascii():
            continue                       # hidden networks and names the pixel font can't show
        inuse, ssid, sig = f[0] == "*", f[1], int(f[2] or 0)
        sec = "eap" if "802.1X" in f[3] else "" if f[3] in ("", "--") else "psk"
        old = best.get(ssid)
        if old is None or (inuse and not old[3]) or (not old[3] and sig > old[1]):
            best[ssid] = (ssid, sig, sec, inuse)
    return sorted(best.values(), key=lambda n: (not n[3], -n[1]))


def known_wifi():
    """Names of saved Wi-Fi connection profiles, by SSID -> profile name."""
    rc, out = cmd(["nmcli", "-t", "-f", "NAME,TYPE", "con", "show"], 10)
    names = [_split(l)[0] for l in out.splitlines() if rc == 0 and l.endswith(":802-11-wireless")]
    known = {}
    for n in names:
        rc2, ssid = cmd(["nmcli", "-g", "802-11-wireless.ssid", "con", "show", "id", n], 10)
        known[(ssid if rc2 == 0 and ssid else n)] = n
    return known


def wifi_connect(ssid, password=None, profile=None):
    if profile:
        return cmd(["nmcli", "con", "up", "id", profile], 45, sudo_retry=True)
    argv = ["nmcli", "dev", "wifi", "connect", ssid]
    if password:
        argv += ["password", password]
    return cmd(argv, 45, sudo_retry=True)


def wifi_connect_enterprise(ssid, identity, password, eap="peap", phase2="mschapv2",
                            check_cert=False):
    """Save a WPA/WPA2/WPA3-Enterprise (802.1X) profile for ssid and bring it up.

    PEAP or TTLS with an inner method (MSCHAPv2 for most work/uni networks, PAP
    for some TTLS ones). check_cert=False doesn't verify the server's
    certificate (what most phones offer as "don't validate"); True checks it
    against the system's CA certificates. The profile keeps the password (NM's
    system-owned secret) so later joins need nothing. If it doesn't come up, the
    new profile is deleted again so a retry starts clean.
    """
    name = ssid
    cmd(["nmcli", "con", "delete", "id", name], 15, sudo_retry=True)     # an earlier failed try
    argv = ["nmcli", "con", "add", "type", "wifi", "con-name", name, "ssid", ssid,
            "wifi-sec.key-mgmt", "wpa-eap", "802-1x.eap", eap,
            "802-1x.phase2-auth", phase2, "802-1x.identity", identity,
            "802-1x.password", password, "802-1x.password-flags", "0"]
    if check_cert:
        argv += ["802-1x.system-ca-certs", "yes"]
    rc, out = cmd(argv, 20, sudo_retry=True)
    if rc != 0:
        return rc, out.replace(password, "*****")
    since = time.strftime("%Y-%m-%d %H:%M:%S")
    log.info("enterprise join %r as %r (%s/%s, check cert %s)", ssid, identity, eap, phase2, check_cert)
    rc, out = cmd(["nmcli", "con", "up", "id", name], 60, sudo_retry=True)
    if rc != 0:
        cmd(["nmcli", "con", "delete", "id", name], 15, sudo_retry=True)
        reason = eap_reason(since)
        log.info("enterprise join failed: %s", reason or out.replace(password, "*****").splitlines()[-1:])
        if reason:
            return rc, reason
    return rc, out.replace(password, "*****") if password else out


def eap_reason(since):
    """Why the last 802.1X login failed, from wpa_supplicant's log, in words a
    person can act on (nmcli itself only says "secrets were required")."""
    rc, out = cmd(["journalctl", "-u", "wpa_supplicant", "--since", since, "--no-pager", "-o", "cat"], 10)
    if rc != 0:
        return None
    if "error 691" in out or "EAP-MSCHAPV2: failure" in out:
        return "USERNAME OR PASSWORD REJECTED"
    if "error 648" in out:
        return "PASSWORD EXPIRED"
    if "certificate" in out.lower() and ("fail" in out.lower() or "reject" in out.lower()):
        return "SERVER CERTIFICATE NOT TRUSTED: TURN CHECK CERT OFF"
    if "EAP-FAILURE" in out:
        return "LOGIN REFUSED: TRY TTLS OR INNER PAP"
    if "EAP-STARTED" not in out:
        return "NO LOGIN STARTED: OUT OF RANGE?"
    return None


def ip_address():
    rc, out = cmd(["hostname", "-I"], 5)
    return out.split()[0] if rc == 0 and out.split() else None


# ---- power and the stock launcher --------------------------------------------

def power(action):
    """'reboot' or 'poweroff'."""
    rc, out = cmd(["systemctl", action], 15)
    if rc != 0:
        cmd(["sudo", "-n", "systemctl", action], 15)


def exec_stock():
    """Replace this process with M5's stock launcher (same service, same PID)."""
    log.info("switching to the stock launcher")
    os.execv(STOCK, [STOCK])


def uninstall_dropin():
    """Undo the install: remove our drop-in so APPLaunch.service starts the stock
    launcher again, now and after every reboot."""
    try:
        os.remove(DROPIN)
    except FileNotFoundError:
        pass
    try:
        os.rmdir(os.path.dirname(DROPIN))
    except OSError:
        pass
    cmd(["systemctl", "--user", "daemon-reload"], 20)
    time.sleep(0.2)
