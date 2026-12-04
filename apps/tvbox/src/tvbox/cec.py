"""HDMI-CEC: the TV's own remote controls playback, and playing wakes the TV and switches it to us.

The vc4 HDMI CEC adapter has kernel RC passthrough: once we hold a logical
address, remote-control key presses from the TV arrive as key events on the
"vc4-hdmi" input device, which keys.py reads like any keyboard. cec-follower
runs alongside to answer the TV's questions (power status, OSD name, menu
state); some TVs only send remote keys to devices that answer them.

Everything here is best-effort: with no TV, or a TV with CEC off, the
commands fail quietly.
"""

import logging
import os
import re
import shutil
import subprocess
import threading

DEV = "/dev/cec0"
OSD_NAME = "TV Box"

log = logging.getLogger("tvbox.cec")


def _run(*args, timeout=8):
    try:
        r = subprocess.run(["cec-ctl", "-d", DEV, "-s", *args], capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout + r.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


def available():
    return os.path.exists(DEV) and shutil.which("cec-ctl") is not None


class Cec:
    def __init__(self):
        self.follower = None
        self.configured = False
        self.phys = None
        self._lock = threading.Lock()

    def setup(self):
        """Claim a playback-device logical address (and start answering the TV)."""
        with self._lock:
            if self.configured or not available():
                return self.configured
            rc, out = _run("--playback", "-o", OSD_NAME)
            m = re.search(r"Physical Address\s*:\s*([0-9a-f.]+)", out)
            self.phys = m.group(1) if m else None
            if rc != 0 or not self.phys or self.phys == "f.f.f.f":
                log.info("cec setup: rc=%s phys=%s (no TV / CEC off?)", rc, self.phys)
                _run("--clear")
                return False
            self.configured = True
            log.info("cec: playback device at %s", self.phys)
            if shutil.which("cec-follower"):
                try:
                    self.follower = subprocess.Popen(["cec-follower", "-d", DEV, "-n"],
                                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                     stderr=subprocess.DEVNULL)
                except OSError as e:
                    log.info("cec-follower: %s", e)
            return True

    def take_over_tv(self):
        """Wake the TV and switch it to our input (in the background)."""
        threading.Thread(target=self._take_over, daemon=True, name="cec-on").start()

    def _take_over(self):
        if not self.setup():
            return
        _run("--to", "0", "--image-view-on")
        _run("--to", "15", "--active-source", "phys-addr=" + self.phys)

    def close(self):
        with self._lock:
            if self.follower is not None:
                self.follower.terminate()
                try:
                    self.follower.wait(2)
                except subprocess.TimeoutExpired:
                    self.follower.kill()
                self.follower = None
            if self.configured:
                _run("--clear")
                self.configured = False
