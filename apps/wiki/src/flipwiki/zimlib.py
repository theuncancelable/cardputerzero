"""Finding and reading Kiwix ZIM files (python3-libzim)."""

import glob
import re
import logging
import os

log = logging.getLogger("flipwiki.zim")
_REFRESH = re.compile(r"""http-equiv=["']refresh["'][^>]*url=['"]?([^'">]+)""", re.I)

# The app's own process never imports libzim (it holds the GIL for seconds on a big
# file): zimserver.py runs it in a helper. Shown on screen if it's missing.
try:
    import importlib.util
    HAVE_LIBZIM = importlib.util.find_spec("libzim") is not None
except (ImportError, ValueError):
    HAVE_LIBZIM = False


def data_dirs():
    dirs = []
    if os.environ.get("FLIPWIKI_DIR"):
        dirs.append(os.environ["FLIPWIKI_DIR"])
    dirs += [os.path.expanduser("~/wiki"), "/srv/wiki"]
    return dirs


def complete(path):
    """False while a .zim is still downloading: the header says where the file's
    closing checksum sits (checksumPos, at byte 72), so a whole file is at least
    that long plus the 16-byte checksum."""
    import struct
    try:
        with open(path, "rb") as f:
            head = f.read(80)
        if len(head) < 80 or head[:4] != b"ZIM\x04":
            return False
        (checksum_pos,) = struct.unpack_from("<Q", head, 72)
        return os.path.getsize(path) >= checksum_pos + 16
    except OSError:
        return False


def find_zims(dirs=None):
    """Every .zim in the data folders (and one level below), biggest first."""
    seen, out = set(), []
    for d in dirs or data_dirs():
        for pat in ("*.zim", "*/*.zim"):
            for p in glob.glob(os.path.join(d, pat)):
                rp = os.path.realpath(p)
                if rp in seen or not os.path.isfile(rp) or not complete(rp):
                    continue
                seen.add(rp)
                out.append(p)
    out.sort(key=lambda p: (-os.path.getsize(p), os.path.basename(p)))
    return out


def size_text(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%.0f %s" if n >= 10 or unit == "B" else "%.1f %s") % (n, unit)
        n /= 1024.0


class Book:
    """One open ZIM file."""

    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)
        from libzim.reader import Archive
        self.zim = Archive(path)
        try:
            self.title = self.zim.get_metadata("Title").decode("utf-8", "replace").strip()
        except Exception:
            self.title = ""
        self.title = self.title or os.path.splitext(self.name)[0]
        self.count = self.zim.article_count
        self.size = os.path.getsize(path)
        self.has_titles = self.zim.has_title_index
        self.has_fulltext = self.zim.has_fulltext_index
        self._sugg = None
        self._search = None

    # ---- lookups ----

    def entry(self, path):
        """The entry at path (following redirects), or None."""
        for p in (path, "A/" + path):
            try:
                e = self.zim.get_entry_by_path(p)
            except KeyError:
                continue
            hops = 0
            while e.is_redirect and hops < 8:
                e = e.get_redirect_entry()
                hops += 1
            return e
        return None

    def by_title(self, title):
        try:
            e = self.zim.get_entry_by_title(title)
        except KeyError:
            return None
        while e.is_redirect:
            e = e.get_redirect_entry()
        return e

    def main_path(self):
        try:
            e = self.zim.main_entry
            while e.is_redirect:
                e = e.get_redirect_entry()
            return e.path
        except Exception:
            return None

    def random(self):
        """A random article: (path, title). (libzim 3.6, Debian's, has no
        get_random_entry: pick entry ids until one is an HTML article.)"""
        import random as rnd
        for _ in range(200):
            if hasattr(self.zim, "get_random_entry"):
                e = self.zim.get_random_entry()
            else:
                e = self.zim._get_entry_by_id(rnd.randrange(self.zim.entry_count))
            if e.is_redirect:
                continue
            item = e.get_item()
            if item.mimetype.startswith("text/html") and item.size > 2048 and e.path != self.main_path():
                return e.path, e.title
        return None

    def content(self, path):
        """(title, path, html bytes as a memoryview, fragment) for an article, or None.

        Follows mwoffliner's small "meta refresh" redirect pages too (their
        target often names a section: "Knot#Components")."""
        frag = None
        for _ in range(4):
            e = self.entry(path)
            if e is None:
                return None
            item = e.get_item()
            if not item.mimetype.startswith("text/html"):
                return None
            data = memoryview(item.content)
            if len(data) < 2048:
                m = _REFRESH.search(bytes(data).decode("utf-8", "replace"))
                if m:
                    from .htmltext import link_target
                    target = link_target(m.group(1))
                    if target:
                        path, frag = target[0], target[1] or None
                        continue
            return e.title, e.path, data, frag
        return None

    # ---- searching ----

    def suggest(self, q, n=20):
        """Titles matching q, best first: [(path, title)]."""
        if not q.strip():
            return []
        if self._sugg is None:
            from libzim.suggestion import SuggestionSearcher
            self._sugg = SuggestionSearcher(self.zim)
        out = []
        for p in self._sugg.suggest(q).getResults(0, n):
            out.append((p, self._title(p)))
        return out

    def fulltext(self, q, n=20):
        """Articles whose text matches q: [(path, title)]."""
        if not self.has_fulltext or not q.strip():
            return []
        from libzim.search import Query, Searcher
        if self._search is None:
            self._search = Searcher(self.zim)
        out = []
        for p in self._search.search(Query().set_query(q)).getResults(0, n):
            out.append((p, self._title(p)))
        return out

    def exact(self, q):
        """The article whose title is q, trying Wikipedia's capitals ("eiffel tower"
        -> Eiffel_tower, Eiffel_Tower): [(path, title)], instant."""
        q = " ".join(q.split())
        out, seen = [], set()
        for v in (q[:1].upper() + q[1:], q.title(), q):
            e = self.entry(v.replace(" ", "_"))
            if e is not None and e.path not in seen:
                try:
                    if not e.get_item().mimetype.startswith("text/html"):
                        continue
                except Exception:
                    continue
                seen.add(e.path)
                out.append((e.path, e.title))
                break
        return out

    def search(self, q):
        """Home screen rows for q: [(kind, path, title)]; kind s = title, f = full text."""
        rows = [("s", p, t) for p, t in self.exact(q)]
        have = {p for _, p, _ in rows}
        rows += [("s", p, t) for p, t in self.suggest(q, 20) if p not in have]
        if len(rows) < 8 and len(q.strip()) >= 3:
            have = {p for _, p, _ in rows}
            rows += [("f", p, t) for p, t in self.fulltext(q, 15) if p not in have]
        return rows

    def _title(self, path):
        try:
            return self.zim.get_entry_by_path(path).title
        except KeyError:
            return path.replace("_", " ")


class SyncBook(Book):
    """A Book in this process that does its slow jobs at once (for previews)."""

    ready = True
    error = None
    _result = None

    def submit(self, tag, op, arg):
        from .zimserver import run_op
        self._result = (tag, run_op(self, op, arg))

    def take(self):
        r, self._result = self._result, None
        return r

    def busy(self, kind=None):
        return False

    def cancel(self):
        pass

    def close(self):
        pass
