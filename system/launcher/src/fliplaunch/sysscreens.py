"""Settings pages the stock launcher has and fliplaunch didn't: system update,
ADB debug, Bluetooth, clock, battery, system info. Backends in devices.py."""

import time

from flipkit import icons
from flipkit.gfx import BLACK, DIM, GREEN, MID, ORANGE, RED, W, WHITE, fit
from flipkit.ui import AH, Confirm, ListScreen, draw_spinner, wrap

from . import devices, system


class Ask(Confirm):
    """A yes/no that only closes itself (the stock Confirm goes back home)."""
    CLOSE_ALL = False


class Poll:
    """Calls fetch() in a thread at most every `every` s; .value holds the result."""

    def __init__(self, fetch, every=2.0, value=None):
        self.fetch, self.every, self.value = fetch, every, value
        self.at, self.running = -1e9, False

    def get(self, app, force=False):
        if not self.running and (force or time.monotonic() - self.at >= self.every):
            self.running = True
            self.at = time.monotonic()

            def done(r):
                def apply(a):
                    self.running = False
                    if not isinstance(r, Exception):
                        self.value = r
                app.post(apply)
            system.background(self.fetch, done=done)
        return self.value


def run_then(app, fn, args=(), ok=None, fail="FAILED", after=None):
    """Run fn(*args) in the background; toast ok / the failure; then after(app)."""
    def done(r):
        def show(a):
            good = isinstance(r, tuple) and r and r[0] == 0
            if good and ok:
                a.toast(ok, GREEN, icons.CHECK)
            elif not good:
                msg = (r[1].splitlines() or [fail])[-1] if isinstance(r, tuple) and r[1:] and r[1] else fail
                a.alert(fit(msg.upper(), 200), RED, icons.WARN)
            if after:
                after(a)
        app.post(show)
    system.background(fn, *args, done=done)


class TextEntry:
    """Typing a line (a name, a date). Reuses the Wi-Fi password box."""

    def __new__(cls, title, label, subject, on_done, text="", min_len=1):
        from .ui import PasswordScreen
        s = PasswordScreen(subject, on_done, label=label, min_len=min_len, hidden=False,
                           text=text, action="OK")
        s.TITLE = title
        s.HELP = (("TYPE", "THE TEXT"), ("ENTER", "DONE"), ("DEL", "DELETE A LETTER"),
                  ("ESC", "CANCEL"))
        return s


class InfoScreen(ListScreen):
    """Read-only rows of (label, value), refreshed every few seconds."""

    HELP = (("UP / DOWN", "SCROLL"),)

    def __init__(self, title, fetch, every=3.0):
        super().__init__()
        self.TITLE = title
        self.poll = Poll(fetch, every, [])

    def items(self, app, st):
        rows = self.poll.get(app) or []
        if not rows:
            return [(None, "READING...", "", None)]
        from flipkit.gfx import text_width
        # The value gets what the label leaves (the kit needs room for both).
        return [(None, k, fit(str(v).upper(), max(24, W - 44 - text_width(k.upper()))), None)
                for k, v in rows]

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), None,
                ("", icons.ARROW_DOWN, "down"), None]


def battery_screen(app):
    path = getattr(app.device.battery, "path", None)
    return InfoScreen("BATTERY", lambda: devices.battery_details(path), 2.0)


def sysinfo_screen():
    return InfoScreen("SYSTEM INFO", devices.system_info, 5.0)


# ---- system update ----------------------------------------------------------------

class UpdateScreen(ListScreen):
    """The stock launcher's own updaters: package index refresh, its app
    packages, and (only from the stock launcher) the launcher itself."""

    TITLE = "SYSTEM UPDATE"
    HELP = (("OK", "ON CHECK: REFRESH LIST"),
            ("OK", "ON APPS: UPDATE THEM"),
            ("", "SAME UPDATERS AS STOCK"),
            ("ESC", "BACK, IT KEEPS GOING"))

    def __init__(self):
        super().__init__()
        self.state = Poll(lambda: {
            "apt": devices.unit_state(devices.APT_UNIT),
            "apps": devices.unit_state(devices.APPS_UNIT),
            "apps_status": devices.update_status("apps-status"),
        }, 1.5, {})
        self.debs = None
        self.counting = False
        self.started = {}                 # key -> when we started it (systemd lags a moment)

    def running(self, key):
        if time.monotonic() - self.started.get(key, -1e9) < 4:
            return True
        return (self.state.value or {}).get(key) in ("active", "activating", "deactivating")

    def busy(self):
        return super().busy()

    def count(self, app):
        if self.counting:
            return
        self.counting = True

        def done(r):
            def apply(a):
                self.counting = False
                self.debs = r if isinstance(r, list) else None
            app.post(apply)
        system.background(devices.upgradable, done=done)

    def items(self, app, st):
        s = self.state.get(app) or {}
        if self.debs is None and not self.counting and s and not self.running("apt"):
            self.count(app)
        apt_running = self.running("apt")
        if apt_running:
            check_val = "..."
        elif self.counting:
            check_val = "..."
        elif self.debs is not None:
            check_val = "%d NEW" % len(self.debs) if self.debs else "UP TO DATE"
        else:
            check_val = ""
        apps_val = ("..." if not s else
                    devices.apps_status_text(s.get("apps_status")) if s.get("apps_status") else "")
        if self.running("apps") and not apps_val:
            apps_val = "STARTING..."
        return [
            (icons.GLOBE, "CHECK", check_val, self.check),
            (icons.ARROW_DOWN, "M5 APPS", fit(apps_val, 90), self.update_apps),
            (icons.INFO, "DEBIAN", "%d" % len(self.debs) if self.debs else "",
             lambda a: a.toast("UPGRADE THEM OVER SSH: SUDO APT UPGRADE", ORANGE, icons.INFO)),
            (icons.HOME, "LAUNCHER", "IN STOCK", lambda a: a.toast(
                "OPEN THE STOCK LAUNCHER TO UPDATE IT", ORANGE, icons.INFO)),
        ]

    def draw(self, app, c, st):
        super().draw(app, c, st)
        if self.running("apt") or self.running("apps"):
            draw_spinner(c, W - 12, AH() - 10, r=4)

    def check(self, app):
        if self.running("apt"):
            return
        self.debs = None
        self.started["apt"] = time.monotonic()

        def after(a):
            self.state.get(a, force=True)
        run_then(app, devices.start_unit, (devices.APT_UNIT,), after=after)
        app.toast("REFRESHING THE PACKAGE LIST")

    def update_apps(self, app):
        if self.running("apps"):
            app.push(Ask("STOP UPDATING APPS?", "CURRENT ONE FINISHES",
                         lambda a: run_then(a, devices.stop_unit, (devices.APPS_UNIT,), ok="STOPPING")))
            return

        def go(a):
            self.started["apps"] = time.monotonic()
            run_then(a, devices.start_unit, (devices.APPS_UNIT,), ok="UPDATING APPS",
                     after=lambda b: self.state.get(b, force=True))
        app.push(Ask("UPDATE THE APPS?", "M5 APPS FROM GITHUB", go))


# ---- ADB --------------------------------------------------------------------------

class GuideScreen:
    """Numbered steps with a choice at the bottom (the stock USB-switch guide)."""

    modal = False

    def __init__(self, title, steps, ok_label, on_ok, later="LATER"):
        self.TITLE, self.steps, self.ok_label, self.on_ok, self.later = title, steps, ok_label, on_ok, later
        self.HELP = (("OK / 8", ok_label), ("ESC / 4", later))

    def busy(self):
        return False

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), None, None, None, ("OK", None, "ok")]

    def key(self, app, k):
        if k == "back":
            app.pop()
        elif k == "ok":
            app.pop()
            self.on_ok(app)

    def draw(self, app, c, st):
        c.text(W // 2, 2, self.TITLE, WHITE, align="center")
        y = 14
        for i, s in enumerate(self.steps):
            c.text(6, y, str(i + 1), ORANGE)
            c.text(16, y, fit(s, W - 20), MID)
            y += 11
        c.text(W // 2, y + 3, "OK: %s   ESC: %s" % (self.ok_label, self.later), DIM, align="center")


ADB_ON_STEPS = ("LEFT SWITCH: OTG -> USB", "USB HUB + PORTS GO OFF",
                "CABLE: TOP-RIGHT USB-C", "RESTART TO FINISH")
ADB_OFF_STEPS = ("LEFT SWITCH: USB -> OTG", "USB HUB + PORTS COME BACK",
                 "RESTART TO FINISH")


class AdbScreen(ListScreen):
    TITLE = "ADB DEBUG"
    HELP = (("OK", "ON ADB: ON / OFF"),
            ("", "NEEDS USB DEVICE MODE"),
            ("", "PAIR A COMPUTER: SEE README"),
            ("OK", "ON FORGET: REVOKE ALL"))

    def __init__(self):
        super().__init__()
        self.st = Poll(devices.adb_status, 3.0)
        self.working = False

    def items(self, app, st):
        if not devices.adb_available():
            return [(icons.WARN, "ADB HELPER NOT INSTALLED", "", None)]
        s = self.st.get(app)
        if s is None:
            return [(None, "READING...", "", None)]
        on = s["enabled"] or s["running"]
        return [
            (icons.SLIDERS, "ADB", "..." if self.working else ("ON" if s["running"] else
                                                              "ON AFTER RESTART" if s["enabled"] else "OFF"),
             lambda a: self.toggle(a, not on)),
            (None, "USB MODE", "DEVICE" if s["peripheral"] else "HOST (OTG)", None),
            (None, "PAIRED COMPUTERS", "%d" % s["hosts"], None),
            (icons.WARN, "FORGET COMPUTERS", "", lambda a: a.push(Ask(
                "FORGET ALL COMPUTERS?", "THEY MUST PAIR AGAIN",
                lambda b: run_then(b, devices.adb_forget_hosts, ok="FORGOTTEN",
                                   after=lambda c: self.st.get(c, True))))),
        ]

    def toggle(self, app, on):
        if self.working:
            return
        app.push(Ask("TURN ADB %s?" % ("ON" if on else "OFF"),
                     "MAY NEED A RESTART", lambda a: self.apply(a, on)))

    def apply(self, app, on):
        self.working = True

        def done(r):
            def show(a):
                self.working = False
                self.st.get(a, True)
                if isinstance(r, Exception):
                    a.alert("ADB: FAILED", RED, icons.WARN)
                    return
                rc, out, reboot = r
                if rc == devices.ADB_NO_HOST:
                    a.alert("PAIR A COMPUTER FIRST", RED, icons.WARN)
                elif rc != 0:
                    a.alert(fit(((out.splitlines() or ["FAILED"])[-1]).upper(), 200), RED, icons.WARN)
                elif reboot:
                    a.push(GuideScreen("ENABLE ADB" if on else "DISABLE ADB",
                                       ADB_ON_STEPS if on else ADB_OFF_STEPS,
                                       "RESTART NOW", lambda b: b.ask("reboot")))
                else:
                    a.toast("ADB " + ("ON" if on else "OFF"), GREEN, icons.CHECK)
            app.post(show)
        system.background(devices.adb_set, on, done=done)


# ---- Bluetooth ---------------------------------------------------------------------

class BluetoothScreen(ListScreen):
    TITLE = "BLUETOOTH"
    HELP = (("OK", "ON TOP ROW: ON / OFF"),
            ("OK", "ON A DEVICE: PAIR / CONNECT"),
            ("8", "SCAN FOR DEVICES"),
            ("OK", "ON NAME: RENAME THIS DEVICE"))

    def __init__(self):
        super().__init__()
        self.info = Poll(devices.bt_show, 3.0)
        self.devs = Poll(devices.bt_devices, 3.0, [])
        self.scanning = False

    def busy(self):
        return super().busy() or self.scanning

    def items(self, app, st):
        info = self.info.get(app)
        if info is None:
            return [(None, "READING..." if self.info.running or self.info.at < 0 else
                     "NO BLUETOOTH", "", None)]
        rows = [(icons.SOUND, "BLUETOOTH", "ON" if info["powered"] else "OFF", self.toggle),
                (None, "NAME", fit(info["alias"].upper(), 70), self.rename)]
        if not info["powered"]:
            return rows
        devs = self.devs.get(app) or []
        for mac, name, paired, conn in devs:
            val = "CONNECTED" if conn else "PAIRED" if paired else ""
            icon = icons.CHECK if conn else None
            rows.append((icon, name, val, lambda a, d=(mac, name, paired, conn): self.pick(a, *d)))
        rows.append((icons.GLOBE, "SCAN", "SCANNING..." if self.scanning else "", self.scan))
        return rows

    def draw(self, app, c, st):
        super().draw(app, c, st)
        if self.scanning:
            draw_spinner(c, W - 12, AH() - 10, r=4)

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("OK", None, "ok"),
                ("", icons.ARROW_DOWN, "down"), ("SCAN", None, self.scan)]

    def refresh(self, app):
        self.info.get(app, True)
        self.devs.get(app, True)

    def toggle(self, app):
        info = self.info.value or {}
        on = not info.get("powered")
        run_then(app, devices.bt_power, (on,), ok="BLUETOOTH " + ("ON" if on else "OFF"),
                 after=self.refresh)

    def rename(self, app):
        cur = (self.info.value or {}).get("alias", "")
        app.push(TextEntry("BLUETOOTH NAME", "NAME OTHERS SEE", "THIS DEVICE",
                           lambda a, t: run_then(a, devices.bt_alias, (t,), ok="RENAMED",
                                                 after=self.refresh), text=cur))

    def scan(self, app):
        if self.scanning or not (self.info.value or {}).get("powered"):
            return
        self.scanning = True

        def done(r):
            def apply(a):
                self.scanning = False
                self.refresh(a)
            app.post(apply)
        system.background(devices.bt_scan, 10, done=done)

    def pick(self, app, mac, name, paired, conn):
        if conn:
            app.push(DeviceMenu(self, mac, name, paired, conn))
        elif paired:
            app.toast("CONNECTING: " + name)
            run_then(app, devices.bt_connect, (mac,), ok="CONNECTED: " + name,
                     fail="COULDN'T CONNECT", after=self.refresh)
        else:
            app.push(PairScreen(self, mac, name))


class DeviceMenu(ListScreen):
    HELP = (("OK", "CHOOSE"),)

    def __init__(self, bt, mac, name, paired, conn):
        super().__init__()
        self.bt, self.mac, self.name = bt, mac, name
        self.TITLE = fit(name.upper(), 120)

    def items(self, app, st):
        def disc(a):
            a.pop()
            run_then(a, devices.bt_disconnect, (self.mac,), ok="DISCONNECTED", after=self.bt.refresh)

        def forget(a):
            a.pop()
            a.push(Ask("FORGET " + fit(self.name.upper(), 80) + "?", "IT MUST PAIR AGAIN",
                       lambda b: run_then(b, devices.bt_forget, (self.mac,), ok="FORGOTTEN",
                                          after=self.bt.refresh)))
        return [(None, "DISCONNECT", "", disc),
                (icons.WARN, "FORGET", "", forget),
                (None, "ADDRESS", self.mac, None)]


class PairScreen:
    """Pairing one device; shows a passkey or asks for a PIN as BlueZ requires."""

    modal = False
    HELP = (("OK / 8", "YES, IT MATCHES"),
            ("ESC", "CANCEL"))

    def __init__(self, bt, mac, name):
        self.bt, self.mac, self.name = bt, mac, name
        self.TITLE = "PAIRING"
        self.msg, self.code, self.question = "PAIRING...", None, None
        self.pairing = None
        self.started = False

    def busy(self):
        return not self.started

    def ambient(self):
        return self.pairing is not None and not self.pairing.finished

    def event(self, app, kind, value):
        def apply(a):
            if kind == "passkey":
                self.code, self.msg = value, "TYPE THIS ON THE DEVICE, THEN ENTER"
            elif kind == "confirm":
                self.code, self.question, self.msg = value, "confirm", "DOES IT SHOW THIS NUMBER?"
            elif kind in ("pin", "passkey_in"):
                a.push(TextEntry("PAIRING", "PIN OR PASSKEY FOR", self.name,
                                 lambda b, t: self.pairing.answer(t)))
                self.msg = "ENTER THE CODE"
            elif kind == "done":
                ok, why = value
                if a.stack and a.stack[-1] is self:
                    a.pop()
                if ok:
                    a.alert("PAIRED: " + self.name, GREEN, icons.CHECK)
                elif why != "CANCELLED":
                    a.alert("COULDN'T PAIR: " + why, RED, icons.WARN)
                self.bt.refresh(a)
        app.post(apply)

    def softkeys(self, app, st):
        if self.question:
            return [("NO", None, "back"), None, None, None, ("YES", None, "ok")]
        return [("", icons.BACK, "back"), None, None, None, None]

    def key(self, app, k):
        if k == "back":
            if self.question and self.pairing:
                self.pairing.answer(False)
            if self.pairing:
                self.pairing.cancel()
            else:
                app.pop()
        elif k == "ok" and self.question and self.pairing:
            self.question = None
            self.msg = "PAIRING..."
            self.pairing.answer(True)

    def draw(self, app, c, st):
        if not self.started:
            self.started = True
            self.pairing = devices.Pairing(self.mac, lambda kind, v: self.event(app, kind, v))
        c.text(W // 2, 4, fit(self.name.upper(), W - 8), WHITE, align="center")
        if self.code:
            c.text(W // 2, 20, self.code, ORANGE, align="center", scale=2)
        else:
            draw_spinner(c, W // 2, 30, r=6)
        for i, line in enumerate(wrap(self.msg, W - 10, 2)):
            c.text(W // 2, 48 + i * 9, line, MID, align="center")


# ---- clock -------------------------------------------------------------------------

class ClockScreen(ListScreen):
    TITLE = "CLOCK"
    HELP = (("OK", "ON AUTOMATIC: ON / OFF"),
            ("OK", "ON TIME: SET IT (AUTO OFF)"),
            ("OK", "ON TIME ZONE: PICK ONE"),
            ("OK", "ON RTC: SAVE / LOAD"))

    def __init__(self):
        super().__init__()
        self.clk = Poll(devices.clock, 5.0)
        self.rtc = Poll(devices.rtc_time, 1.0)

    def refresh(self, app):
        self.clk.get(app, True)
        self.rtc.get(app, True)

    def items(self, app, st):
        k = self.clk.get(app)
        rtc = self.rtc.get(app)
        if k is None:
            return [(None, "READING...", "", None)]
        auto = ("ON, SYNCED" if k["synced"] else "ON") if k["ntp"] else "OFF"
        return [
            (icons.CLOCK, "TIME", time.strftime("%H:%M:%S"), self.set_time),
            (None, "DATE", time.strftime("%a %d %b %Y").upper(), self.set_time),
            (icons.GLOBE, "AUTOMATIC", auto, lambda a: run_then(
                a, devices.set_ntp, (not k["ntp"],), ok="AUTOMATIC TIME " + ("OFF" if k["ntp"] else "ON"),
                after=self.refresh)),
            (None, "TIME ZONE", fit(k["tz"].split("/")[-1].upper().replace("_", " "), 70),
             lambda a: a.push(ZoneScreen(self))),
            (None, "RTC (UTC)", (rtc or "--")[5:16] if rtc else "--", None),
            (icons.ARROW_DOWN, "SAVE TIME TO RTC", "", lambda a: run_then(
                a, devices.rtc_from_system, ok="RTC SET", after=self.refresh)),
            (icons.ARROW_UP, "LOAD TIME FROM RTC", "", lambda a: a.push(Ask(
                "SET CLOCK FROM RTC?", "USES THE BOARD'S CLOCK", lambda b: run_then(
                    b, devices.system_from_rtc, ok="CLOCK SET", after=self.refresh)))),
        ]

    def set_time(self, app):
        k = self.clk.value or {}
        if k.get("ntp"):
            app.toast("TURN AUTOMATIC OFF FIRST")
            return

        def done(a, text):
            t = text.strip()
            try:
                time.strptime(t, "%Y-%m-%d %H:%M")
            except ValueError:
                a.alert("USE YYYY-MM-DD HH:MM", RED, icons.WARN)
                return
            run_then(a, devices.set_time, (t,), ok="TIME SET", after=self.refresh)
        app.push(TextEntry("SET TIME", "YYYY-MM-DD HH:MM", "LOCAL TIME", done,
                           text=time.strftime("%Y-%m-%d %H:%M"), min_len=16))


class ZoneScreen(ListScreen):
    """Region, then city."""

    HELP = (("UP / DOWN", "PICK"), ("OK", "CHOOSE"), ("A LETTER", "JUMP TO IT"))

    def __init__(self, clock, region=None, zones=None):
        super().__init__()
        self.clock, self.region = clock, region
        self.TITLE = (region or "TIME ZONE").upper()
        self.zones = zones
        if zones is None:
            self.zones = []
            self.loading = True
        else:
            self.loading = False

    def on_enter(self, app):
        if self.zones == [] and self.loading:
            def done(r):
                def apply(a):
                    self.loading = False
                    self.zones = r if isinstance(r, list) else []
                app.post(apply)
            system.background(devices.timezones, done=done)

    def entries(self):
        if self.region:
            return [z.split("/", 1)[1] for z in self.zones if z.startswith(self.region + "/")]
        regions = []
        for z in self.zones:
            r = z.split("/", 1)[0] if "/" in z else z
            if r not in regions:
                regions.append(r)
        return regions

    def items(self, app, st):
        if self.loading:
            return [(None, "READING...", "", None)]
        return [(None, e.replace("_", " "), "", lambda a, e=e: self.choose(a, e)) for e in self.entries()]

    def key(self, app, k):
        ch = (k.term or "").upper() if k == "other" else ""
        if len(ch) == 1 and ch.isalpha():
            ents = self.entries()
            for j in range(1, len(ents) + 1):
                i = (self.sel + j) % len(ents)
                if ents[i][:1].upper() == ch:
                    self.sel = i
                    return
        super().key(app, k)

    def choose(self, app, e):
        if self.region is None and any(z.startswith(e + "/") for z in self.zones):
            app.push(ZoneScreen(self.clock, e, self.zones))
            return
        tz = (self.region + "/" + e) if self.region else e
        while app.stack and isinstance(app.stack[-1], ZoneScreen):
            app.pop()
        run_then(app, devices.set_timezone, (tz,), ok="TIME ZONE: " + tz.upper(),
                 after=self.clock.refresh)
