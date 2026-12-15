"""Auto power-off: shut the CardputerZero down when it's been left alone.

    python3 -B -m fliplaunch.autooff      (a systemd user service, fliplaunch-autooff)

The board has no suspend, so "asleep" still draws ~260 mA and a forgotten
device runs flat in about six hours. Nor can it cut its own power: after a
power-off it stays on (backlight fully lit) until the switch is slid off, but
halted it draws ~145 mA (measured 2026-12-15), about twice as long a run.
The shutdown hook fliplaunch-off leaves a "POWERED OFF" picture on the LCD.
This powers it off cleanly after
AUTO OFF minutes (launcher Settings; ~/.config/fliplaunch/config.json key
"auto_off", 0 = never) with no key pressed on any keyboard, unless it's busy:

  - charging (or on USB power and full)
  - the screen is lit (an app keeps it awake, e.g. the Reader playing)
  - sound is playing (music, a video)
  - a Timer countdown is running (its helper process is alive)
  - someone is logged in over SSH

Separately, at BATTERY_FLOOR percent while discharging it powers off whatever
is going on, so the battery is never run completely flat.

It only reads key events (no grab), so apps see every key as before.
"""

import glob
import json
import logging
import os
import select
import subprocess
import time

CONFIG = os.path.expanduser("~/.config/fliplaunch/config.json")
DEFAULT_MINUTES = 60
BATTERY_FLOOR = 3              # percent
POLL = 30                      # seconds between checks
BACKLIGHT = "/sys/class/backlight/backlight/brightness"
BATTERY = "/sys/class/power_supply/bq27220-0"

log = logging.getLogger("autooff")


def _read(path, default=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def minutes():
    try:
        with open(CONFIG) as f:
            v = json.load(f).get("auto_off", DEFAULT_MINUTES)
        return max(0, int(v))
    except (OSError, ValueError, TypeError):
        return DEFAULT_MINUTES


def battery():
    """(percent or None, status string)."""
    try:
        pct = int(_read(BATTERY + "/capacity"))
    except ValueError:
        pct = None
    return pct, _read(BATTERY + "/status")


def screen_lit():
    # The launcher and the apps use 1 as their dimmest ("off" is 1 plus a black
    # frame); 0 on this board means fully on, so anything but 1 is lit.
    v = _read(BACKLIGHT, "1")
    return v != "1"


def sound_playing():
    for status in glob.glob("/proc/asound/card*/pcm*p/sub*/status"):
        if "RUNNING" in _read(status):
            return True
    return False


def timer_running():
    for cmdline in glob.glob("/proc/[0-9]*/cmdline"):
        if b"fliptimer.helper" in (_read_bytes(cmdline)):
            return True
    return False


def _read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return b""


def ssh_session():
    # Established TCP connections whose local port is 22 (0x0016).
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        for line in _read(table).splitlines()[1:]:
            parts = line.split()
            if len(parts) > 3 and parts[1].endswith(":0016") and parts[3] == "01":
                return True
    return False


def busy_reason():
    pct, status = battery()
    if status and status != "Discharging":
        return "power connected"
    if screen_lit():
        return "screen on"
    if sound_playing():
        return "sound playing"
    if timer_running():
        return "timer running"
    if ssh_session():
        return "ssh session"
    return None


class KeyWatch:
    """Every input device's key events, read without grabbing."""

    def __init__(self):
        self.fds = {}
        self.stamp = None

    def rescan(self):
        stamp = _stat_mtime("/dev/input")
        if stamp == self.stamp:
            return
        self.stamp = stamp
        for fd in self.fds.values():
            os.close(fd)
        self.fds = {}
        for path in glob.glob("/dev/input/event*"):
            try:
                self.fds[path] = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                pass

    def wait(self, timeout):
        """True if a key (or any input event) arrived within timeout."""
        self.rescan()
        if not self.fds:
            time.sleep(timeout)
            return False
        try:
            ready, _, _ = select.select(list(self.fds.values()), [], [], timeout)
        except (OSError, ValueError):
            self.stamp = None
            return False
        got = False
        for fd in ready:
            try:
                while os.read(fd, 4096):
                    got = True
            except BlockingIOError:
                pass
            except OSError:
                self.stamp = None              # device gone: rescan next time
        return got


def _stat_mtime(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


def power_off(why):
    pct, status = battery()
    log.warning("powering off: %s (battery %s%%, %s)", why, pct, status)
    rc = subprocess.call(["systemctl", "poweroff"])
    if rc != 0:
        subprocess.call(["sudo", "-n", "systemctl", "poweroff"])


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    keys = KeyWatch()
    last_active = time.monotonic()     # last key press, or last moment it was busy
    log.info("started (auto off %s min)", minutes() or "never")
    while True:
        if keys.wait(POLL):
            last_active = time.monotonic()
            continue
        pct, status = battery()
        if pct is not None and pct <= BATTERY_FLOOR and status == "Discharging":
            power_off("battery at %d%%" % pct)
            return
        limit = minutes() * 60
        if not limit:
            continue
        if busy_reason():              # the countdown starts once it's idle
            last_active = time.monotonic()
            continue
        idle = time.monotonic() - last_active
        if idle >= limit:
            power_off("left alone for %d min" % (idle // 60))
            return


if __name__ == "__main__":
    main()
