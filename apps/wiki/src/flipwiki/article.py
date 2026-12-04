"""One open article: parsed in a background thread, laid out on demand.

Long articles never exist as one big string: the HTML is fed to the parser in
32 KB slices straight from libzim's buffer, and lines are only wrapped down
to a little past what's on screen. Text size changes just re-wrap.
"""

import logging
import threading

from .htmltext import ArticleParser
from .textview import Fonts, render_line, wrap_block

log = logging.getLogger("flipwiki.article")
CHUNK = 32768
LINE_CACHE = 48


class Article:
    def __init__(self, title, path, data, size, width, wake=None, sync=False):
        self.title, self.path = title, path
        self.width = width
        self.parser = ArticleParser()
        self.parser.blocks.append(("h", [(title, "b", -1)], 1))   # the article's own title
        self.total_bytes = len(data)
        self.read_bytes = 0
        self.wake = wake
        self.cancelled = False
        self.error = None
        self.set_size(size)
        if sync:
            self._parse(data)
        else:
            self.thread = threading.Thread(target=self._parse, args=(data,), daemon=True)
            self.thread.start()

    # ---- parsing (background) ----

    def _parse(self, data):
        p = self.parser
        try:
            n = len(data)
            for i in range(0, n, CHUNK):
                if self.cancelled or p.done:
                    break
                p.feed_bytes(data[i:i + CHUNK])
                self.read_bytes = min(n, i + CHUNK)
            if not p.done:
                p.feed_bytes(b"", final=True)
        except Exception as ex:          # a page we can't read still shows what we got
            log.exception("parse %s", self.path)
            self.error = str(ex)
            p.done = True
        self.read_bytes = self.total_bytes
        del data
        if self.wake:
            self.wake.set()

    @property
    def done(self):
        return self.parser.done

    def close(self):
        self.cancelled = True

    # ---- layout ----

    def set_size(self, size):
        self.fonts = Fonts(size)
        self.lines = []
        self.next_block = 0
        self.height = 0
        self._cache = {}

    def layout_to(self, y):
        """Wrap blocks until the text reaches y px (or runs out)."""
        blocks = self.parser.blocks
        while self.height < y and self.next_block < len(blocks):
            bi = self.next_block
            lines, self.height = wrap_block(blocks[bi], bi, self.fonts, self.width, self.height)
            self.lines += lines
            self.next_block += 1

    def complete(self):
        """Everything parsed and laid out."""
        return self.done and self.next_block >= len(self.parser.blocks)

    def estimated_height(self):
        if self.complete():
            return self.height
        frac = self.read_bytes / max(1, self.total_bytes)
        laid = self.next_block / max(1, len(self.parser.blocks))
        frac = max(0.01, frac * laid)
        return max(self.height, int(self.height / frac))

    def block_y(self, bi):
        """Top of block bi, laying out as far as needed (None if it doesn't exist yet)."""
        while True:
            for ln in self._lines_from_block(bi):
                return ln.y - (self.fonts.lh // 2 if ln.kind == "h" and bi else 0)
            if self.next_block >= len(self.parser.blocks):
                return None
            self.layout_to(self.height + 2000)

    def _lines_from_block(self, bi):
        lo, hi = 0, len(self.lines)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.lines[mid].block < bi:
                lo = mid + 1
            else:
                hi = mid
        if lo < len(self.lines):
            yield self.lines[lo]

    def line_at(self, y):
        """Index of the first line whose bottom is below y."""
        lo, hi = 0, len(self.lines)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.lines[mid].y + self.lines[mid].h <= y:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def top_block(self, y):
        i = self.line_at(y)
        return self.lines[i].block if i < len(self.lines) else max(0, self.next_block - 1)

    def visible_lines(self, y0, h):
        self.layout_to(y0 + h * 2)
        i = self.line_at(y0)
        out = []
        while i < len(self.lines) and self.lines[i].y < y0 + h:
            out.append((i, self.lines[i]))
            i += 1
        return out

    def line_image(self, i, sel_link=-1):
        ln = self.lines[i]
        sel = sel_link if any(r[3] == sel_link for r in ln.runs) else -1
        key = (i, sel)
        img = self._cache.get(key)
        if img is None:
            if len(self._cache) >= LINE_CACHE:
                self._cache.pop(next(iter(self._cache)))
            img = self._cache[key] = render_line(ln, self.fonts, self.width, sel)
        return img

    # ---- links and sections ----

    def links_from(self, y):
        """Links in reading order, de-duplicated by target, and the index of the
        first one at or below y: ([(link index, path, frag, text)], start)."""
        p = self.parser
        text = {}
        for kind, runs, _ in p.blocks:
            for t, st, link in runs:
                if link >= 0:
                    text[link] = text.get(link, "") + t
        first_link = None
        i = self.line_at(y)
        while i < len(self.lines) and first_link is None:
            for r in self.lines[i].runs:
                if r[3] >= 0:
                    first_link = r[3]
                    break
            i += 1
        out, seen, start = [], set(), None
        for li, (path, frag) in enumerate(p.links):
            if path in seen or li not in text:
                continue
            seen.add(path)
            if start is None and first_link is not None and li >= first_link:
                start = len(out)
            out.append((li, path, frag, text[li].strip() or path.replace("_", " ")))
        return out, start or 0

    def headings(self):
        return list(self.parser.headings)

    def anchor_block(self, frag):
        for level, text, bi, anchor in self.parser.headings:
            if anchor == frag or text.replace(" ", "_") == frag:
                return bi
        return None

    def plain_text(self, max_blocks=60):
        """The first blocks as plain text (for quick answers)."""
        out = []
        for kind, runs, _ in self.parser.blocks[1:max_blocks]:
            out.append((kind, "".join(t for t, _, _ in runs)))
        return out
