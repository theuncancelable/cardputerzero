"""fliplaunch: the CardputerZero home screen.

  python3 -m fliplaunch                     run (as APPLaunch.service, via the drop-in)
  python3 -m fliplaunch --preview DIR [--root R]   render screens to PNGs (works on a Mac)
"""

import argparse
import logging
import os
import signal
import sys
import time

CACHE = os.path.expanduser("~/.cache/fliplaunch")


class Device:
    def __init__(self, brightness):
        from flipkit.device import NoDevice
        from . import system
        self.backlight = system.Backlight(brightness)
        self.battery = system.Battery()
        self.speaker = NoDevice._Spk()


def make_launcher(root, settings, preview=False):
    from . import apps
    from .appicons import IconCache
    from .ui import Launcher

    exclude = {"/usr/share/APPLaunch/bin/fliplaunch"}
    app = Launcher(lambda: apps.scan(root, exclude, check_bin=not preview),
                   IconCache(os.path.join(CACHE, "icons") if not preview
                             else os.path.join(settings.pop("_cache"), "icons")),
                   settings, preview=preview)
    app.stamp_fn = lambda: apps.stamp(root)
    if preview:                     # no dpkg on the Mac: the workspace's apps by name
        mine = {"A1 Panel", "AI Studio", "Filer", "Calculator", "Recorder", "Terminal",
                "Wiki", "Tunes", "Monitor"}
        own = frozenset(a.exec for a in app.all_apps if a.name in mine)
        app.own_fn = lambda: own
    else:
        app.own_fn = lambda: apps.own_execs(root)
    app.relayout()
    return app


def _input_stamp():
    try:
        return os.stat("/dev/input").st_mtime_ns
    except OSError:
        return None


def main_loop():
    from flipkit.keys import Keys
    from flipkit.run import Settings
    from evdev import ecodes as e
    from . import runner, system
    from .display import Display

    keymap = {e.KEY_VOLUMEUP: "volup", e.KEY_VOLUMEDOWN: "voldown", e.KEY_MUTE: "mute",
              e.KEY_BRIGHTNESSUP: "brup", e.KEY_BRIGHTNESSDOWN: "brdown"}
    repeatable = ("volup", "voldown", "brup", "brdown")

    store = Settings("fliplaunch")
    cfg = store.load()
    if "brightness" not in cfg:
        cfg["brightness"] = system.current_backlight_percent()
        store.save("brightness", cfg["brightness"])
    app = make_launcher("/usr/share/APPLaunch", cfg)
    app.save_setting = store.save
    app.device = Device(app.settings["brightness"])
    app.device.backlight.set(1.0, force=True)

    runner.become_subreaper()
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)

    # At boot the LCD driver may load after we start (/dev/fb_lcd is its udev link).
    for _ in range(60):
        if os.path.exists("/dev/fb_lcd"):
            break
        time.sleep(0.5)
    display = Display("/dev/fb_lcd" if os.path.exists("/dev/fb_lcd") else None)
    keys = Keys(keymap, repeatable)
    input_stamp = _input_stamp()
    next_frame = 0.0
    dark = False
    logging.info("ready: %d apps", len(app.apps))
    try:
        while not stop:
            wait = max(0.0, next_frame - time.monotonic())
            pressed = keys.read(min(wait, 0.5))
            for k in pressed:
                app.press(k)
            if pressed or time.monotonic() >= next_frame or app.request:
                frame = app.render()
                level = app.backlight_level()
                if level > 0 and not app.device.backlight.level:
                    display.invalidate()                      # waking up: send it all
                app.device.backlight.set(level)
                if level > 0:
                    display.show(frame, app.hires_layer())
                    dark = False
                elif not dark:                                # black once, then nothing
                    display.clear()
                    dark = True
                next_frame = time.monotonic() + app.frame_interval
            runner.reap()
            # A keyboard plugged in or paired later (USB, Bluetooth) appears here.
            stamp = _input_stamp()
            if stamp != input_stamp:
                input_stamp = stamp
                keys.close()
                keys = Keys(keymap, repeatable)

            req, app.request = app.request, None
            if not req:
                continue
            if req[0] == "launch":
                entry = req[1]
                app.set_setting("last", entry.exec)
                for _ in range(10):                           # let the banner open
                    if not app.overlay.moving:
                        break
                    time.sleep(0.03)
                    display.show(app.render())
                keys.close()                                  # the app has the keyboard now
                try:
                    runner.run(entry.exec)
                except Exception:
                    logging.exception("launch failed")
                # Back home: fresh keyboard list (ZeroDesk adds and removes its
                # virtual one), a whole frame, our brightness, a rescan (the App
                # Store may have changed the list).
                keys = Keys(keymap, repeatable)
                display.invalidate()
                app.overlay.dismiss()
                app.overlay.until = 0
                app.wake()
                app.device.backlight.set(1.0, force=True)
                app.rescan(force=True)
                next_frame = 0.0
            elif req[0] in ("stock", "uninstall"):
                if req[0] == "uninstall":
                    system.uninstall_dropin()
                keys.close()
                display.clear()
                display.close()
                system.exec_stock()                            # doesn't return
            elif req[0] in ("reboot", "poweroff"):
                app.toast("RESTARTING..." if req[0] == "reboot" else "POWERING OFF...")
                display.show(app.render())
                system.power(req[0])
    finally:
        keys.close()
        try:
            display.clear()
        except Exception:
            pass
    return 0


def preview(outdir, root):
    """Render the main screens to PNGs from a copy of /usr/share/APPLaunch."""
    from flipkit import anim, icons
    from flipkit.gfx import GREEN
    from flipkit.device import NoDevice
    from . import ui
    from .display import panel_image

    os.makedirs(outdir, exist_ok=True)
    T0 = 1000.0

    def shot(name, setup, style="theme", sel=0, wifi=(True, 3), info=None):
        anim.freeze(T0)
        app = make_launcher(root, {"icons": style, "_cache": os.environ.get("TMPDIR", "/tmp") + "/fliplaunch-preview", "brightness": 60}, preview=True)
        app.device = NoDevice(battery=(76, ""))
        app.wifi = wifi
        app.sel = sel
        if sel >= len(app.apps):            # past MY APPS: the shelf of the other apps
            app.folder = None
            app.apps = app.layout()
            app.sel = min(sel, len(app.apps) - 1)
        app.info.update(info or {"volume": (35, False), "ssid": "HomeNet", "ip": "192.168.1.226"})
        setup(app)
        anim.freeze(T0 + 1.0)
        app.render()
        anim.freeze(T0 + 2.0)                      # settled: no tweens or wipes left
        frame = app.render()
        panel_image(frame, app.hires_layer()).save(os.path.join(outdir, name + ".png"))
        anim.freeze(None)
        return app

    def nets(a):
        s = ui.WifiScreen()
        s.on_enter = lambda app: None
        s.nets = [("HomeNet", 92, "psk", True), ("eduroam", 85, "eap", False),
                  ("NetComm 2989", 64, "psk", False), ("Cafe Guest", 40, "", False)]
        s.known = {"HomeNet": "HomeNet", "Hotspot": "Hotspot"}
        s.sel = 2
        a.push(s)

    def pw(a):
        s = ui.PasswordScreen("NetComm 2989", None)
        s.text = "Hunter2pass"
        a.push(s)

    shot("1-home-theme", lambda a: None, "theme", sel=0)
    shot("2-home-colour", lambda a: None, "color", sel=0)
    shot("4-home-page2", lambda a: None, "theme", sel=13)
    shot("5-opening", lambda a: a.open(a.apps[a.sel]), "theme", sel=21)
    shot("6-settings", lambda a: a.push(ui.SettingsMenu()), "theme")
    shot("7-wifi", nets, "theme")
    shot("8-password", pw, "theme")

    def ent(a):
        s = ui.EnterpriseScreen("eduroam", None)
        s.identity, s.password = "me@uni.edu", "secret"
        a.push(s)
    shot("17-enterprise", ent, "theme")
    shot("9-volume", lambda a: a.show_volume((40, False)), "theme", sel=3, wifi=(False, 0))
    def arrange(a, picked):
        a.settings["hidden"] = [a.all_apps[2].exec, a.all_apps[6].exec]
        a.start_arranging()
        a.overlay.until = 0
        a.sel, a.picked = 3, picked

    shot("11-arrange", lambda a: arrange(a, False), "theme")
    shot("12-arrange-moving", lambda a: arrange(a, True), "theme")
    shot("13-settings-arrange", lambda a: (a.push(ui.SettingsMenu()), a.stack[-1].__setattr__("sel", 8)))
    shot("13c-settings-sounds", lambda a: (a.push(ui.SettingsMenu()), a.stack[-1].__setattr__("sel", 3)))
    shot("13b-settings-theme", lambda a: (a.push(ui.SettingsMenu()), a.stack[-1].__setattr__("sel", 7)))
    shot("13d-settings-autooff", lambda a: (a.push(ui.SettingsMenu()), a.stack[-1].__setattr__("sel", 5)))
    from flipkit.keys import Key
    shot("14-help", lambda a: a.key(Key("help")))
    shot("15-help-arrange", lambda a: (arrange(a, False), a.key(Key("help"))))
    shot("16-help-settings", lambda a: (a.push(ui.SettingsMenu()), a.key(Key("help"))))
    shot("10-stock", lambda a: (a.push(ui.SettingsMenu()), a.stack[-1].__setattr__("sel", 15),
                                a.push(ui.Confirm("OPEN STOCK LAUNCHER?", "UNTIL NEXT RESTART", None))))
    from . import sysscreens as ss
    from . import devices
    devices.adb_available = lambda: True

    def fixed(poll, value):
        poll.value, poll.at = value, 1e18          # no fetching in a preview

    def pushed(screen, setup=None, sel=0):
        def go(a):
            if setup:
                setup(screen)
            screen.sel = sel
            a.push(screen)
        return go

    shot("18-settings-new", lambda a: (a.push(ui.SettingsMenu()), a.stack[-1].__setattr__("sel", 12)))
    shot("19-bluetooth", pushed(ss.BluetoothScreen(), lambda s: (
        fixed(s.info, {"powered": True, "discoverable": False, "alias": "cp0"}),
        fixed(s.devs, [("AA:BB:CC:DD:EE:01", "Keychron K3", True, True),
                       ("AA:BB:CC:DD:EE:02", "JBL Go 3", True, False),
                       ("AA:BB:CC:DD:EE:03", "Pixel Buds", False, False)])), sel=2))
    pair = ss.PairScreen(None, "AA", "Keychron K3")
    pair.started, pair.code, pair.msg = True, "482913", "TYPE THIS ON THE DEVICE, THEN ENTER"
    shot("20-pairing", lambda a: a.push(pair))
    shot("21-clock", pushed(ss.ClockScreen(), lambda s: (
        fixed(s.clk, {"tz": "Australia/Sydney", "ntp": True, "synced": True, "rtc_local": False}),
        fixed(s.rtc, "2026-11-30 00:53:04"))))
    shot("22-battery", pushed(ss.InfoScreen("BATTERY", None), lambda s: fixed(s.poll, [
        ("CHARGE", "89%"), ("STATE", "DISCHARGING"), ("VOLTAGE", "4.00 V"),
        ("CURRENT", "-282 MA"), ("POWER", "-1.13 W"), ("TEMPERATURE", "35.4 C")])))
    shot("23-update", pushed(ss.UpdateScreen(), lambda s: (
        fixed(s.state, {"apt": "inactive", "apps": "active", "apps_status": "downloading:3:9:x:1:0"}),
        setattr(s, "debs", ["a"] * 12))))
    shot("24-adb", pushed(ss.AdbScreen(), lambda s: fixed(s.st, {
        "peripheral": True, "running": False, "enabled": False, "hosts": 0})))
    shot("25-adb-guide", lambda a: a.push(ss.GuideScreen("ENABLE ADB", ss.ADB_ON_STEPS, "RESTART", None)))
    for i, (t, d) in enumerate([("TURN ADB OFF?", "MAY NEED A RESTART"),
                                ("STOP UPDATING APPS?", "CURRENT ONE FINISHES"),
                                ("FORGET ALL COMPUTERS?", "THEY MUST PAIR AGAIN"),
                                ("SET CLOCK FROM RTC?", "USES THE BOARD'S CLOCK"),
                                ("FORGET LONGDEVICENAME?", "IT MUST PAIR AGAIN")]):
        shot("27-ask-%d" % i, lambda a, t=t, d=d: a.push(ss.Ask(t, d, None)))
    def other_shelf(a):
        a.sel = 5
        a.key(Key("down"))
    shot("28-group-home", lambda a: None)
    shot("29-group-other", other_shelf)
    shot("30-group-menu", lambda a: (a.start_arranging(), a.__setattr__("sel", 2),
                                     a.overlay.dismiss(), a.push(ui.GroupMenu(a.apps[2]))))
    shot("31-group-carry", lambda a: (a.start_arranging(), a.overlay.dismiss(),
                                      a.__setattr__("sel", 5), a.key(Key("ok")),
                                      a.key(Key("down"))))
    shot("26-sysinfo", pushed(ss.InfoScreen("SYSTEM INFO", None), lambda s: fixed(s.poll, [
        ("MODEL", "PI CM0 REV 1.0"), ("DEBIAN", "13.2 TRIXIE"),
        ("KERNEL", "6.12.47"), ("UPTIME", "1 H 05 MIN"),
        ("MEMORY", "188/416 MB FREE"), ("STORAGE", "9.8/29 GB FREE")])))
    print("wrote previews to", outdir)


def main(argv=None):
    p = argparse.ArgumentParser(prog="fliplaunch")
    p.add_argument("--preview", metavar="DIR")
    p.add_argument("--root", default="/usr/share/APPLaunch")
    a = p.parse_args(argv)
    if a.preview:
        preview(a.preview, a.root)
        return 0
    return main_loop()


def logged():
    os.makedirs(CACHE, exist_ok=True)
    logging.basicConfig(filename=os.path.join(CACHE, "fliplaunch.log"), level=logging.INFO,
                        format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("flipkit.keys").setLevel(logging.WARNING)    # no key log on a launcher
    logging.info("start pid=%d argv=%s", os.getpid(), sys.argv[1:])
    try:
        return main()
    except BaseException:
        logging.exception("crash")
        raise


if __name__ == "__main__":
    sys.exit(logged())
