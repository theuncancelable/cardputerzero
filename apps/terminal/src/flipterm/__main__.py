"""python3 -m flipterm            run on the device
python3 -m flipterm --preview DIR   render preview PNGs (works on a Mac)"""

import os
import select
import signal
import sys
import time

from flipkit.run import Settings, logged

from .app import TermApp, geometry

APP = "flipterm"
READ_BUDGET = 0.03           # s of pty reading per loop turn, so keys stay responsive
MIN_GAP = 0.04               # s between frames while output streams in


def load_app():
    settings = Settings(APP)
    cfg = settings.load()
    app = TermApp(font=int(cfg.get("size", 0) or 0))
    for k in ("sleep", "alert_sound"):
        if k in cfg:
            app.settings[k] = cfg[k]
    app.save_setting = settings.save
    return app


def run(app):
    from flipkit.device import Device

    from .display import Display
    from .keys import TermKeys
    from .term import Shell

    display = Display()
    keys = TermKeys()
    device = Device()
    app.device = device
    cols, rows = geometry(app.font)
    shell = Shell(rows, cols)
    app.attach(shell)
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    signal.signal(signal.SIGHUP, lambda *_: stop.append(1))
    next_frame = 0.0
    last_draw = 0.0
    gap = MIN_GAP
    try:
        while not stop and not app.quit:
            now = time.monotonic()
            due = next_frame
            awake = app.backlight_level() > 0
            if app.pending and awake:
                due = min(due, last_draw + gap)
            timeout = min(0.5, max(0.0, due - now), keys.rep.wait())
            keys.rescan()                            # keyboards plugged in since
            fds = list(keys.devices) + ([shell] if shell.alive else [])
            try:
                ready, _, _ = select.select(fds, [], [], timeout)
            except InterruptedError:
                ready = []
            pressed = False
            for f in ready:
                if f is shell:
                    t_end = time.monotonic() + READ_BUDGET
                    while time.monotonic() < t_end:
                        data = shell.read(8192)
                        if not data:
                            break
                        app.feed(data)
                else:
                    for k in keys.events(f):
                        app.press(k)
                        pressed = True
            for k in keys.rep.due():                 # a held key repeating
                app.press(k)
                pressed = True
            if not shell.alive:
                app.quit = True       # exit / Ctrl+D: back to the launcher
                break
            now = time.monotonic()
            if pressed or now >= next_frame or (app.pending and awake and now >= last_draw + gap):
                t0 = now
                frame = app.render()
                app.pending = False
                level = app.backlight_level()
                device.backlight.set(level)
                if level > 0:
                    display.show(app.picture(frame))
                else:
                    display.off()
                last_draw = time.monotonic()
                gap = min(0.25, max(MIN_GAP, (last_draw - t0) * 1.5))
                next_frame = last_draw + app.frame_interval
    finally:
        device.backlight.restore()
        app.shutdown()
        shell.close()
        display.close()
        keys.close()
    return 0


def main():
    if "--preview" in sys.argv:
        from .preview import previews
        out = sys.argv[sys.argv.index("--preview") + 1]
        previews(out)
        return 0
    return logged(lambda: run(load_app()), APP)


if __name__ == "__main__":
    sys.exit(main() or 0)
