"""Headset buttons (Apple's USB-C EarPods and other USB/Bluetooth headsets).

The daemon reads them, so they work with the screen off or another app open.
It grabs each headset's input device, so the screen app (which opens every
keyboard) and other apps don't act on the same press too.

The EarPods send volume up/down, play/pause and, on a long press, voice
command. Like a phone, the centre button counts clicks: one plays or pauses,
two skips ahead, three goes back.
"""

import logging
import time

log = logging.getLogger("musicplayer.headset")

CLICK_GAP = 0.4        # s between clicks of one double/triple click


class Headsets:
    def __init__(self, daemon, on_command):
        self.d = daemon
        self.cmd = on_command          # fn(dict) runs a daemon command
        self.devs = {}                 # path -> evdev.InputDevice
        self.clicks, self.click_seq = 0, 0
        try:
            import evdev
            from evdev import ecodes
            self.evdev, self.e = evdev, ecodes
        except ImportError:
            log.warning("no evdev: headset buttons off")
            return
        self.monitor = None
        try:
            import pyudev
            self.monitor = pyudev.Monitor.from_netlink(pyudev.Context())
            self.monitor.filter_by("input")
            self.monitor.start()
            daemon.watch_fd(self.monitor.fileno(), self._udev)
        except Exception as ex:      # no pyudev: only headsets present at start work
            log.warning("no udev monitor (%s): headsets are found at start only", ex)
        self.scan()

    def _is_headset(self, d):
        e = self.e
        if d.info.bustype not in (e.BUS_USB, e.BUS_BLUETOOTH):
            return False
        keys = d.capabilities().get(e.EV_KEY, [])
        # A media remote, not a full keyboard (a USB keyboard also has these keys).
        return (e.KEY_PLAYPAUSE in keys or e.KEY_VOLUMEUP in keys) and e.KEY_A not in keys

    def scan(self):
        for path in self.evdev.list_devices():
            if path in self.devs:
                continue
            try:
                d = self.evdev.InputDevice(path)
            except OSError:
                continue
            if not self._is_headset(d):
                d.close()
                continue
            try:
                d.grab()
            except OSError as ex:
                log.warning("couldn't grab %s: %s", d.name, ex)
            self.devs[path] = d
            self.d.watch_fd(d.fd, lambda p=path: self._read(p))
            log.info("headset buttons: %s (%s)", d.name, path)

    def _drop(self, path):
        d = self.devs.pop(path, None)
        if d:
            self.d.unwatch_fd(d.fd)
            try:
                d.close()
            except OSError:
                pass
            log.info("headset gone: %s", path)

    def _udev(self):
        while True:
            dev = self.monitor.poll(timeout=0)
            if dev is None:
                break
            node = dev.device_node or ""
            if dev.action == "remove" and node in self.devs:
                self._drop(node)
            elif dev.action == "add" and node.startswith("/dev/input/event"):
                self.d.at(0.3, self.scan)      # let udev set the node's permissions

    def _read(self, path):
        d = self.devs.get(path)
        if not d:
            return
        e = self.e
        try:
            events = list(d.read())
        except OSError:                        # unplugged mid-read
            self._drop(path)
            return
        for ev in events:
            if ev.type != e.EV_KEY or ev.value == 0:
                continue
            if ev.code in (e.KEY_VOLUMEUP, e.KEY_VOLUMEDOWN):     # 1 press, 2 held
                self.cmd({"cmd": "vol", "by": 0.05 if ev.code == e.KEY_VOLUMEUP else -0.05})
            elif ev.code in (e.KEY_PLAYPAUSE, e.KEY_PLAY, e.KEY_PAUSE) and ev.value == 1:
                self.clicks += 1
                self.click_seq += 1
                seq = self.click_seq
                self.d.at(CLICK_GAP, lambda s=seq: self._clicked(s))
            elif ev.code == e.KEY_NEXTSONG and ev.value == 1:
                self.cmd({"cmd": "next"})
            elif ev.code == e.KEY_PREVIOUSSONG and ev.value == 1:
                self.cmd({"cmd": "prev"})

    def _clicked(self, seq):
        if seq != self.click_seq:              # another click came: wait for that one
            return
        n, self.clicks = self.clicks, 0
        log.info("headset: %d click(s)", n)
        self.cmd({"cmd": {1: "toggle", 2: "next"}.get(n, "prev")})
