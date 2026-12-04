"""Quick answers: "capital of France" -> the sentence from the best article that
answers it best. No AI: pick the article the question is about (a title match
for its key words, else full-text search), then score its first sentences and
infobox rows by how many of the remaining words they contain."""

import re

from .htmltext import parse_all

QUESTION_WORDS = {"what", "who", "whom", "whose", "when", "where", "which", "why", "how",
                  "is", "are", "was", "were", "does", "do", "did", "can", "define", "tell"}
STOP = QUESTION_WORDS | {
    "a", "an", "the", "of", "in", "on", "at", "to", "for", "by", "with", "from", "and", "or",
    "it", "its", "me", "about", "be", "been", "being", "has", "have", "had", "much", "many",
    "this", "that", "these", "those", "there", "as", "into", "than", "then", "you", "i", "my",
    "s", "called", "used", "use", "mean", "means", "meaning",
}
# Words that point at a fact, and the infobox labels that hold it.
FACT_LABELS = {
    "capital": ("capital",), "population": ("population",), "born": ("born",),
    "died": ("died",), "founded": ("founded", "established", "formation"),
    "area": ("area", "total area"), "currency": ("currency",), "language": ("language", "official languages"),
    "height": ("height", "elevation"), "leader": ("leader", "president", "prime minister"),
    "invented": ("inventor", "invented"), "author": ("author", "written by"),
    "located": ("location", "country"), "where": ("location", "country", "region"),
    "when": ("date", "founded", "born", "established", "released", "first"),
    "used": ("typical use", "use"), "use": ("typical use", "use"), "uses": ("typical use", "use"),
}
MAX_HTML = 200_000          # only the top of the article is read


def is_question(q):
    words = q.lower().split()
    if len(words) < 2:
        return False
    return q.rstrip().endswith("?") or words[0] in QUESTION_WORDS or (" of " in q.lower() and len(words) >= 3)


def terms(q):
    return [w for w in re.findall(r"[a-z0-9]+", q.lower()) if w not in STOP]


def _stem(w):
    for suf in ("ing", "ed", "es", "s", "ly"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[:-len(suf)]
    return w


_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])")


def sentences(text):
    return [s.strip() for s in _SENT.split(text) if len(s.strip()) > 12]


def _norm(t):
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def candidates(book, q):
    """Articles the question might be about: [(path, title)], best guess first."""
    ts = terms(q)
    out, seen = [], set()

    def add(path, title):
        if path and path not in seen:
            seen.add(path)
            out.append((path, title))

    # The longest run of key words that is a title ("reef knot", "france"),
    # later words first ("capital of FRANCE").
    for n in range(len(ts), 0, -1):
        for i in range(len(ts) - n, -1, -1):
            phrase = " ".join(ts[i:i + n])
            hits = [(p, t) for p, t in book.suggest(phrase, 5)
                    if _norm(t) == phrase or _norm(t.split(" (")[0]) == phrase]
            hits.sort(key=lambda pt: "(" in pt[1])          # "X" before "X (film)"
            for p, t in hits[:2]:
                add(p, t)
        if out:
            break
    for path, title in book.fulltext(" ".join(ts), 3):
        add(path, title)
    if not out:
        for path, title in book.suggest(" ".join(ts), 2):
            add(path, title)
    return out[:4]


def find(book, q):
    """Best answer: dict(title, path, text, score) or None."""
    ts = terms(q)
    if not ts:
        return None
    qwords = [w.strip("?,.") for w in q.lower().split()]
    labels = tuple(l for w in qwords for l in FACT_LABELS.get(w, ()))
    best = None
    for rank, (path, title) in enumerate(candidates(book, q)):
        got = book.content(path)
        if got is None:
            continue
        title, path, data, _ = got
        p = parse_all(data[:MAX_HTML])
        tw = set(_stem(w) for w in re.findall(r"[a-z0-9]+", title.lower()))
        want = set(_stem(w) for w in ts if _stem(w) not in tw)
        first = True
        for kind, runs, extra in p.blocks[:80]:      # parse_all adds no title block
            text = "".join(t for t, _, _ in runs).strip()
            if kind in ("h", "dim", "ibh", "ibend") or not text:
                continue
            if kind == "fact":
                label, value = extra[0], text
                text = "%s: %s" % (label, value)
                if not value.strip():
                    continue
                lw = set(_stem(w) for w in re.findall(r"[a-z0-9]+", label.lower()))
                vw = set(_stem(w) for w in re.findall(r"[a-z0-9]+", value.lower()))
                sc = 8.0 * len(lw & want) + 2.0 * len(vw & want)
                if any(label.lower().startswith(l) for l in labels):
                    sc += 8
                if sc <= 0:
                    continue
                cands = [(text, sc)]
            else:
                cands = []
                for j, s in enumerate(sentences(text)):
                    sw = set(_stem(w) for w in re.findall(r"[a-z0-9]+", s.lower()))
                    sc = 3.0 * len(sw & want)
                    if first and j == 0:
                        sc += 1.5 if want else 10       # "what is X": the opening line
                    sc -= max(0, len(s) - 220) / 120.0
                    cands.append((s, sc))
                if kind == "p":
                    first = False
            for s, sc in cands:
                sc -= rank * 3.0
                if best is None or sc > best["score"]:
                    best = dict(title=title, path=path, text=s, score=sc)
    return best
