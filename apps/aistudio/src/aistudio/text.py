"""Text at the panel's native resolution: DejaVu, 1-bit (crisp, like Wiki and
Terminal), markdown stripped to plain text, word wrapping."""

import os
import re

from PIL import ImageFont

FONT_DIRS = (os.environ.get("AISTUDIO_FONTS", ""), "/usr/share/fonts/truetype/dejavu")
LH = 15              # line height of body text, panel px


def _font(name, size):
    for d in FONT_DIRS:
        p = os.path.join(d, name) if d else ""
        if p and os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


SANS = _font("DejaVuSans.ttf", 12)          # message text (Wiki's article size)
SMALL = _font("DejaVuSans.ttf", 11)         # errors, hints
MONO = _font("DejaVuSansMono.ttf", 10)      # paths and commands

# ---- markdown -> plain text -----------------------------------------------------
# The system prompt asks for plain text; this cleans up what slips through.

_FENCE = re.compile(r"^[ \t]*```.*(\n|$)", re.M)
_HEAD = re.compile(r"^[ \t]{0,3}#{1,6}\s+", re.M)
_RULE = re.compile(r"^[ \t]*([-*_])([ \t]*\1){2,}[ \t]*(\n|$)", re.M)
_TABLE_RULE = re.compile(r"^[ \t]*\|?[ \t]*:?-{2,}:?[ \t]*(\|[ \t]*:?-{2,}:?[ \t]*)*\|?[ \t]*(\n|$)", re.M)
_BULLET = re.compile(r"^([ \t]*)[-*+]\s+", re.M)
_QUOTE = re.compile(r"^[ \t]*>\s?", re.M)
_LINK = re.compile(r"!?\[([^\]]*)\]\(([^)\s]*)\)")
_EMPH = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])")
_UNDER = re.compile(r"(?<![\w_])_(?!\s)([^_\n]+?)(?<!\s)_(?![\w_])")


def plain(s):
    s = _FENCE.sub("", s)
    s = _TABLE_RULE.sub("", s)
    s = _RULE.sub("", s)
    s = _HEAD.sub("", s)
    s = _QUOTE.sub("", s)
    s = _BULLET.sub(lambda m: m.group(1) + "• ", s)
    s = _LINK.sub(lambda m: m.group(1) or m.group(2), s)
    s = s.replace("**", "").replace("__", "").replace("`", "")
    s = _EMPH.sub(r"\1", s)
    s = _UNDER.sub(r"\1", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip("\n")


# ---- wrapping -----------------------------------------------------------------

_TOKEN = re.compile(r"\S+\s*|\s+")


def spans(text, font, width):
    """Wrap text to width px: [(start, end)] into text, one per line. Words break
    at spaces; a word wider than a line breaks between letters."""
    out = []
    pos = 0
    for para in text.split("\n"):
        start = end = 0                      # the line being filled: para[start:end]
        for m in _TOKEN.finditer(para):
            if font.getlength(para[start:m.end()].rstrip(), mode="1") <= width:
                end = m.end()
                continue
            if end > start:                  # the word goes on the next line
                out.append((pos + start, pos + end))
                start = end = m.start()
            while font.getlength(para[start:m.end()].rstrip(), mode="1") > width:
                cut = start + 1              # a word too long for a line: split it
                while cut < m.end() and font.getlength(para[start:cut + 1], mode="1") <= width:
                    cut += 1
                out.append((pos + start, pos + cut))
                start = end = cut
            end = m.end()
        out.append((pos + start, pos + end))
        pos += len(para) + 1
    return out


_cache = {}


def wrap(text, font, width):
    """Wrapped lines (trailing spaces dropped). Finished texts are cached."""
    key = (text, id(font), width)
    lines = _cache.get(key)
    if lines is None:
        lines = [text[a:b].rstrip() for a, b in spans(text, font, width)]
        if len(_cache) > 400:
            _cache.clear()
        _cache[key] = lines
    return lines
