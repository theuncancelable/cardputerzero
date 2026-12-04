"""Recent articles and bookmarks, kept in ~/.local/share/flipwiki/history.json."""

import json
import os
import time

MAX_RECENT = 40


class Store:
    def __init__(self, path=None):
        self.path = path or os.path.expanduser("~/.local/share/flipwiki/history.json")
        self.recent, self.marks = [], []
        try:
            with open(self.path) as f:
                d = json.load(f)
            self.recent = [r for r in d.get("recent", []) if isinstance(r, dict) and "path" in r]
            self.marks = [r for r in d.get("marks", []) if isinstance(r, dict) and "path" in r]
        except (OSError, ValueError):
            pass

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump({"recent": self.recent, "marks": self.marks}, f, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def visit(self, book, path, title, block=0):
        """Put an article at the top of the recent list, remembering where you were."""
        self.recent = [r for r in self.recent if not (r["path"] == path and r.get("book") == book)]
        self.recent.insert(0, {"book": book, "path": path, "title": title, "block": block,
                               "t": int(time.time())})
        del self.recent[MAX_RECENT:]
        self.save()

    def place(self, book, path):
        for r in self.recent:
            if r["path"] == path and r.get("book") == book:
                return r.get("block", 0)
        return 0

    def is_marked(self, book, path):
        return any(r["path"] == path and r.get("book") == book for r in self.marks)

    def toggle_mark(self, book, path, title):
        if self.is_marked(book, path):
            self.marks = [r for r in self.marks if not (r["path"] == path and r.get("book") == book)]
            self.save()
            return False
        self.marks.insert(0, {"book": book, "path": path, "title": title, "t": int(time.time())})
        self.save()
        return True

    def remove_mark(self, book, path):
        self.marks = [r for r in self.marks if not (r["path"] == path and r.get("book") == book)]
        self.save()

    def for_book(self, items, book):
        return [r for r in items if r.get("book") == book]
