"""System Monitor screens: home (everything at a glance), processes, services."""

import threading

from flipkit import icons
from flipkit.anim import now
from flipkit.gfx import BLACK, DIM, DROP, GREEN, MID, ORANGE, RED, W, WHITE, fit
from flipkit.ui import AH, App, Confirm

from . import stats

# ---- formatting --------------------------------------------------------------


def fmt_dur(sec):
    if sec is None:
        return "--"
    m = int(sec // 60)
    if m < 60:
        return "%dM" % m
    h, m = divmod(m, 60)
    if h < 24:
        return "%dH%02d" % (h, m)
    d, h = divmod(h, 24)
    return "%dD %02dH" % (d, h)


def fmt_mb(mb):
    if mb is None:
        return "--"
    if mb >= 1024:
        return "%.1fG" % (mb / 1024)
    if mb < 10:
        return "%.1fM" % mb
    return "%dM" % round(mb)


def level(pct, warn=70, crit=90):
    return RED if pct >= crit else ORANGE if pct >= warn else WHITE


def temp_color(t):
    return RED if t >= 75 else ORANGE if t >= 65 else WHITE


def wifi_bars(dbm):
    if dbm is None:
        return 0
    return 4 if dbm >= -55 else 3 if dbm >= -65 else 2 if dbm >= -75 else 1 if dbm >= -85 else 0


# ---- widgets -----------------------------------------------------------------


def bar(c, x, y, w, h, frac, color):
    """A level in a sunken well."""
    c.sunken(x, y, w, h)
    n = int(round((w - 2) * max(0.0, min(1.0, frac))))
    if n > 0:
        c.fill(x + 1, y + 1, n, h - 2, color)


def graph(c, x, y, w, h, values, color=ORANGE):
    """CPU history in a well: newest on the right, a lit top on a dithered column."""
    c.sunken(x, y, w, h)
    inner = h - 2
    vals = values[-(w - 2):]
    x0 = x + 1 + (w - 2 - len(vals))
    for i, v in enumerate(vals):
        n = int(round(inner * v / 100.0))
        if n <= 0:
            continue
        top = y + 1 + inner - n
        if n > 1:
            c.dither(x0 + i, top + 1, 1, n - 1, DIM)
        c.fill(x0 + i, top, 1, 1, color)


def signal_icon(c, x, y, bars, color):
    """Four rising bars, 7 px tall; missing ones as dim stubs."""
    for i in range(4):
        h = 2 + i * 5 // 3
        c.fill(x + i * 2, y + 7 - h, 1, h, color if i < bars else DROP)


def row_text(c, x, xr, y, label, value, vcolor=WHITE):
    c.text(x, y, label, MID)
    c.text(xr, y, value, vcolor, align="right")


# ---- home --------------------------------------------------------------------


class Monitor(App):
    TITLE = "MONITOR KEYS"
    HELP = (("4  OK  C", "PROCESSES"),
            ("5  Z", "SERVICES"))

    def __init__(self, collector):
        super().__init__()
        self.collector = collector
        self.results = []             # (ok, text) from background actions, shown as banners

    def state(self):
        return self.collector.snap

    def update(self, st):
        while self.results:
            ok, text = self.results.pop(0)
            if ok:
                self.toast(text, GREEN, icons.CHECK)
            else:
                self.toast(text, RED, icons.WARN)

    def home_softkeys(self, st):
        return [("PROC", None, "procs"), ("SERV", None, "services"), None, None, ("", icons.BACK, "back")]

    def home_key(self, k):
        if k in ("procs", "ok", "right"):
            self.push(ProcScreen())
        elif k in ("services", "left"):
            self.push(ServiceScreen())
        else:
            super().home_key(k)

    def draw_home(self, c, st):
        if not st.get("ready"):
            c.text(W // 2, AH() // 2 - 3, "READING...", MID, align="center")
            return
        L, LR, R, RR = 0, 73, 80, W - 1
        c.vline(76, 0, AH() - 1, DROP)

        # CPU: total, history, one bar per core
        cpu = st["cpu"]
        row_text(c, L, LR, 0, "CPU", "%d%%" % round(cpu[0]), level(cpu[0]))
        graph(c, L, 9, 74, 16, st["history"])
        cores = cpu[1:] or [cpu[0]]
        gap = 2
        cw = (74 - gap * (len(cores) - 1)) // len(cores)
        for i, v in enumerate(cores):
            bar(c, L + i * (cw + gap), 26, cw, 5, v / 100.0, RED if v >= 90 else ORANGE)

        mem = st["mem"] or {}
        if mem:
            row_text(c, L, LR, 34, "RAM", "%d/%dM" % (mem["used"], mem["total"]),
                     level(100.0 * mem["used"] / max(1, mem["total"]), 80, 92))
            bar(c, L, 43, 74, 5, mem["used"] / max(1, mem["total"]), ORANGE)
            if mem["swap_total"]:
                row_text(c, L, LR, 52, "SWAP", "%d/%dM" % (mem["swap_used"], mem["swap_total"]))
            else:
                row_text(c, L, LR, 52, "SWAP", "OFF", MID)
        row_text(c, L, LR, 62, "UP", fmt_dur(st.get("uptime")))

        # Right: temperature, battery, Wi-Fi
        t = st.get("temp")
        row_text(c, R, RR, 0, "TEMP", "%.1f°" % t if t is not None else "--", temp_color(t or 0))
        b = st.get("bat")
        if b:
            charging = b["status"] in ("charging", "full") or (b["ma"] or 0) > 5
            pcolor = GREEN if charging else RED if b["pct"] <= 15 else WHITE
            row_text(c, R, RR, 10, "BAT", "%d%%" % b["pct"], pcolor)
            bar(c, R, 19, 74, 5, b["pct"] / 100.0, GREEN if charging else RED if b["pct"] <= 15 else ORANGE)
            if b["ma"] is not None:
                c.text(R, 27, "%+dMA" % round(b["ma"]), GREEN if b["ma"] > 5 else WHITE)
            if b["status"] == "full":
                c.text(RR, 27, "FULL", GREEN, align="right")
            elif b["eta"] is not None:
                c.text(RR, 27, fmt_dur(b["eta"]), GREEN if charging else MID, align="right")
            if b["now"] and b["full"]:
                c.text(R, 36, "%d/%dMAH" % (b["now"], b["full"]), MID)
        else:
            row_text(c, R, RR, 10, "BAT", "NONE", MID)

        dbm = st.get("dbm")
        c.text(R, 46, "WIFI", MID)
        signal_icon(c, R + 27, 46, wifi_bars(dbm), ORANGE)
        c.text(RR, 46, "%dDB" % dbm if dbm is not None else "OFF", WHITE if dbm is not None else MID, align="right")
        c.text(R, 55, fit(st.get("ssid") or ("NOT CONNECTED" if dbm is None else "--"), 74),
               WHITE if st.get("ssid") else MID)
        c.text(R, 64, fit(st.get("ip") or "NO ADDRESS", 74), WHITE if st.get("ip") else MID)


# ---- lists -----------------------------------------------------------------------


class AskFirst(Confirm):
    """Confirm that goes back to the list after YES (the kit's goes home)."""

    HELP = (("4  8", "NO / YES"),
            ("Z  C", "SWITCH NO / YES"),
            ("OK", "ANSWER"))

    def key(self, app, k):
        if k == "ok" and self.yes:
            self.flash_t0 = now()
            app.pop()
            self.on_yes(app)
        else:
            super().key(app, k)


class Table:
    """A dense list: 7 rows of 9 px under a one-line header, the selected row
    lit up. Instant scrolling (smooth scrolling tears the panel)."""

    modal = False
    ROW = 9
    TOP = 9
    WANT = None                   # what the collector should read while we're open

    def __init__(self):
        self.sel = 0
        self.top = 0
        self.sel_key = None       # keeps the selection on the same row when the list reorders

    def on_enter(self, app):
        app.collector.want.add(self.WANT)
        app.collector.refresh(self.WANT)

    def on_exit(self, app):
        app.collector.want.discard(self.WANT)

    def busy(self):
        return False

    def rows(self, app, st):
        return []

    def row_key(self, r):
        return id(r)

    def _sync(self, rows):
        if self.sel_key is not None:
            for i, r in enumerate(rows):
                if self.row_key(r) == self.sel_key:
                    self.sel = i
                    break
        self.sel = max(0, min(self.sel, len(rows) - 1))
        if rows:
            self.sel_key = self.row_key(rows[self.sel])

    def selected(self, app):
        rows = self.rows(app, app.state())
        if not rows:
            return None
        self._sync(rows)
        return rows[self.sel]

    def key(self, app, k):
        rows = self.rows(app, app.state())
        if k == "back":
            app.pop()
        elif not rows:
            return
        elif k in ("up", "down"):
            self._sync(rows)
            self.sel = (self.sel + (1 if k == "down" else -1)) % len(rows)
            self.sel_key = self.row_key(rows[self.sel])
        elif k == "ok":
            self.activate(app, self.selected(app))
        else:
            self.other_key(app, k)

    def activate(self, app, r):
        pass

    def other_key(self, app, k):
        pass

    def header(self, c, app, st, rows):
        pass

    def draw_row(self, c, r, y, sel, rw):
        pass

    def draw(self, app, c, st):
        rows = self.rows(app, st)
        self.header(c, app, st, rows)
        c.hline(0, self.TOP - 1, W, DROP)
        if rows is None:
            c.text(W // 2, 34, "READING...", MID, align="center")
            return
        self._sync(rows)
        n = (AH() - self.TOP + 1) // self.ROW
        if self.sel < self.top:
            self.top = self.sel
        elif self.sel >= self.top + n:
            self.top = self.sel - n + 1
        self.top = max(0, min(self.top, max(0, len(rows) - n)))
        scroll = len(rows) > n
        rw = W - 5 if scroll else W
        for i in range(self.top, min(len(rows), self.top + n)):
            y = self.TOP + (i - self.top) * self.ROW
            sel = i == self.sel
            if sel:
                c.fill(0, y, rw, self.ROW - 1, ORANGE)
            self.draw_row(c, rows[i], y + 1, sel, rw)
        if scroll:
            h = AH() - self.TOP
            c.sunken(W - 4, self.TOP, 4, h)
            th = max(6, (h - 2) * n // len(rows))
            ty = self.TOP + 1 + int((h - 2 - th) * self.top / max(1, len(rows) - n))
            c.raised(W - 3, ty, 2, th - 1, ORANGE)


class ProcScreen(Table):
    WANT = "procs"
    HELP = (("F  X", "MOVE"),
            ("OK  6", "END IT (ASKS FIRST)"),
            ("8", "SORT BY CPU / MEMORY"))

    def __init__(self):
        super().__init__()
        self.by = "mem"

    def rows(self, app, st):
        procs = st.get("procs")
        if procs is None:
            return None
        k = "rss" if self.by == "mem" else "cpu"
        return sorted(procs, key=lambda p: (p[k], p["rss"]), reverse=True)

    def row_key(self, r):
        return r["pid"]

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("END", None, "ok"),
                ("", icons.ARROW_DOWN, "down"), ("CPU" if self.by == "mem" else "MEM", None, "sort")]

    def other_key(self, app, k):
        if k == "sort":
            self.by = "cpu" if self.by == "mem" else "mem"
            self.sel, self.top = 0, 0
            self.sel_key = None

    def activate(self, app, p):
        if p is None:
            return
        if p["protected"]:
            app.toast("PROTECTED: THE DEVICE NEEDS IT", RED, icons.WARN)
            return

        def end(a):
            ok, msg = stats.end_process(p)
            a.results.append((ok, "%s: %s" % (msg, p["name"].upper())))
            a.collector.refresh("procs")

        who = "" if p["mine"] else "  (ROOT)" if p["uid"] == 0 else "  (OTHER USER)"
        app.push(AskFirst(fit("END %s?" % p["name"], W - 34), "PID %d  %s%s" % (p["pid"], fmt_mb(p["rss"]), who), end))

    def header(self, c, app, st, rows):
        c.text(0, 0, "PROCESSES", ORANGE)
        c.text(W - 1, 0, "MEM  CPU" if self.by == "mem" else "CPU  MEM", MID, align="right")
        if rows:
            c.text(64, 0, "%d" % len(rows), DIM)

    def draw_row(self, c, p, y, sel, rw):
        name_c = BLACK if sel else DIM if p["protected"] else WHITE if p["mine"] else MID
        val_c = BLACK if sel else MID
        c.text(2, y, fit(p["name"], 84), name_c)
        first, second = (fmt_mb(p["rss"]), "%d%%" % round(p["cpu"])) if self.by == "mem" else \
            ("%d%%" % round(p["cpu"]), fmt_mb(p["rss"]))
        c.text(rw - 30, y, first, BLACK if sel else WHITE, align="right")
        c.text(rw - 2, y, second, val_c, align="right")


STATE = {"active": ("ON", GREEN), "failed": ("FAIL", RED), "activating": ("UP~", ORANGE),
         "deactivating": ("DOWN~", ORANGE)}


class ServiceScreen(Table):
    WANT = "services"
    HELP = (("F  X", "MOVE"),
            ("OK  6", "START / STOP (ASKS)"),
            ("8", "WHAT IT IS"))

    def __init__(self):
        super().__init__()
        self.pending = {}         # unit -> "start" / "stop" while systemctl runs

    def rows(self, app, st):
        return st.get("services")

    def row_key(self, r):
        return r["unit"]

    def _running(self, s):
        return s["active"] in ("active", "activating", "reloading")

    def softkeys(self, app, st):
        s = self.selected(app)
        mid = None
        if s and s["unit"] not in self.pending:
            if not self._running(s):
                mid = ("RUN", None, "ok")
            elif not s["protected"]:
                mid = ("STOP", None, "ok")
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), mid,
                ("", icons.ARROW_DOWN, "down"), ("INFO", None, "info")]

    def other_key(self, app, k):
        if k == "info":
            s = self.selected(app)
            if s:
                text = "%s: %s" % (s["name"].upper(), (s["desc"] or s["sub"]).upper())
                app.overlay.show(text, 4)

    def activate(self, app, s):
        if s is None or s["unit"] in self.pending:
            return
        action = "start" if not self._running(s) else "stop"
        if action == "stop" and s["protected"]:
            app.toast("PROTECTED: THE DEVICE NEEDS IT", RED, icons.WARN)
            return

        def go(a):
            self.pending[s["unit"]] = action

            def work():
                ok, msg = stats.service_action(s["unit"], action)
                a.results.append((ok, "%s: %s" % (s["name"].upper(), msg.upper())))
                self.pending.pop(s["unit"], None)
                a.collector.refresh("services")

            threading.Thread(target=work, daemon=True).start()

        detail = fit(s["desc"] or s["unit"], W - 34)
        app.push(AskFirst(fit("%s %s?" % (action.upper(), s["name"]), W - 34), detail, go))

    def header(self, c, app, st, rows):
        c.text(0, 0, "SERVICES", ORANGE)
        if rows:
            on = sum(1 for s in rows if self._running(s))
            c.text(W - 1, 0, "%d ON" % on, MID, align="right")

    def draw_row(self, c, s, y, sel, rw):
        name_c = BLACK if sel else DIM if s["protected"] else WHITE
        c.text(2, y, fit(s["name"], 84), name_c)
        if s["enabled"] == "enabled":
            c.text(rw - 34, y, "BOOT", BLACK if sel else DIM, align="right")
        if s["unit"] in self.pending:
            label, color = "WAIT", ORANGE
        else:
            label, color = STATE.get(s["active"], ("OFF", MID))
        c.text(rw - 2, y, label, BLACK if sel else color, align="right")
