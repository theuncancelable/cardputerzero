"""Gallery of the kit's widgets, and the smallest example of an app.

  python3 -m flipkit              run on the device
  python3 -m flipkit --preview D  render each screen to PNGs in D (works on a Mac)
"""

import argparse
import os
import sys

from . import icons
from .gfx import GREEN, MID, ORANGE, RED, W
from .ui import AH, App, Confirm, ListScreen, draw_spinner


class Things(ListScreen):
    def items(self, app, st):
        return [
            (icons.BELL, "SHOW A BANNER", "", lambda a: a.toast("SAVED: 3 FILES", GREEN, icons.CHECK)),
            (icons.WARN, "AN ALERT", "", lambda a: a.alert("BATTERY LOW", RED, icons.BATTERY, "alert")),
            (icons.GEAR, "ASK FIRST", "", lambda a: a.push(Confirm("DELETE IT?", "CAN'T BE UNDONE",
                                                                   lambda a: a.toast("DELETED", GREEN, icons.CHECK)))),
            (icons.MOON, "SLEEP AFTER", "2 MIN", lambda a: None),
            (icons.SOUND, "SOUND", "ON", lambda a: None),
            (icons.INFO, "ABOUT", "", lambda a: a.toast("FLIPKIT: CARDPUTERZERO UI")),
        ]


class Gallery(App):
    TITLE = "GALLERY KEYS"
    HELP = (("OK", "OPEN THE LIST"), ("4", "LIST"), ("6", "SAY HELLO"))

    def __init__(self):
        super().__init__()
        self.overlay.band = lambda: (34, AH())   # banners stay clear of the title

    def draw_home(self, c, st):
        c.text(W // 2, 6, "FLIPKIT", ORANGE, scale=2, align="center")
        c.text(W // 2, 26, "PIXEL UI FOR CARDPUTERZERO", MID, align="center")
        draw_spinner(c, W // 2, AH() - 22)

    def home_softkeys(self, st):
        return [("LIST", None, "ok"), None,
                ("HI", None, lambda a: a.toast("HELLO")),
                None, ("", icons.BACK, "back")]

    def home_key(self, k):
        if k == "ok":
            self.push(Things())
        else:
            super().home_key(k)

    def ambient(self, st, screen):
        return screen is None          # the spinner turns at 8 fps


def preview(outdir):
    from . import anim
    from .run import save_png

    os.makedirs(outdir, exist_ok=True)
    T0 = 1000.0

    def shot(name, setup):
        anim.freeze(T0)
        app = Gallery()
        app.overlay.until = 0
        setup(app)
        save_png(app, os.path.join(outdir, name + ".png"), at=T0 + 1.0)

    shot("1-home", lambda a: None)
    shot("2-list", lambda a: a.push(Things()))
    shot("3-banner", lambda a: a.toast("SAVED: 3 FILES", GREEN, icons.CHECK))
    shot("4-confirm", lambda a: (a.push(Things()), a.push(Confirm("DELETE IT?", "CAN'T BE UNDONE", None))))
    shot("5-alert", lambda a: a.alert("BATTERY LOW", RED, icons.BATTERY))
    shot("6-help", lambda a: a.key("help"))

    from .textentry import TextEntry

    class Files(ListScreen):
        KEEP_CASE = True
        def items(self, app, st):
            return [(icons.INFO, "Holiday photos 2026.jpg", "2MB", None),
                    (icons.INFO, "notes.txt", "1KB", None),
                    (icons.INFO, "README.md", "", None)]

    def typing(a):
        t = TextEntry("RENAME", "Holiday photos.jpg", hint="KEEPS CASE")
        a.push(t)
    shot("7-text-entry", typing)
    shot("8-text-help", lambda a: (typing(a), a.key("help")))
    shot("9-keep-case-list", lambda a: a.push(Files()))

    def maths(a):
        a.draw_home = lambda c, st: (c.text(4, 8, "6 × 7 ÷ 2 = 21", ORANGE, scale=2),
                                     c.text(4, 30, "√2 ≈ 1.414  π ≈ 3.14159", MID),
                                     c.text(4, 42, "Mixed Case: gjpqy {}\\^$`", MID, keep_case=True))
    shot("10-symbols", maths)
    print("wrote previews to", outdir)


def main():
    p = argparse.ArgumentParser(prog="flipkit")
    p.add_argument("--preview", metavar="DIR")
    a = p.parse_args()
    if a.preview:
        preview(a.preview)
        return 0
    from .run import run
    run(Gallery())
    return 0


if __name__ == "__main__":
    sys.exit(main())
