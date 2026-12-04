"""Wiki for the CardputerZero: offline Wikipedia from Kiwix ZIM files.

  flipwiki                         run on the device (reads ~/wiki/*.zim)
  flipwiki --preview DIR --zim F   render every screen to PNGs in DIR (works on a Mac)
"""

import argparse
import os
import sys

APP = "flipwiki"


def load_app(**kw):
    from flipkit.run import Settings

    from .app import WikiApp
    from .store import Store

    settings = Settings(APP)
    cfg = settings.load()
    app = WikiApp(Store(), size_i=int(cfg.get("size", 0) or 0), book_name=cfg.get("book"),
                  live=bool(cfg.get("live", False)), **kw)
    for k in ("sleep", "alert_sound"):
        if k in cfg:
            app.settings[k] = cfg[k]
    app.save_setting = settings.save
    return app


def keymap():
    try:
        from evdev import ecodes as e
    except ImportError:
        return {}
    return {e.KEY_T: "toc", e.KEY_L: "links", e.KEY_B: "mark", e.KEY_R: "random",
            e.KEY_S: "search", e.KEY_HOME: "top", e.KEY_G: "top"}


def main():
    ap = argparse.ArgumentParser(prog=APP)
    ap.add_argument("--preview", metavar="DIR")
    ap.add_argument("--zim", help="for --preview: the ZIM file to use")
    args = ap.parse_args()
    if args.preview:
        from .preview import preview
        return preview(args.preview, args.zim)

    from flipkit.run import logged, run

    def go():
        app = load_app()
        run(app, wake=app.wake_ev, keymap=keymap())
        return 0

    return logged(go, APP)


if __name__ == "__main__":
    sys.exit(main())
