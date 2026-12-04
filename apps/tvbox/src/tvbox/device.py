"""The Cardputer's screen backlight (dims while a video plays and nobody touches the keys).

Fails quietly on a Mac (previews) or a device without a backlight.
"""

import logging

BACKLIGHT = "/sys/class/backlight/backlight"

log = logging.getLogger("tvbox.device")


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
        value = 0 if level <= 0 else max(1, int(round(max(self.orig, 1) * level)))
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
