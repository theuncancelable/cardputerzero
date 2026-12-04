"""The Cardputer itself: screen backlight, battery gauge and speaker.

Everything here fails quietly: on a Mac (previews) or a device without one of
these parts, the methods just do nothing.
"""

import io
import logging
import math
import subprocess
import threading
import time
import wave

BACKLIGHT = "/sys/class/backlight/backlight"
BATTERY = "/sys/class/power_supply/bq27220-0"
SPEAKER = "plughw:CARD=ES8389Audio,DEV=0"

log = logging.getLogger("flipkit.device")


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


class Backlight:
    """Sets the backlight as a fraction of the brightness it had at start-up,
    and puts that brightness back when the app closes."""

    def __init__(self, path=BACKLIGHT):
        self.path = path
        self.max = int(_read(path + "/max_brightness") or 0)
        self.orig = int(_read(path + "/brightness") or 0)
        self.level = 1.0

    def set(self, level):
        if level == self.level or not self.max:
            return
        self.level = level
        # 0 is not off on this board: it disables the PWM and the LED goes fully
        # on. 1 is the dimmest; "off" is that plus a black frame (display.off()).
        value = max(1, int(round(max(self.orig, 1) * level)))
        try:
            with open(self.path + "/brightness", "w") as f:
                f.write(str(value))
        except OSError as e:
            log.info("backlight: %s", e)

    def restore(self):
        self.level = None
        if self.max:
            try:
                with open(self.path + "/brightness", "w") as f:
                    f.write(str(self.orig or self.max))
            except OSError:
                pass


class Battery:
    """Charge level from the fuel gauge, read at most every 20 seconds."""

    def __init__(self, path=BATTERY):
        self.path = path
        self._at = -1e9
        self._val = (None, "")

    def read(self):
        """(percent or None, "CHARGING" / "FULL" / "")."""
        if time.monotonic() - self._at > 20:
            self._at = time.monotonic()
            pct = _read(self.path + "/capacity")
            status = (_read(self.path + "/status") or "").lower()
            self._val = (int(pct) if pct and pct.isdigit() else None,
                         "CHARGING" if status == "charging" else "FULL" if status == "full" else "")
        return self._val


def _tone_wav(notes, rate=22050, volume=0.45):
    """A WAV of square-ish beeps: notes are (frequency Hz or 0 for a rest, seconds)."""
    import numpy as np

    parts = []
    for freq, dur in notes:
        n = int(rate * dur)
        t = np.arange(n) / rate
        if freq:
            # A little of the 3rd harmonic makes it sound like a buzzer, not a sine.
            w = np.sin(2 * math.pi * freq * t) + 0.3 * np.sin(6 * math.pi * freq * t)
            env = np.minimum(1, np.minimum(t / 0.005, (dur - t) / 0.02))   # no clicks
            parts.append(w * env * volume / 1.3)
        else:
            parts.append(np.zeros(n))
    pcm = (np.concatenate(parts) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


CHIMES = {
    "done": [(784, 0.09), (0, 0.03), (1047, 0.09), (0, 0.03), (1319, 0.18)],    # rising: finished
    "alert": [(988, 0.12), (0, 0.08), (988, 0.12)],                               # two beeps: look
    "error": [(659, 0.16), (0, 0.05), (523, 0.16), (0, 0.05), (392, 0.28)],     # falling: failed
}


class Speaker:
    def __init__(self, device=SPEAKER):
        self.device = device
        self._cache = {}

    def chime(self, kind):
        """Play one of CHIMES in the background."""
        def go():
            try:
                data = self._cache.get(kind) or self._cache.setdefault(kind, _tone_wav(CHIMES[kind]))
                subprocess.run(["aplay", "-q", "-D", self.device, "-"], input=data,
                               timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as e:
                log.info("chime: %s", e)
        threading.Thread(target=go, daemon=True).start()


class Device:
    def __init__(self):
        self.backlight = Backlight()
        self.battery = Battery()
        self.speaker = Speaker()


class NoDevice:
    """Stand-in for previews: no backlight, a fixed battery, silent."""

    class _BL:
        level = 1.0

        def set(self, level):
            self.level = level

        def restore(self):
            pass

    class _Bat:
        def __init__(self, val):
            self.val = val

        def read(self):
            return self.val

    class _Spk:
        def chime(self, kind):
            pass

    def __init__(self, battery=(76, "")):
        self.backlight = self._BL()
        self.battery = self._Bat(battery)
        self.speaker = self._Spk()
