"""python3 -m pytest apps/steno/tests (or python3 apps/steno/tests/test_steno.py)."""

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from flipsteno import diagram  # noqa: E402
from flipsteno.course import SETTLE, Course, Lesson, Progress, Session, plain  # noqa: E402
from flipsteno.preview import fixture_course  # noqa: E402


def lesson(words, **meta):
    return Lesson(dict({"id": "t/x", "title": "X", "cat": "Drills"}, **meta), words)


def typed(s, text, settle=True):
    """Type text; then (settle) let the burst end, as if no more keys came."""
    for ch in text:
        if ch == "\b":
            s.backspace()
        else:
            s.type(ch)
    if settle and s.pending is not None:
        clock = s.clock
        s.clock = lambda: clock() + SETTLE
        s.settle()
        s.clock = clock


def test_plain():
    assert plain(" The  cat ") == "thecat"
    assert plain("The", case=True) == "The"
    assert plain("parakeets—") == plain("parakeets--") == "parakeets-"
    assert plain("‘Not’") == "'not'"
    assert plain("a…") == "a..."
    assert plain("Brontë gynæcologist") == "brontegynaecologist"
    assert plain("^ology", ignore="^") == "ology"


def test_session_right_and_wrong():
    clock = [0.0]
    s = Session(lesson([("was", "WAS"), ("in the", "TPH-T"), ("said,", "SAEUD/KW-BG")]),
                clock=lambda: clock[0])
    typed(s, " was")
    assert s.pos == 1 and s.results[-1][1]
    typed(s, " in")
    assert s.pos == 1 and s.state() == "ok"
    typed(s, " the")                       # a phrase, spaces ignored
    assert s.pos == 2
    typed(s, " sad")
    assert s.state() == "bad" and s.missed
    typed(s, "\b\b\b\b said")             # steno undo, then the right word
    assert s.state() == "ok"
    typed(s, ",")
    assert s.done
    assert [r for _, r, _ in s.results] == [True, True, False]
    assert s.misses() == [("said,", "SAEUD/KW-BG")]


def test_prefix_misstroke_is_a_miss():
    s = Session(lesson([("the", "-T"), ("of", "-F")]))
    typed(s, " there", settle=False)       # a whole wrong word that starts like the right one
    assert s.pos == 0 and s.state() == "bad" and s.missed
    typed(s, "\b\b\b\b\b\b the of")
    assert s.done
    assert [r for _, r, _ in s.results] == [False, True]


def test_back_to_back_words_count_on_the_space():
    s = Session(lesson([("the", "-T"), ("of", "-F"), ("and", "SKP")]))
    typed(s, " the of", settle=False)
    assert s.pos == 1 and s.pending is not None    # "of" waits for its burst to end
    typed(s, " and")
    assert s.done and all(r for _, r, _ in s.results)


def test_space_after_words():
    s = Session(lesson([("the", "-T"), ("of", "-F")]))
    typed(s, "the of ", settle=False)              # engines that put the space after
    assert s.done


def test_monkeytype_marks():
    s = Session(lesson([("part", "PART"), ("said,", "SED/KW-BG")]))
    assert s.marks() == ([("p", "todo"), ("a", "todo"), ("r", "todo"), ("t", "todo")], "", 0)
    typed(s, " pr", settle=False)
    assert s.marks() == ([("p", "ok"), ("a", "bad"), ("r", "todo"), ("t", "todo")], "", 2)
    typed(s, "\b\b\bparts", settle=False)
    assert s.marks()[1] == "s" and all(st == "ok" for _, st in s.marks()[0])
    typed(s, "\b")
    typed(s, " said,")
    assert s.done


def test_session_limits_and_reps():
    items = [(str(i), "S") for i in range(10)]
    s = Session(lesson(items), start=8, limit=5, reps=3)
    assert s.order == [8, 9] * 3
    s = Session(lesson(items), start=0, limit=0, reps=1)
    assert len(s.order) == 10


def test_case_sensitive():
    s = Session(lesson([("Cat", "KAT")]), case=True)
    typed(s, " cat")
    assert s.state() == "bad"
    s = Session(lesson([("Cat", "KAT")]))
    typed(s, " cat")
    assert s.done


def test_wpm():
    clock = [0.0]
    s = Session(lesson([("abcd", "A")] * 12), clock=lambda: clock[0])
    for _ in range(12):
        typed(s, " a")
        clock[0] += 1
        typed(s, "bcd")
    # 12 words x 5 chars in 12 s (the clock starts at the first letter)
    assert s.wpm() == round(12 * 5 / 5 / (12 / 60))


def test_progress_survives_restart():
    tmp = tempfile.mkdtemp()
    course = Course(fixture_course(os.path.join(tmp, "data")))
    path = os.path.join(tmp, "progress.json")
    p = Progress(path)
    les = course.open("fundamentals/introduction")
    s = Session(les, 0, limit=4, reps=1)
    typed(s, " was her has part")
    assert s.done
    p.record(s)
    q = Progress(path)                    # a fresh start of the app
    assert q.lesson(les.id)["start"] == 4
    assert q.met("was") == 1 and q.counts() == (4, 0)
    assert q.last == les.id
    # the rest of the lesson wraps round and marks it done
    s = Session(les, q.lesson(les.id)["start"], limit=0)
    for w, _ in les.items[4:]:
        typed(s, " " + w)
    q.record(s)
    assert Progress(path).lesson(les.id)["done"] and Progress(path).lesson(les.id)["start"] == 0


def test_resume_part_way():
    tmp = tempfile.mkdtemp()
    p = Progress(os.path.join(tmp, "p.json"))
    les = lesson([(w, "S") for w in "a b c d e f".split()])
    s = Session(les, 0, limit=0, reps=1)
    typed(s, " a b c")
    p.record(s)                           # left after three words
    assert Progress(p.path).lesson("t/x")["start"] == 3
    s = Session(les, 0, limit=0, reps=3)  # with repeats it starts the chunk again
    typed(s, " a b")
    p.reset_lesson("t/x")
    p.record(s)
    assert "start" not in Progress(p.path).lesson("t/x")


def test_memorised_after_30():
    tmp = tempfile.mkdtemp()
    p = Progress(os.path.join(tmp, "p.json"))
    les = lesson([("the", "-T")])
    for _ in range(30):
        s = Session(les)
        typed(s, " the")
        p.record(s)
    assert p.counts() == (0, 1)


def test_diagram():
    o = diagram.ORDER
    assert diagram.parse("STKPWHR") == {o.index(c) for c in "STKPWHR"}
    assert diagram.parse("-T") == {o.rindex("T")}
    assert diagram.parse("KPA*") == {3, 4, 8, 10}
    assert diagram.parse("1-D") == {0, 1, 21}
    assert diagram.parse("TPHAOEUT") is not None
    assert diagram.parse("{^}") is None
    assert diagram.strokes("KPA/TPR") is not None and len(diagram.strokes("KPA/TPR")) == 2


def test_real_course_if_built():
    c = Course()
    if not c.ok:
        return
    assert len(c.lessons) == 470
    assert [n for n, _ in c.categories()] == ["Fundamentals", "Drills", "Collections", "Stories"]
    assert c.lessons[0]["id"] == "fundamentals/introduction"
    unreadable = 0
    for m in c.lessons:
        les = c.open(m["id"])
        assert len(les) == m["n"]
        unreadable += sum(1 for _, k in les.items if diagram.strokes(k) is None)
    print("outlines without a diagram:", unreadable)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
