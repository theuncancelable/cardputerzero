"""Timer's screens: three modes side by side (countdowns, stopwatch, pomodoro),
switched with left/right, each a big readout with a bar or ring under it."""

import math
import os
import time

from flipkit import icons
from flipkit.anim import now as anim_now
from flipkit.gfx import (BLACK, DIM, DROP, GREEN, MID, ORANGE, RED, W, WHITE, fit, text_width)
from flipkit.textentry import TextEntry
from flipkit.ui import AH, App, Confirm, ListScreen

from . import digits, store

RESET = ["#.###..", "##...#.", "###...#", "......#", "#.....#", ".#...#.", "..###.."]
TOMATO = ["..#.#..", ".#####.", "#######", "#######", "#######", ".#####.", "..###.."]
TOMATO_EMPTY = ["..#.#..", ".#####.", "#.....#", "#.....#", "#.....#", ".#...#.", "..###.."]

MODES = ("timers", "watch", "pomo")
TABS = {"timers": "TIMERS", "watch": "WATCH", "pomo": "POMO"}
TOP = 12                       # content starts under the tabs

PRESETS = [("TEA", 3 * 60), ("EGGS", 7 * 60), ("PASTA", 10 * 60), ("NAP", 20 * 60),
           ("1 MIN", 60), ("5 MIN", 5 * 60), ("15 MIN", 15 * 60), ("30 MIN", 30 * 60), ("1 HOUR", 3600)]
WORK_CHOICES = [15 * 60, 20 * 60, 25 * 60, 30 * 60, 45 * 60, 50 * 60]
SHORT_CHOICES = [3 * 60, 5 * 60, 10 * 60]
LONG_CHOICES = [10 * 60, 15 * 60, 20 * 60, 30 * 60]
EVERY_CHOICES = [2, 3, 4, 5, 6]
SLEEP_CHOICES = [30, 60, 120, 300, 0]
PHASE_NAMES = {"work": "WORK", "short": "SHORT BREAK", "long": "LONG BREAK"}
ALARM_REPEAT = 3


def ceil_s(x):
    return int(math.ceil(x - 1e-6))


def cycle(choices, cur):
    return choices[(choices.index(cur) + 1) % len(choices)] if cur in choices else choices[0]


def mins(sec):
    return "%d MIN" % (sec // 60)


_ring_cache = {}


def ring_points(cx, cy, r0, r1):
    """Pixels of a ring with their angle as a fraction of a turn, clockwise from 12."""
    key = (cx, cy, r0, r1)
    if key not in _ring_cache:
        pts = []
        for y in range(-r1, r1 + 1):
            for x in range(-r1, r1 + 1):
                d = math.hypot(x, y)
                if r0 <= d <= r1:
                    a = (math.atan2(x, -y) / (2 * math.pi)) % 1.0
                    pts.append((cx + x, cy + y, a))
        _ring_cache[key] = pts
    return _ring_cache[key]


def draw_ring(c, cx, cy, r0, r1, p, color):
    lit, dark = [], []
    for x, y, a in ring_points(cx, cy, r0, r1):
        (lit if a < p else dark).append((x, y))
    if dark:
        c.d.point(dark, fill=DIM)
    if lit:
        c.d.point(lit, fill=color)


def bar(c, x, y, w, h, p, color):
    """A sunken track filled to p (0-1)."""
    c.sunken(x, y, w, h)
    fw = int(round((w - 2) * max(0.0, min(1.0, p))))
    c.dither(x + 1 + fw, y + 1, w - 2 - fw, h - 2, DIM)     # what's left, visible in every theme
    if fw > 0:
        c.fill(x + 1, y + 1, fw, h - 2, color)


class TimerApp(App):
    TITLE = "TIMER"
    HELP = (("Z C", "SWITCH MODE"), ("OK", "START / PAUSE"), ("F X", "PICK A TIMER"),
            ("= -", "+/- ONE MINUTE"))

    def __init__(self, st_store=None, clock=time.time):
        super().__init__()
        self.store = st_store or store.Store()
        self.clock = clock
        self.mode = "timers"
        self.sel_id = None
        self.rings = []                        # more chimes still to play (time, kind)
        st = self.store.load()
        self.seen = max([e["at"] for e in st["events"]] or [0.0])

    # ---- data -------------------------------------------------------------------

    def state(self):
        return self.store.load(), self.clock()

    def edit(self):
        return self.store.edit()

    def register(self, on):
        """Tell the helper an app is watching (it then leaves the chiming to us)."""
        with self.edit() as st:
            st["viewer"] = os.getpid() if on else None

    def shutdown(self):
        super().shutdown()
        try:
            self.register(False)
        except OSError:
            pass

    def selected(self, st):
        ts = st["timers"]
        if not ts:
            self.sel_id = None
            return None
        for t in ts:
            if t["id"] == self.sel_id:
                return t
        self.sel_id = ts[-1]["id"]
        return ts[-1]

    def next_redraw(self):
        """When the readout next changes (a second boundary), for the wake thread."""
        st, now = self.state()
        times = []
        if self.mode == "timers":
            times += [t["end"] for t in st["timers"] if t["state"] == "run"]
        elif self.mode == "pomo" and st["pomo"]["state"] == "run":
            times.append(st["pomo"]["end"])
        due = store.next_due(st)
        out = [now + ((e - now) % 1.0) + 0.005 for e in times]
        if due is not None:
            out.append(due + 0.005)
        if self.rings:
            out.append(self.rings[0][0])
        return min(out) if out else None

    def update(self, data):
        st, now = data
        due = store.next_due(st)
        if due is not None and due <= now:
            with self.edit() as s:
                store.tick(s, self.clock())
            st = self.store.load()
        new = [e for e in st["events"] if e["at"] > self.seen]
        if new:
            self.seen = max(e["at"] for e in new)
            e = new[-1]
            color = RED if e["kind"] == "timer" else GREEN if e["chime"] == "done" else ORANGE
            self.alert(e["title"] + ": " + e["detail"], color, icons.BELL, chime=e["chime"])
            if e["kind"] == "timer":
                self.mode = "timers"
                done = [t for t in st["timers"] if t["state"] == "done"]
                if done:
                    self.sel_id = max(done, key=lambda t: t["done_at"] or 0)["id"]
                t0 = self.clock()
                self.rings = [(t0 + 1.4 * i, e["chime"]) for i in range(1, ALARM_REPEAT)]
            else:
                self.mode = "pomo"
        while self.rings and self.rings[0][0] <= self.clock():
            _, kind = self.rings.pop(0)
            if self.settings.get("alert_sound", True):
                self.device.speaker.chime(kind)

    def ambient(self, data, screen):
        st, now = data
        if screen is not None:
            return False
        if self.mode == "watch" and st["watch"]["run"]:
            return True                            # tenths
        if self.mode == "timers" and any(t["state"] == "done" for t in st["timers"]):
            return True                            # blinking
        return False

    # ---- keys -------------------------------------------------------------------

    def home_key(self, k):
        if k in ("left", "right"):
            i = MODES.index(self.mode) + (1 if k == "right" else -1)
            self.mode = MODES[i % len(MODES)]
            self.rings = []
        elif k == "ok":
            {"timers": self.toggle_timer, "watch": self.watch_toggle, "pomo": self.pomo_toggle}[self.mode](self)
        elif self.mode == "timers" and k in ("up", "down"):
            st = self.store.load()
            ids = [t["id"] for t in st["timers"]]
            if ids:
                cur = self.selected(st)
                i = ids.index(cur["id"]) + (1 if k == "down" else -1)
                self.sel_id = ids[i % len(ids)]
        elif self.mode == "timers" and k in ("plus", "minus"):
            self.nudge(60 if k == "plus" else -60)
        else:
            super().home_key(k)

    def _with_timer(self, fn):
        sid = self.selected(self.store.load())
        if sid is None:
            return
        with self.edit() as st:
            for t in st["timers"]:
                if t["id"] == sid["id"]:
                    fn(t, self.clock())

    @staticmethod
    def toggle_timer(a):
        t = a.selected(a.store.load())
        if t is None:
            a.push(NewTimer())
        elif t["state"] == "done":
            a.rings = []
            a._with_timer(lambda t, now: store.reset_timer(t))
        else:
            a._with_timer(store.toggle_timer)

    def nudge(self, delta):
        if self.selected(self.store.load()) is None:
            return
        self._with_timer(lambda t, now: store.nudge_timer(t, now, delta))

    @staticmethod
    def reset_timer(a):
        a.rings = []
        a._with_timer(lambda t, now: store.reset_timer(t))

    @staticmethod
    def delete_timer(a):
        t = a.selected(a.store.load())
        if t is None:
            return

        def go(a2):
            with a2.edit() as st:
                st["timers"] = [x for x in st["timers"] if x["id"] != t["id"]]
            a2.sel_id = None
        a.push(Confirm("DELETE %s?" % t["name"], "IT WON'T RING", go))

    def add_timer(self, name, dur):
        with self.edit() as st:
            t = store.add_timer(st, self.clock(), name, dur)
        if t is None:
            self.toast("TIMERS FULL: DELETE ONE FIRST", RED, icons.WARN)
            return
        self.mode, self.sel_id = "timers", t["id"]

    @staticmethod
    def watch_toggle(a):
        with a.edit() as st:
            store.watch_toggle(st["watch"], a.clock())

    @staticmethod
    def watch_lap(a):
        with a.edit() as st:
            store.watch_lap(st["watch"], a.clock())

    @staticmethod
    def watch_reset(a):
        with a.edit() as st:
            store.watch_reset(st["watch"])

    @staticmethod
    def pomo_toggle(a):
        with a.edit() as st:
            store.pomo_toggle(st["pomo"], a.clock())

    @staticmethod
    def pomo_skip(a):
        with a.edit() as st:
            store.pomo_advance(st, a.clock(), counted=False)

    @staticmethod
    def pomo_reset(a):
        with a.edit() as st:
            store.pomo_reset(st["pomo"])

    def home_softkeys(self, data):
        st, now = data
        gear = ("", icons.GEAR, lambda a: a.push(SettingsMenu()))
        if self.mode == "timers":
            t = self.selected(st)
            if t is None:
                return [("NEW", None, lambda a: a.push(NewTimer())), None, None, None, gear]
            go = (("", icons.STOP, "ok") if t["state"] == "done" else
                  ("", icons.PAUSE, "ok") if t["state"] == "run" else ("", icons.PLAY, "ok"))
            return [("NEW", None, lambda a: a.push(NewTimer())), ("", RESET, self.reset_timer), go,
                    ("DEL", None, self.delete_timer), gear]
        if self.mode == "watch":
            w = st["watch"]
            el = store.watch_elapsed(w, now)
            return [("", RESET, self.watch_reset) if el > 0 and not w["run"] else None,
                    ("LAPS", None, lambda a: a.push(LapList())) if w["laps"] else None,
                    ("", icons.PAUSE, "ok") if w["run"] else ("", icons.PLAY, "ok"),
                    ("LAP", None, self.watch_lap) if w["run"] else None, gear]
        p = st["pomo"]
        busy = p["state"] != "idle" or p["count"] or p["phase"] != "work"
        return [("", RESET, self.pomo_reset) if busy else None, ("SKIP", None, self.pomo_skip),
                ("", icons.PAUSE, "ok") if p["state"] == "run" else ("", icons.PLAY, "ok"), None, gear]

    # ---- drawing ----------------------------------------------------------------

    def draw_home(self, c, data):
        st, now = data
        self.draw_tabs(c, st)
        {"timers": self.draw_timers, "watch": self.draw_watch, "pomo": self.draw_pomo}[self.mode](c, st, now)

    def draw_tabs(self, c, st):
        running = {"timers": any(t["state"] == "run" for t in st["timers"]),
                   "watch": st["watch"]["run"], "pomo": st["pomo"]["state"] == "run"}
        alarm = any(t["state"] == "done" for t in st["timers"])
        slot = W // 3
        for i, m in enumerate(MODES):
            x = i * slot + (1 if i else 0)
            sel = m == self.mode
            o = c.key(x, 0, slot - 2, 9, sel) if sel else 0
            label = TABS[m]
            fg = BLACK if sel else MID
            tw = text_width(label)
            lx = x + (slot - 2 - tw) // 2 + o
            with c.region(x, 0, slot - 1, 10, "tab", pad=0):
                c.text(lx, 1 + o, label, fg)
            if running[m] or (m == "timers" and alarm):
                dot = RED if (m == "timers" and alarm) else (BLACK if sel else ORANGE)
                c.fill(lx + tw + 2, 3 + o, 2, 2, dot)
        c.hline(0, 10, W, DROP)

    def draw_timers(self, c, st, now):
        t = self.selected(st)
        if t is None:
            digits.draw(c, W // 2, TOP + 12, "0:00", DIM, align="center")
            c.text(W // 2, TOP + 40, "NO TIMERS", MID, align="center")
            return
        ts = st["timers"]
        left = store.remaining(t, now)
        blink = int(anim_now() * 2) % 2 == 0
        if t["state"] == "done":
            color, icon = (RED if blink else DIM), icons.BELL
        elif t["state"] == "run":
            color, icon = ORANGE, icons.PLAY
        elif t["state"] == "pause":
            color, icon = MID, icons.PAUSE
        else:
            color, icon = WHITE, None
        tag = "%d/%d" % (ts.index(t) + 1, len(ts)) if len(ts) > 1 else ""
        name_w = W - (text_width(tag) + 6 if tag else 0) - (10 if icon else 0)
        c.label(0, TOP, icon, fit(t["name"], name_w), WHITE, icon_color=color if icon else None)
        if tag:
            c.text(W, TOP, tag, DIM, align="right")
        s = store.fmt(ceil_s(left))
        digits.draw(c, W // 2, TOP + 10, s, color, align="center")
        p = 1.0 if t["state"] == "done" else 1 - left / max(1.0, float(t["dur"]))
        bar(c, 0, TOP + 34, W, 5, p, RED if t["state"] == "done" else ORANGE)
        y = TOP + 43
        if len(ts) > 1:
            self.draw_chips(c, ts, t, now, y)
        else:
            c.text(W // 2, y + 2, self.status(t, now), MID, align="center")

    def status(self, t, now):
        if t["state"] == "run":
            return "RINGS AT " + time.strftime("%H:%M", time.localtime(t["end"]))
        if t["state"] == "pause":
            return "PAUSED"
        if t["state"] == "done":
            return "DONE " + time.strftime("%H:%M", time.localtime(t["done_at"] or now))
        return "READY: " + store.fmt(t["dur"])

    def draw_chips(self, c, ts, sel, now, y):
        n = min(4, len(ts))
        i = ts.index(sel)
        first = max(0, min(i - n // 2, len(ts) - n))
        cw = (W - (n - 1) * 3) // n - 1
        for k in range(n):
            t = ts[first + k]
            x = k * (cw + 4)
            down = t is sel
            o = c.key(x, y, cw, 11, down)
            fg = BLACK if down else (RED if t["state"] == "done" else ORANGE if t["state"] == "run" else MID)
            with c.region(x + o, y + o, cw, 11, "timer chip", pad=1):
                c.text(x + cw // 2 + o, y + 2 + o, fit(store.fmt(ceil_s(store.remaining(t, now))), cw - 2),
                       fg, align="center")
        if first > 0:
            c.fill(0, y + 13, 3, 1, DIM)
        if first + n < len(ts):
            c.fill(W - 3, y + 13, 3, 1, DIM)

    def draw_watch(self, c, st, now):
        w = st["watch"]
        el = store.watch_elapsed(w, now)
        color = ORANGE if w["run"] else (WHITE if el > 0 else DIM)
        y = TOP + 2
        if el < 3600:
            main = store.fmt(el)
            tenth = "." + str(int(el * 10) % 10)
            mw, tw = digits.width(main), digits.width(tenth, 1)
            x = (W - mw - tw - 2) // 2
            digits.draw(c, x, y, main, color)
            digits.draw(c, x + mw + 2, y + 10, tenth, color, scale=1)
        else:
            digits.draw(c, W // 2, y, store.fmt(el), color, align="center")
        laps = store.lap_times(w)
        rows = []
        if w["run"] or el > 0:
            cur = el - (w["laps"][-1] if w["laps"] else 0.0)
            if w["laps"] or w["run"]:
                rows.append(("LAP %d" % (len(laps) + 1), cur, el, ORANGE if w["run"] else MID))
        best = min(laps) if len(laps) >= 2 else None
        worst = max(laps) if len(laps) >= 2 else None
        for i in range(len(laps) - 1, -1, -1):
            col = GREEN if laps[i] == best else RED if laps[i] == worst else WHITE
            rows.append(("LAP %d" % (i + 1), laps[i], w["laps"][i], col))
        y = TOP + 25
        c.hline(0, y - 2, W, DROP)
        for label, lap, total, col in rows[:3]:
            c.text(0, y, label, MID)
            c.text(98, y, store.fmt(lap, tenths=True), col, align="right")
            c.text(W, y, store.fmt(total, tenths=True), DIM, align="right")
            y += 9

    def draw_pomo(self, c, st, now):
        p = st["pomo"]
        left = store.pomo_remaining(p, now)
        total = float(store.phase_len(p, p["phase"]))
        work = p["phase"] == "work"
        color = ORANGE if work else GREEN
        if p["state"] == "pause":
            color = MID
        cx, cy = 23, TOP + 29
        draw_ring(c, cx, cy, 16, 22, 1 - left / max(1.0, total), color)
        n = str(min(p["count"] + (1 if work else 0), 99) or 1)
        digits.draw(c, cx + 1, cy - 4, n, WHITE, scale=1, align="center")
        x0 = 52
        rw = W - x0
        icon = icons.PAUSE if p["state"] == "pause" else icons.PLAY if p["state"] == "run" else None
        c.label(x0, TOP + 1, icon, fit(PHASE_NAMES[p["phase"]], rw - 10), color if icon else WHITE)
        digits.draw(c, x0 + rw // 2, TOP + 11, store.fmt(ceil_s(left)), WHITE if p["state"] == "idle" else color,
                    align="center")
        y = TOP + 36
        every = p["every"]
        filled = every if p["phase"] == "long" else p["count"]
        gap = 9
        tx = x0 + (rw - (every * gap - 2)) // 2
        for i in range(every):
            c.bitmap(tx + i * gap, y, TOMATO if i < filled else TOMATO_EMPTY, RED if i < filled else DIM)
        c.text(x0 + rw // 2, y + 11, "TODAY %d" % self.today(p, now), MID, align="center")

    @staticmethod
    def today(p, now):
        return p["today"] if p.get("day") == time.strftime("%Y-%m-%d", time.localtime(now)) else 0


# ---- screens ------------------------------------------------------------------

class NewTimer(ListScreen):
    TITLE = "NEW TIMER"
    HELP = (("F X", "MOVE"), ("OK", "START IT"))

    def items(self, app, st):
        def typed(a):
            a.pop()
            a.push(TextEntry("HOW LONG?", "", ask_name,
                             validate=lambda s: None if store.parse_duration(s) else "TRY 5, 4:30 OR 1H20M",
                             hint="MINUTES, M:SS OR 1H20M"))

        def ask_name(a, s):
            dur = store.parse_duration(s)
            a.push(TextEntry("NAME IT", store.short_name(dur), lambda a2, n: a2.add_timer(
                n.strip() or store.short_name(dur), dur)))

        def preset(name, dur):
            return lambda a: (a.pop(), a.add_timer(name, dur))

        out = [(icons.SLIDERS, "TYPE A TIME", "", typed)]
        out += [(icons.CLOCK, name, store.fmt(dur), preset(name, dur)) for name, dur in PRESETS]
        return out


class LapList(ListScreen):
    TITLE = "LAPS"
    HELP = (("F X", "SCROLL"),)

    def items(self, app, data):
        st, now = data
        w = st["watch"]
        laps = store.lap_times(w)
        best = min(laps) if len(laps) >= 2 else None
        out = []
        for i in range(len(laps) - 1, -1, -1):
            tag = " BEST" if laps[i] == best else ""
            out.append((None, "LAP %d%s" % (i + 1, tag), store.fmt(laps[i], tenths=True), None))
        return out

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), None, ("", icons.ARROW_DOWN, "down"), None]


class SettingsMenu(ListScreen):
    TITLE = "SETTINGS"
    HELP = (("F X", "MOVE"), ("OK", "CHANGE"))

    def items(self, app, data):
        st, now = data
        p = st["pomo"]

        def pomo(key, choices):
            def go(a):
                with a.edit() as s:
                    q = s["pomo"]
                    q[key] = cycle(choices, q[key])
                    if q["state"] == "idle" and key == q["phase"]:
                        q["left"] = float(q[key])
            return go

        def sound(a):
            on = not a.settings.get("alert_sound", True)
            a.set_setting("alert_sound", on)
            a.toast("ALERT SOUND " + ("ON" if on else "OFF"), icon=icons.BELL)
            if on:
                a.device.speaker.chime("done")

        def sleep(a):
            a.set_setting("sleep", cycle(SLEEP_CHOICES, a.settings.get("sleep", 120)))

        sl = app.settings.get("sleep", 120)
        return [
            (icons.BELL, "ALERT SOUND", "ON" if app.settings.get("alert_sound", True) else "OFF", sound),
            (icons.CLOCK, "WORK", mins(p["work"]), pomo("work", WORK_CHOICES)),
            (icons.CLOCK, "SHORT BREAK", mins(p["short"]), pomo("short", SHORT_CHOICES)),
            (icons.CLOCK, "LONG BREAK", mins(p["long"]), pomo("long", LONG_CHOICES)),
            (icons.CLOCK, "LONG BREAK EVERY", "%d" % p["every"], pomo("every", EVERY_CHOICES)),
            (icons.MOON, "SCREEN OFF", "NEVER" if not sl else ("%d SEC" % sl if sl < 60 else mins(sl)), sleep),
        ]
