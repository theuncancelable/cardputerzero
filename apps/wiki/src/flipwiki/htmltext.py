"""Wikipedia article HTML (as Kiwix's mwoffliner writes it) -> plain text blocks.

Fed in chunks, so a long article never has to sit in memory as one decoded
string: blocks appear while the rest is still being read.

A block is (kind, runs, extra):
  kind  "h" heading (extra = level 2-6, plus its anchor id in .anchors)
        "p" paragraph, "li" list item (extra = depth), "dim" caption / hatnote,
        "end" a note that the article was cut short
  The infobox ("key facts") comes as: "ibh" a header (extra 1 for its title row),
        "fact" a field (runs = its value, extra = (label, is a sub-field)),
        "ibv" a line with no label (extra "m": dim), "ibend" its end.
        The first infobox is moved below the lead's first paragraph (as
        Wikipedia's app does) and gets a "Key facts" entry in .headings.
  runs  [(text, style, link)]: style "n" normal, "b" bold, "l" link, "m" dim;
        link is an index into .links, or -1
"""

import codecs
import re
from html.parser import HTMLParser
from urllib.parse import unquote

VOID = {"br", "img", "hr", "meta", "link", "input", "wbr", "source", "col", "area", "base", "track"}
SKIP_TAGS = {"script", "style", "head", "noscript", "svg", "math", "figure", "audio", "video",
             "h1", "button", "nav", "footer"}
SKIP_CLASSES = {
    "reference", "mw-ref", "mw-editsection", "navbox", "navbox-styles", "reflist", "references",
    "mw-references-wrap", "noprint", "metadata", "ambox", "sistersitebox", "side-box", "thumb",
    "gallery", "mw-empty-elt", "shortdescription", "zim-footer", "mw-cite-backlink", "toc",
    "vertical-navbox", "sidebar", "portal", "catlinks", "printfooter", "mw-jump-link",
    "infobox-image", "mwe-math-element", "mbox-small", "navigation-not-searchable", "authority-control",
    "mw-kartographer-maplink", "plainlinks-print", "geo-inline-hidden", "box-Multiple_issues",
    "mw-indicators", "hide-when-compact", "cs1-hidden-error", "sr-only",
    "geo-nondefault", "geo-multi-punct", "switcher-container", "infobox-caption",
}
DIM_CLASSES = {"hatnote", "dablink", "rellink"}
BLOCK = {"p", "div", "li", "ul", "ol", "dl", "dt", "dd", "blockquote", "h2", "h3", "h4", "h5",
         "h6", "tr", "table", "caption", "section", "figcaption", "pre", "center", "details"}
# Whole sections that are only references and such (dropped, and left out of the contents).
SKIP_SECTIONS = {"references", "notes", "citations", "sources", "bibliography", "further reading",
                 "external links", "footnotes", "notes and references", "references and notes",
                 "works cited", "general and cited references", "general and cited sources", "cited sources", "explanatory notes"}
MAX_CHARS = 400_000          # longer articles are cut short (memory)
MAX_TABLE_ROWS = 24
_WS = re.compile(r"\s+")
_ZW = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"))
SUP = str.maketrans("0123456789+-−=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁿ")
SUB = str.maketrans("0123456789+-−=()", "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎")
SEP = ("\x1f", "sep", -1)        # a break inside an infobox cell (joined with " · ")
IB_HEAD = {"infobox-above", "infobox-header", "infobox-title"}
LABEL_JUNK = {"see list", "show", "hide", "list"}


def tidy(runs, label=False, junk=False):
    """Collapse whitespace across runs, trim, merge alike neighbours, and turn
    SEP breaks into " · " (a space before "(...)", nothing before ",")."""
    out = []
    prev_space = True
    sep = False
    for text, style, link in runs:
        if style == "sep":
            sep = bool(out)
            continue
        t = _WS.sub(" ", text.translate(_ZW))
        if junk and t.strip().lower() in LABEL_JUNK:
            continue                     # "See list" of a collapsed list (shown open here)
        if prev_space or sep:
            t = t.lstrip(" ")
        if not t:
            continue
        if sep:
            sep = False
            if out:
                last = out[-1][0].rstrip(" ")
                out[-1] = (last, out[-1][1], out[-1][2])
                if t[0] in ",;:.)" or last.endswith(("(", "/", "–", "-")):
                    pass
                elif t[0] == "(" or (label and t[0].islower()):
                    out.append((" ", "n", -1))
                else:
                    out.append((" · ", "m", -1))
        prev_space = t.endswith(" ")
        if out and out[-1][1] == style and out[-1][2] == link:
            out[-1] = (out[-1][0] + t, style, link)
        else:
            out.append((t, style, link))
    while out and not out[-1][0].strip():
        out.pop()
    while out and out[-1][1] == "m" and out[-1][0].strip() == "·":
        out.pop()
    if out:
        out[-1] = (out[-1][0].rstrip(), out[-1][1], out[-1][2])
    return out


def link_target(href):
    """An href inside the ZIM -> (path, fragment), or None for links that leave it."""
    if not href or href.startswith(("#", "http:", "https:", "//", "mailto:", "javascript:", "geo:")):
        return None
    href = unquote(href)
    path, _, frag = href.partition("#")
    while path.startswith("./"):
        path = path[2:]
    while path.startswith("../"):
        path = path[3:]
    if not path:
        return None
    return path, frag


class ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self.links = []            # [(path, fragment)]
        self.headings = []         # [(level, text, block index, anchor)]
        self.chars = 0
        self.done = False
        self.truncated = False
        self._skip = 0             # depth inside something we don't show
        self._skip_tag = None
        self._stack = []           # open tags: (tag, flags)
        self._runs = []
        self._style = []           # "b" / "l" / "m" pushed by open tags
        self._link = -1
        self._lists = []           # ["ul" / "ol", counter]
        self._head = None          # (level, anchor) while inside a heading
        self._drop_level = 0       # dropping a references-type section of this level
        self._tables = []          # [kind, rows]: kind "info", "infonest" or "data"
        self._cell = 0             # cells so far in this table row
        self._row = None           # infobox: [(tag, classes, runs)] of the row being read
        self._ctag = None          # infobox: the open cell (tag, classes)
        self._ib = None            # infobox: its blocks, while it's being read
        self._held = None          # the first infobox, waiting for the lead's first paragraph
        self._ib_seen = False
        self._seen_p = False
        self._supsub = []          # open <sup>/<sub>
        self._dec = codecs.getincrementaldecoder("utf-8")("replace")

    # ---- feeding ----

    def feed_bytes(self, data, final=False):
        if self.done:
            return
        text = self._dec.decode(bytes(data), final)
        if text:
            self.feed(text)
        if final:
            self.close()
            self._flush()
            self._release()
            self.done = True

    # ---- helpers ----

    def _cur_style(self):
        return self._style[-1] if self._style else "n"

    def _flush(self, kind=None, extra=0):
        if self._row is not None and kind != "h":
            return                   # inside an infobox row: runs collect until the row ends
        runs = self._runs
        self._runs = []
        if not runs:
            return
        out = tidy(runs)
        if not out:
            return
        if kind is None:
            kind, extra = self._block_kind()
        if kind == "h":
            level, anchor = extra
            text = "".join(t for t, _, _ in out).strip()
            if level <= 2 and self._drop_level:
                self._drop_level = 0
            if text.lower() in SKIP_SECTIONS:
                self._drop_level = level
                return
            if self._drop_level and level > self._drop_level:
                return
            self._release()
            self.headings.append((level, text, len(self.blocks), anchor))
            self.blocks.append(("h", [(text, "b", -1)], level))
            return
        if self._drop_level:
            return
        self.blocks.append((kind, out, extra))
        if kind == "p":
            self._seen_p = True
            self._release()
        self.chars += sum(len(t) for t, _, _ in out)
        if self.chars > MAX_CHARS and not self.truncated:
            self.truncated = True
            self.blocks.append(("end", [("The rest of this article is too long to show here.", "m", -1)], 0))
            self.done = True

    # ---- the infobox ----

    def _in_row(self):
        return self._row is not None

    def _end_cell(self):
        if self._ctag is not None:
            tag, classes = self._ctag
            self._row.append((tag, classes, self._runs))
            self._runs = []
            self._ctag = None

    def _end_row(self):
        if self._row is None:
            return
        self._end_cell()
        cells, self._row = self._row, None
        self._runs = []
        if self._ib is None or self._drop_level:
            return
        cells = [(t, c, tidy(r, label=(i == 0 and len(cells) > 1), junk=True))
                 for i, (t, c, r) in enumerate(cells)]
        cells = [(t, c, r) for t, c, r in cells
                 if r and "".join(x for x, _, _ in r).strip().lower() not in LABEL_JUNK]
        if not cells:
            return
        if len(cells) == 1:
            tag, classes, runs = cells[0]
            text = "".join(t for t, _, _ in runs).strip()
            if tag == "th" or classes & IB_HEAD:
                self._ib.append(("ibh", [(text, "h", -1)], 1 if "infobox-above" in classes or not self._ib else 0))
            else:
                dim = "infobox-subheader" in classes or all(st == "m" for _, st, _ in runs)
                self._ib.append(("ibv", runs, "m" if dim else ""))
            return
        label = "".join(t for t, _, _ in cells[0][2]).strip().rstrip(":").strip()
        sub = label.startswith("•")
        label = label.lstrip("• ").strip()
        value = []
        for _, _, runs in cells[1:]:
            if value:
                value.append(SEP)
            value += runs
        value = tidy(value)
        if value:
            self._ib.append(("fact", value, (label, sub)))
            self.chars += len(label) + sum(len(t) for t, _, _ in value)

    def _end_infobox(self):
        self._end_row()
        ib, self._ib = self._ib, None
        # Headers with nothing under them (their rows were pictures), and a title
        # that only repeats the article's.
        page = "".join(t for t, _, _ in self.blocks[0][1]).strip().lower() if self.blocks else ""
        keep = []
        for i, b in enumerate(ib):
            if b[0] == "ibh":
                nxt = ib[i + 1][0] if i + 1 < len(ib) else None
                text = b[1][0][0].strip().lower()
                if b[2] == 1 and text == page:
                    continue
                if b[2] != 1 and nxt in (None, "ibh"):
                    continue
            keep.append(b)
        ib = keep
        if not ib:
            return
        ib.append(("ibend", [], 0))
        if not self._ib_seen and not self._seen_p:
            self._held = ib              # shown after the lead's first paragraph
        else:
            self._put_infobox(ib)
        self._ib_seen = True

    def _put_infobox(self, ib):
        if not self._ib_seen:            # the first one, met after the lead began
            self.headings.append((2, "Key facts", len(self.blocks), "key-facts"))
        self.blocks += ib

    def _release(self):
        if self._held:
            held, self._held = self._held, None
            self._put_infobox_held(held)

    def _put_infobox_held(self, ib):
        self.headings.append((2, "Key facts", len(self.blocks), "key-facts"))
        self.blocks += ib

    def _block_kind(self):
        for tag, flags in reversed(self._stack):
            if "dim" in flags:
                return "dim", 0
            if tag == "li":
                return "li", max(1, len(self._lists))
            if tag == "dd":
                return "li", max(1, len(self._lists) + 1)
            if tag == "blockquote":
                return "li", 1
        return "p", 0

    def _add(self, text, style=None):
        if self._skip or self.done:
            return
        self._runs.append((text, style or self._cur_style(), self._link if style != "m" else -1))

    # ---- HTMLParser callbacks ----

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        if self._skip:
            if tag == self._skip_tag:
                self._skip += 1
            return
        a = dict(attrs)
        classes = set((a.get("class") or "").split())
        style = (a.get("style") or "").replace(" ", "").lower()
        hidden = "display:none" in style
        if tag in SKIP_TAGS or classes & SKIP_CLASSES or hidden or a.get("role") == "navigation":
            if tag not in VOID:
                self._skip, self._skip_tag = 1, tag
            return
        top = self._tables[-1][0] if self._tables else None
        in_ib = top in ("info", "infonest")
        if tag in VOID:
            if tag == "br":
                if self._row is not None:
                    self._runs.append(SEP)
                else:
                    self._flush()
            return
        flags = set()
        if tag in BLOCK:
            if self._row is not None:
                if not (top == "info" and tag in ("tr", "td", "th")) and "display:inline" not in style:
                    self._runs.append(SEP)
            else:
                self._flush()
            if classes & DIM_CLASSES:
                flags.add("dim")
        if tag in ("ul", "ol"):
            self._lists.append([tag, 0])
        elif tag == "li" and self._lists:
            lst = self._lists[-1]
            lst[1] += 1
            if not in_ib:
                self._add("• " if lst[0] == "ul" else "%d. " % lst[1], "m")
        elif tag in ("h2", "h3", "h4", "h5", "h6"):
            self._head = (int(tag[1]), a.get("id") or "")
        elif tag in ("b", "strong", "th", "dt"):
            info_th = tag == "th" and in_ib
            self._style.append("m" if info_th else "b" if self._cur_style() != "l" else "l")
            flags.add("style")
        elif tag == "a":
            target = link_target(a.get("href"))
            external = "external" in classes or "extiw" in classes
            if target and not external:
                self._link = len(self.links)
                self.links.append(target)
                self._style.append("l")
                flags.add("style")
                flags.add("link")
        elif tag in ("sup", "sub"):
            self._supsub.append(tag)
            flags.add("supsub")
        elif tag == "table":
            kind = "info" if "infobox" in classes or "vcard" in classes else "data"
            if in_ib:
                kind = "infonest"      # tables inside an infobox are part of it
            elif kind == "info":
                self._ib = []
            self._tables.append([kind, 0])
        elif tag == "tr" and top == "info":
            self._end_row()
            self._row = []
        elif tag == "tr" and top == "infonest":
            pass
        elif tag == "tr" and self._tables:
            self._tables[-1][1] += 1
            self._cell = 0
            if self._tables[-1][0] == "data" and self._tables[-1][1] > MAX_TABLE_ROWS:
                self._skip, self._skip_tag = 1, "tr"
                return
        if tag in ("td", "th") and top == "info":
            if self._row is None:
                self._row = []
            self._end_cell()
            self._ctag = (tag, classes)
        elif tag in ("td", "th") and top == "infonest":
            pass
        elif tag in ("td", "th") and self._tables:
            if self._cell:
                info = self._tables[-1][0] == "info"
                self._add(": " if info and self._cell == 1 else " · ", "m")
            self._cell += 1
        self._stack.append((tag, flags))

    def handle_endtag(self, tag):
        if self.done:
            return
        if self._skip:
            if tag == self._skip_tag:
                self._skip -= 1
            return
        if tag in VOID:
            return
        # Close up to the matching tag (tolerates sloppy markup).
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                break
        else:
            return
        while len(self._stack) > i:
            t, flags = self._stack.pop()
            self._close(t, flags)

    def _close(self, tag, flags):
        if tag in ("h2", "h3", "h4", "h5", "h6") and self._head:
            head, self._head = self._head, None
            self._flush("h", head)
        elif tag == "table" and self._tables and self._tables[-1][0] == "info":
            self._end_infobox()
        elif self._row is not None and tag in BLOCK:
            top = self._tables[-1][0] if self._tables else None
            if top == "info" and tag in ("td", "th"):
                self._end_cell()
            elif top == "info" and tag == "tr":
                self._end_row()
            else:
                self._runs.append(SEP)
        elif tag in BLOCK:
            self._flush()
        if "supsub" in flags and self._supsub:
            self._supsub.pop()
        if "style" in flags and self._style:
            self._style.pop()
        if "link" in flags:
            self._link = -1
        if tag in ("ul", "ol") and self._lists:
            self._lists.pop()
        elif tag == "table" and self._tables:
            self._tables.pop()

    def handle_data(self, data):
        if self._skip or self.done:
            return
        if self._supsub:
            if data.strip().startswith("["):
                return                   # a note marker without the reference class
            table = SUP if self._supsub[-1] == "sup" else SUB
            raw = data.strip()
            if raw and all(ord(ch) in table for ch in raw):
                data = data.translate(table)
        if self._head:
            self._runs.append((data, "b", -1))
        else:
            self._add(data)


def parse_all(data, chunk=32768):
    """Parse a whole article at once (tests, quick answers)."""
    p = ArticleParser()
    mv = memoryview(data)
    for i in range(0, len(mv), chunk):
        p.feed_bytes(mv[i:i + chunk])
        if p.done:
            break
    p.feed_bytes(b"", final=True)
    return p
