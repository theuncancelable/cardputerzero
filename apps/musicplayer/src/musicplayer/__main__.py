"""Tunes: a music player for the CardputerZero (local files + YouTube audio).

  musicplayer              the screen app (started from APPLaunch)
  musicplayer --daemon     the player itself (normally the systemd user service)
  musicplayer --preview D  render every screen to PNGs in D (works on a Mac too)
"""

import argparse
import os
import select
import sys
import threading
import time

from . import common


def keymap():
    """Tunes' keys on top of the kit's (arrows incl. F/X/Z/C, OK, ESC, 4-8, + -)."""
    from evdev import ecodes as e
    return {
        e.KEY_SPACE: "play", e.KEY_P: "play", e.KEY_PLAYPAUSE: "play",
        e.KEY_N: "next", e.KEY_NEXTSONG: "next", e.KEY_B: "prev", e.KEY_PREVIOUSSONG: "prev",
        e.KEY_VOLUMEUP: "vol+", e.KEY_VOLUMEDOWN: "vol-", e.KEY_MUTE: "mute",
        e.KEY_S: "shuffle", e.KEY_R: "repeat", e.KEY_Q: "queue", e.KEY_O: "screenoff",
        e.KEY_L: "library", e.KEY_M: "menu",
    }


def listen(app, client, wake, stop):
    """Background thread: read the daemon's messages, wake the frame loop for each,
    and reconnect (starting the daemon) if it goes away."""
    while not stop.is_set():
        if not client.ok:
            if client.connect(wait=2.0):
                app.reentered = True
                wake.set()
            else:
                time.sleep(2)
            continue
        try:
            ready, _, _ = select.select([client], [], [], 1.0)
        except (OSError, ValueError):
            continue
        if ready and client.read():
            wake.set()


def run():
    from flipkit.run import run as run_app

    from . import ui
    from .client import Client

    client = Client()
    app = ui.App(client)
    wake, stop = threading.Event(), threading.Event()
    threading.Thread(target=listen, args=(app, client, wake, stop), daemon=True).start()
    try:
        run_app(app, wake, keymap(), repeatable=("vol+", "vol-"))
    finally:
        stop.set()
        if client.ok:
            client.conn.flush()


def preview(outdir):
    """Every screen as a PNG, from canned daemon states."""
    from flipkit import anim
    from flipkit.run import save_png

    from . import ui

    os.makedirs(outdir, exist_ok=True)

    class FakeClient:
        ok = True

        def __init__(self, state):
            self.state = state
            self.queue = None
            self.yt_results = None

        def send(self, **kw):
            pass

    base = {"t": "state", "volume": 0.45, "muted": False, "error": "",
            "local": {"count": 12, "index": 3, "playing": True}}
    t = time.time()
    playing = dict(base, source="local", now={
        "title": "Teardrop", "artist": "Massive Attack", "album": "Mezzanine",
        "playing": True, "pos": 83.0, "at": t, "dur": 330.0, "shuffle": True, "repeat": "all",
        "index": 3, "count": 12, "loaded": True})
    resume = dict(base, source="local", now=dict(playing["now"], playing=False,
                                                 loaded=False, shuffle=False, repeat="off"))
    empty = dict(base, source=None, now={}, local={"count": 0, "index": 0, "playing": False})
    yt_state = dict(playing, yt={"available": True, "searching": False, "query": "lofi", "jobs": [
        {"id": "b", "title": "Night Drive", "status": "downloading", "pct": 42},
        {"id": "c", "title": "Rainy Cafe", "status": "queued", "pct": 0}]})
    later = 1000.0      # a frozen clock, long after any animation

    def shot(name, state, screen=None, setup=None, at=later):
        anim.freeze(0.0)                # screens built at t=0, drawn at `at`
        app = ui.App(FakeClient(state))
        if setup:
            setup(app)
        if screen is not None:
            app.stack.append(screen)
        save_png(app, os.path.join(outdir, name + ".png"), at=at)

    def with_queue(app):
        app.client.queue = {"t": "queue", "cur": 3, "items": [
            {"i": i, "title": n} for i, n in enumerate(
                ["Angel", "Risingson", "Teardrop", "Inertia Creeps", "Exchange", "Dissolved Girl",
                 "Man Next Door", "Black Milk", "Mezzanine", "Group Four", "(Exchange)"])]}

    def with_results(app):
        app.client.yt_results = {"t": "yt_results", "query": "lofi hip hop", "error": "", "items": [
            {"id": "a", "title": "lofi hip hop radio - beats to relax/study to", "duration": None,
             "live": True},
            {"id": "b", "title": "Night Drive ~ lofi hip hop mix", "duration": 3725},
            {"id": "c", "title": "Rainy Cafe - chill lofi beats", "duration": 2911},
            {"id": "d", "title": "Best of lofi hip hop 2021", "duration": 22258},
            {"id": "e", "title": "Coffee Shop Vibes", "duration": 1840}]}

    shot("01-now-playing", playing)
    shot("02-help", playing, setup=lambda app: app.key("help"))     # Fn+H
    shot("03-resume", resume)
    shot("04-empty", empty)
    shot("05-library", playing, ui.Library())
    br = ui.Browser("/music")
    br._dirs = ["/music/Massive Attack", "/music/Portishead", "/music/Boards of Canada"]
    br._files = ["/music/%s.flac" % n for n in ("01 Angel", "02 Risingson", "03 Teardrop",
                                                "04 Inertia Creeps", "05 Exchange")]
    br.sel = 3
    shot("06-browser", playing, br)
    q = ui.Queue()
    q._index = 3
    shot("07-queue", playing, q, with_queue)
    shot("08-menu", playing, ui.Menu())
    yts = ui.YouTubeScreen()
    yts.sel = 2
    shot("09-youtube", yt_state, yts, with_results)
    shot("10-library-yt", yt_state, ui.Library())
    sb = ui.SearchBox("SEARCH YOUTUBE", lambda a, q: None, ui.icons.YT)
    sb.text = "boards of can"

    def under_search(app):
        with_results(app)
        app.stack.append(yts)
    shot("11-search", yt_state, sb, under_search)

    def yt_help(app):
        with_results(app)
        app.stack.append(ui.YouTubeScreen())
        app.key("help")
    shot("12-help-youtube", yt_state, setup=yt_help)
    print("wrote", len(os.listdir(outdir)), "PNGs to", outdir)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="musicplayer", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--daemon", action="store_true")
    p.add_argument("--preview", metavar="DIR")
    a = p.parse_args(argv)
    if a.daemon:
        from .daemon import main as daemon_main
        return daemon_main()
    if a.preview:
        return preview(a.preview)
    from flipkit.run import logged
    os.makedirs(common.LOG_DIR, exist_ok=True)
    return logged(lambda: run() or 0, "musicplayer")


if __name__ == "__main__":
    sys.exit(main())
