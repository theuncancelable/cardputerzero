"""Stroke hints in Lapwing theory: for each word or phrase of a lesson, the
best outline from the Lapwing dictionaries (aerickt/plover-lapwing-aio, MIT),
in the order the user's Javelin firmware loads them (a dictionary higher in
the list wins a stroke defined twice):

    lapwing-commands, lapwing-numbers, lapwing-uk-additions,
    lapwing-proper-nouns, lapwing-base

Above those in the list: Jeff phrasing and Emily's symbols. Jeff phrasing is
a program: its pinned jeff-phrasing.py (it only imports re) is loaded, its
reverse lookup offers one-stroke phrases, and a Lapwing stroke it claims isn't
offered, since it would type Jeff's phrase. Emily's symbols' table is read with
ast (nothing run), and its strokes (SKWH...) likewise win over Lapwing's.
Emily's modifiers and Abby's left-hand modifiers only make key combinations,
never lesson text.

A word that isn't in the dictionaries is built the way Lapwing would write
it: punctuation and quotes as their own strokes, a capital as KPA (cap next
word) plus the word, a suffix stroke ({^s}, {^ing}...) after its root, or
fingerspelled as the last resort.
"""

import ast
import importlib.util
import json
import os
import urllib.request
from collections import defaultdict

REPO = "aerickt/plover-lapwing-aio"
COMMIT = "ce0ca1a788b40b3b81a30a52b05d580e57b592a9"        # 2026-12-06
RAW = "https://raw.githubusercontent.com/%s/%s/" % (REPO, COMMIT)
# Highest priority first, as in Javelin's active dictionaries list.
DICTS = ("lapwing-commands", "lapwing-numbers", "lapwing-uk-additions",
         "lapwing-proper-nouns", "lapwing-base")

TYPO = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                      "\u2026": "..."})
# Joiners inside a word: the stroke that writes them attached on both sides.
JOINERS = (("\u2014", "{^}\u2014{^}"), ("\u2013", "{^}\u2013{^}"), ("--", "{^}\u2014{^}"),
           ("-", "{^}-{^}"))
LEADING = "\"'(["
TRAILING = ".,;:!?\"')]"
PUNCT = {",": "{,}", ".": "{.}", "?": "{?}", "!": "{!}", ":": "{:}", ";": "{;}",
         "...": "{^...}", "(": "{(^}", ")": "{^)}"}
VOWELS = "aeiouy"
SHORT_SUFFIXES = ("s", "es", "ed", "d", "er", "ly", "'s", "en", "al", "ic", "y", "or", "st")


def fetch(cache):
    """The dictionaries and licence at COMMIT, in cache/ (downloaded once)."""
    folder = os.path.join(cache, "lapwing-" + COMMIT[:12])
    os.makedirs(folder, exist_ok=True)
    for fn in [d + ".json" for d in DICTS] + ["emily-symbols.py", "jeff-phrasing.py", "LICENSE"]:
        path = os.path.join(folder, fn)
        if os.path.exists(path):
            continue
        rel = fn if fn == "LICENSE" else "plover_lapwing/dictionaries/" + fn
        print("downloading %s %s" % (REPO, fn))
        with urllib.request.urlopen(RAW + rel, timeout=600) as r:
            data = r.read()
        with open(path + ".part", "wb") as f:
            f.write(data)
        os.replace(path + ".part", path)
    return folder


def _rank(outline):
    """Fewer strokes, then no star, then fewer keys: the outline to show."""
    return (outline.count("/"), outline.count("*"), len(outline), outline)


def emily_symbols(path):
    """{symbol: stroke} from emily-symbols.py's table, read with ast (not run):
    the plain spaced form, SKWH + variant vowels + the pattern."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    table = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                 and any(getattr(t, "id", "") == "symbols" for t in n.targets))
    out = {}
    for pattern, sel in table["SKWH"].items():
        if not pattern:
            continue
        for v, sym in enumerate(sel if isinstance(sel, list) else [sel]):
            if not sym or sym.startswith("{#") or sym.startswith("{*") or sym in ("{<}",):
                continue                           # commands (Tab, arrows...), not text
            vowels = ("", "E", "U", "EU")[v]
            out.setdefault(sym.replace("\\{", "{").replace("\\}", "}"),
                           "SKWH" + (vowels or "-") + pattern)
    return out


def load_jeff(path):
    """Jeff phrasing's own module, from the pinned download (imports only re)."""
    spec = importlib.util.spec_from_file_location("jeff_phrasing", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Lapwing:
    def __init__(self, folder):
        merged = {}
        for name in reversed(DICTS):              # lowest priority first: later ones win
            with open(os.path.join(folder, name + ".json"), encoding="utf-8") as f:
                merged.update(json.load(f))
        self.emily = emily_symbols(os.path.join(folder, "emily-symbols.py"))
        self.jeff = load_jeff(os.path.join(folder, "jeff-phrasing.py"))
        rev = defaultdict(list)
        for stroke, text in merged.items():
            if not any(self._claimed(s) for s in stroke.split("/")):   # theirs come first
                rev[text].append(stroke)
        # Glued numbers ({&10}, {^ ^}{&10}) also stand for the plain digits.
        for text, strokes in list(rev.items()):
            core = text.replace("{^ ^}", "")
            if core.startswith("{&") and core.endswith("}") and core[2:-1].isdigit():
                rev[core[2:-1]].extend(strokes)
        for sym, stroke in self.emily.items():
            rev[sym].append(stroke)
        self.best = {text: min(strokes, key=_rank) for text, strokes in rev.items() if strokes}
        self.cap = self.best.get("{}{:case:cap_first_word}", "KPA")
        # Affix strokes ({^ing}, {re^}...), longest first.
        self.suffixes = sorted(((t[2:-1], s) for t, s in self.best.items()
                                if t.startswith("{^") and t.endswith("}") and t[2:-1].isalpha()
                                or t == "{^'s}"), key=lambda a: -len(a[0]))
        self.prefixes = sorted(((t[1:-2], s) for t, s in self.best.items()
                                if t.startswith("{") and t.endswith("^}") and t[1:-2].isalpha()),
                               key=lambda a: -len(a[0]))
        self._memo = {}
        self.letters = {}
        for text, stroke in self.best.items():
            if text.startswith("{>}{&") and len(text) == 7:          # {>}{&a}
                self.letters[text[5]] = stroke
            elif text.startswith("{&") and len(text) == 4:           # {&A}
                self.letters.setdefault(text[2], stroke)

    def _claimed(self, stroke):
        """Does Emily's symbols or Jeff phrasing take this stroke before Lapwing?"""
        if stroke.startswith("SKWH"):
            return True
        try:
            return bool(self.jeff.lookup([stroke]))
        except Exception:                         # noqa: BLE001 - KeyError: not a phrase
            return False

    def word(self, w, depth=0):
        """The outline for one word (maybe with punctuation round it), or None."""
        if not w:
            return None
        if w in self.best:
            return self.best[w]
        if w in PUNCT and PUNCT[w] in self.best:
            return self.best[PUNCT[w]]
        if w.isdigit():
            return self._number(w)
        for ch, joiner in JOINERS:
            if ch in w.strip(ch):
                parts = [self.word(p, depth) for p in w.split(ch)]
                join = self.best.get(joiner)
                if join and all(parts):
                    return ("/" + join + "/").join(parts)
                return None
        if w[0] in LEADING or w[-1] in TRAILING or w.endswith(("\u2014", "\u2013")):
            return self._peeled(w, depth)
        low = w.lower()
        if low != w and w[0].isupper() and w[1:] == low[1:]:
            got = self.word(low, depth)
            if got:
                return self.cap + "/" + got
        if depth < 2:
            got = self._affixed(w, depth)
            if got:
                return got
        if depth == 0 and w.isalpha() and len(w) <= 10 and all(ch in self.letters for ch in w):
            return "/".join(self.letters[ch] for ch in w)
        return None

    def _affixed(self, w, depth):
        """w as a prefix stroke + word, or word + a suffix stroke (Plover's spelling
        rules undone: a dropped e, a doubled consonant, y to i)."""
        key = (w, depth)
        if key in self._memo:
            return self._memo[key]
        found = []
        for suf, stroke in self.suffixes:
            if not w.endswith(suf) or len(w) - len(suf) < 2:
                continue
            if len(suf) < 3 and suf not in SHORT_SUFFIXES:
                continue                          # "plump" isn't "plum" + {^p}
            root = w[:-len(suf)]
            roots = [root]
            if suf[0] in VOWELS:
                roots.append(root + "e")
                if len(root) > 2 and root[-1] == root[-2] and root[-1] not in VOWELS:
                    roots.append(root[:-1])
            if root.endswith("i"):
                roots.append(root[:-1] + "y")
            for r in roots:
                got = self.word(r, depth + 1)
                if got:
                    found.append(got + "/" + stroke)
                    break
            if len(found) >= 3:
                break
        for pre, stroke in self.prefixes:
            if w.startswith(pre) and len(w) - len(pre) >= 3:
                got = self.word(w[len(pre):], depth + 1)
                if got:
                    found.append(stroke + "/" + got)
                    if len(found) >= 6:
                        break
        best = min(found, key=_rank) if found else None
        self._memo[key] = best
        return best

    def _number(self, w):
        """Digits as Lapwing's glued number strokes, longest pieces first."""
        best = {0: []}
        for i in range(1, len(w) + 1):
            for j in range(max(0, i - 4), i):
                if j in best and w[j:i] in self.best:
                    cand = best[j] + [self.best[w[j:i]]]
                    if i not in best or len(cand) < len(best[i]):
                        best[i] = cand
        return "/".join(best[len(w)]) if len(w) in best else None

    def _mark(self, ch, attach):
        """A punctuation or quote stroke: Lapwing's attached form, else Emily's symbol."""
        if ch == '"':
            got = self.best.get('{^~|"}' if attach == "after" else '{~|"^}')
        else:
            got = self.best.get(PUNCT.get(ch, ""))
        return got or self.best.get(ch)

    def _peeled(self, w, depth):
        """Quotes and punctuation round a word: their own strokes."""
        pre, post = [], []
        for dash, joiner in JOINERS[:2]:
            if w.endswith(dash):                  # a dash at the end attaches to the next word
                post.insert(0, self.best.get(joiner))
                w = w[:-1]
        if w.endswith("..."):
            post.insert(0, self.best.get("{^...}"))
            w = w[:-3]
        while w and w[-1] in TRAILING:
            ch = w[-1]
            post.insert(0, self._mark(ch, "after"))
            w = w[:-1]
        while w and w[0] in LEADING:
            ch = w[0]
            pre.append(self._mark(ch, "before"))
            w = w[1:]
        if not pre and not post:
            return None                           # nothing came off: don't go round again
        core = self.word(w, depth) if w else ""
        parts = pre + [core] + post
        if any(p is None for p in parts):
            return None
        return "/".join(p for p in parts if p)

    def letter(self, text):
        """A single letter as fingerspelled (for the fingerspelling lesson)."""
        return self.letters.get(text, "")

    def outline(self, text):
        """The outline for a lesson item (a word or a phrase), or "" if there's none."""
        text = text.translate(TYPO).strip()
        found = [self.best[text]] if text in self.best else []
        if " " in text:                           # a phrase: Jeff phrasing may write it in one
            try:
                found += ["/".join(r) for r in self.jeff.reverse_lookup(text)]
            except Exception:                     # noqa: BLE001 - its lookup, not ours
                pass
        if found:
            return min(found, key=_rank)
        parts = [self.word(t) for t in text.split()]
        if parts and all(parts):
            return "/".join(parts)
        return ""
