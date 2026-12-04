"""Screens, drawn on the W x H safe-area canvas (2x on the device).

Layout follows a fixed grid so every screen lines up the same way:
rows of 7px text on a 10px pitch, one right column at X_COL, and icons
centred on the text they label (Canvas.label).

Depth: light comes from the top-left. Keys are raised (lit top-left edge,
shaded bottom-right edge, drop shadow); the selected key is pressed in.
Wells such as the progress track are cut into the surface.

Animation: screens wipe in and out under a lit edge, dialogs unfold from a
line, keys sink and spring back, messages unfold as a banner mid-screen, and the
percentage counts to new values. While printing, stripes flow along the
progress track, heaters pulse while warming up and the clock ticks. The app
only draws fast while something is moving (see App.frame_interval).

No permanent header or toolbar: hints and messages show as a banner in the
middle of the screen for a few seconds; any key puts it away.
"""

import dataclasses
import math
import time

import flipkit.ui as kit
from flipkit import anim
from flipkit.anim import Tween, ease_out, now, since
from flipkit.gfx import (BLACK, DIM, DROP, GREEN, H, HI, KEY, KEY_HI, KEY_SH, MID, ORANGE, RED, SH, W,
                         WHITE, Canvas, fit, lerp, text_width)
from flipkit.ui import (AH, ALERT_SECONDS, BAR_H, FLASH, HINT_SECONDS, PRESS, SLOT, SOFT_W,
                        TOAST_SECONDS, UNFOLD, WIPE, ListScreen, draw_softkeys, draw_spinner, wrap)

from . import icons
from .printer import ACTIVE

# ---- soft-key bar ----
# The kit draws it; the status screen packs its rows tighter while it's on.
# It can be switched off in the menu.
SOFTKEYS = True


# ---- layout grid (status screen) ----
# Four bands with clear air between them: two small text lines, the number
# block, the progress bar, and the temperatures. With the soft-key bar the
# same bands are packed into the shorter area.
GRIDS = {
    False: dict(Y_LINE1=1, Y_LINE2=11, Y_BIG=23, Y_TIME=26, Y_BAR=49, Y_TEMPS=61),
    True: dict(Y_LINE1=0, Y_LINE2=9, Y_BIG=19, Y_TIME=22, Y_BAR=43, Y_TEMPS=53),
}
X_COL = 74       # right column: time left, stage


def set_softkeys(on):
    global SOFTKEYS
    SOFTKEYS = bool(on)
    kit.set_softkeys(SOFTKEYS)
    globals().update(GRIDS[SOFTKEYS])


set_softkeys(True)

HELP = (                       # Fn+H on the status screen
    ("OK  M", "MENU"),
    ("P", "PAUSE / RESUME"),
    ("V", "CAMERA"),
    ("T", "TEMPERATURES"),
    ("O", "PLATE PICTURE"),
    ("L", "LIGHT ON / OFF"),
    ("A", "FILAMENT"),
    ("I", "PRINT INFO"),
    ("D", "CLEAR A FINISHED PRINT"),
)
BIG_WORD = {"IDLE", "FAILED", "OFFLINE"}   # statuses shown as one big word mid-screen
SLEEP_CHOICES = (60, 120, 300, 0)   # screen off after this many idle seconds (0: never)


def fmt_minutes(m):
    if m is None:
        return "--"
    m = int(round(m))
    if m < 1:
        return "<1M"
    h, m = divmod(m, 60)
    return "%dH%02dM" % (h, m) if h else "%dM" % m


def fmt_temp(v):
    return "--" if v is None else "%d" % round(v)


def speed_label(s):
    return (s or "").replace("_", " ").upper()


def heating(cur, tgt):
    return bool(tgt) and cur is not None and cur < tgt - 3


class App(kit.App):
    TITLE = "A1 PANEL KEYS"
    HELP = HELP

    def __init__(self, source):
        self.source = source          # LiveSource or DemoSource
        super().__init__()
        self.prog = Tween(None, 0.6)  # displayed percentage, counts toward the real one
        self._route = ""
        self._problem = None          # (title, detail) when there's no printer to show
        self._prev = None             # (status, errors) last seen, to notice changes
        self._sent = {}               # action -> when we sent it (our own pause isn't news)
        self._low_batt = None         # lowest battery warning given so far
        self.cleared = set()          # error messages put away (code, or text if no code)
        # On the status screen the banner sits between the second text line and
        # the temperatures, so it covers the numbers but nothing is cut.
        self.overlay.band = lambda: (Y_LINE2 + 8, Y_TEMPS)

    def state(self):
        """The printer's state, minus error messages that were put away, and a
        finished (or failed) print shown as READY once it's been cleared."""
        st = self.source.state()
        if self.is_dismissed(st):
            st = dataclasses.replace(st, status="IDLE", file="", progress=None)
        if not self.cleared:
            return st
        errors = [e for e in st.errors if error_key(e) not in self.cleared]
        error = "" if st.error in self.cleared else st.error
        if errors == st.errors and error == st.error:
            return st
        return dataclasses.replace(st, errors=errors, error=error)

    # A finished print stays at 100% for as long as the printer says "finish"
    # (until the next print, on an A1). The check key clears it to READY; it
    # comes back by itself with the next print, and survives a restart.
    def is_dismissed(self, st):
        return (st.status in ("FINISHED", "FAILED")
                and self.settings.get("dismissed") == [st.status, st.file])

    def dismiss(self, st):
        if st.status in ("FINISHED", "FAILED") and not self.is_dismissed(st):
            self.set_setting("dismissed", [st.status, st.file])

    def clear_errors(self):
        self.cleared |= {error_key(e) for e in all_errors(self.source.state())}

    # ---- kit hooks --------------------------------------------------------------

    def update(self, st):
        self._problem = self.source.problem()
        raw = self.source.state()
        if self.settings.get("dismissed") and raw.status not in ("FINISHED", "FAILED", "OFFLINE"):
            self.set_setting("dismissed", None)      # a new print: the next finish shows again
        self.prog.set(st.progress)
        self._watch(st, self._problem)
        self._check_battery()
        # Say which route we're on whenever it changes (LAN = direct, WEB = remote).
        route = self.source.route_text()
        if route and route != self._route and route != "DEMO":
            self.toast("CONNECTED VIA " + route, icon=self.source.route_icon())
        self._route = route

    def draw_home(self, c, st):
        if self._problem:
            draw_problem(c, self._problem)
        else:
            draw_status(c, st, self)

    def home_softkeys(self, st):
        if self.source.problem():
            return [None, None, None, None, None]
        pause = None
        if st.active:
            pause = ("", icons.PLAY, "pause") if st.status == "PAUSED" else ("", icons.PAUSE, "pause")
        last = ("", icons.BULB, "light") if st.light is not None else None
        if st.file and (st.active or st.status in ("FINISHED", "FAILED")):
            last = ("PIC", None, "plate")         # while printing: the plate picture (light is in CAM)
        done = ("", icons.CHECK, "dismiss") if st.status in ("FINISHED", "FAILED") else None
        return [("MENU", None, "menu"),
                ("CAM", None, "camera") if self.source.can("camera") else None,
                ("TEMP", None, "temps") if self.source.can("temps") else None,
                pause or done or ("INFO", None, "info"),
                last]

    def home_key(self, k):
        st = self.source.state()
        if k in ("ok", "menu"):
            self.push(Menu())
        elif k == "pause" and st.active:
            self.toggle_pause(st)
        elif k == "light":
            self.toggle_light(st)
        elif k == "ams":
            self.push(AmsScreen())
        elif k == "camera" and self.source.can("camera"):
            self.push(CameraScreen())
        elif k == "temps" and self.source.can("temps"):
            self.push(TempScreen(st))
        elif k == "info":
            self.push(InfoScreen())
        elif k == "plate" and st.file:
            self.push(PlateScreen())
        elif k == "dismiss" and st.status in ("FINISHED", "FAILED"):
            self.dismiss(st)
            self.prog = Tween(None, 0.6)
        else:
            super().home_key(k)       # ESC twice quits; anything else points to Fn+H

    def busy(self):
        return self.prog.busy

    def ambient(self, st, screen):
        problem = self._problem
        if screen:
            return False
        if problem:
            return problem[0] in ("CONNECTING", "RECONNECTING")
        return (st.status in ("PRINTING", "PAUSED", "PREPARING")
                or heating(st.nozzle, st.nozzle_target) or heating(st.bed, st.bed_target))

    # ---- printer ---------------------------------------------------------------

    def send(self, name, done, **kw):
        """Send an action, remembering it so its effect isn't announced as news."""
        self._sent[name] = time.monotonic()
        self.source.action(name, done, **kw)

    def _watch(self, st, problem):
        """Announce print finished / failed / paused and new errors."""
        if problem:
            return
        raw = self.source.state()
        # The printer keeps HMS messages listed long after they're dealt with.
        # Resuming from a pause deals with whatever caused it; a message the
        # printer drops and reports again later is new again.
        if self._prev and self._prev[0] == "PAUSED" and raw.status == "PRINTING":
            self.clear_errors()
            st = self.state()
        self.cleared &= {error_key(e) for e in all_errors(raw)}
        errs = {e[1] for e in st.errors} | ({st.error} if st.error else set())
        prev, self._prev = self._prev, (st.status, errs)
        if prev is None:              # first look after start-up: nothing is news yet
            return
        was, old_errs = prev
        recent = lambda name: time.monotonic() - self._sent.get(name, -1e9) < 60
        said = False
        if st.status != was and was in ACTIVE:
            said = True
            if st.status == "FINISHED":
                self.alert("PRINT FINISHED", GREEN, icons.CHECK, "done")
            elif st.status == "FAILED" and not recent("stop"):
                self.alert("PRINT FAILED", RED, icons.WARN, "error")
            elif st.status == "PAUSED" and was == "PRINTING" and not recent("pause"):
                why = st.stage.upper().replace("PAUSED ", "", 1)
                self.alert("PAUSED: " + why if why else "PRINT PAUSED", ORANGE, icons.PAUSE, "alert")
            else:
                said = False
        new = errs - old_errs
        if new and not said:
            self.alert(sorted(new)[0], RED, icons.WARN, "alert")

    def _check_battery(self):
        pct, status = self.device.battery.read()
        if pct is None:
            return
        if status or pct > 20:
            self._low_batt = None
            return
        for level in (15, 5):
            if pct <= level and (self._low_batt is None or self._low_batt > level):
                self._low_batt = level
                self.alert("CARDPUTER BATTERY %d%%" % pct, RED, icons.BATTERY, "alert")

    def toggle_softkeys(self):
        set_softkeys(not SOFTKEYS)
        self.save_setting("softkeys", SOFTKEYS)
        self.toast("BUTTON BAR " + ("ON" if SOFTKEYS else "OFF"))

    # ---- actions --------------------------------------------------------------

    def _done(self, label, ok_text=None):
        def cb(ok, msg):
            if ok:
                self.toast(ok_text or label + " SENT", GREEN, icons.CHECK)
            else:
                self.toast(label + " " + msg, RED, icons.WARN)
        return cb

    def toggle_pause(self, st):
        if st.status == "PAUSED":
            self.send("resume", self._done("RESUME"))
        else:
            self.send("pause", self._done("PAUSE"))
        self.toast("SENDING...")

    def toggle_light(self, st):
        target = "LIGHT " + ("OFF" if st.light else "ON")
        self.source.action("light_toggle", self._done("LIGHT", target))
        self.toast(target + "...", icon=icons.BULB)

# ---- status screen -----------------------------------------------------------

def draw_status(c, st, app=None):
    active = st.active
    color = {"FAILED": RED, "FINISHED": GREEN}.get(st.status, ORANGE)
    t = now()

    # Line 1: status word, ETA (or what to do) on the right.
    if st.status == "PAUSED":
        # A raised white chip, so a paused printer is obvious at a glance.
        w = text_width(st.status) + 5
        c.raised(0, Y_LINE1 - 1, w, 9, WHITE, WHITE, (170, 160, 150))
        c.text(2, Y_LINE1, st.status, BLACK)
        x_after = w + 4
    elif st.status not in BIG_WORD:
        x_after = c.text(0, Y_LINE1, st.status, color) + 4
    else:
        x_after = 0
    why = stop_reason(st)
    if (why or st.errors) and st.status not in BIG_WORD:
        c.bitmap(x_after, Y_LINE1, icons.WARN, RED if why else ORANGE)   # orange: see Menu > Errors
    if st.status == "PAUSED":
        if (t * 1.2) % 1 < 0.7:                          # slow blink
            c.text(W, Y_LINE1, "P TO RESUME", WHITE, align="right")
    elif active and st.remaining_min:
        eta = time.strftime("%H:%M", time.localtime(time.time() + st.remaining_min * 60))
        c.text(W, Y_LINE1, "ETA " + eta, MID, align="right")

    # Line 2: the error if there is one, else the file name; layers on the right.
    layers = ""
    if active and st.layer is not None and st.total_layers:
        layers = "%d/%d" % (st.layer, st.total_layers)
        c.label(W, Y_LINE2, icons.LAYERS, layers, MID, align="right")
    room = W - (c.label_width(icons.LAYERS, layers) + 6 if layers else 0)
    if why:
        c.text(0, Y_LINE2, fit(why, room), RED)
    elif st.file:
        name = st.file.rsplit(".gcode", 1)[0].rsplit(".3mf", 1)[0]
        c.text(0, Y_LINE2, fit(name, room), MID)

    if active or st.status == "FINISHED":
        shown = app.prog.get() if app else st.progress   # counts toward the real value
        shown = st.progress if shown is None else shown

        # Big progress number; the % sits on the same bottom line.
        w = c.text(0, Y_BIG, "%d" % round(shown), WHITE, scale=3)
        c.text(w + 3, Y_BIG + 7, "%", WHITE, scale=2)

        # Right column: one thing, centred on the big number.
        if not active:
            c.label(X_COL, Y_TIME, icons.CHECK, "DONE", GREEN, scale=2)
        elif st.remaining_min is None:
            lines = wrap(st.stage or "STARTING", W - X_COL)
            top = Y_BIG + (21 - (len(lines) * 10 - 3)) // 2
            for i, line in enumerate(lines):
                c.text(X_COL, top + i * 10, line, ORANGE)
        else:
            clock = icons.CLOCK_FRAMES[int(time.time()) % 4] if st.status == "PRINTING" else icons.CLOCK
            c.label(X_COL, Y_TIME, clock, fmt_minutes(st.remaining_min), ORANGE, scale=2)

        # Progress: a raised bar in a sunken track. While printing, stripes flow
        # along the part that's left.
        c.sunken(0, Y_BAR, W, 6)
        done = int((W - 2) * max(0.0, min(shown, 100.0)) / 100)
        if st.status == "PRINTING":
            c.fill(1 + done, Y_BAR + 1, W - 2 - done, 4, BLACK)
            c.stripes(1 + done, Y_BAR + 1, W - 2 - done, 4, DIM, int(t * 8))
        else:
            c.dither(1 + done, Y_BAR + 1, W - 2 - done, 4, DIM)
        if done > 1:
            c.fill(1, Y_BAR + 1, done, 4, ORANGE)
            c.hline(1, Y_BAR + 1, done, HI)
            c.hline(1, Y_BAR + 4, done, SH)
    else:
        word = "READY" if st.status == "IDLE" else st.status
        # With nothing on the two lines above, centre the word in the space over the dots.
        y = Y_BIG if (why or st.file) else (Y_BAR + 2 - 21) // 2
        c.text(W // 2, y, word, color, scale=3, align="center")
        c.dots(0, Y_BAR + 2, W, DIM)

    draw_temps(c, st, Y_TEMPS)


def draw_temps(c, st, y):
    t = now()
    pulse = (t * 2) % 1 < 0.5          # 2 Hz while a heater is warming up
    for x, icons_, cur, tgt in ((0, None, st.nozzle, st.nozzle_target),
                                (W // 2 + 4, icons.BED_FRAMES, st.bed, st.bed_target)):
        warming = heating(cur, tgt)
        if icons_ is None:
            icon = icons.NOZZLE
        else:
            icon = icons_[int(t * 4) % 2] if warming else icons.BED
        icon_color = (HI if pulse else ORANGE) if warming else ORANGE
        w = c.label(x, y, icon, fmt_temp(cur), WHITE, scale=2, icon_color=icon_color)
        c.text(x + w + 1, y, "°", WHITE)
        if tgt:
            c.text(x + w + 6, y + 7, "/" + fmt_temp(tgt), HI if warming else MID)


def draw_problem(c, problem):
    title, detail = problem
    lines = detail.split("\n")
    block = 14 + 6 + 7 + 8 + len(lines) * 10 - 3
    top = (AH() - block) // 2
    if title in ("CONNECTING", "RECONNECTING"):
        draw_spinner(c, W // 2, top + 7)
        title_color = ORANGE
    else:
        c.bitmap(W // 2 - 7, top, icons.WARN, RED, scale=2)
        title_color = RED
    c.text(W // 2, top + 20, title, title_color, align="center")
    for i, line in enumerate(lines):
        c.text(W // 2, top + 35 + i * 10, fit(line, W), MID, align="center")


# ---- menus -------------------------------------------------------------------

LOAD_TEMPS = {"PLA": 220, "PETG": 250, "ABS": 260, "ASA": 260, "TPU": 230, "PA": 280, "PC": 270}


def spool(st):
    return next((t for t in st.trays if t.active and not t.empty), None) or \
        next((t for t in st.trays if not t.empty), None)


def not_while_printing(app, st, label, go):
    """Moves, extrusion and filament changes only while the printer is idle."""
    if st.active:
        return lambda a: a.toast("NOT WHILE PRINTING", RED, icons.WARN)
    return go


class Menu(ListScreen):
    """Main menu. Print controls first during a print, then the screens."""

    def items(self, app, st):
        out = []
        if st.active:
            if st.status == "PAUSED":
                out.append((icons.PLAY, "RESUME", "", lambda a: (a.pop(), a.toggle_pause(st))))
            else:
                out.append((icons.PAUSE, "PAUSE", "", lambda a: (a.pop(), a.toggle_pause(st))))
            out.append((icons.STOP, "STOP PRINT", "", lambda a: a.push(
                Confirm("STOP PRINT?", "CAN'T BE UNDONE", lambda a2: a2.send(
                    "stop", a2._done("STOP"))))))
        if st.file and (st.active or st.status in ("FINISHED", "FAILED")):
            out.append((icons.CUBE, "PLATE", "O", lambda a: a.push(PlateScreen())))
        errors = all_errors(st)
        if errors:
            out.append((icons.WARN, "ERRORS", str(len(errors)), lambda a: a.push(ErrorsScreen())))
        if app.source.can("camera"):
            out.append((icons.CAMERA, "CAMERA", "V", lambda a: a.push(CameraScreen())))
        if app.source.can("temps"):
            temps = "OFF" if not (st.nozzle_target or st.bed_target) else \
                "%s/%s" % (fmt_temp(st.nozzle_target), fmt_temp(st.bed_target))
            out.append((icons.THERMO, "TEMPERATURES", temps,
                        lambda a: a.push(TempScreen(st))))
        out.append((icons.SLIDERS, "CONTROLS", ">", lambda a: a.push(ControlsMenu())))
        sp = spool(st)
        out.append((icons.SPOOL, "FILAMENT", sp.kind if sp else ">", lambda a: a.push(FilamentMenu())))
        out.append((icons.INFO, "INFO", "I", lambda a: a.push(InfoScreen())))
        out.append((icons.GEAR, "SETTINGS", ">", lambda a: a.push(SettingsMenu())))
        out.append((icons.BACK, "EXIT APP", "", lambda a: setattr(a, "quit", True)))
        return out


def sleep_label(seconds):
    return "NEVER" if not seconds else "%d MIN" % (seconds // 60)


class SettingsMenu(ListScreen):
    def items(self, app, st):
        def cycle_sleep(a):
            cur = a.settings.get("sleep", 120)
            nxt = SLEEP_CHOICES[(SLEEP_CHOICES.index(cur) + 1) % len(SLEEP_CHOICES)] \
                if cur in SLEEP_CHOICES else SLEEP_CHOICES[0]
            a.set_setting("sleep", nxt)
            a.toast("SCREEN OFF: " + sleep_label(nxt), icon=icons.MOON)

        def toggle_sound(a):
            on = not a.settings.get("alert_sound", True)
            a.set_setting("alert_sound", on)
            a.toast("ALERT SOUND " + ("ON" if on else "OFF"), icon=icons.BELL)
            if on:
                a.device.speaker.chime("done")       # let you hear what it sounds like

        return [
            (icons.SLIDERS, "BUTTON BAR", "ON" if SOFTKEYS else "OFF", lambda a: a.toggle_softkeys()),
            (icons.MOON, "SCREEN OFF", sleep_label(app.settings.get("sleep", 120)), cycle_sleep),
            (icons.BELL, "ALERT SOUND", "ON" if app.settings.get("alert_sound", True) else "OFF", toggle_sound),
        ]


class ControlsMenu(ListScreen):
    def items(self, app, st):
        out = []
        if st.light is not None:
            out.append((icons.BULB, "LIGHT", "ON" if st.light else "OFF", lambda a: a.toggle_light(st)))
        if app.source.can("fan") and st.fan_pct is not None:
            out.append((icons.FAN, "PART FAN", "OFF" if not st.fan_pct else "%d%%" % st.fan_pct,
                        lambda a: a.push(FanMenu(st))))
        if st.speed_options:
            out.append((icons.SPEED, "SPEED", speed_label(st.speed), lambda a: a.push(SpeedMenu(st))))
        if app.source.can("move"):
            out.append((icons.MOVE, "MOVE AXES", "BUSY" if st.active else ">",
                        not_while_printing(app, st, "MOVE", lambda a: a.push(MoveScreen()))))
        if app.source.can("extrude"):
            out.append((icons.DROP_ICON, "EXTRUDE", "BUSY" if st.active else ">",
                        not_while_printing(app, st, "EXTRUDE", lambda a: a.push(ExtrudeScreen()))))
        if app.source.can("sound") and st.sound is not None:
            def toggle_sound(a):
                a.source.action("sound_toggle", a._done("SOUND", "SOUND " + ("OFF" if st.sound else "ON")))
            out.append((icons.SOUND, "SOUND", "ON" if st.sound else "OFF", toggle_sound))
        return out


class FilamentMenu(ListScreen):
    def items(self, app, st):
        sp = spool(st)
        out = [(icons.SPOOL, "SPOOL", sp.kind if sp else "NONE", lambda a: a.push(AmsScreen()))]
        if app.source.can("load"):
            temp = LOAD_TEMPS.get((sp.kind if sp else "").upper().split()[0] if sp and sp.kind else "", 220)

            def load(a):
                tray = a.source.tray_entity()
                a.push(Confirm("LOAD FILAMENT?", "HEATS NOZZLE TO %d°" % temp, lambda a2: a2.source.action(
                    "load", a2._done("LOAD"), tray=tray, temperature=temp)))
            out.append((icons.LOAD, "LOAD", "BUSY" if st.active else "%d°" % temp,
                        not_while_printing(app, st, "LOAD", load)))
        if app.source.can("unload"):
            def unload(a):
                a.push(Confirm("UNLOAD FILAMENT?", "HEATS AND RETRACTS", lambda a2: a2.source.action(
                    "unload", a2._done("UNLOAD"))))
            out.append((icons.UNLOAD, "UNLOAD", "BUSY" if st.active else "",
                        not_while_printing(app, st, "UNLOAD", unload)))
        return out


class FanMenu(ListScreen):
    STEPS = (0, 25, 50, 75, 100)

    def __init__(self, st=None):
        super().__init__()
        if st and st.fan_pct is not None:   # start on the closest step
            self.sel = min(range(len(self.STEPS)), key=lambda i: abs(self.STEPS[i] - st.fan_pct))

    def items(self, app, st):
        def pick(pct):
            def go(a):
                a.pop()
                a.source.action("fan", a._done("FAN", "FAN " + ("OFF" if not pct else "%d%%" % pct)), percent=pct)
            return go
        cur = None if st.fan_pct is None else min(self.STEPS, key=lambda v: abs(v - st.fan_pct))
        return [(icons.CHECK if v == cur else None, "OFF" if not v else "%d%%" % v, "", pick(v))
                for v in self.STEPS]


class SpeedMenu(ListScreen):
    def __init__(self, st=None):
        super().__init__()
        if st and st.speed in st.speed_options:
            self.sel = st.speed_options.index(st.speed)   # start on the current speed

    def items(self, app, st):
        def pick(opt):
            def go(a):
                a.pop()
                a.source.action("speed", a._done("SPEED"), option=opt)
                a.toast("SPEED " + speed_label(opt) + "...", icon=icons.SPEED)
            return go
        return [(icons.CHECK if o == st.speed else None, speed_label(o), "", pick(o))
                for o in st.speed_options]


class Confirm(kit.Confirm):
    """NO / YES dialog; YES sends a printer command, so it says so."""

    SENT_TEXT = "SENDING..."


class AmsScreen:
    modal = False

    def busy(self):
        return False

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), None, None, None, None]

    def key(self, app, k):
        if k in ("back", "ok"):
            app.pop()

    def draw(self, app, c, st):
        ams = [t for t in st.trays if not t.external]
        if not ams and st.trays:
            self.draw_external(c, st.trays[0])
            return
        trays = ams[:4]
        if not trays:
            c.bitmap(W // 2 - 3, 26, icons.SPOOL, ORANGE)
            c.text(W // 2, 40, "NO AMS FOUND", ORANGE, align="center")
            return
        cw = W // 4
        for i in range(4):
            x = i * cw
            cx = x + cw // 2
            t = trays[i] if i < len(trays) else None
            sx, sy, sw, sh = x + 5, 4, cw - 10, 32
            if t and t.active:
                c.box(sx - 2, sy - 2, sw + 4, sh + 4, ORANGE)
            if not t or t.empty:
                c.sunken(sx, sy, sw, sh)
                c.dither(sx + 1, sy + 1, sw - 2, sh - 2, DIM)
                c.text(cx, 40, "EMPTY", DIM, align="center")
            else:
                c.sunken(sx, sy, sw, sh, t.color)
                c.text(cx, 40, fit(t.kind, cw - 2), WHITE, align="center")
                name = t.name.upper().replace("BAMBU ", "").replace(t.kind.upper(), "").strip()
                c.text(cx, 50, fit(name, cw - 2), MID, align="center")
            active = bool(t and t.active)
            c.text(cx, 60, str(i + 1), ORANGE if active else DIM, align="center")
            if active:
                c.bitmap(cx - 2, 67, icons.ARROW_UP, ORANGE)

    def draw_external(self, c, t):
        """No AMS: one big well for the spool on the external holder, centred vertically."""
        sw = sh = 44
        sx, sy = 6, (AH() - sh) // 2
        c.box(sx - 2, sy - 2, sw + 4, sh + 4, ORANGE if t.active else DIM)
        if t.empty:
            c.sunken(sx, sy, sw, sh)
            c.dither(sx + 1, sy + 1, sw - 2, sh - 2, DIM)
        else:
            c.sunken(sx, sy, sw, sh, t.color)
        x = sx + sw + 10
        c.text(x, sy + 2, "EXTERNAL SPOOL", MID)
        if t.empty:
            c.text(x, sy + 14, "EMPTY", DIM, scale=2)
            return
        c.text(x, sy + 14, fit(t.kind, W - x, 2), WHITE, scale=2)
        name = t.name.upper().replace("BAMBU ", "").replace(t.kind.upper(), "").strip()
        for i, line in enumerate(wrap(name, W - x)):
            c.text(x, sy + 32 + i * 10, line, ORANGE)


# ---- temperatures ------------------------------------------------------------

class TempScreen:
    """Nozzle and bed targets as two big keys. Up/down picks one, left/right
    (or +/-) change it by 5°, 1/2/0 load presets, OK sends what changed, ESC
    leaves without touching the heaters."""

    modal = False
    ROW_H = 26
    PRESETS = {"1": (220, 60), "2": (250, 70), "0": (0, 0)}   # PLA, PETG, off

    def __init__(self, st):
        self.sel = 0
        self.vals = [int(round(st.nozzle_target or 0)), int(round(st.bed_target or 0))]
        self.orig = list(self.vals)
        self.levels = [Tween(1.0, PRESS), Tween(0.0, PRESS)]
        self.flash_t0 = -1e9

    def busy(self):
        return since(self.flash_t0) < FLASH or any(t.busy for t in self.levels)

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("-5", None, "minus"), ("BED" if self.sel == 0 else "NOZ", None, "down"),
                ("+5", None, "plus"), ("SET", None, "ok")]

    def key(self, app, k):
        st = app.source.state()
        if k in ("up", "down"):
            self.sel = 1 - self.sel
        elif k in ("left", "right", "minus", "plus"):
            step = 5 if k in ("right", "plus") else -5
            top = (st.nozzle_max, st.bed_max)[self.sel]
            self.vals[self.sel] = int(max(0, min(top, self.vals[self.sel] + step)))
        elif k in self.PRESETS:
            self.vals = list(self.PRESETS[k])
        elif k == "ok":
            changes = {name: v for name, v, o in zip(("nozzle", "bed"), self.vals, self.orig) if v != o}
            app.pop()
            if changes:
                app.source.action("temps", app._done("TEMPS", "TEMPS SET"), **changes)
                app.toast("SETTING TEMPS...", icon=icons.THERMO)
        elif k == "back":
            app.pop()

    def draw(self, app, c, st):
        for i, (icon, label, cur) in enumerate(((icons.NOZZLE, "NOZZLE", st.nozzle),
                                                (icons.BED, "BED", st.bed))):
            y = i * (self.ROW_H + 3)
            self.levels[i].set(1.0 if i == self.sel else 0.0)
            p = self.levels[i].get()
            o = c.key_anim(0, y, W - 2, self.ROW_H, p, d=2)
            on = p >= 0.5
            fg, sub = (BLACK, (96, 40, 4)) if on else (ORANGE, MID)
            c.label(6 + o, y + 5 + o, icon, label, fg)
            c.text(6 + o, y + 15 + o, "NOW " + fmt_temp(cur) + "°", sub)
            # The target, big, with arrows on the selected one; white when changed.
            val = "OFF" if self.vals[i] == 0 else str(self.vals[i])
            changed = self.vals[i] != self.orig[i]
            vcol = BLACK if on else (WHITE if changed else ORANGE)
            vw = text_width(val, 2) + (6 if val != "OFF" else 0)
            vx = W - 2 - 13 - vw
            c.text(vx + o, y + 6 + o, val, vcol, scale=2)
            if val != "OFF":
                c.text(vx + vw - 5 + o, y + 6 + o, "°", vcol)
            if i == self.sel:
                c.bitmap(vx - 8 + o, y + 10 + o, icons.ARROW_LEFT, fg)
                c.bitmap(W - 2 - 9 + o, y + 10 + o, icons.ARROW_RIGHT, fg)
        if SOFTKEYS:
            return          # the bar has -5 / +5 / SET (presets still on 1, 2, 0)
        # Presets, and the key that applies: orange once something has changed.
        y = 2 * (self.ROW_H + 3) + 3
        c.text(0, y + 3, "1 PLA  2 PETG  0 OFF", MID)
        dirty = self.vals != self.orig
        label = "OK SET"
        bw = text_width(label) + 8
        bx = W - 2 - bw
        if dirty:
            c.raised(bx, y, bw, 12, ORANGE, HI, SH, d=2)
        else:
            c.raised(bx, y, bw, 12, KEY, KEY_HI, KEY_SH, d=2)
        c.text(bx + 4, y + 3, label, BLACK if dirty else DIM)


# ---- live camera -------------------------------------------------------------

class _Still:
    """A stopped camera feed's last frame."""

    def __init__(self, feed):
        self.frame, self.frame_at = feed.frame, getattr(feed, "frame_at", 0)
        self.status = getattr(feed, "status", "")

    def stop(self):
        pass


class CameraScreen:
    """The printer camera, full screen at the panel's real resolution. Opening
    it switches the camera on in Home Assistant if needed; leaving switches it
    back off. OK toggles fill-the-screen / whole picture."""

    modal = False
    keep_awake = True       # you're watching it

    def __init__(self):
        self.feed = None
        self.fill = True

    def on_enter(self, app):
        self.feed = app.source.camera()
        self.feed.start()

    def on_exit(self, app):
        if self.feed:
            self.feed.stop()
            # Keep the last picture, so it's still there while the screen wipes away.
            self.feed = _Still(self.feed)

    def busy(self):
        return False

    def softkeys(self, app, st):
        light = ("", icons.BULB, lambda a: a.toggle_light(a.source.state())) if st.light is not None else None
        return [("", icons.BACK, "back"), ("FIT" if self.fill else "FILL", None, "ok"), None, None, light]

    def key(self, app, k):
        if k in ("back", "camera"):
            app.pop()
        elif k == "ok":
            self.fill = not self.fill
            app.toast("FILL SCREEN" if self.fill else "WHOLE PICTURE", icon=icons.CAMERA)

    def draw(self, app, c, st):
        from PIL import Image

        f = self.feed
        if not f or f.frame is None:
            status = f.status if f else "STARTING CAMERA"
            if status == "CAMERA NOT RESPONDING":
                draw_problem(c, (status, "IS THE PRINTER ON?\nESC TO GO BACK"))
            else:
                draw_spinner(c, W // 2, 28)
                c.text(W // 2, 44, status, ORANGE, align="center")
                c.text(W // 2, 56, "ABOUT 1 FRAME EVERY 2S", MID, align="center")
            return

        img = f.frame
        sw, sh = W * 2, AH() * 2                               # the picture area in real pixels
        k = (max if self.fill else min)(sw / img.width, sh / img.height)
        nw, nh = max(1, round(img.width * k)), max(1, round(img.height * k))
        im = img.resize((nw, nh), Image.BILINEAR)
        if self.fill:
            x0, y0 = (nw - sw) // 2, (nh - sh) // 2
            c.photo = (im.crop((x0, y0, x0 + sw, y0 + sh)), (0, 0))
        else:
            c.photo = (im, ((sw - nw) // 2, (sh - nh) // 2))
        c.photo_real = True                                    # themes leave the camera alone

        # Small chips stay on top of the picture: LIVE (or how old the frame is)...
        age = time.monotonic() - f.frame_at
        text = "LIVE" if age < 6 else "%dS AGO" % age
        w = text_width(text) + 13
        c.raised(0, 0, w, 9, KEY, KEY_HI, KEY_SH)
        c.fill(3, 3, 3, 3, RED if age < 6 and now() % 2 < 1.4 else DIM)
        c.text(9, 1, text, ORANGE)
        c.keep_over_photo(0, 0, w + 1, 10)
        # ...and the print's progress while printing.
        if st.active:
            text = "%d%%  %s" % (round(st.progress), fmt_minutes(st.remaining_min))
            w = text_width(text) + 6
            c.raised(W - w - 1, 0, w, 9, KEY, KEY_HI, KEY_SH)
            c.text(W - w + 2, 1, text, ORANGE)
            c.keep_over_photo(W - w - 1, 0, w + 1, 10)


# ---- moving the axes -----------------------------------------------------------

class MoveScreen:
    """Jog the print head and bed. Arrows move X/Y, +/- moves Z, 1/2/3 pick the
    step, H homes. Each key on screen presses in when used. Idle only."""

    modal = False
    STEPS = (1, 10, 50)
    KW, KH = 18, 13

    def __init__(self):
        self.step_i = 1
        self.hit, self.hit_t0 = None, -1e9
        self.last = ""

    def busy(self):
        return since(self.hit_t0) < 0.2

    def _press(self, name):
        self.hit, self.hit_t0 = name, now()

    def softkeys(self, app, st):
        def step(a):
            self.key(a, str((self.step_i + 1) % len(self.STEPS) + 1))
        return [("", icons.BACK, "back"), ("STEP", None, step), ("HOME", None, "home"), ("Z+", None, "plus"), ("Z-", None, "minus")]

    def key(self, app, k):
        st = app.source.state()
        if k == "back":
            app.pop()
            return
        if k in ("1", "2", "3"):
            self.step_i = int(k) - 1
            self._press("step" + k)
            return
        d = self.STEPS[self.step_i]
        # Z+ means the nozzle goes up, away from the bed. On the A1, move_axis
        # with a positive Z distance moves the nozzle down, so Z is sent inverted.
        moves = {"left": ("X", -d), "right": ("X", d), "up": ("Y", d), "down": ("Y", -d),
                 "plus": ("Z", -d), "minus": ("Z", d)}
        if k not in moves and k != "home":
            return
        if st.active:
            app.toast("NOT WHILE PRINTING", RED, icons.WARN)
            return

        def failed(ok, msg):
            import logging
            logging.getLogger("a1panel.move").info("move result: ok=%s %s", ok, msg)
            if not ok:
                app.toast("MOVE " + msg, RED, icons.WARN)
        self._press(k)
        if k == "home":
            self.last = "HOMING ALL AXES"
            app.source.action("move", failed, axis="Home")
        else:
            axis, dist = moves[k]
            # Say what physically moves. On the A1 the bed is Y: up pushes it away
            # from you (the integration turns move_axis Y+ into G-code Y-).
            self.last = {"up": "BED BACK", "down": "BED FWD", "left": "HEAD LEFT", "right": "HEAD RIGHT",
                         "plus": "Z UP", "minus": "Z DOWN"}[k] + " %d MM" % d
            import logging
            logging.getLogger("a1panel.move").info("sending move_axis %s %+d (key %s)", axis, dist, k)
            app.source.action("move", failed, axis=axis, distance=dist)

    def _key(self, c, x, y, w, name, label=None, icon=None):
        down = self.hit == name and since(self.hit_t0) < 0.18
        o = c.key(x, y, w, self.KH, down, d=2)
        fg = BLACK if down else ORANGE
        if icon:
            c.bitmap(x + (w - len(icon[0])) // 2 + o, y + (self.KH - len(icon)) // 2 + o, icon, fg)
        if label:
            c.text(x + w // 2 + o, y + 3 + o, label, fg, align="center")

    def draw(self, app, c, st):
        kw, kh = self.KW, self.KH
        # X/Y pad.
        self._key(c, kw + 1, 2, kw, "up", icon=icons.ARROW_UP)
        self._key(c, 0, 18, kw, "left", icon=icons.ARROW_LEFT)
        self._key(c, 2 * (kw + 1), 18, kw, "right", icon=icons.ARROW_RIGHT)
        self._key(c, kw + 1, 34, kw, "down", icon=icons.ARROW_DOWN)
        c.text(kw + 1 + kw // 2, 21, "XY", MID, align="center")
        # Z.
        self._key(c, 62, 2, 20, "plus", label="Z+")
        c.text(72, 21, "Z", MID, align="center")
        self._key(c, 62, 34, 20, "minus", label="Z-")
        # Step size: the current one stays pressed in.
        c.text(92, 2, "STEP MM", MID)
        for i, v in enumerate(self.STEPS):
            x = 92 + i * 21
            o = c.key(x, 12, 18, kh, i == self.step_i, d=2)
            c.text(x + 9 + o, 15 + o, str(v), BLACK if i == self.step_i else ORANGE, align="center")
        self._key(c, 92, 34, 60, "home", label="H HOME")
        # What happened last, or why nothing will.
        if st.active:
            c.label(0, 62, icons.WARN, "NOT WHILE PRINTING", RED)
        elif self.last:
            c.text(0, 62, self.last, WHITE)
        elif not SOFTKEYS:              # the bar already labels Z, step and home
            c.text(0, 62, "ARROWS XY  +/- Z  1-3 STEP", MID)


# ---- extrude / retract ---------------------------------------------------------

class ExtrudeScreen:
    """Push filament out or pull it back. Needs a hot nozzle; T opens the
    temperature screen."""

    modal = False
    MIN_TEMP = 170

    def __init__(self):
        self.sel = 0
        self.levels = [Tween(1.0, PRESS), Tween(0.0, PRESS)]
        self.flash_t0 = -1e9

    def busy(self):
        return since(self.flash_t0) < FLASH or any(t.busy for t in self.levels)

    def softkeys(self, app, st):
        def run(i):
            def go(a):
                self.sel = i
                self.key(a, "ok")
            return go
        return [("", icons.BACK, "back"), ("TEMP", None, "temps"), None, ("EXTR", None, run(0)), ("RETR", None, run(1))]

    def key(self, app, k):
        st = app.source.state()
        if k in ("left", "right", "up", "down"):
            self.sel = 1 - self.sel
        elif k == "temps":
            app.push(TempScreen(st))
        elif k == "ok":
            if (st.nozzle or 0) < self.MIN_TEMP:
                app.toast("HEAT NOZZLE FIRST (T)", RED, icons.WARN)
                return
            kind = ("Extrude", "Retract")[self.sel]
            self.flash_t0 = now()
            app.source.action("extrude", app._done(kind.upper()), kind=kind)
            app.toast(kind.upper() + "...", icon=icons.DROP_ICON)
        elif k == "back":
            app.pop()

    def draw(self, app, c, st):
        hot = (st.nozzle or 0) >= self.MIN_TEMP
        c.label(0, 4, icons.NOZZLE, "NOZZLE %s°" % fmt_temp(st.nozzle), WHITE, icon_color=ORANGE)
        if hot:
            c.text(0, 16, "READY", GREEN)
        else:
            c.text(0, 16, "HEAT TO %d°+ FIRST" % self.MIN_TEMP, RED)
            c.text(0, 26, "T SETS THE TEMPERATURE", MID)
        flash = 1 - since(self.flash_t0) / FLASH if since(self.flash_t0) < FLASH else 0.0
        bw, bh = (W - 8) // 2, 20
        for i, (label, icon) in enumerate((("EXTRUDE", icons.LOAD), ("RETRACT", icons.UNLOAD))):
            self.levels[i].set(1.0 if i == self.sel else 0.0)
            p = self.levels[i].get()
            x = i * (bw + 4)
            o = c.key_anim(x, 48, bw, bh, p, d=2, flash=flash if i == self.sel else 0.0)
            fg = BLACK if p >= 0.5 else (ORANGE if hot else DIM)
            c.label(x + bw // 2 + o, 48 + (bh - 7) // 2 + o, icon, label, fg, align="center")


# ---- info --------------------------------------------------------------------

class InfoScreen:
    """Read-only printer details, one per line with a dotted leader."""

    modal = False
    ROW = 10

    def __init__(self):
        self.top = 0

    def busy(self):
        return False

    def rows(self, app, st):
        url = app.source.url_text()
        host = url.split("://", 1)[-1].split("/", 1)[0].split(":")[0]
        route = app.source.route_text()
        rows = list(st.info) + [("CONNECTION", (route + " " if route else "") + host)]
        pct, status = app.device.battery.read()
        if pct is not None:
            rows.append(("BATTERY", "%d%%" % pct + (" " + status if status else "")))
        return rows

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), None, ("", icons.ARROW_DOWN, "down"), None]

    def key(self, app, k):
        rows = self.rows(app, app.source.state())
        visible = AH() // self.ROW
        if k == "down":
            self.top = min(max(0, len(rows) - visible), self.top + 1)
        elif k == "up":
            self.top = max(0, self.top - 1)
        elif k in ("back", "ok", "info"):
            app.pop()

    def draw(self, app, c, st):
        rows = self.rows(app, st)
        visible = AH() // self.ROW
        scroll = len(rows) > visible
        right = W - (6 if scroll else 0)
        for i, (label, value) in enumerate(rows[self.top:self.top + visible]):
            y = i * self.ROW + 1
            lw = c.text(0, y, label, MID)
            value = fit(value, right - lw - 8)
            vw = text_width(value)
            c.text(right, y, value, WHITE, align="right")
            c.dots(lw + 3, y + 6, max(0, right - vw - lw - 6), DIM)
        if scroll:
            c.sunken(W - 4, 0, 4, AH())
            th = max(8, (AH() - 2) * visible // len(rows))
            ty = 1 + int((AH() - 2 - th) * self.top / max(1, len(rows) - visible))
            c.raised(W - 3, ty, 2, th - 1, ORANGE)


# ---- the print job -------------------------------------------------------------

def local_hhmm(iso):
    """'2026-11-28T10:12:00+00:00' -> '11:12' in local time, or ''."""
    from datetime import datetime
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return (t.astimezone() if t.tzinfo else t).strftime("%H:%M")
    except (ValueError, AttributeError):
        return ""


def can_skip(app, st):
    return st.status in ("PRINTING", "PAUSED") and len(st.objects) > 1 and app.source.can("skip")


class PlateScreen:
    """The slicer's picture of the plate being printed, as big as it fits. SKIP
    (or OK) opens the list of objects, so you can see what you're skipping."""

    modal = False

    def busy(self):
        return False

    def softkeys(self, app, st):
        skip = ("SKIP", None, "ok") if can_skip(app, st) else None
        cam = ("", icons.CAMERA, "camera") if app.source.can("camera") else None
        return [("", icons.BACK, "back"), None, skip, None, cam]

    def key(self, app, k):
        st = app.source.state()
        if k == "ok" and can_skip(app, st):
            app.push(SkipScreen())
        elif k == "camera" and app.source.can("camera"):
            app.push(CameraScreen())
        elif k in ("back", "ok", "plate"):
            app.pop()

    def draw(self, app, c, st):
        img = app.source.cover() if hasattr(app.source, "cover") else None
        side = AH()
        x0 = (W - side) // 2
        if img is None:
            c.sunken(x0, 0, side, side)
            c.dither(x0 + 1, 1, side - 2, side - 2, DIM)
            c.bitmap(W // 2 - 3, side // 2 - 10, icons.CUBE, MID)
            c.text(W // 2, side // 2 + 1, "NO PICTURE", MID, align="center")
        else:
            n = 2 * side                       # at the panel's real resolution
            c.photo = (img.resize((n, n)), (2 * x0, 0))
            c.photo_real = True
        # The file name, small, in the corner; the objects left in the other.
        name = st.file.rsplit(".gcode", 1)[0].rsplit(".3mf", 1)[0].replace("_", " ")
        for i, line in enumerate(wrap(name, x0 - 2, max_lines=6)):
            c.text(0, i * 10, line, MID)
        if st.objects:
            left = len([i for i in st.objects if i not in st.skipped])
            lines = ["%d OF %d" % (left, len(st.objects)) if st.skipped & set(st.objects) else str(left),
                     "OBJECTS" if left != 1 else "OBJECT"]
            for i, line in enumerate(lines):
                c.text(W, i * 10, line, ORANGE if i == 0 else MID, align="right")


class SkipScreen(ListScreen):
    """The objects on the plate. Pick one to stop printing it (asks first).
    Names repeat when you print copies, so copies get a number."""

    def items(self, app, st):
        ids = sorted(st.objects, key=lambda i: (st.objects[i].lower(), int(i) if i.isdigit() else 0))
        count, seen = {}, {}
        for i in ids:
            count[st.objects[i]] = count.get(st.objects[i], 0) + 1
        out = []
        for i in ids:
            name = st.objects[i]
            if count[name] > 1:
                seen[name] = seen.get(name, 0) + 1
                name = "%s %d" % (name, seen[name])
            name = name.upper()
            if i in st.skipped:
                out.append((icons.SKIP, fit(name, W - 80), "SKIPPED",
                            lambda a: a.toast("ALREADY SKIPPED", icon=icons.SKIP)))
                continue

            def pick(a, i=i, name=name):
                s = a.source.state()
                if not can_skip(a, s):
                    a.toast("ONLY WHILE PRINTING", RED, icons.WARN)
                elif len([j for j in s.objects if j not in s.skipped]) <= 1:
                    a.toast("LAST OBJECT: STOP INSTEAD", RED, icons.WARN)
                else:
                    a.push(Confirm("SKIP THIS OBJECT?", fit(name, W - 34), lambda a2: a2.source.action(
                        "skip", a2._done("SKIP", "SKIPPING " + name), ids=[i])))
            out.append((icons.CUBE, fit(name, W - 26), "", pick))
        return out


# ---- errors --------------------------------------------------------------------

def all_errors(st):
    """(code, text, severity) for the print error and every HMS message."""
    errs = list(st.errors)
    if st.error and st.error not in {e[1] for e in errs}:
        errs.insert(0, ("", st.error, "serious"))
    return errs


def error_key(e):
    return e[0] or e[1]


def stop_reason(st):
    """The message to show in red on the status screen: only while the printer
    is stopped by it. Other HMS messages wait in Menu > Errors."""
    if st.error:
        return st.error
    if st.errors and st.status in ("PAUSED", "FAILED"):
        return st.errors[0][1]
    return ""


SEVERITY_COLOR = {"fatal": RED, "serious": RED, "common": ORANGE, "info": MID}


class ErrorsScreen:
    """Every message the printer is reporting, in full, most severe first."""

    modal = False
    ROW = 10

    def __init__(self):
        self.top = 0

    def busy(self):
        return False

    def lines(self, st):
        out = []
        for code, text, sev in all_errors(st):
            # The code, coloured by how serious it is (red: stop and look).
            out.append((code or "PRINT ERROR", SEVERITY_COLOR.get(sev, RED)))
            out += [(line, WHITE) for line in wrap(text, W - 6, max_lines=8)]
            out.append(("", None))
        if not out:
            out = [("NO ERRORS", GREEN)]
        return out[:-1] if out[-1][1] is None else out

    def softkeys(self, app, st):
        clear = ("HIDE", None, "ok") if all_errors(st) else None
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), clear, ("", icons.ARROW_DOWN, "down"), None]

    def key(self, app, k):
        n = len(self.lines(app.state()))
        visible = AH() // self.ROW
        if k == "down":
            self.top = min(max(0, n - visible), self.top + 1)
        elif k == "up":
            self.top = max(0, self.top - 1)
        elif k == "ok" and all_errors(app.state()):
            # The printer can't be told to forget them; they stay hidden here
            # unless the printer drops one and reports it again.
            app.clear_errors()
            app.pop()
            app.toast("ERRORS HIDDEN", GREEN, icons.CHECK)
        elif k in ("back", "ok"):
            app.pop()

    def draw(self, app, c, st):
        lines = self.lines(st)
        visible = AH() // self.ROW
        self.top = min(self.top, max(0, len(lines) - visible))
        for i, (text, color) in enumerate(lines[self.top:self.top + visible]):
            if color:
                c.text(0, i * self.ROW + 1, text, color)
        if len(lines) > visible:
            c.sunken(W - 4, 0, 4, AH())
            th = max(8, (AH() - 2) * visible // len(lines))
            ty = 1 + int((AH() - 2 - th) * self.top / max(1, len(lines) - visible))
            c.raised(W - 3, ty, 2, th - 1, ORANGE)
