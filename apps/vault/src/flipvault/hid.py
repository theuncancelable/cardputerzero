"""Typing over USB: the CM0's USB-C port as a HID keyboard.

The gadget itself is set up by a small root helper (flipvault-hid, run with
sudo -n). With adbd running it adds a keyboard function next to ADB in the same
composite gadget (g1), so ADB keeps working; without adbd it makes a
keyboard-only gadget. `off` puts things back as they were. The helper chowns
/dev/hidgN to us, so the typing itself runs unprivileged and the text never
leaves this process (not in argv, not in a pipe to another program).

Layout: US. Characters that a US keyboard can't type are refused before
anything is typed, so a password never comes out half-typed.
"""

import os
import select
import subprocess
import time

HELPER = "/usr/share/APPLaunch/apps/flipvault/flipvault-hid"
SHIFT = 0x02

_US = {}
for i, ch in enumerate("abcdefghijklmnopqrstuvwxyz"):
    _US[ch] = (0, 4 + i)
    _US[ch.upper()] = (SHIFT, 4 + i)
for i, ch in enumerate("1234567890"):
    _US[ch] = (0, 30 + i)
for i, ch in enumerate("!@#$%^&*()"):
    _US[ch] = (SHIFT, 30 + i)
for code, plain, shifted in ((45, "-", "_"), (46, "=", "+"), (47, "[", "{"), (48, "]", "}"),
                             (49, "\\", "|"), (51, ";", ":"), (52, "'", '"'), (53, "`", "~"),
                             (54, ",", "<"), (55, ".", ">"), (56, "/", "?")):
    _US[plain] = (0, code)
    _US[shifted] = (SHIFT, code)
_US["\n"] = (0, 40)          # Enter
_US["\t"] = (0, 43)          # Tab
_US[" "] = (0, 44)


class NotConnected(Exception):
    pass


class HidError(Exception):
    pass


def untypeable(text):
    """Characters in text a US keyboard can't type (empty: all fine)."""
    return sorted(set(ch for ch in text if ch not in _US))


def reports(text):
    """8-byte keyboard reports for text: each key down, then all keys up."""
    up = bytes(8)
    for ch in text:
        mod, code = _US[ch]
        yield bytes([mod, 0, code, 0, 0, 0, 0, 0])
        yield up


def udc_state():
    """'configured' when a computer has the gadget, else 'not attached', ... or ''."""
    try:
        for name in os.listdir("/sys/class/udc"):
            with open("/sys/class/udc/%s/state" % name) as f:
                return f.read().strip()
    except OSError:
        pass
    return ""


class Keyboard:
    def __init__(self, helper=HELPER):
        self.helper = helper
        self.dev = None          # /dev/hidgN while on
        self.turned_on = False   # we changed the gadget (and must put it back)

    def _run(self, *args, timeout=20):
        try:
            p = subprocess.run(["sudo", "-n", self.helper] + list(args), capture_output=True,
                               text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise HidError("HELPER FAILED") from e
        if p.returncode != 0:
            raise HidError((p.stderr.strip().splitlines() or ["HELPER FAILED"])[-1][:40])
        return p.stdout.strip()

    def status(self):
        try:
            return self._run("status", timeout=5)
        except HidError:
            return "unknown"

    def on(self):
        out = self._run("on")
        dev = out.splitlines()[-1] if out else ""
        if not dev.startswith("/dev/hidg"):
            raise HidError("NO KEYBOARD DEVICE")
        self.dev = dev
        self.turned_on = True
        return dev

    def off(self):
        if not self.turned_on:
            return
        self._run("off")
        self.turned_on = False
        self.dev = None

    def wait_host(self, timeout=6.0, settle=0.0):
        """Wait until a computer has the gadget and has kept it for `settle` s
        (on connect, cardputer-adb-hotplug restarts adbd, which re-binds once)."""
        t0 = time.monotonic()
        since = None
        while time.monotonic() - t0 < timeout:
            if udc_state() == "configured":
                since = since or time.monotonic()
                if time.monotonic() - since >= settle:
                    return True
            else:
                since = None
            time.sleep(0.1)
        return False

    def grant(self):
        out = self._run("grant", timeout=10)
        dev = out.splitlines()[-1] if out else ""
        if not dev.startswith("/dev/hidg"):
            raise HidError("NO KEYBOARD DEVICE")
        self.dev = dev
        return dev

    def type(self, text, key_delay=0.012):
        """Type text into the computer on the USB port. Raises NotConnected / HidError.
        text can be a function, called once connected (a TOTP code made just in time)."""
        if not callable(text) and untypeable(text):
            raise HidError("CAN'T TYPE SOME CHARACTERS")
        if not self.dev or not os.path.exists(self.dev):
            self.on()
            fresh = True
        else:
            fresh = False
        if not self.wait_host(15.0 if fresh else 3.0, settle=3.0 if fresh else 0.5):
            raise NotConnected()
        self.grant()
        if callable(text):
            text = text()
            if untypeable(text):
                raise HidError("CAN'T TYPE SOME CHARACTERS")
        try:
            fd = os.open(self.dev, os.O_WRONLY | os.O_NONBLOCK)
        except OSError:          # re-bound just now: hand it over again
            time.sleep(1.0)
            fd = os.open(self.grant(), os.O_WRONLY | os.O_NONBLOCK)
        try:
            for r in reports(text):
                if not select.select([], [fd], [], 1.0)[1]:
                    raise NotConnected()
                os.write(fd, r)
                time.sleep(key_delay)
            if select.select([], [fd], [], 1.0)[1]:
                os.write(fd, bytes(8))
        except BlockingIOError:
            raise NotConnected()
        except OSError as e:
            raise NotConnected() from e
        finally:
            os.close(fd)
