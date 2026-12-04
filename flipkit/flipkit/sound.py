"""UI sounds: small clicks and blips while navigating, with their own volume.

Every flipkit app plays them through App.press (see ui.py): a tick when the
selection moves, a click on OK and the soft keys, another for back, a key
sound while typing, and a chime with a banner. They're M5Stack's own launcher
sounds (sounds/), read with the wave module (no numpy, for the launcher).

Playback: one long-lived PipeWire stream per app (pw-cat, raw PCM on stdin),
opened on the first sound and closed after IDLE_CLOSE seconds of quiet, so a
keypress sounds at once (a fresh pw-cat takes ~0.4 s to start) and mixes with
music. A sound that would start while the last one is still playing is
dropped, so held-key repeats never pile up behind each other.

The volume (0-100, 0 = off) lives in ~/.config/flipkit/sound, shared by every
app, and is set in the launcher's Settings > UI sounds. It scales the sounds
before they reach the system volume, so it's separate from music: turning
the music down doesn't change how loud the clicks are relative to it.
"""

import array
import logging
import os
import queue
import subprocess
import threading
import time

PATH = os.path.expanduser("~/.config/flipkit/sound")
DEFAULT = 25
RATE = 22050
IDLE_CLOSE = 8.0
# The stream's buffer. 15 ms broke sounds up mid-way: on the CM0 the stream got
# starved while the app redrew (and a small request also shrinks PipeWire's
# graph quantum for everything else). 60 ms is still an instant-feeling click.
LATENCY = "60ms"
PRE_PAD = 0.010                  # s of silence before each sound...
POST_PAD = 0.030                 # ...and after it

log = logging.getLogger("flipkit.sound")


# ---- the sounds -----------------------------------------------------------------
# M5Stack's own launcher sounds, converted to 22.05 kHz mono WAV (sounds/README.md
# says which and their licences): what the CardputerZero already sounds like.

SOUND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sounds")
SOUNDS = ("move", "ok", "back", "type", "toast")

_raw = {}
_scaled = {}


def _load(name):
    import wave
    with wave.open(os.path.join(SOUND_DIR, name + ".wav")) as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2
        a = array.array("h")
        a.frombytes(w.readframes(w.getnframes()))
    return a


def samples(name, volume):
    """The sound as 16-bit mono PCM bytes at this volume (0-100)."""
    key = (name, volume)
    b = _scaled.get(key)
    if b is None:
        base = _raw.get(name)
        if base is None:
            base = _raw[name] = _load(name)
        g = (volume / 100.0) ** 2                     # loudness feels roughly squared
        b = array.array("h", (int(v * g) for v in base)).tobytes()
        # Silence around it: the stream is never starved halfway through a sound,
        # and it ends on silence rather than running dry (which can crackle).
        b = bytes(2 * int(RATE * PRE_PAD)) + b + bytes(2 * int(RATE * POST_PAD))
        if len(_scaled) > 64:
            _scaled.clear()
        _scaled[key] = b
    return b


# ---- the volume setting -----------------------------------------------------------

_state = {"vol": None, "checked": -1e9, "mtime": None}


def volume():
    """UI sound volume, 0-100 (re-read from its file at most once a second)."""
    env = os.environ.get("FLIPKIT_SOUND")
    if env is not None:                       # e.g. previews: FLIPKIT_SOUND=0 or "off"
        try:
            return max(0, min(100, int(env)))
        except ValueError:
            return 0
    t = time.monotonic()
    if t - _state["checked"] >= 1.0:
        _state["checked"] = t
        try:
            m = os.stat(PATH).st_mtime
        except OSError:
            m = None
        if m != _state["mtime"] or _state["vol"] is None:
            _state["mtime"] = m
            try:
                with open(PATH) as f:
                    _state["vol"] = max(0, min(100, int(f.read().strip())))
            except (OSError, ValueError):
                _state["vol"] = DEFAULT
    return _state["vol"]


def set_volume(v):
    """Save the UI sound volume for every app."""
    v = max(0, min(100, int(v)))
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        f.write("%d\n" % v)
    os.replace(tmp, PATH)
    _state["vol"], _state["checked"] = v, time.monotonic()


# ---- playback ----------------------------------------------------------------------

class Player:
    """One PipeWire stream, fed from a background thread so the UI never waits."""

    def __init__(self):
        self.q = queue.Queue(maxsize=8)
        self.busy_until = 0.0
        self.thread = None
        self.disabled = False             # no pw-cat here (a Mac preview): stay quiet

    def play(self, name, vol=None):
        vol = volume() if vol is None else vol
        if vol <= 0 or self.disabled or name not in SOUNDS:
            return
        now = time.monotonic()
        if now < self.busy_until:
            return                        # the last sound is still playing: skip this one
        data = samples(name, vol)
        self.busy_until = now + len(data) / 2.0 / RATE      # padding included: never queue up
        try:
            self.q.put_nowait(data)
        except queue.Full:
            return
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._run, daemon=True, name="flipkit-sound")
            self.thread.start()

    def _run(self):
        proc = None
        try:
            while True:
                try:
                    data = self.q.get(timeout=IDLE_CLOSE)
                except queue.Empty:
                    return                # quiet for a while: close the stream
                if proc is None or proc.poll() is not None:
                    try:
                        proc = subprocess.Popen(
                            ["pw-cat", "--playback", "--raw", "--format", "s16", "--rate", str(RATE),
                             "--channels", "1", "--latency", LATENCY, "--media-role", "Notification",
                             "-P", "media.name=flipkit-ui", "-"],
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    except OSError as e:
                        log.info("ui sound off: %s", e)
                        self.disabled = True
                        return
                try:
                    proc.stdin.write(data)
                    proc.stdin.flush()
                except (BrokenPipeError, OSError):
                    proc = None
        finally:
            if proc is not None:
                try:
                    proc.stdin.close()
                    proc.wait(timeout=2)
                except Exception:
                    proc.kill()


_player = Player()


def play(name, vol=None):
    """Play a UI sound (non-blocking; nothing if the volume is 0)."""
    _player.play(name, vol)
