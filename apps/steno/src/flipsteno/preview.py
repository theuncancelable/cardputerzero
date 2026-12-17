"""Mac/device previews of every screen: python3 -m flipsteno --preview DIR.

They use a small made-up course (FIXTURE), so they don't change when the
real course data does, and work where the data hasn't been built.
"""

import json
import os
import tempfile
import zlib

T0 = 1000.0

FIXTURE = [
    ("fundamentals/introduction", "Introduction", "Fundamentals", "",
     [("was", "WAS"), ("her", "HER"), ("has", "HAS"), ("part", "PART"), ("put", "PUT"),
      ("set", "SET"), ("war", "WAR"), ("kept", "KEPT"), ("sort", "SORT"), ("top", "TOP")]),
    ("fundamentals/one-syllable-words-with-simple-keys", "One-syllable words with simple keys",
     "Fundamentals", "",
     [("sat", "SAT"), ("pet", "PET"), ("rot", "ROT"), ("tub", "TUB"), ("wrap", "WRAP")]),
    ("drills/top-100-words", "Top 100 words", "Drills", "",
     [("the", "-T"), ("of", "-F"), ("and", "SKP"), ("to", "TO"), ("in", "TPH"),
      ("that", "THA"), ("is", "S"), ("it", "T")]),
    ("collections/tech/git", "Git commands", "Collections", "Tech",
     [("git status", "TKPWEUT/STA*TS"), ("commit", "KPHEUT")]),
    ("stories/aesop/the-fox-and-the-grapes", "The Fox and the Grapes", "Stories",
     "Aesop's Fables",
     [("A", "KPA/AEU"), ("famished", "TPA/PHEURB/-D"), ("Fox", "KPA/TPOBGS"), ("saw", "SAU"),
      ("some", "SOPL"), ("clusters", "KHRUS/TERZ"), ("of", "-F"), ("ripe", "RAOEUP"),
      ("black", "PWHRABG"), ("grapes", "TKPWRAEUPZ"), ("Constantinople", "")]),
]


def fixture_course(folder):
    os.makedirs(folder, exist_ok=True)
    lessons, at = [], 0
    with open(os.path.join(folder, "lessons.bin"), "wb") as f:
        for lid, title, cat, sub, words in FIXTURE:
            data = zlib.compress("".join("%s\t%s\n" % w for w in words).encode())
            f.write(data)
            lessons.append({"id": lid, "title": title, "sub": "", "cat": cat, "subcat": sub,
                            "n": len(words), "warn": "", "ignore": "", "at": at,
                            "len": len(data), "next": ""})
            at += len(data)
    lessons[0]["next"] = lessons[1]["id"]
    with open(os.path.join(folder, "index.json"), "w") as f:
        json.dump({"source": "https://github.com/didoesdigital/typey-type-data/tree/"
                             "02e890e1740c5be41b9d519f719f1c6cc7aea788",
                   "lessons": lessons}, f)
    return folder


class FakeSteno:
    def __init__(self, connected=True):
        self.connected = connected


def preview(out):
    from flipkit import anim
    from flipkit.run import save_png
    from flipkit.keys import Key

    from .app import Groups, Lessons, Practice, ProgressScreen, SettingsScreen, About, Steno
    from .course import Course, Progress

    os.makedirs(out, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="flipsteno-")
    course = Course(fixture_course(os.path.join(tmp, "data")))
    clock = [T0]
    n = [0]

    def make(connected=True, hints="always"):
        anim.freeze(T0)
        clock[0] = T0
        n[0] += 1
        app = Steno(course, Progress(os.path.join(tmp, "p%d.json" % n[0])),
                    clock=lambda: clock[0], steno=FakeSteno(connected))
        app.settings["hints"] = hints
        app.overlay.until = 0
        return app

    def shot(name, app):
        app.trans = None
        app.overlay.until = 0
        save_png(app, os.path.join(out, name + ".png"), at=T0 + 1.0)

    def typ(app, text, dt=0.25):
        for ch in text:
            clock[0] += dt
            app.press(Key("steno:" + ch))
        clock[0] += 0.5                    # the burst is over: a matched word counts
        app.update(None)

    app = make()
    shot("1-home", app)

    app = make()
    app.open_lesson("fundamentals/introduction")
    typ(app, " was her has", 0.3)
    typ(app, " pr")
    shot("2-practice-miss", app)

    app = make()
    app.open_lesson("fundamentals/introduction")
    typ(app, " was", 0.3)
    typ(app, " h")
    shot("3-practice-typing", app)

    app = make(hints="miss")
    app.open_lesson("stories/aesop/the-fox-and-the-grapes")
    typ(app, " A")
    shot("4-story-hint-on-miss", app)

    app = make()
    app.open_lesson("stories/aesop/the-fox-and-the-grapes")
    typ(app, " A")
    shot("5-story-two-strokes", app)

    app = make()
    app.settings["reps"] = 1
    app.open_lesson("fundamentals/introduction")
    typ(app, " was her has part put set war kept", 0.12)
    typ(app, " sr")
    app.press(Key("steno:del"))
    app.press(Key("steno:del"))
    typ(app, "sort top", 0.12)
    shot("6-results", app)

    app = make()
    app.push(Lessons("Fundamentals"))
    shot("7-lessons", app)

    app = make()
    app.push(Groups("Stories"))
    shot("8-stories", app)

    app = make()
    app.push(SettingsScreen())
    shot("9-settings", app)

    app = make()
    app.progress.d["met"] = {"was": 31, "her": 12, "the": 40, "of": 2}
    app.progress.d["lessons"] = {"fundamentals/introduction": {"best_wpm": 38, "done": True},
                                 "drills/top-100-words": {"best_wpm": 41}}
    app.progress.d["last"] = "drills/top-100-words"
    app.push(ProgressScreen())
    shot("10-progress", app)

    app = make()
    app.push(About())
    shot("11-about", app)

    app = make(connected=False)
    app.open_lesson("drills/top-100-words")
    shot("12-no-keyboard", app)

    app = make()
    app.open_lesson("drills/top-100-words")
    app.key("help")
    shot("13-practice-help", app)

    app = make()
    app.key("help")
    shot("14-help", app)
    return 0
