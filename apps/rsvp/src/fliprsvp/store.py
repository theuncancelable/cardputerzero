"""Where each book is up to, and its speed: ~/.local/share/fliprsvp/state.json.
And finding books: ~/Books (and its subfolders), Documents, Downloads, plus
the sample that ships with the app."""

import json
import os
import time

from .books import EXTS, quick_title

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_DIR = os.path.join(HERE, "sample")


def data_dir():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "fliprsvp")


class State:
    def __init__(self, path=None):
        self.path = path or os.path.join(data_dir(), "state.json")
        try:
            with open(self.path) as f:
                self.d = json.load(f)
        except (OSError, ValueError):
            self.d = {}
        self.d.setdefault("books", {})

    def book(self, path):
        return self.d["books"].get(path, {})

    def update(self, path, **kw):
        b = self.d["books"].setdefault(path, {})
        b.update(kw)
        b["seen"] = time.time()
        if "wpm" in kw:
            self.d["wpm"] = kw["wpm"]          # new books start at the last speed used
        self.save()

    @property
    def wpm(self):
        return self.d.get("wpm")

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.d, f, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass


def roots(home=None):
    home = home or os.path.expanduser("~")
    # (folder, how deep to look)
    return [(os.path.join(home, "Books"), 3), (os.path.join(home, "Documents"), 1),
            (os.path.join(home, "Downloads"), 1), (SAMPLE_DIR, 1)]


def scan(home=None):
    """[(path, title)] of every book, ~/Books first."""
    out, seen = [], set()
    for root, depth in roots(home):
        if not os.path.isdir(root):
            continue
        base = root.rstrip(os.sep).count(os.sep)
        found = []
        for d, dirs, files in os.walk(root):
            dirs[:] = sorted(x for x in dirs if not x.startswith("."))
            if d.count(os.sep) - base >= depth - 1:
                dirs[:] = []
            for f in files:
                if f.startswith(".") or not f.lower().endswith(EXTS):
                    continue
                p = os.path.join(d, f)
                rp = os.path.realpath(p)
                if rp in seen:
                    continue
                seen.add(rp)
                found.append(p)
        found.sort(key=lambda p: p.lower())
        out += found
    return out


class Library:
    def __init__(self, state, home=None):
        self.state, self.home = state, home
        self.items = []
        self._titles = {}

    def refresh(self):
        items = []
        for p in scan(self.home):
            st = self.state.book(p)
            title = st.get("title")
            if not title:
                title = self._titles.get(p) or quick_title(p)
                self._titles[p] = title
            items.append((p, title))
        # Most recently read first, then the rest in folder order.
        recent = sorted((it for it in items if self.state.book(it[0]).get("seen")),
                        key=lambda it: -self.state.book(it[0])["seen"])
        rest = [it for it in items if not self.state.book(it[0]).get("seen")]
        self.items = recent + rest
        return self.items

    def progress(self, path):
        st = self.state.book(path)
        total, pos = st.get("total"), st.get("pos", 0)
        if not total:
            return None
        if pos >= total - 1:
            return 1.0
        return pos / total
