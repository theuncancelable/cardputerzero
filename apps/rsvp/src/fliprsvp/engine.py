"""RSVP timing and the optimal recognition point.

Each word gets a weight: 1 for a short plain word, more for a long one and
for the pause after it (comma, sentence, paragraph). Weights are scaled so
that their mean over the whole book is 1: at 300 WPM the book really goes
by at 300 words a minute, with the slow-downs paid for by the plain words.
"""

from .books import COMMA, PARAGRAPH, SENTENCE

WPM_MIN, WPM_MAX, WPM_STEP = 100, 1000, 25
DEFAULT_WPM = 300

EXTRA = {COMMA: 0.6, SENTENCE: 1.3, PARAGRAPH: 2.2}
LEAD_IN = 0.35          # s: the first word after resuming stays this much longer


def weight(word, mark):
    letters = sum(ch.isalnum() for ch in word)
    w = 1.0 + 0.06 * max(0, letters - 6) + EXTRA.get(mark, 0.0)
    if any(ch.isdigit() for ch in word):
        w += 0.3
    return w


class Timing:
    def __init__(self, book):
        self.w = [weight(wd, mk & 3) for wd, mk in zip(book.words, book.marks)]
        self.mean = (sum(self.w) / len(self.w)) if self.w else 1.0

    def duration(self, i, wpm):
        """Seconds word i stays on screen at wpm."""
        return 60.0 / wpm * self.w[i] / self.mean


def clamp_wpm(wpm):
    return max(WPM_MIN, min(WPM_MAX, int(wpm)))


def orp(word):
    """Index of the letter the eye should land on (a bit left of the middle)."""
    start = 0
    while start < len(word) and not word[start].isalnum():
        start += 1
    end = len(word)
    while end > start and not word[end - 1].isalnum():
        end -= 1
    n = end - start
    if n <= 0:
        return min(len(word) - 1, len(word) // 2) if word else 0
    k = 0 if n == 1 else 1 if n <= 5 else 2 if n <= 9 else 3 if n <= 13 else 4
    return start + k


class Player:
    """Where the reader is and when the next word is due (clock: any monotonic seconds)."""

    def __init__(self, book, pos=0, wpm=DEFAULT_WPM):
        self.book = book
        self.timing = Timing(book)
        self.pos = max(0, min(pos, len(book) - 1))
        self.wpm = clamp_wpm(wpm)
        self.playing = False
        self.next_at = 0.0
        self.shown = 0          # words advanced while playing (for measuring)

    def play(self, t):
        if self.pos >= len(self.book) - 1:
            self.pos = 0
        self.playing = True
        self.next_at = t + self.timing.duration(self.pos, self.wpm) + LEAD_IN

    def pause(self):
        self.playing = False

    def tick(self, t):
        """Advance if the current word's time is up. True if the word changed."""
        if not self.playing or t < self.next_at:
            return False
        if self.pos >= len(self.book) - 1:
            self.playing = False              # the end
            return False
        self.pos += 1
        self.shown += 1
        d = self.timing.duration(self.pos, self.wpm)
        # Keep to the schedule (no drift from drawing time); after a long stall
        # (swap, a slow frame) start counting again from now instead of racing.
        self.next_at = self.next_at + d if t - self.next_at < d else t + d
        return True

    def wait(self, t):
        return max(0.0, self.next_at - t) if self.playing else None

    def set_wpm(self, wpm, t):
        old = self.wpm
        self.wpm = clamp_wpm(wpm)
        if self.playing and old != self.wpm:
            # Rescale what's left of the current word.
            self.next_at = t + max(0.0, self.next_at - t) * old / self.wpm

    def seek(self, i):
        self.pos = max(0, min(i, len(self.book) - 1))
