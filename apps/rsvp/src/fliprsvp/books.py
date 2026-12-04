"""Books -> a flat list of words, each with the pause that follows it.

Formats: .txt (Project Gutenberg headers stripped), .md, .html/.htm and
.epub (a zip of XHTML, read with the standard library). Every format goes
through Builder: paragraphs of plain text plus chapter marks.

A parsed book is cached in ~/.cache/fliprsvp/ so a big epub only costs its
parse once.
"""

import hashlib
import html
import json
import os
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree

EXTS = (".txt", ".epub", ".md", ".markdown", ".html", ".htm", ".xhtml")
CACHE_VERSION = 4

# Pause after a word.
NONE, COMMA, SENTENCE, PARAGRAPH = 0, 1, 2, 3
JOIN = 4             # flag: a piece of a long word that goes on in the next token

LONG = 14            # longer words are split into pieces with a hyphen
PIECE = 9
_ABBREV = {"mr", "mrs", "ms", "dr", "st", "vs", "etc", "jr", "sr", "prof", "mt", "no", "e.g", "i.e"}
_CLOSERS = "\"'”’)]»"
_OPENERS = "\"'“‘([«"


class Book:
    """words[i] is shown alone; marks[i] is the pause after it; chapters are
    (title, first word index)."""

    def __init__(self, title, words, marks, chapters):
        self.title = title
        self.words = words
        self.marks = marks
        self.chapters = chapters or [("START", 0)]

    def __len__(self):
        return len(self.words)

    def sentence_start(self, i):
        """First word of the sentence word i is in."""
        i = max(0, min(i, len(self.words) - 1))
        while i > 0 and self.pause(i - 1) < SENTENCE:
            i -= 1
        return i

    def pause(self, i):
        return self.marks[i] & 3

    def joined(self, i):
        return bool(self.marks[i] & JOIN)

    def paragraph_start(self, i):
        i = max(0, min(i, len(self.words) - 1))
        while i > 0 and self.pause(i - 1) < PARAGRAPH:
            i -= 1
        return i

    def next_sentence(self, i):
        n = len(self.words)
        while i < n - 1 and self.pause(i) < SENTENCE:
            i += 1
        return min(i + 1, n - 1)

    def chapter_at(self, i):
        k = 0
        for j, (_, start) in enumerate(self.chapters):
            if start <= i:
                k = j
        return k


class Builder:
    def __init__(self):
        self.words, self.marks, self.chapters = [], bytearray(), []

    def chapter(self, title):
        title = " ".join(title.split())[:80]
        if not title:
            return
        if self.chapters and self.chapters[-1][1] == len(self.words):
            self.chapters[-1] = (title, len(self.words))       # two marks, no text between
        else:
            self.chapters.append((title, len(self.words)))

    def para(self, text):
        toks = tokens(text)
        if not toks:
            return
        for w in toks:
            for piece, join in split_long(w):
                self.words.append(piece)
                self.marks.append(JOIN if join else pause_after(piece))
        self.marks[-1] = (self.marks[-1] & JOIN) | PARAGRAPH

    def book(self, title):
        chapters = self.chapters
        if chapters and chapters[0][1] > 0:
            chapters = [("START", 0)] + chapters
        return Book(title, self.words, bytes(self.marks), chapters)


def tokens(text):
    text = text.replace("­", "")                   # soft hyphens
    text = re.sub(r"\s*([—–]|--)\s*", r"\1 ", text)   # dashes end the word before
    return text.split()


def split_long(w):
    """[(piece, joins the next)]: a long word in pieces, at its hyphens first."""
    if len(w) <= LONG:
        return [(w, False)]
    parts = [p + "-" for p in w.split("-")[:-1]] + [w.split("-")[-1]]
    out = []
    for p in parts:
        if not p:
            continue
        if len(p) > LONG:
            n = -(-len(p) // PIECE)                       # pieces of about equal length
            k = -(-len(p) // n)
            while len(p) > k:
                out.append((p[:k] + "-", True))
                p = p[k:]
        out.append((p, False))
    return out


def pause_after(w):
    core = w.rstrip(_CLOSERS)
    if not core:
        return NONE
    last = core[-1]
    if last in ".!?…":
        if last == "." and core.lstrip(_OPENERS).rstrip(".").lower() in _ABBREV:
            return NONE
        if last == "." and len(core) == 2 and core[0].isupper():    # an initial: "J."
            return NONE
        return SENTENCE
    if last in ",;:—–" or core.endswith("--"):
        return COMMA
    return NONE


# ---- plain text ---------------------------------------------------------------

_CHAPTER = re.compile(r"^(chapter|book|part|act|scene|prologue|epilogue|preface|introduction)\b[\w .:'-]{0,60}$",
                      re.I)
_ROMAN = re.compile(r"^[IVXLC]+\.?$")


def read_text(path):
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1", "replace")


def strip_gutenberg(text):
    m = re.search(r"^\*\*\* ?START OF (THE|THIS) PROJECT GUTENBERG.*$", text, re.M | re.I)
    if m:
        text = text[m.end():]
    m = re.search(r"^\*\*\* ?END OF (THE|THIS) PROJECT GUTENBERG.*$", text, re.M | re.I)
    if m:
        text = text[:m.start()]
    return text


def parse_txt(text, b):
    text = strip_gutenberg(text.replace("\r\n", "\n").replace("\r", "\n"))
    blocks = re.split(r"\n\s*\n", text)
    if len(blocks) < 3 and text.count("\n") > 20:         # no blank lines: one line, one paragraph
        blocks = text.split("\n")
    for blk in blocks:
        s = " ".join(blk.split())
        if not s:
            continue
        if len(s) < 70 and (_CHAPTER.match(s) or _ROMAN.match(s)):
            b.chapter(s)
        b.para(s)


def parse_md(text, b):
    text = text.replace("\r\n", "\n")
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    para = []

    def flush():
        if para:
            b.para(" ".join(para))
            para.clear()

    for line in text.split("\n"):
        s = line.strip()
        m = re.match(r"^(#{1,6})\s+(.*?)\s*#*$", s)
        if m:
            flush()
            title = _md_inline(m.group(2))
            if len(m.group(1)) <= 2:
                b.chapter(title)
            b.para(title)
        elif not s or re.match(r"^([-*_]\s*){3,}$", s):
            flush()
        else:
            s = re.sub(r"^([-*+]|\d+\.)\s+", "", s)
            s = s.lstrip("> ")
            if re.match(r"^\s*([-*+]|\d+\.)\s+", line):
                flush()
            para.append(_md_inline(s))
    flush()


def _md_inline(s):
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"(\*\*|__|\*|_|`)", "", s)
    return s


# ---- HTML / XHTML --------------------------------------------------------------

_BLOCK = {"p", "div", "br", "li", "blockquote", "tr", "dd", "dt", "section", "article",
          "h1", "h2", "h3", "h4", "h5", "h6", "pre", "hr", "table", "ul", "ol", "figure",
          "header", "footer", "aside"}
_SKIP = {"script", "style", "head", "title", "svg", "math", "nav", "rt", "rp"}


class _Html(HTMLParser):
    def __init__(self, b, chapter_level=2):
        super().__init__(convert_charrefs=True)
        self.b, self.level = b, chapter_level
        self.buf, self.skip, self.head, self.heading = [], 0, None, []
        self.title = None
        self._in_title = False
        self.first_heading = None

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag in _SKIP:
            self.skip += 1
        elif tag in _BLOCK:
            self.flush()
            if tag[0] == "h" and tag[1:].isdigit():
                self.head = int(tag[1])
                self.heading = []

    def handle_startendtag(self, tag, attrs):
        if tag in _BLOCK:
            self.flush()

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK:
            if self.head is not None and tag == "h%d" % self.head:
                text = " ".join(" ".join(self.heading).split())
                if text:
                    if self.first_heading is None:
                        self.first_heading = text
                    if self.head <= self.level:
                        self.b.chapter(text)
                self.head = None
            self.flush()

    def handle_data(self, data):
        if self._in_title:
            self.title = (self.title or "") + data
        if self.skip:
            return
        self.buf.append(data)
        if self.head is not None:
            self.heading.append(data)

    def flush(self):
        s = " ".join("".join(self.buf).split())
        self.buf = []
        if s:
            self.b.para(s)

    def close(self):
        super().close()
        self.flush()


def parse_html(text, b, chapter_level=2):
    p = _Html(b, chapter_level)
    p.feed(text)
    p.close()
    return p


# ---- EPUB -------------------------------------------------------------------------

def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _epub_opf(z):
    c = ElementTree.fromstring(z.read("META-INF/container.xml"))
    for el in c.iter():
        if _local(el.tag) == "rootfile":
            return el.get("full-path")
    raise ValueError("no rootfile")


def epub_meta(path):
    """(title, author) from an epub's package file, cheaply."""
    with zipfile.ZipFile(path) as z:
        opf = ElementTree.fromstring(z.read(_epub_opf(z)))
    title = author = None
    for el in opf.iter():
        n = _local(el.tag)
        if n == "title" and not title and el.text:
            title = " ".join(el.text.split())
        elif n == "creator" and not author and el.text:
            author = " ".join(el.text.split())
    return title, author


def parse_epub(path, b):
    with zipfile.ZipFile(path) as z:
        opf_path = _epub_opf(z)
        base = posixpath.dirname(opf_path)
        opf = ElementTree.fromstring(z.read(opf_path))
        manifest, spine, toc_id, nav_href, title = {}, [], None, None, None
        for el in opf.iter():
            n = _local(el.tag)
            if n == "item":
                href = posixpath.normpath(posixpath.join(base, unquote(el.get("href", ""))))
                manifest[el.get("id")] = (href, el.get("media-type", ""))
                if "nav" in (el.get("properties") or "").split():
                    nav_href = href
            elif n == "itemref" and el.get("linear", "yes") != "no":
                spine.append(el.get("idref"))
            elif n == "spine":
                toc_id = el.get("toc")
            elif n == "title" and not title and el.text:
                title = " ".join(el.text.split())
        # Table of contents: file -> its first entry's title.
        toc = {}
        try:
            if toc_id and toc_id in manifest:
                toc = _ncx_toc(z, manifest[toc_id][0])
            elif nav_href:
                toc = _nav_toc(z, nav_href)
        except (KeyError, ElementTree.ParseError, ValueError):
            toc = {}
        for idref in spine:
            if idref not in manifest:
                continue
            href, mt = manifest[idref]
            if "html" not in mt and not href.endswith(("html", "htm")):
                continue
            try:
                text = z.read(href).decode("utf-8", "replace")
            except KeyError:
                continue
            start = len(b.words)
            nch = len(b.chapters)
            if href in toc:
                b.chapter(toc[href])
            p = parse_html(text, b, chapter_level=0 if href in toc or toc else 2)
            if len(b.words) == start:              # an empty page (cover image): no chapter
                del b.chapters[nch:]
            elif not toc and len(b.chapters) == nch and p.first_heading:
                b.chapters.append((p.first_heading[:80], start))
    return title


def _ncx_toc(z, href):
    root = ElementTree.fromstring(z.read(href))
    base = posixpath.dirname(href)
    out = {}
    for np_ in root.iter():
        if _local(np_.tag) != "navPoint":
            continue
        label, src = None, None
        for el in np_:
            if _local(el.tag) == "navLabel":
                label = "".join(el.itertext())
            elif _local(el.tag) == "content":
                src = el.get("src")
        if label and src:
            f = posixpath.normpath(posixpath.join(base, unquote(src.split("#")[0])))
            out.setdefault(f, " ".join(label.split()))
    return out


def _nav_toc(z, href):
    text = z.read(href).decode("utf-8", "replace")
    base = posixpath.dirname(href)
    out = {}
    for m in re.finditer(r'<a[^>]+href="([^"#]+)[^"]*"[^>]*>(.*?)</a>', text, re.S):
        f = posixpath.normpath(posixpath.join(base, unquote(m.group(1))))
        label = html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))
        out.setdefault(f, " ".join(label.split()))
    return out


# ---- loading, with a cache -----------------------------------------------------------

def default_title(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    return " ".join(stem.replace("_", " ").replace("-", " ").split()) or stem


def quick_title(path):
    """A book's title for the library without parsing it all."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".epub":
            t, _ = epub_meta(path)
            return t or default_title(path)
        with open(path, "rb") as f:
            head = f.read(4096).decode("utf-8", "replace")
        if ext == ".txt":
            m = re.search(r"^Title:\s*(.+)$", head, re.M)
            if m:
                return m.group(1).strip()
        elif ext in (".md", ".markdown"):
            m = re.search(r"^#\s+(.+)$", head, re.M)
            if m:
                return _md_inline(m.group(1)).strip()
        else:
            m = re.search(r"<title[^>]*>(.*?)</title>", head, re.S | re.I)
            if m and m.group(1).strip():
                return html.unescape(" ".join(m.group(1).split()))
    except (OSError, zipfile.BadZipFile, ValueError, KeyError, ElementTree.ParseError):
        pass
    return default_title(path)


def parse(path):
    ext = os.path.splitext(path)[1].lower()
    b = Builder()
    title = None
    if ext == ".epub":
        title = parse_epub(path, b)
    elif ext in (".md", ".markdown"):
        parse_md(read_text(path), b)
    elif ext in (".html", ".htm", ".xhtml"):
        p = parse_html(read_text(path), b)
        title = p.title and " ".join(p.title.split())
    else:
        parse_txt(read_text(path), b)
    if not b.words:
        raise ValueError("no text in this file")
    return b.book(title or quick_title(path))


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "fliprsvp")


def load(path, cache=True):
    st = os.stat(path)
    key = hashlib.sha1(("%d|%s|%d|%d" % (CACHE_VERSION, os.path.abspath(path), st.st_size,
                                          int(st.st_mtime))).encode()).hexdigest()[:16]
    cpath = os.path.join(cache_dir(), key + ".json")
    if cache:
        try:
            with open(cpath, encoding="utf-8") as f:
                d = json.load(f)
            return Book(d["title"], d["words"].split("\n"), bytes(d["marks"], "ascii"),
                        [tuple(c) for c in d["chapters"]])
        except (OSError, ValueError, KeyError):
            pass
    book = parse(path)
    if cache:
        try:
            os.makedirs(cache_dir(), exist_ok=True)
            # One cache file per book; drop the oldest beyond 20.
            old = sorted((os.path.join(cache_dir(), n) for n in os.listdir(cache_dir())),
                         key=os.path.getmtime)
            for p in old[:-19]:
                os.remove(p)
            tmp = cpath + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"title": book.title, "words": "\n".join(book.words),
                           "marks": book.marks.decode("ascii"),
                           "chapters": book.chapters}, f)
            os.replace(tmp, cpath)
        except OSError:
            pass
    return book
