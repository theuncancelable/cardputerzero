"""A1 Panel: Bambu Lab A1 remote for the CardputerZero, via Home Assistant.

  a1panel              run on the device
  a1panel --demo       run with a sample printer (no Home Assistant)
  a1panel --discover   print which Home Assistant entities were found
  a1panel --preview D  render every screen to PNGs in D (works on a Mac too)
"""

import argparse
import json
import os
import sys
import threading
import time

CONFIG_DIR = os.path.expanduser(os.environ.get("A1PANEL_CONFIG", "~/.config/a1panel"))
DEFAULT_URLS = ["http://homeassistant.local:8123"]


def load_config():
    cfg = {}
    try:
        with open(os.path.join(CONFIG_DIR, "config.json")) as f:
            cfg = json.load(f)
    except FileNotFoundError:
        pass
    token = None
    try:
        with open(os.path.join(CONFIG_DIR, "token")) as f:
            token = f.read().strip() or None
    except FileNotFoundError:
        pass
    return cfg, token


def make_live_source(cfg, token):
    from .ha import HomeAssistant
    from .sources import LiveSource

    wake = threading.Event()
    holder = {}
    ha = HomeAssistant(cfg.get("urls") or DEFAULT_URLS, token,
                       on_change=lambda eid: holder["src"].changed(eid))
    src = LiveSource(ha, cfg.get("entities"), on_change=wake.set)
    holder["src"] = src
    ha.start()
    return src, wake


def save_setting(key, value):
    """Remember a setting (e.g. the soft-key bar) in config.json."""
    path = os.path.join(CONFIG_DIR, "config.json")
    try:
        with open(path) as f:
            cfg = json.load(f)
    except (FileNotFoundError, ValueError):
        cfg = {}
    cfg[key] = value
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, path)


def run(source, wake):
    from flipkit.run import run as run_app

    from . import ui
    from .keys import KEYMAP

    cfg = load_config()[0]
    ui.set_softkeys(cfg.get("softkeys", True))
    app = ui.App(source)
    app.save_setting = save_setting
    app.settings.update({k: cfg[k] for k in ("sleep", "alert_sound", "dismissed") if k in cfg})
    run_app(app, wake, KEYMAP)


def _edited_temps(screen):
    screen.vals = [250, 70]     # as if PETG was picked: values shown changed, OK SET lit
    screen.sel = 1
    return screen


class _NoFrameCamera:
    status = "STARTING CAMERA"
    frame = None
    frame_at = 0.0

    def start(self):
        pass

    def stop(self):
        pass


def _no_frame(screen):
    screen.on_enter = lambda app: setattr(screen, "feed", _NoFrameCamera())
    return screen


HMS_SAMPLE = [
    ("0700_2000_0002_0001", "Filament has run out. Please load new filament.", "serious"),
    ("0300_0D00_0001_0003", "The nozzle temperature is abnormal; the sensor may be disconnected.", "common"),
]


def preview(outdir):
    """Render each screen with sample data to PNG files."""
    from PIL import Image

    from . import printer
    from flipkit.gfx import panel_image
    from .sources import DemoSource
    from .ui import (AmsScreen, App, CameraScreen, Confirm, ControlsMenu, ErrorsScreen, ExtrudeScreen,
                     FanMenu, FilamentMenu, InfoScreen, PlateScreen, Menu, MoveScreen, SettingsMenu,
                     SkipScreen, SpeedMenu, TempScreen)

    from flipkit import anim

    os.makedirs(outdir, exist_ok=True)
    T0 = 1000.0
    anim.freeze(T0)       # every screen is built at T0 and drawn 1s later, when settled

    def save(name, app):
        # Place the safe area on the full panel, exactly as the device shows it.
        anim.freeze(T0 + 1.0)
        panel_image(app.render()).save(os.path.join(outdir, name + ".png"))
        anim.freeze(T0)

    from . import icons

    def state(**changes):
        s = printer.demo_state(0)
        for k, v in changes.items():
            setattr(s, k, v)
        return s

    def make(st=None, screen=None, hints=False, problem=None, alert=None):
        class Src(DemoSource):
            def problem(self):
                return problem
        app = App(Src(st or state(), frozen=True))
        if not hints:
            app.overlay.until = 0
        if alert:
            from flipkit import gfx
            text, color, icon = alert
            app.overlay.show(text, 5, getattr(gfx, color), getattr(icons, icon))
            app.overlay.t_in = T0 - 1
        if screen:
            app.stack.append(screen)
            if hasattr(screen, "on_enter"):
                screen.on_enter(app)
        return app

    def cleared(app):                       # the check key pressed on a finished print
        app.save_setting = lambda k, v: None
        app.dismiss(app.source.state())
        return app

    cold = dict(nozzle=26.0, nozzle_target=0, bed=24.0, bed_target=0)
    shots = {
        "01-printing": make(),
        "02-printing-hints": make(hints=True),
        "03-paused": make(state(status="PAUSED")),
        "04-preparing": make(state(status="PREPARING", progress=0, remaining_min=None,
                                   stage="auto bed leveling", layer=0)),
        "04b-starting": make(state(status="PRINTING", progress=0, remaining_min=None,
                                   stage="", layer=0)),
        "05-finished": make(state(status="FINISHED", progress=100, remaining_min=0, **cold)),
        "05b-finished-cleared": cleared(make(state(status="FINISHED", progress=100, remaining_min=0, **cold))),
        "06-failed": make(state(status="FAILED", error="FILAMENT RUNOUT", **cold)),
        "07-idle": make(state(status="IDLE", file="", layer=None, **cold)),
        "08-offline": make(state(status="OFFLINE", file="", layer=None, nozzle=None,
                                 nozzle_target=None, bed=None, bed_target=None, trays=[],
                                 light=None, speed="")),
        "09-menu": make(screen=Menu()),
        "10-menu-paused": make(state(status="PAUSED"), screen=Menu()),
        "11-menu-idle": make(state(status="IDLE", file="", layer=None, **cold), screen=Menu()),
        "12-speed": make(screen=SpeedMenu(state())),
        "13-confirm": make(screen=Confirm("STOP PRINT?", "CAN'T BE UNDONE", lambda a: None)),
        "24-temps": make(screen=TempScreen(state())),
        "25-temps-edited": make(screen=_edited_temps(TempScreen(state()))),
        "26-camera": make(screen=CameraScreen()),
        "27-camera-starting": make(screen=_no_frame(CameraScreen())),
        "28-controls": make(screen=ControlsMenu()),
        "29-fan": make(screen=FanMenu(state())),
        "30-move": make(state(status="IDLE", file="", layer=None, **cold), screen=MoveScreen()),
        "31-move-busy": make(screen=MoveScreen()),
        "32-extrude": make(state(status="IDLE", file="", layer=None, **cold), screen=ExtrudeScreen()),
        "33-filament": make(state(status="IDLE", file="", layer=None, **cold), screen=FilamentMenu()),
        "34-info": make(screen=InfoScreen()),
        "35-plate": make(screen=PlateScreen()),
        "36-plate-finished": make(state(status="FINISHED", progress=100, remaining_min=0, skipped=set(), **cold),
                                screen=PlateScreen()),
        "37-plate-no-picture": make(state(cover_at="", objects={}), screen=PlateScreen()),
        "38-skip": make(screen=SkipScreen()),
        "39-skip-confirm": make(screen=Confirm("SKIP THIS OBJECT?", "CALIBRATION CUBE", lambda a: None)),
        "40-errors": make(state(errors=HMS_SAMPLE, error=HMS_SAMPLE[0][1]), screen=ErrorsScreen()),
        "41-status-error": make(state(status="PAUSED", stage="paused filament runout",
                                      errors=HMS_SAMPLE, error=HMS_SAMPLE[0][1])),
        "46-status-old-hms": make(state(errors=HMS_SAMPLE)),
        "42-menu-errors": make(state(errors=HMS_SAMPLE, error=HMS_SAMPLE[0][1]), screen=Menu()),
        "43-settings": make(screen=SettingsMenu()),
        "44-alert-finished": make(state(status="FINISHED", progress=100, remaining_min=0, **cold), alert=(
            "PRINT FINISHED", "GREEN", "CHECK")),
        "45-alert-paused": make(state(status="PAUSED", stage="paused filament runout"), alert=(
            "PAUSED: FILAMENT RUNOUT", "ORANGE", "PAUSE")),
        "14-ams": make(screen=AmsScreen()),
        "15-no-ams": make(state(trays=[]), screen=AmsScreen()),
        "15b-external-spool": make(state(trays=[printer.Tray((250, 250, 250), "PLA", "Bambu PLA Basic", True, False, True)]), screen=AmsScreen()),
        "16-no-token": make(problem=("NO TOKEN", "SAVE AN HA TOKEN TO\n~/.CONFIG/A1PANEL/TOKEN")),
        "17-connecting": make(problem=("CONNECTING", "LOADING PRINTER...")),
        "18-no-connection": make(problem=("NO CONNECTION", "CAN'T REACH HOME ASSISTANT\nRETRYING...")),
        "19-no-printer": make(problem=("NO PRINTER FOUND", "IS THE BAMBU LAB\nINTEGRATION SET UP?")),
    }
    toast = make()
    toast.toast("PAUSE SENT", color=(120, 220, 90), icon=icons.CHECK)
    shots["20-toast-ok"] = toast
    err = make()
    err.toast("STOP FAILED: 500", color=(255, 64, 48), icon=icons.WARN)
    shots["21-toast-error"] = err
    route = make()
    route.toast("CONNECTED VIA WEB", icon=icons.GLOBE)
    shots["22-toast-route"] = route
    for f in os.listdir(outdir):
        if f.endswith(".png"):
            os.remove(os.path.join(outdir, f))
    for name, a in shots.items():
        save(name, a)
    # One contact sheet with every screen, for reviewing at a glance.
    files = sorted(f for f in os.listdir(outdir) if f[0].isdigit())
    tiles = [Image.open(os.path.join(outdir, f)) for f in files]
    tw, th = tiles[0].size
    cols = 3
    sheet = Image.new("RGB", (cols * (tw + 8) + 8, ((len(tiles) + cols - 1) // cols) * (th + 8) + 8),
                      (40, 40, 40))
    for i, t in enumerate(tiles):
        sheet.paste(t, (8 + (i % cols) * (tw + 8), 8 + (i // cols) * (th + 8)))
    sheet.save(os.path.join(outdir, "all-screens.png"))
    # The same screens with the soft-key bar off, for comparing.
    from . import ui
    ui.set_softkeys(False)
    off = {"b1-printing": make(), "b2-idle": make(state(status="IDLE", file="", layer=None, **cold)),
           "b3-menu": make(screen=Menu()), "b4-temps": make(screen=TempScreen(state())),
           "b5-camera": make(screen=CameraScreen()), "b6-move": make(state(status="IDLE", **cold), screen=MoveScreen())}
    for name, a in off.items():
        save(name, a)
    ui.set_softkeys(True)
    pairs = [("01-printing", "b1-printing"), ("07-idle", "b2-idle"), ("09-menu", "b3-menu"),
             ("24-temps", "b4-temps"), ("26-camera", "b5-camera"), ("30-move", "b6-move")]
    tiles = [(Image.open(os.path.join(outdir, a + ".png")), Image.open(os.path.join(outdir, b + ".png")))
             for a, b in pairs]
    tw, th = tiles[0][0].size
    sheet = Image.new("RGB", (2 * (tw + 8) + 8, len(tiles) * (th + 8) + 8), (40, 40, 40))
    for i, (with_bar, without) in enumerate(tiles):
        sheet.paste(with_bar, (8, 8 + i * (th + 8)))
        sheet.paste(without, (16 + tw, 8 + i * (th + 8)))
    sheet.save(os.path.join(outdir, "compare-bar.png"))
    print("wrote %d screens to %s" % (len(shots) + len(off), outdir))


def export_gifs(outdir):
    """Record the animations to GIFs at device size, by stepping a frozen clock."""
    from PIL import Image

    from flipkit import anim

    from . import printer
    from flipkit.gfx import panel_image
    from .sources import DemoSource
    from .ui import App

    os.makedirs(outdir, exist_ok=True)
    T0 = 2000.0

    def record(name, state, script, seconds, fps=30, hints=False):
        anim.freeze(T0)
        app = App(DemoSource(state, frozen=True))
        if not hints:
            app.overlay.until = 0
        frames, steps = [], int(seconds * fps)
        pending = sorted(script)
        for i in range(steps + 1):
            t = i / fps
            while pending and pending[0][0] <= t:
                anim.freeze(T0 + pending[0][0])
                app.key(pending.pop(0)[1])
            anim.freeze(T0 + t)
            frames.append(panel_image(app.render()))
        frames[0].save(os.path.join(outdir, name + ".gif"), save_all=True,
                       append_images=frames[1:], duration=int(1000 / fps), loop=0, disposal=1)

    printing = printer.demo_state(0)
    heat = printer.demo_state(0)
    heat.status, heat.progress, heat.remaining_min, heat.stage = "PREPARING", 0, None, "heatbed preheating"
    heat.nozzle, heat.bed = 140.0, 38.0

    # Menu: slide in, move down twice (keys sink and spring back), open speed, back out.
    record("1-menu", printing, [(0.4, "ok"), (1.0, "down"), (1.4, "down"), (1.8, "down"),
                                (2.3, "ok"), (3.0, "back"), (3.5, "back")], 4.2)
    # Stop dialog: drops in, switch to YES and back to NO, cancel.
    record("2-dialog", printing, [(0.3, "ok"), (0.8, "down"), (1.3, "ok"), (2.2, "right"),
                                  (2.7, "left"), (3.3, "back"), (3.8, "back")], 4.4)
    # Hint tray sliding down and back up, then a message.
    record("3-tray", printing, [(0.2, "other"), (4.6, "light")], 7.0, fps=20)
    # Live animations: stripes on the progress track, ticking clock.
    record("4-printing", printing, [], 3.0, fps=8)
    # Warming up: pulsing heater icons and moving heat waves.
    record("5-heating", heat, [], 2.0, fps=8)
    anim.freeze(None)
    print("wrote 5 GIFs to %s" % outdir)


def discover_cmd(cfg, token):
    src, wake = make_live_source(cfg, token)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and not (src.ha.ready and src.mapping):
        if src.ha.error in ("TOKEN REJECTED",):
            break
        time.sleep(0.2)
    print("connected via:", src.ha.url, "(%s)" % src.ha.route, "error:", src.ha.error)
    for role in sorted(src.mapping):
        print("  %-14s %s" % (role, src.mapping[role]))
    for t in src.trays:
        print("  %-14s %s" % ("tray", t))
    st = src.state()
    print("state:", st)
    src.ha.stop()


def main(argv=None):
    p = argparse.ArgumentParser(prog="a1panel")
    p.add_argument("--demo", action="store_true")
    p.add_argument("--discover", action="store_true")
    p.add_argument("--preview", metavar="DIR")
    p.add_argument("--gif", metavar="DIR")
    a = p.parse_args(argv)

    if a.gif:
        export_gifs(a.gif)
        return 0
    if a.preview:
        preview(a.preview)
        return 0
    cfg, token = load_config()
    if a.discover:
        if not token:
            print("no token in %s/token" % CONFIG_DIR, file=sys.stderr)
            return 1
        discover_cmd(cfg, token)
        return 0
    if a.demo or cfg.get("demo"):
        from .sources import DemoSource
        wake = threading.Event()
        run(DemoSource(), wake)
        return 0
    if not token:
        from .sources import DemoSource

        class NoToken(DemoSource):
            def problem(self):
                return ("NO TOKEN", "SAVE AN HA TOKEN TO\n~/.CONFIG/A1PANEL/TOKEN")
        run(NoToken(), threading.Event())
        return 0
    src, wake = make_live_source(cfg, token)
    try:
        run(src, wake)
    finally:
        src.ha.stop()
    return 0


def _logged_main():
    """Launchers discard output, so log start-up and crashes to a file."""
    import logging
    import traceback

    log_dir = os.path.expanduser("~/.cache/a1panel")
    os.makedirs(log_dir, exist_ok=True)
    logging.basicConfig(filename=os.path.join(log_dir, "a1panel.log"), level=logging.INFO,
                        format="%(asctime)s %(message)s")
    logging.info("start argv=%s fb=%s home=%s", sys.argv[1:],
                 os.environ.get("APPLAUNCH_LINUX_FBDEV_DEVICE"), os.environ.get("HOME"))
    try:
        rc = main()
        logging.info("exit rc=%s", rc)
        return rc
    except BaseException:
        logging.error("crash:\n%s", traceback.format_exc())
        raise


if __name__ == "__main__":
    sys.exit(_logged_main())
