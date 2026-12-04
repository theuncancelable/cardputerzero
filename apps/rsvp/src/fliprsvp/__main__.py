"""Reader for the CardputerZero: an RSVP speed reader for books.

  fliprsvp                 run on the device (books in ~/Books, Documents, Downloads)
  fliprsvp --preview DIR   render every screen to PNGs in DIR (works on a Mac)
"""

import argparse
import sys

APP = "fliprsvp"


def keymap():
    try:
        from evdev import ecodes as e
    except ImportError:
        return {}
    return {e.KEY_P: "para", e.KEY_T: "toc"}


def main():
    ap = argparse.ArgumentParser(prog=APP)
    ap.add_argument("--preview", metavar="DIR")
    args = ap.parse_args()
    if args.preview:
        from .preview import preview
        return preview(args.preview)

    from flipkit.run import Settings, logged, run

    def go():
        from .app import Reader
        from .store import Library, State

        state = State()
        app = Reader(state, Library(state))
        settings = Settings(APP)
        cfg = settings.load()
        for k in ("sleep", "alert_sound"):
            if k in cfg:
                app.settings[k] = cfg[k]
        app.save_setting = settings.save
        run(app, keymap=keymap())
        return 0

    return logged(go, APP)


if __name__ == "__main__":
    sys.exit(main())
