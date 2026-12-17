"""The Typey Type course as built by tools/build_data.py, the matching rules,
and the learner's progress.

Course data: data/index.json (every lesson) and data/lessons.bin (each
lesson's "word<TAB>stroke" records, zlib'd). Opening a lesson reads only its
own bytes.

Progress, ~/.local/share/flipsteno/progress.json:
  met      {word: times typed right}, like Typey Type's: 1-29 is "seen",
           30 or more "memorised"
  lessons  {lesson id: {start, sessions, best_wpm, best_acc, seen, done, at}}
  last     the lesson practised last
"""

import json
import os
import re
import time
import unicodedata
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIRS = (os.environ.get("FLIPSTENO_DATA", ""), os.path.join(HERE, "..", "data"),
             os.path.join(HERE, "..", "..", "data"))

MEMORISED = 30          # times typed right before a word counts as memorised
# A steno keyboard types a word as a quick burst of keys. Typed text that
# matches the word only counts once the burst is over: this long with no more
# keys, or the next word's space. Otherwise a misstroke that starts with the
# word ("there" for "the") would count as right and spill into the next word.
SETTLE = 0.15

CATEGORIES = ("Fundamentals", "Drills", "Collections", "Stories")


def data_dir():
    for d in DATA_DIRS:
        if d and os.path.isfile(os.path.join(d, "index.json")):
            return os.path.abspath(d)
    return None


class Lesson:
    def __init__(self, meta, items):
        self.meta = meta
        self.id = meta["id"]
        self.title = meta["title"]
        self.items = items              # [(word, stroke)]

    def __len__(self):
        return len(self.items)


class Course:
    def __init__(self, folder=None):
        self.dir = folder or data_dir()
        self.lessons, self.by_id, self.source = [], {}, ""
        if not self.dir:
            return
        with open(os.path.join(self.dir, "index.json"), encoding="utf-8") as f:
            d = json.load(f)
        self.lessons = d["lessons"]
        self.source = d.get("source", "")
        self.by_id = {m["id"]: m for m in self.lessons}

    @property
    def ok(self):
        return bool(self.lessons)

    def categories(self):
        """[(category, lesson count)] in course order."""
        out = []
        for c in CATEGORIES:
            n = sum(1 for m in self.lessons if m["cat"] == c)
            if n:
                out.append((c, n))
        return out

    def subcategories(self, cat):
        """[(subcategory, count)] in course order; [] if the category has none."""
        seen = {}
        for m in self.lessons:
            if m["cat"] == cat and m["subcat"]:
                seen[m["subcat"]] = seen.get(m["subcat"], 0) + 1
        return list(seen.items())

    def in_group(self, cat, subcat=None):
        return [m for m in self.lessons
                if m["cat"] == cat and (subcat is None or m["subcat"] == subcat)]

    def open(self, lid):
        m = self.by_id[lid]
        with open(os.path.join(self.dir, "lessons.bin"), "rb") as f:
            f.seek(m["at"])
            raw = zlib.decompress(f.read(m["len"])).decode("utf-8")
        items = [tuple(ln.split("\t", 1)) for ln in raw.split("\n") if ln]
        return Lesson(m, items)


# ---- matching ------------------------------------------------------------------

# What a USB keyboard can't type, or a steno engine may type differently: the
# typed text and the material are both compared in this plain form (like Typey
# Type's "simple typography", with spaces ignored).
_TYPO = str.maketrans({"‘": "'", "’": "'", "‚": "'", "‛": "'",
                       "“": '"', "”": '"', "„": '"', "—": "-",
                       "–": "-", "‒": "-", "−": "-", " ": " ",
                       "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE",
                       "…": "..."})
_SPACE = re.compile(r"\s+")
_DASHES = re.compile(r"-{2,}")


def simple(s):
    """s in simple typography: straight quotes, plain dashes, no accents (also
    what the pixel font can draw)."""
    s = s.translate(_TYPO)
    if any(ord(ch) > 127 for ch in s):
        s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))
    return s


def plain(s, case=False, ignore=""):
    """s as it's compared: simple typography, no accents, no spaces, the
    lesson's ignored characters gone, lower case unless case matters."""
    s = _DASHES.sub("-", _SPACE.sub("", simple(s)))
    for ch in ignore:
        s = s.replace(ch, "")
    return s if case else s.lower()


class Session:
    """One practice run: the words, what's typed, the scores.

    Typed text arrives a character at a time (the steno keyboard sends each
    word as keystrokes, and undo as Backspaces). The current word is done the
    moment the typed text matches it; it's a miss as soon as the typed text
    stops being the start of it.
    """

    def __init__(self, lesson, start=0, limit=45, reps=1, case=False, clock=time.monotonic):
        self.lesson, self.clock, self.case = lesson, clock, case
        self.ignore = lesson.meta.get("ignore", "")
        n = len(lesson)
        self.start = start if 0 <= start < n else 0
        self.end = n if not limit else min(n, self.start + limit)
        chunk = list(range(self.start, self.end))
        self.order = chunk * max(1, reps)           # indexes into lesson.items
        self.pos = 0
        self.typed = ""
        self.missed = False                         # the current word went wrong at some point
        self.results = []                           # (index, right first time)
        self.t0 = None                              # first keystroke
        self.t_end = None
        self.chars = 0                              # characters of the words finished
        self.pending = None                         # when the typed text matched the word
        self._target = None

    # ---- the current word ----
    @property
    def done(self):
        return self.pos >= len(self.order)

    @property
    def index(self):
        return self.order[self.pos] if not self.done else None

    def item(self, ahead=0):
        i = self.pos + ahead
        return self.lesson.items[self.order[i]] if i < len(self.order) else None

    def target(self):
        if self._target is None or self._target[0] != self.pos:
            w = self.item()[0]
            self._target = (self.pos, plain(w, self.case, self.ignore))
        return self._target[1]

    def marks(self):
        """The current word as typed so far, monkeytype style:
        ([(char, "ok" | "bad" | "todo")], extra typed past its end, caret index)."""
        word = self.item()[0]
        target, typed = self.target(), plain(self.typed, self.case, self.ignore)
        same = 0
        while same < min(len(target), len(typed)) and target[same] == typed[same]:
            same += 1
        out, pos, caret = [], 0, None
        for i, ch in enumerate(word):
            n = len(plain(ch, self.case, self.ignore))
            if caret is None and n and pos >= len(typed):
                caret = i
            if n == 0:
                st = "ok" if pos < same or (pos and pos <= same and pos == len(typed)) else "todo"
            elif pos + n <= same:
                st = "ok"
            elif pos < len(typed):
                st = "bad"
            else:
                st = "todo"
            out.append((ch, st))
            pos += n
        extra = self.typed.strip()[-(len(typed) - len(target)):] if len(typed) > len(target) else ""
        return out, extra, len(word) if caret is None else caret

    def state(self):
        """'' nothing typed, 'ok' typed so far is right, 'bad' it isn't."""
        t = plain(self.typed, self.case, self.ignore)
        if not t:
            return ""
        return "ok" if self.target().startswith(t) else "bad"

    # ---- input ----
    def type(self, ch):
        """A character from the steno keyboard. Returns the word finished, if any
        (a matched word finishes when the next word's space arrives, or in settle())."""
        if self.done:
            return None
        done = None
        if self.pending is not None and not ch.strip():
            done = self._finish(right=not self.missed, at=self.pending)
            if self.done:
                return done
        if self.t0 is None:
            if not ch.strip():
                return done                          # a leading space doesn't start the clock
            self.t0 = self.clock()
        self.typed += ch
        self._check()
        return done

    def _check(self):
        t = plain(self.typed, self.case, self.ignore)
        if t == self.target():
            if self.pending is None:
                self.pending = self.clock()
            return
        self.pending = None
        if t and not self.target().startswith(t):
            self.missed = True

    def settle(self):
        """Call every frame: finish a matched word once its burst is over."""
        if self.pending is not None and self.clock() - self.pending >= SETTLE:
            return self._finish(right=not self.missed, at=self.pending)
        return None

    def backspace(self):
        self.typed = self.typed[:-1]
        self._check()

    def skip(self):
        """Give up on this word (it counts as a miss)."""
        if not self.done:
            if self.t0 is None:
                self.t0 = self.clock()
            self.missed = True
            self._finish(right=False, typed=False)

    def _finish(self, right, typed=True, at=None):
        word = self.item()[0]
        self.pending = None
        self.results.append((self.index, right, typed))
        self.chars += len(word) + 1
        self.pos += 1
        self.typed = ""
        self.missed = False
        if self.done:
            self.t_end = self.clock() if at is None else at
        return word

    # ---- scores ----
    def elapsed(self):
        if self.t0 is None:
            return 0.0
        return (self.t_end or self.clock()) - self.t0

    def wpm(self):
        """Words a minute, a word being 5 characters plus its space (as typing tests do)."""
        m = self.elapsed() / 60
        return int(round(self.chars / 5 / m)) if m > 0.05 else 0

    def accuracy(self):
        """Share of finished words typed right first time (None before any)."""
        if not self.results:
            return None
        return sum(1 for _, r, _ in self.results if r) / len(self.results)

    def misses(self):
        """The words missed, each once, in order: [(word, stroke)]."""
        out, seen = [], set()
        for i, r, _ in self.results:
            if not r and i not in seen:
                seen.add(i)
                out.append(self.lesson.items[i])
        return out


# ---- progress ------------------------------------------------------------------

def state_dir():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "flipsteno")


class Progress:
    def __init__(self, path=None):
        self.path = path or os.path.join(state_dir(), "progress.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.d = json.load(f)
        except (OSError, ValueError):
            self.d = {}
        self.d.setdefault("met", {})
        self.d.setdefault("lessons", {})

    def lesson(self, lid):
        return self.d["lessons"].get(lid, {})

    @property
    def last(self):
        return self.d.get("last")

    def met(self, word):
        return self.d["met"].get(word.strip(), 0)

    def counts(self):
        """(seen, memorised) words over the whole course, as Typey Type counts them."""
        seen = mem = 0
        for n in self.d["met"].values():
            if n >= MEMORISED:
                mem += 1
            elif n > 0:
                seen += 1
        return seen, mem

    def record(self, s):
        """A session finished (or was left part way): count the words typed
        right, remember where the lesson is up to and its best scores.
        Returns (newly seen, newly memorised)."""
        met = self.d["met"]
        new_seen = new_mem = 0
        for i, right, typed in s.results:
            if not typed:
                continue
            w = s.lesson.items[i][0].strip()
            n = met.get(w, 0) + 1
            met[w] = n
            new_seen += n == 1
            new_mem += n == MEMORISED
        lid = s.lesson.id
        p = self.d["lessons"].setdefault(lid, {})
        finished = s.done
        if s.results:
            p["sessions"] = p.get("sessions", 0) + (1 if finished else 0)
            if finished:
                nxt = s.end if s.end < len(s.lesson) else 0
                if s.end >= len(s.lesson):
                    p["done"] = True
                p["start"] = nxt
            elif len(set(s.order)) == len(s.order) and s.index is not None:
                p["start"] = s.index           # left part way (no repeats): resume at this word
                p["best_wpm"] = max(p.get("best_wpm", 0), s.wpm())
                acc = s.accuracy()
                if acc is not None:
                    p["best_acc"] = max(p.get("best_acc", 0.0), round(acc, 3))
            words = {w.strip() for w, _ in s.lesson.items}
            p["seen"] = sum(1 for w in words if met.get(w, 0) > 0)
            p["words"] = len(words)
            p["at"] = int(time.time())
            self.d["last"] = lid
        self.save()
        return new_seen, new_mem

    def reset_lesson(self, lid):
        self.d["lessons"].pop(lid, None)
        self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.d, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError:
            pass
