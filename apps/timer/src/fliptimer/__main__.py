"""Timer for the CardputerZero: countdowns, stopwatch with laps, pomodoro.

  fliptimer               run on the device
  fliptimer --preview D   render every screen with sample data to PNGs in D (works on a Mac)
  fliptimer --status      print the shared state (what the background helper sees)
"""

import argparse
import json
import os
import sys
import tempfile
import threading
import time

APP = "fliptimer"


def run():
    from flipkit.run import Settings, run as run_app

    from .ui import TimerApp

    app = TimerApp()
    settings = Settings(APP)
    app.save_setting = settings.save
    cfg = settings.load()
    app.settings.update({k: cfg[k] for k in ("sleep", "alert_sound") if k in cfg})
    app.register(True)

    # Wake the frame loop right when a readout's second ticks over or a timer is due,
    # instead of drawing faster than the 1 fps idle rate.
    wake = threading.Event()

    def ticker():
        while not app.quit:
            try:
                t = app.next_redraw()
            except Exception:
                t = None
            delay = 0.5 if t is None else t - time.time()
            if delay <= 0:
                wake.set()
                delay = 0.05
            time.sleep(min(0.5, max(0.02, delay)))
    threading.Thread(target=ticker, daemon=True).start()
    run_app(app, wake)
    return 0


def status():
    from . import store
    s = store.Store()
    st = s.load()
    st["helper_pid"] = store.helper_pid()
    print(json.dumps(st, indent=1))
    return 0


# ---- previews ------------------------------------------------------------------

def preview(outdir):
    os.environ["FLIPTIMER_NO_HELPER"] = "1"
    from flipkit import anim, icons
    from flipkit.gfx import RED, panel_image

    from . import store
    from .ui import LapList, NewTimer, SettingsMenu, TimerApp

    os.makedirs(outdir, exist_ok=True)
    T0 = 1000.0
    tmp = tempfile.mkdtemp(prefix="fliptimer-preview-")

    def shot(name, build, setup=lambda a: None, mode="timers", at=1.0):
        anim.freeze(T0)
        now = time.time()
        s = store.Store(os.path.join(tmp, name))
        st = store.empty()
        build(st, now)
        s.save(st)
        app = TimerApp(s, clock=lambda: now)
        app.mode = mode
        app.overlay.until = 0
        setup(app)
        anim.freeze(T0 + at)
        panel_image(app.render()).save(os.path.join(outdir, name + ".png"))

    def three(st, now):
        a = store.add_timer(st, now - 100, "TEA", 180)
        b = store.add_timer(st, now - 30, "PASTA", 600)
        store.pause_timer(b, now)
        store.add_timer(st, now - 50, "LAUNDRY", 3600 + 22 * 60)
        return a

    def done(st, now):
        three(st, now)
        t = store.add_timer(st, now - 500, "EGGS", 7 * 60)
        store.tick(st, now - 50)
        return t

    def one(st, now):
        store.add_timer(st, now - 61, "A VERY LONG TIMER NAME", 25 * 60)

    def idle(st, now):
        store.add_timer(st, now, "NAP", 20 * 60, start=False)

    def many(st, now):
        for i, (n, d) in enumerate([("TEA", 180), ("EGGS", 420), ("PASTA", 600), ("RICE", 900),
                                    ("OVEN", 2400), ("NAP", 1200)]):
            store.add_timer(st, now - 10 * i, n, d)

    def watch(st, now, laps=(31.2, 62.9, 97.4, 126.0), run=True, extra=11.3):
        w = st["watch"]
        w["laps"] = list(laps)
        w["acc"] = (laps[-1] if laps else 0) + extra
        if run:
            w["run"], w["t0"], w["acc"] = True, now - w["acc"], 0.0

    def pomo(phase="work", state="run", count=2, left=14 * 60 + 23):
        def b(st, now):
            p = st["pomo"]
            p.update(phase=phase, state=state, count=count, today=count + 3,
                     day=time.strftime("%Y-%m-%d", time.localtime(now)))
            if state == "run":
                p["end"] = now + left
            else:
                p["left"] = float(left)
        return b

    nothing = lambda st, now: None
    shot("01-timers", three)
    shot("02-timers-alarm", done)
    shot("03-timer-single", one)
    shot("04-timer-ready", idle)
    shot("05-timers-many", many, lambda a: [a.key("down") for _ in range(3)])
    shot("06-timers-empty", nothing)
    shot("07-new-timer", nothing, lambda a: a.push(NewTimer()))

    def typing(a):
        a.push(NewTimer())
        a.key("ok")
        a.stack[-1].text = "4:30"
        a.stack[-1].cur = 4
    shot("08-typing-time", nothing, typing)

    def bad(a):
        typing(a)
        a.stack[-1].text = "soon"
        a.key("ok")
    shot("09-typing-bad", nothing, bad)
    shot("10-delete", three, lambda a: a.key("s3"))
    shot("11-alarm-banner", three, lambda a: a.alert("TIME'S UP: EGGS", RED, icons.BELL))
    shot("12-watch", lambda st, now: watch(st, now), mode="watch")
    shot("13-watch-idle", nothing, mode="watch")
    shot("14-watch-paused", lambda st, now: watch(st, now, laps=(), run=False, extra=83.4), mode="watch")
    shot("15-watch-hour", lambda st, now: watch(st, now, laps=(1800.0,), extra=2000.0), mode="watch")
    shot("16-laps", lambda st, now: watch(st, now), lambda a: a.push(LapList()), mode="watch")
    shot("17-pomo-work", pomo(), mode="pomo")
    shot("18-pomo-break", pomo("short", "run", 3, 3 * 60 + 5), mode="pomo")
    shot("19-pomo-long-paused", pomo("long", "pause", 4, 9 * 60), mode="pomo")
    shot("20-pomo-idle", lambda st, now: None, mode="pomo")
    shot("21-settings", nothing, lambda a: a.push(SettingsMenu()))
    shot("22-help", nothing, lambda a: a.key("help"))
    shot("23-help-new", nothing, lambda a: (a.push(NewTimer()), a.key("help")))
    shot("24-unused-key", three, lambda a: a.key("other"))
    print("wrote previews to", outdir)


def main(argv=None):
    p = argparse.ArgumentParser(prog=APP)
    p.add_argument("--preview", metavar="DIR")
    p.add_argument("--status", action="store_true")
    p.add_argument("--helper", action="store_true", help="run the background helper")
    a = p.parse_args(argv)
    if a.preview:
        preview(a.preview)
        return 0
    if a.status:
        return status()
    if a.helper:
        from .helper import main as helper_main
        return helper_main()
    from flipkit.run import logged
    return logged(run, APP)


if __name__ == "__main__":
    sys.exit(main())
