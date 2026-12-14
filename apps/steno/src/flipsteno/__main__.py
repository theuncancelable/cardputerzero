"""Steno for the CardputerZero: practise Typey Type's steno course with a
steno keyboard that types words over USB (e.g. a Nolltronics EcoSteno).

  flipsteno                 run on the device
  flipsteno --preview DIR   render every screen to PNGs in DIR (works on a Mac)
"""

import argparse
import sys

APP = "flipsteno"


def main():
    ap = argparse.ArgumentParser(prog=APP)
    ap.add_argument("--preview", metavar="DIR")
    args = ap.parse_args()
    if args.preview:
        from .preview import preview
        return preview(args.preview)

    from flipkit.run import Settings, logged, run

    def go():
        from .app import DEFAULTS, Steno
        from .course import Course, Progress
        from .stenoinput import Input

        keys = Input()
        app = Steno(Course(), Progress(), steno=keys)
        settings = Settings(APP)
        cfg = settings.load()
        for k in ("sleep", "alert_sound", *DEFAULTS):
            if k in cfg:
                app.settings[k] = cfg[k]
        app.save_setting = settings.save
        run(app, keys=keys)
        return 0

    return logged(go, APP)


if __name__ == "__main__":
    sys.exit(main())
