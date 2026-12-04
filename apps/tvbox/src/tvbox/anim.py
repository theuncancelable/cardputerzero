"""Animation timing: a clock that can be frozen (for previews), easing, tweens."""

import time

_frozen = None

FAST = 1 / 30      # frame interval while something is moving
AMBIENT = 1 / 8    # frame interval for calm live animations (stripes, pulses)
IDLE = 1.0         # nothing moving: once a second for clocks and data


def now():
    return _frozen if _frozen is not None else time.monotonic()


def freeze(t):
    """Pin the clock (previews and GIF export); freeze(None) to unpin."""
    global _frozen
    _frozen = t


def clamp01(t):
    return 0.0 if t < 0 else 1.0 if t > 1 else t


def ease_out(t):
    t = clamp01(t)
    return 1 - (1 - t) ** 3


def ease_back(t):
    """Ease out with a small overshoot: lands, goes a touch past, settles."""
    t = clamp01(t)
    c1 = 1.70158
    return 1 + (c1 + 1) * (t - 1) ** 3 + c1 * (t - 1) ** 2


def since(t0):
    return now() - t0


class Tween:
    """A number that glides to new targets instead of jumping."""

    def __init__(self, value, duration):
        self.v0 = self.v1 = value
        self.t0 = -1e9
        self.duration = duration

    def set(self, value, snap=False):
        if snap or self.v1 is None:
            self.v0 = self.v1 = value
            self.t0 = -1e9
        elif value != self.v1:
            self.v0, self.v1, self.t0 = self.get(), value, now()

    def get(self):
        if self.v1 is None or self.v0 is None:
            return self.v1
        return self.v0 + (self.v1 - self.v0) * ease_out(since(self.t0) / self.duration)

    @property
    def busy(self):
        return since(self.t0) < self.duration
