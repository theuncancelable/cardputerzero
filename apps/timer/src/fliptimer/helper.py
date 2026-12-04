"""The background helper: keeps countdowns and the pomodoro ringing while the
Timer app is closed.

  python3 -m fliptimer.helper

Started by the app (store.ensure_helper) whenever something is running. It
holds helper.lock, sleeps until the next end (or until the app sends SIGUSR1
after a change), fires what's due, chimes when no app is watching, and exits
as soon as nothing is running. Standard library only: a few MB of RAM.
"""

import fcntl
import json
import logging
import math
import os
import signal
import struct
import subprocess
import sys
import threading
import time

from . import store

CONFIG = os.path.expanduser("~/.config/fliptimer/config.json")
RATE = 22050
MAX_SLEEP = 60.0
ALARM_REPEAT = 3          # a finished countdown rings this many times

log = logging.getLogger("fliptimer.helper")


def alert_sound_on():
    try:
        with open(CONFIG) as f:
            return bool(json.load(f).get("alert_sound", True))
    except (OSError, ValueError):
        return True


def chime_pcm(kind, repeat=1, volume=0.45):
    """The kit's chime (flipkit.device.CHIMES) as raw s16 mono PCM, without numpy."""
    from flipkit.device import CHIMES
    notes = list(CHIMES[kind])
    seq = []
    for i in range(repeat):
        seq += notes + ([(0, 0.6)] if i < repeat - 1 else [])
    out = bytearray()
    for freq, dur in seq:
        n = int(RATE * dur)
        if not freq:
            out += bytes(2 * n)
            continue
        w = 2 * math.pi * freq / RATE
        vals = []
        for i in range(n):
            t = i / RATE
            env = min(1.0, t / 0.005, (dur - t) / 0.02)
            v = (math.sin(w * i) + 0.3 * math.sin(3 * w * i)) * env * volume / 1.3
            vals.append(int(v * 32767))
        out += struct.pack("<%dh" % n, *vals)
    return bytes(out)


def play(kind, repeat=1):
    data = chime_pcm(kind, repeat)
    cmds = [["pw-cat", "--playback", "--raw", "--format", "s16", "--rate", str(RATE), "--channels", "1",
             "--media-role", "Notification", "-P", "media.name=fliptimer-alarm", "-"]]
    try:
        from flipkit.device import SPEAKER
        cmds.append(["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-D", SPEAKER, "-"])
    except ImportError:
        pass
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, input=data, timeout=20, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
            if r.returncode == 0:
                log.info("chime %s x%d via %s", kind, repeat, cmd[0])
                return
        except (OSError, subprocess.SubprocessError) as e:
            log.info("chime via %s: %s", cmd[0], e)


def main():
    os.makedirs(os.path.expanduser("~/.cache/fliptimer"), exist_ok=True)
    logging.basicConfig(filename=os.path.expanduser("~/.cache/fliptimer/helper.log"), level=logging.INFO,
                        format="%(asctime)s %(message)s")
    s = store.Store()
    os.makedirs(s.dir, exist_ok=True)
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGUSR1})   # taken by sigtimedwait below
    lockf = open(os.path.join(s.dir, "helper.lock"), "a+")
    try:
        fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0                              # another helper is already on it
    lockf.seek(0)
    lockf.truncate()
    lockf.write(str(os.getpid()))
    lockf.flush()
    log.info("helper start pid=%d", os.getpid())
    def _term(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, _term)
    ringing = []
    while True:
        with s.lock():
            st = s._read()
            now = time.time()
            events = store.tick(st, now)
            if events:
                s.save(st)
            due = store.next_due(st)
            watched = store.viewer_alive(st)
            if due is None:
                # Let go of helper.lock while still holding the state lock: an app
                # adding a timer now will see no helper and start a fresh one.
                fcntl.flock(lockf, fcntl.LOCK_UN)
                lockf.close()
        for e in events:
            log.info("fired %s: %s %s (app %s)", e["kind"], e["title"], e["detail"],
                     "open" if watched else "closed")
            if not watched and alert_sound_on():
                th = threading.Thread(target=play, args=(e["chime"], ALARM_REPEAT if e["kind"] == "timer" else 1))
                th.start()
                ringing.append(th)
        if due is None:
            break
        wait = min(MAX_SLEEP, max(0.02, due - time.time()))
        signal.sigtimedwait({signal.SIGUSR1}, wait)
    for th in ringing:
        th.join(timeout=30)
    log.info("helper exit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
