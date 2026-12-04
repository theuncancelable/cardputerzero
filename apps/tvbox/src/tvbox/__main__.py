"""TV Box: an ad-free YouTube box. The Cardputer is the remote; videos play on the TV over HDMI.

  tvbox                 run on the device
  tvbox --preview DIR   render every screen to PNGs in DIR (works on a Mac too)
  tvbox --search Q      print search results (no screen)
  tvbox --play QUERY    play the first result for QUERY on the TV (no screen; Ctrl-C stops)
"""

import argparse
import logging
import os
import signal
import sys
import threading
import time

log = logging.getLogger("tvbox")


def run():
    from . import cec as cecmod
    from .app import App
    from .gfx import FramebufferDisplay
    from .keys import DEBOUNCE, Keys
    from .player import Player
    from .device import Backlight

    display = FramebufferDisplay()
    keys = Keys()
    backlight = Backlight()
    app = App(cec=cecmod.Cec() if cecmod.available() else None, backlight=backlight)
    app.player = Player(on_event=app.on_player_event)
    missing = setup_missing()
    if missing:
        from .ui import SetupScreen
        app.stack = [SetupScreen(missing)]
    else:
        app.yt.warm()                 # import yt-dlp while the user is still choosing
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    next_frame = 0.0
    try:
        while not stop.is_set() and not app.quit:
            wait = max(0.0, next_frame - time.monotonic())
            keys.debounce = 0 if getattr(app.screen, "text_input", False) else DEBOUNCE
            pressed = keys.read(min(wait, 0.1))
            for k in pressed:
                app.key(k)
            app.tick()
            if pressed or time.monotonic() >= next_frame or not app._events.empty():
                frame = app.render()
                level = app.backlight_level()
                backlight.set(level)
                display.show(frame)
                next_frame = time.monotonic() + app.frame_interval
    finally:
        backlight.restore()
        app.shutdown()
        display.close()
        keys.close()
    if app.restart:
        log.info("restarting after setup")
        os.execv("/usr/share/APPLaunch/bin/tvbox", ["tvbox"])


def setup_missing():
    """Why the per-user setup (venv with yt-dlp, Deno) is needed, or '' if it isn't."""
    from .yt import DATA, DENO
    if not os.path.exists(os.path.join(DATA, "venv", "bin", "python")):
        return "YT-DLP NOT INSTALLED"
    if not os.path.exists(DENO):
        return "DENO NOT INSTALLED"
    return ""


def search_cmd(q):
    from .yt import YT, fmt_count, fmt_time
    yt = YT()
    t = time.monotonic()
    for v in yt.search(q):
        print("%s  %-60s %-20s %8s %6s" % (v.id, v.title[:60], v.channel[:20], fmt_time(v.duration),
                                            fmt_count(v.views)))
    print("(%.1fs)" % (time.monotonic() - t))


def play_cmd(q, quality):
    """Headless: search, extract, play on the TV and print stats every few seconds."""
    from .player import Player
    from .yt import YT, sponsor_segments
    yt = YT()
    t0 = time.monotonic()
    v = yt.search(q, 5)[0]
    t1 = time.monotonic()
    s = yt.stream(v, quality)
    t2 = time.monotonic()
    print("video: %s %s" % (v.id, v.title))
    print("search %.1fs, extract %.1fs: %s %sx%s@%s %s + %s" % (t1 - t0, t2 - t1, s.format_id, s.width,
                                                                 s.height, s.fps, s.vcodec, s.acodec))
    try:
        print("sponsorblock:", sponsor_segments(v.id))
    except Exception as e:
        print("sponsorblock failed:", e)
    loaded = threading.Event()
    ended = threading.Event()

    def on_event(name, msg):
        if name == "file-loaded":
            loaded.set()
        elif name in ("end-file", "mpv-exit"):
            ended.set()
    p = Player(on_event)
    p.start()
    t3 = time.monotonic()
    p.load(s)
    loaded.wait(30)
    print("mpv start %.1fs, file loaded %.1fs after loadfile" % (t3 - t2, time.monotonic() - t3))
    try:
        while not ended.wait(5):
            pr = p.props
            print("pos %6.1f  fps %5.1f  drops vo %s dec %s  cache %4.1fs  hw %s" % (
                pr.get("time-pos") or 0, pr.get("estimated-vf-fps") or 0, pr.get("frame-drop-count"),
                pr.get("decoder-frame-drop-count"), pr.get("demuxer-cache-duration") or 0,
                pr.get("hwdec-current")), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        p.stop_process()


def preview(outdir):
    from .preview import render_all
    render_all(outdir)


def main(argv=None):
    p = argparse.ArgumentParser(prog="tvbox")
    p.add_argument("--preview", metavar="DIR")
    p.add_argument("--search", metavar="QUERY")
    p.add_argument("--play", metavar="QUERY")
    p.add_argument("--quality", type=int, default=720)
    a = p.parse_args(argv)
    if a.preview:
        preview(a.preview)
    elif a.search:
        search_cmd(a.search)
    elif a.play:
        play_cmd(a.play, a.quality)
    else:
        run()
    return 0


def _logged_main():
    """Launchers discard output, so log start-up and crashes to a file."""
    import traceback
    log_dir = os.path.expanduser("~/.cache/tvbox")
    os.makedirs(log_dir, exist_ok=True)
    handlers = [logging.FileHandler(os.path.join(log_dir, "tvbox.log"))]
    if sys.stderr.isatty():
        handlers.append(logging.StreamHandler())
    logging.basicConfig(handlers=handlers, level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    log.info("start argv=%s python=%s fb=%s", sys.argv[1:], sys.executable,
             os.environ.get("APPLAUNCH_LINUX_FBDEV_DEVICE"))
    try:
        rc = main()
        log.info("exit rc=%s", rc)
        return rc
    except BaseException:
        log.error("crash:\n%s", traceback.format_exc())
        raise


if __name__ == "__main__":
    sys.exit(_logged_main())
