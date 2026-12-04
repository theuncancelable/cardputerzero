"""python3 -m pytest rsvp/tests  (or: python3 rsvp/tests/test_reader.py)"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fliprsvp import books, engine  # noqa: E402
from fliprsvp.preview import STORY, make_epub  # noqa: E402
from fliprsvp.store import SAMPLE_DIR, Library, State, scan  # noqa: E402


def _tmp(name, text):
    d = tempfile.mkdtemp()
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def test_epub_chapters_and_title():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "x.epub")
    make_epub(p, STORY)
    b = books.parse(p)
    assert b.title == "The Lighthouse Keeper"
    assert [t for t, _ in b.chapters] == ["I. The Light", "II. The Storm", "III. Morning"]
    assert b.words[b.chapters[1][1]] == "II."
    assert "p{}" not in b.words                               # <style> skipped
    assert books.quick_title(p) == "The Lighthouse Keeper"


def test_txt_gutenberg_and_chapters():
    p = _tmp("g.txt", "Title: Test Book\n\nlicence blah\n*** START OF THE PROJECT GUTENBERG EBOOK TEST ***\n\n"
                      "CHAPTER I\n\nIt was a dark night. Mr. Smith\nwent home.\n\nCHAPTER II\n\nThe end!\n\n"
                      "*** END OF THE PROJECT GUTENBERG EBOOK TEST ***\nmore licence\n")
    b = books.parse(p)
    assert b.title == "Test Book"
    assert [t for t, _ in b.chapters] == ["CHAPTER I", "CHAPTER II"]
    assert "licence" not in b.words
    i = b.words.index("night.")
    assert b.pause(i) == books.SENTENCE
    assert b.pause(b.words.index("Mr.")) == books.NONE      # abbreviation
    assert b.pause(b.words.index("home.")) == books.PARAGRAPH


def test_md_and_sample():
    b = books.parse(os.path.join(SAMPLE_DIR, "welcome.md"))
    assert b.title == "Welcome to Reader"
    assert len(b.chapters) == 4
    assert "dedicate—" in b.words                           # spaced dash sticks to the word


def test_long_words_split_and_join():
    p = _tmp("l.txt", "An incomprehensibilities word and a battle-field-of-the-republic.")
    b = books.parse(p)
    i = b.words.index("incompr-")
    assert b.joined(i) and b.words[i + 1] == "ehensib-" and b.joined(i + 1)
    assert not b.joined(b.words.index("battle-"))           # a real hyphen isn't joined
    assert all(len(w) <= books.LONG + 1 for w in b.words)


def test_sentence_navigation():
    p = _tmp("s.txt", "One two three. Four five six. Seven eight.\n\nNine ten.")
    b = books.parse(p)
    five = b.words.index("five")
    assert b.words[b.sentence_start(five)] == "Four"
    assert b.words[b.next_sentence(five)] == "Seven"
    assert b.words[b.paragraph_start(b.words.index("ten."))] == "Nine"


def test_orp():
    assert engine.orp("a") == 0
    assert engine.orp("word") == 1
    assert engine.orp("reading") == 2
    assert engine.orp("“Hello,”") == 2                  # skips the opening quote
    assert engine.orp("incomprehens") == 3


def test_mean_rate_is_the_set_wpm():
    b = books.parse(os.path.join(SAMPLE_DIR, "welcome.md"))
    t = engine.Timing(b)
    total = sum(t.duration(i, 300) for i in range(len(b)))
    assert abs(total - len(b) / 300 * 60) < 1e-6


def test_player_keeps_schedule():
    b = books.parse(os.path.join(SAMPLE_DIR, "welcome.md"))
    p = engine.Player(b, 0, 400)
    p.play(0.0)
    t, shown = 0.0, []
    while p.playing and t < 30:
        t += 0.004                       # a 4 ms frame clock
        if p.tick(t):
            shown.append(t)
    assert p.pos == len(shown)
    expected = engine.LEAD_IN + sum(p.timing.duration(i, 400) for i in range(len(shown)))
    assert abs(shown[-1] - expected) < 0.01


def test_library_and_state():
    home = tempfile.mkdtemp()
    os.makedirs(os.path.join(home, "Books", "sub"))
    make_epub(os.path.join(home, "Books", "sub", "a.epub"), STORY)
    open(os.path.join(home, "Books", "notes.pdf"), "w").close()
    paths = scan(home)
    assert paths[0].endswith("a.epub") and paths[-1].endswith("welcome.md")
    st = State(os.path.join(home, "state.json"))
    lib = Library(st, home)
    lib.refresh()
    st.update(paths[-1], pos=50, total=100, wpm=450)
    assert lib.progress(paths[-1]) == 0.5
    assert State(os.path.join(home, "state.json")).wpm == 450
    assert lib.refresh()[0][0] == paths[-1]                 # most recently read first


def test_cache_roundtrip():
    os.environ["XDG_CACHE_HOME"] = tempfile.mkdtemp()
    p = os.path.join(SAMPLE_DIR, "welcome.md")
    a = books.load(p)
    b = books.load(p)
    assert a.words == b.words and a.marks == b.marks and a.chapters == b.chapters


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
            print("ok", k)
