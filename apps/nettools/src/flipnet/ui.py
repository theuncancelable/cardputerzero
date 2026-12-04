"""Network screens: a menu of tools, each its own screen.

Workers run in daemon threads, write into their screen's data and set
app.redraw; nothing here blocks the frame loop. Previews (app.offline) start
no threads: they fill the same data by hand.
"""

import logging
import threading
import time

from flipkit import icons
from flipkit.anim import now
from flipkit.gfx import BLACK, DIM, DROP, GREEN, MID, ORANGE, RED, W, WHITE, fit, text_width
from flipkit.textentry import TextEntry
from flipkit.ui import AH, App, Confirm, ListScreen, draw_spinner

from . import net

log = logging.getLogger("flipnet")

# ---- icons (7 px) --------------------------------------------------------------------

WIFI = ["..###..", ".#...#.", "#.....#", "..###..", ".#...#.", ".......", "...#..."]
PULSE = ["..#....", "..#....", ".#.#...", "#..#..#", "...#.#.", "....#..", "....#.."]
LAN = ["..###..", "..###..", "...#...", ".#####.", ".#...#.", "###.###", "###.###"]
PLUG = [".#...#.", ".#...#.", "#######", "#######", ".#####.", "..###..", "...#..."]
GAUGE = ["..###..", ".#...#.", "#....##", "#...#.#", "#..#..#", "#######"]
LOCK = [".###.", "#...#", "#####", "##.##", "#####"]

DEFAULTS = {
    "recent": ["1.1.1.1", "8.8.8.8", "debian.org"],
    "ports": "common",
    # LANs that may be swept without asking. The router's MAC is pinned on the
    # first sweep, so another network that happens to use the same subnet asks.
    "home_lans": [{"net": "192.168.1.0/24"}],
}


def bg(app, fn, *a):
    """Run fn in a daemon thread (not in previews), then redraw."""
    if app.offline:
        return

    def work():
        try:
            fn(*a)
        except Exception:
            log.exception("worker %s", getattr(fn, "__name__", fn))
        finally:
            app.redraw.set()
    threading.Thread(target=work, daemon=True).start()


def bars_icon(c, x, y, n, color):
    """Four rising bars, 7 px tall; missing ones as dim stubs."""
    for i in range(4):
        h = 2 + i * 5 // 3
        c.fill(x + i * 2, y + 7 - h, 1, h, color if i < n else DROP)


def dbm_bars(dbm):
    if dbm is None:
        return 0
    return 4 if dbm >= -55 else 3 if dbm >= -65 else 2 if dbm >= -75 else 1 if dbm >= -85 else 0


def nice_max(v):
    for m in (5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000):
        if v <= m:
            return m
    return v


def graph(c, x, y, w, h, vals, vmax, color=ORANGE, lost=RED):
    """Newest on the right; a lit top on a dithered column; None = lost (red tick)."""
    c.sunken(x, y, w, h)
    inner = h - 2
    vals = vals[-(w - 2):]
    x0 = x + 1 + (w - 2 - len(vals))
    for i, v in enumerate(vals):
        if v is None:
            c.fill(x0 + i, y + 1, 1, 2, lost)
            continue
        n = max(1, min(inner, int(round(inner * v / max(1e-9, vmax)))))
        top = y + 1 + inner - n
        if n > 1:
            c.dither(x0 + i, top + 1, 1, n - 1, DIM)
        c.fill(x0 + i, top, 1, 1, color)


def fmt_ms(v):
    if v is None:
        return "--"
    return "%.1f" % v if v < 100 else "%d" % round(v)


def fmt_mbps(v):
    if v is None:
        return "--"
    return "%.1f" % v if v < 100 else "%d" % round(v)


# ---- tables ------------------------------------------------------------------------------

class Table:
    """A dense list under a header: rows of 9 px, the selected row lit.
    Instant scrolling (smooth scrolling tears the panel)."""

    modal = False
    ROW = 9
    TOP = 9
    EMPTY = "NOTHING YET"
    keep_awake = False

    def __init__(self):
        self.sel = 0
        self.top = 0

    def busy(self):
        return False

    def ambient(self):
        return False

    def rows(self, app):
        return []

    def key(self, app, k):
        rows = self.rows(app)
        if k == "back":
            app.pop()
        elif k in ("up", "down") and rows:
            self.sel = (self.sel + (1 if k == "down" else -1)) % len(rows)
        elif k == "ok" and rows:
            self.activate(app, rows[min(self.sel, len(rows) - 1)])
        else:
            self.other_key(app, k)

    def activate(self, app, r):
        pass

    def other_key(self, app, k):
        pass

    def header(self, c, app):
        pass

    def draw_row(self, c, r, y, sel, rw):
        pass

    def draw(self, app, c, st):
        self.header(c, app)
        c.hline(0, self.TOP - 1, W, DROP)
        rows = self.rows(app)
        if not rows:
            c.text(W // 2, self.TOP + (AH() - self.TOP) // 2 - 3, self.EMPTY, MID, align="center")
            return
        self.sel = max(0, min(self.sel, len(rows) - 1))
        n = max(1, (AH() - self.TOP + 1) // self.ROW)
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


def nav_keys(mid=None, right=None):
    return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), mid,
            ("", icons.ARROW_DOWN, "down"), right]


# ---- the app and its menu ----------------------------------------------------------------

class Menu(ListScreen):
    KEEP_CASE = True

    def items(self, app, st):
        s = app.status
        recent = app.cfg.get("recent") or []
        return [
            (WIFI, "WI-FI", s.get("ssid") or "", lambda a: a.push(WifiScreen())),
            (PULSE, "PING", recent[0] if recent else "", lambda a: a.push(HostPicker("PING", start_ping))),
            (LAN, "LAN DEVICES", "", lambda a: a.push(LanScreen())),
            (PLUG, "PORT CHECK", "TCP", lambda a: a.push(PortScreen())),
            (GAUGE, "SPEED TEST", "%dMB" % (net.SPEED_CAP // 1000000), lambda a: a.push(SpeedScreen())),
            (icons.INFO, "INFO", s.get("ip") or "", lambda a: a.push(InfoScreen())),
        ]


class NetApp(App):
    TITLE = "NETWORK KEYS"
    HELP = (("F  X", "MOVE"),
            ("OK  6", "OPEN A TOOL"))

    def __init__(self, cfg=None, offline=False):
        super().__init__()
        self.cfg = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
        self.cfg.update(cfg or {})
        self.offline = offline
        self.redraw = threading.Event()
        self.menu = Menu()
        self.status = {}
        self._status_t = -1e9
        self.later = []               # things a worker wants done on the UI thread

    def remember(self, key, value):
        self.cfg[key] = value
        self.save_setting(key, value)

    def add_recent(self, host):
        r = [h for h in self.cfg.get("recent", []) if h.lower() != host.lower()]
        self.remember("recent", ([host] + r)[:6])

    # home = the menu
    def update(self, st):
        while self.later:
            self.later.pop(0)(self)
        if not self.stack and not self.offline and time.monotonic() - self._status_t > 15:
            self._status_t = time.monotonic()
            bg(self, self._read_status)

    def _read_status(self):
        info = net.lan() or {}
        self.status = {"ip": info.get("ip"), "net": info.get("net"), "gateway": info.get("gateway"),
                       "ssid": None}
        dev = net.wifi_device()
        if dev:
            out = net.sh(["nmcli", "-t", "-f", "GENERAL.CONNECTION", "dev", "show", dev]) or ""
            ssid = out.partition(":")[2].strip()
            self.status["ssid"] = ssid if ssid and ssid != "--" else None

    def draw_home(self, c, st):
        self.menu.draw(self, c, st)

    def home_softkeys(self, st):
        return self.menu.softkeys(self, st)

    def home_key(self, k):
        if k == "back":
            super().home_key(k)
        elif k in ("up", "down", "ok"):
            self.menu.key(self, k)
        elif k == "right":
            self.menu.key(self, "ok")
        else:
            super().home_key(k)

    def busy(self):
        return self.menu.busy()

    def ambient(self, st, screen):
        return screen is None and self.menu.ambient()


# ---- Wi-Fi -----------------------------------------------------------------------------------

class WifiScreen(Table):
    TOP = 8
    TITLE = "WI-FI KEYS"
    HELP = (("F  X", "MOVE"),
            ("OK", "DETAILS OF A NETWORK"),
            ("6", "SCAN AGAIN"),
            ("8", "THIS CONNECTION"))
    EMPTY = "NO NETWORKS FOUND"

    def __init__(self):
        super().__init__()
        self.nets = None
        self.scanning = False
        self.error = None

    def on_enter(self, app):
        self.scan(app)

    def scan(self, app):
        if self.scanning or app.offline:
            return
        self.scanning = True

        def work():
            try:
                nets = net.wifi_scan(rescan=True)
                if nets is None:
                    self.error = "NMCLI FAILED"
                else:
                    self.nets, self.error = nets, None
            finally:
                self.scanning = False
        bg(app, work)

    def ambient(self):
        return self.scanning

    def rows(self, app):
        return self.nets or []

    def softkeys(self, app, st):
        return nav_keys(("SCAN", None, "scan"), ("LINK", None, "link"))

    def other_key(self, app, k):
        if k == "scan":
            self.scan(app)
        elif k in ("link", "right"):
            app.push(LinkScreen())

    def activate(self, app, n):
        app.overlay.show("%s: %s  CH %d  %d MHZ  %d%%  %s" % (
            n["ssid"] or "HIDDEN", n["bssid"], n["chan"], n["freq"], n["signal"], n["security"]), 6)

    def header(self, c, app):
        c.text(0, 0, "WI-FI", ORANGE)
        if self.scanning:
            c.text(W - 12, 0, "SCANNING", MID, align="right")
            draw_spinner(c, W - 4, 3, r=3)
        elif self.error:
            c.text(W, 0, self.error, RED, align="right")
        elif self.nets is not None:
            c.text(W, 0, "%d NEARBY" % len(self.nets), MID, align="right")

    def draw(self, app, c, st):
        if self.nets is None and self.scanning:
            self.header(c, app)
            c.hline(0, self.TOP - 1, W, DROP)
            c.text(W // 2, 36, "LOOKING FOR NETWORKS", MID, align="center")
            return
        super().draw(app, c, st)

    def draw_row(self, c, n, y, sel, rw):
        ink = BLACK if sel else None
        bars_icon(c, 2, y, net.signal_bars(n["signal"]), ink or (GREEN if n["in_use"] else ORANGE))
        name = n["ssid"] or "(hidden)"
        c.text(12, y, fit(name, rw - 12 - 66, keep_case=True),
               ink or (GREEN if n["in_use"] else WHITE if n["ssid"] else DIM), keep_case=True)
        c.text(rw - 46, y, str(n["chan"] or "-"), ink or MID, align="right")
        c.text(rw - 30, y, n["band"], ink or MID, align="right")
        c.text(rw - 2, y, n["sec"], ink or (RED if n["sec"] in ("OPEN", "WEP") else WHITE), align="right")


class LinkScreen:
    """The current connection, refreshed every two seconds while open."""

    modal = False
    keep_awake = True
    TITLE = "CONNECTION KEYS"
    HELP = (("6", "READ AGAIN NOW"),)
    ROW = 8

    def __init__(self):
        self.info = None
        self.stop = threading.Event()

    def on_enter(self, app):
        def loop():
            while not self.stop.is_set():
                try:
                    self.info = net.link_info()
                except Exception:
                    log.exception("link")
                app.redraw.set()
                self.stop.wait(2.0)
        if not app.offline:
            threading.Thread(target=loop, daemon=True).start()

    def on_exit(self, app):
        self.stop.set()

    def busy(self):
        return False

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), None, ("READ", None, "read"), None, None]

    def key(self, app, k):
        if k == "back":
            app.pop()
        elif k == "read":
            bg(app, lambda: setattr(self, "info", net.link_info()))

    def draw(self, app, c, st):
        i = self.info
        if i is None:
            c.text(W // 2, 30, "READING...", MID, align="center")
            return
        if not i.get("dev"):
            c.text(W // 2, 30, "NO WI-FI ADAPTER", MID, align="center")
            return
        y = 0

        def row(label, value, color=WHITE, keep=False):
            nonlocal y
            c.text(0, y, label, MID)
            vx = text_width(label) + 6
            c.text(W, y, fit(value, W - vx, keep_case=keep), color, align="right", keep_case=keep)
            y += self.ROW

        if not i.get("ssid"):
            row("WI-FI", "NOT CONNECTED", MID)
        else:
            row("SSID", i["ssid"], GREEN, keep=True)
            dbm = i.get("rssi")
            sig = "%d DBM" % dbm if dbm is not None else "--"
            if i.get("signal") is not None:
                sig += "  %d%%" % i["signal"]
            c.text(0, y, "SIGNAL", MID)
            bars_icon(c, 40, y, dbm_bars(dbm), ORANGE)
            c.text(W, y, sig, WHITE, align="right")
            y += self.ROW
        row("IP", i.get("ip") or "NONE", WHITE if i.get("ip") else MID)
        row("GATEWAY", i.get("gateway") or "--")
        row("DNS", " ".join(i.get("dns") or []) or "--")
        if i.get("bssid"):
            row("BSSID", i["bssid"])
            row("CHANNEL", "%d  %d MHZ" % (i.get("chan", 0), i.get("freq", 0)))
            row("SECURITY", i.get("security") or "--")
        row("MAC", i.get("mac") or "--")


# ---- hosts -------------------------------------------------------------------------------------

def valid_host(t):
    t = t.strip()
    if not t:
        return "TYPE A HOST OR IP"
    if " " in t or len(t) > 253:
        return "NOT A HOST NAME"
    return None


class HostPicker(ListScreen):
    """Recent hosts, the router, or type a new one."""

    KEEP_CASE = True
    HELP = (("F  X", "MOVE"),
            ("OK", "USE THIS HOST"))

    def __init__(self, title, on_pick):
        super().__init__()
        self.TITLE = title + " KEYS"
        self.on_pick = on_pick

    def pick(self, app, host):
        app.pop()
        app.add_recent(host)
        self.on_pick(app, host)

    def items(self, app, st):
        out = [(None, "NEW HOST...", "", lambda a: a.push(TextEntry(
            "HOST OR IP", "", lambda a2, t: self.pick(a2, t.strip()), validate=valid_host,
            hint="E.G. 1.1.1.1 OR DEBIAN.ORG")))]
        gw = app.status.get("gateway")
        if gw:
            out.append((None, "router", gw, lambda a: self.pick(a, gw)))
        for h in app.cfg.get("recent", []):
            out.append((None, h, "", lambda a, h=h: self.pick(a, h)))
        return out


def start_ping(app, host):
    app.push(PingScreen(host))


# ---- ping ------------------------------------------------------------------------------------

class PingScreen:
    modal = False
    keep_awake = True
    TITLE = "PING KEYS"
    HELP = (("6  OK", "PAUSE / GO ON"),
            ("8", "CLEAR THE STATS"))

    def __init__(self, host):
        self.host = host
        self.s = net.PingSession(host)

    def on_enter(self, app):
        self.s.on_change = app.redraw.set
        if not app.offline:
            self.s.start()

    def on_exit(self, app):
        self.s.stop.set()

    def busy(self):
        return False

    def ambient(self):
        return self.s.ip is None and self.s.error is None

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), None,
                ("", icons.PLAY if self.s.paused else icons.PAUSE, "pause"), None, ("CLR", None, "clear")]

    def key(self, app, k):
        if k == "back":
            app.pop()
        elif k in ("pause", "ok"):
            self.s.paused = not self.s.paused
        elif k == "clear":
            self.s.reset()

    def draw(self, app, c, st):
        s = self.s
        ipw = text_width(s.ip) + 6 if s.ip and s.ip != self.host else 0
        c.text(0, 0, fit(self.host, W - ipw, keep_case=True), WHITE, keep_case=True)
        if ipw:
            c.text(W, 0, s.ip, MID, align="right")
        if s.ip is None and s.error is None:
            draw_spinner(c, W // 2, 30)
            c.text(W // 2, 42, "LOOKING UP", MID, align="center")
            return
        if s.error and not s.hist:
            c.text(W // 2, 32, s.error, RED, align="center")
            return
        got = [v for v in s.hist if v is not None]
        vmax = nice_max(max(got) if got else 5)
        graph(c, 0, 9, W, 32, s.hist, vmax)
        c.text(2, 11, "%dMS" % vmax, DIM)
        last = s.hist[-1] if s.hist else None
        if s.paused:
            c.text(0, 44, "PAUSED", MID, scale=2)
        elif s.hist and last is None:
            c.text(0, 44, "LOST", RED, scale=2)
        elif s.hist:
            c.text(0, 44, fmt_ms(last), WHITE, scale=2)
            c.text(text_width(fmt_ms(last), 2) + 3, 51, "MS", MID)
        loss = s.loss
        c.text(W, 44, "LOSS %d%%" % round(loss), RED if loss >= 5 else GREEN if s.sent else MID, align="right")
        c.text(W, 53, "%d/%d" % (s.recv, s.sent), MID, align="right")
        c.text(0, 63, "MIN %s  AVG %s  MAX %s" % (fmt_ms(s.min), fmt_ms(s.avg), fmt_ms(s.max)), MID)


# ---- LAN -----------------------------------------------------------------------------------------

class AskSweep(Confirm):
    """Not the home LAN: ask before sweeping. Closes only itself."""

    CLOSE_ALL = False


class LanScreen(Table):
    TOP = 8
    TITLE = "LAN KEYS"
    HELP = (("F  X", "MOVE"),
            ("OK", "DETAILS"),
            ("6", "SHOW MAC / NAME"),
            ("8", "SWEEP AGAIN"))
    EMPTY = "NO DEVICES"

    def __init__(self):
        super().__init__()
        self.info = None
        self.devices = None
        self.net = None
        self.state = "start"          # start, reading, sweeping, done, nolan, asked-no
        self.progress = 0.0
        self.found = 0
        self.show = "name"
        self.home = None
        self.stop = threading.Event()

    def on_enter(self, app):
        bg(app, self._begin, app)

    def on_exit(self, app):
        self.stop.set()

    def _begin(self, app):
        self.state = "reading"
        info = net.lan()
        if not info:
            self.state = "nolan"
            return
        self.info, self.net = info, net.sweep_hosts(info["net"], info["ip"])[0]
        gw_mac = net.gateway_mac(info.get("gateway"), info["dev"])
        self.home = net.home_status(app.cfg.get("home_lans"), info["net"], gw_mac)
        self.devices = net.lan_devices(info, do_sweep=False)["devices"]   # the ARP table, no traffic
        if self.home == "pin" and gw_mac:
            lans = [dict(e) for e in app.cfg.get("home_lans", [])]
            for e in lans:
                if e.get("net") == info["net"]:
                    e["gw_mac"] = gw_mac
            app.remember("home_lans", lans)
            self.home = "home"
        if self.home == "home":
            self._sweep(app)
        else:
            self.state = "ask"
            app.later.append(self.ask)
            app.redraw.set()

    def ask(self, app):
        if app.stack and app.stack[-1] is self:
            app.push(AskSweep("NOT YOUR HOME LAN", "SWEEP %s?" % self.net,
                              lambda a: bg(a, self._sweep, a)))

    def _sweep(self, app):
        self.state = "sweeping"
        self.progress, self.found = 0.0, 0

        def prog(done, total, alive):
            self.progress, self.found = done / max(1, total), alive
            app.redraw.set()
        res = net.lan_devices(self.info, do_sweep=True, progress=prog, stop=self.stop)
        self.devices = res["devices"]
        self.state = "done"

    def ambient(self):
        return self.state in ("reading", "sweeping")

    def rows(self, app):
        return self.devices or []

    def softkeys(self, app, st):
        sweep = None
        if self.info and self.state in ("done", "ask"):
            sweep = ("SCAN", None, "sweep")
        return nav_keys(("MAC" if self.show == "name" else "NAME", None, "show"), sweep)

    def other_key(self, app, k):
        if k == "show":
            self.show = "mac" if self.show == "name" else "name"
        elif k == "sweep" and self.info and self.state in ("done", "ask"):
            if self.home == "home":
                bg(app, self._sweep, app)
            else:
                self.ask(app)

    def activate(self, app, d):
        bits = [d["mac"] or "NO MAC", d["name"] or "NO NAME"]
        if d["rtt"] is not None:
            bits.append("%s MS" % fmt_ms(d["rtt"]))
        app.overlay.show("%s%s: %s" % (d["ip"], "  " + d["tag"] if d["tag"] else "", "  ".join(bits)), 6)

    def header(self, c, app):
        c.text(0, 0, self.net or "LAN", ORANGE)
        if self.state == "sweeping":
            c.sunken(W - 40, 1, 40, 6)
            c.fill(W - 39, 2, int(38 * self.progress), 4, ORANGE)
            c.text(W - 44, 0, "%d" % self.found, MID, align="right")
        elif self.state == "ask":
            c.text(W, 0, "ARP ONLY", RED, align="right")
        elif self.devices is not None and self.state == "done":
            c.text(W, 0, "%d FOUND" % len(self.devices), MID, align="right")

    def draw(self, app, c, st):
        if self.state == "nolan":
            c.text(W // 2, 30, "NOT ON A NETWORK", MID, align="center")
            return
        if self.devices is None:
            self.header(c, app)
            c.hline(0, self.TOP - 1, W, DROP)
            draw_spinner(c, W // 2, 34)
            return
        super().draw(app, c, st)

    def draw_row(self, c, d, y, sel, rw):
        ink = BLACK if sel else None
        short = "." + d["ip"].rsplit(".", 1)[1] if self.net and self.net.endswith("/24") else d["ip"]
        ipw = 24 if short.startswith(".") else 80
        c.text(2, y, short, ink or WHITE)
        tag_w = 14 if d["tag"] else 0
        if d["tag"]:
            c.text(rw - 2, y, d["tag"], ink or GREEN, align="right")
        room = rw - 2 - ipw - tag_w - 2
        if self.show == "mac":
            c.text(ipw, y, fit(d["mac"] or "--", room), ink or MID)
        else:
            name = d["name"] or "--"
            c.text(ipw, y, fit(name, room, keep_case=True), ink or (WHITE if d["name"] else DIM), keep_case=True)


# ---- ports ------------------------------------------------------------------------------------------

STATE_LABEL = {"open": ("OPEN", GREEN), "closed": ("CLOSED", MID), "silent": ("NO REPLY", DIM),
               "error": ("UNREACH", RED)}


class PortScreen(Table):
    TITLE = "PORT CHECK KEYS"
    HELP = (("5", "HOST TO CHECK"),
            ("6", "TYPE PORTS: 22,80,8000-8010"),
            ("7", "COMMON PORTS"),
            ("8  OK", "RUN THE CHECK"),
            ("F  X", "SCROLL RESULTS"))
    TOP = 20
    EMPTY = "NOT RUN YET"

    def __init__(self):
        super().__init__()
        self.host = None
        self.ip = None
        self.results = {}
        self.ports = []
        self.running = False
        self.error = None
        self.stop = threading.Event()

    def on_enter(self, app):
        recent = app.cfg.get("recent") or []
        self.host = app.status.get("gateway") or (recent[0] if recent else None)

    def on_exit(self, app):
        self.stop.set()

    def ambient(self):
        return self.running

    def spec(self, app):
        return app.cfg.get("ports") or "common"

    def rows(self, app):
        return sorted(self.results.items(), key=lambda kv: (kv[1][0] != "open", kv[0]))

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("HOST", None, "host"), ("PORT", None, "ports"),
                ("STD", None, "common"), None if self.running else ("RUN", None, "run")]

    def key(self, app, k):
        if k == "ok":
            k = "run"
        super().key(app, k)

    def other_key(self, app, k):
        if k == "host":
            def picked(a, h):
                self.host = h
            app.push(HostPicker("PORT CHECK", picked))
        elif k == "ports":
            def done(a, t):
                a.remember("ports", t.strip() or "common")
            def check(t):
                try:
                    net.parse_ports(t)
                except ValueError as e:
                    return str(e)
            cur = self.spec(app)
            app.push(TextEntry("PORTS", "" if cur == "common" else cur, done, validate=check,
                               hint="22,80,8000-8010"))
        elif k == "common":
            app.remember("ports", "common")
        elif k == "run" and not self.running:
            self.run(app)

    def run(self, app):
        if not self.host:
            app.toast("PICK A HOST FIRST", RED, icons.WARN)
            return
        try:
            self.ports = net.parse_ports(self.spec(app))
        except ValueError as e:
            app.toast(str(e), RED, icons.WARN)
            return
        self.results, self.error, self.running, self.sel, self.top = {}, None, True, 0, 0
        self.stop = threading.Event()

        def work():
            try:
                self.ip = net.resolve(self.host)
            except (OSError, UnicodeError):
                self.error = "CAN'T FIND HOST"
                self.running = False
                return

            def got(p, state, ms):
                self.results[p] = (state, ms)
                app.redraw.set()
            try:
                net.check_ports(self.ip, self.ports, got, self.stop)
            finally:
                self.running = False
        bg(app, work)

    def header(self, c, app):
        c.text(0, 0, "HOST", MID)
        c.text(36, 0, fit(self.host or "NONE", W - 36, keep_case=True), WHITE if self.host else DIM,
               keep_case=True)
        c.text(0, 9, "PORTS", MID)
        spec = self.spec(app)
        label = "COMMON (%d)" % len(net.COMMON_PORTS) if spec == "common" else spec
        if self.running:
            right = "%d/%d" % (len(self.results), len(self.ports))
        elif self.error:
            right = self.error
        elif self.results:
            right = "%d OPEN" % sum(1 for s, _ in self.results.values() if s == "open")
        else:
            right = ""
        rw = text_width(right) + 6 if right else 0
        c.text(36, 9, fit(label, W - 36 - rw), WHITE)
        if right:
            c.text(W, 9, right, RED if self.error else GREEN if "OPEN" in right else MID, align="right")

    def draw(self, app, c, st):
        if self.running and not self.results:
            self.header(c, app)
            c.hline(0, self.TOP - 1, W, DROP)
            draw_spinner(c, W // 2, 42)
            return
        super().draw(app, c, st)

    def draw_row(self, c, kv, y, sel, rw):
        p, (state, ms) = kv
        ink = BLACK if sel else None
        label, color = STATE_LABEL.get(state, ("?", MID))
        c.text(28, y, str(p), ink or WHITE, align="right")
        c.text(34, y, fit(net.service(p).upper(), 52), ink or MID)
        c.text(rw - 2, y, label, ink or color, align="right")
        if ms is not None:
            c.text(rw - 52, y, "%sMS" % fmt_ms(ms), ink or DIM, align="right")


# ---- speed -----------------------------------------------------------------------------------------------

class SpeedScreen:
    modal = False
    keep_awake = True
    TITLE = "SPEED TEST KEYS"
    HELP = (("6  OK", "START / STOP"),)

    def __init__(self):
        self.samples = []
        self.mbps = None
        self.bytes = 0
        self.secs = 0.0
        self.result = None
        self.error = None
        self.running = False
        self.stop = threading.Event()

    def on_exit(self, app):
        self.stop.set()

    def busy(self):
        return False

    def ambient(self):
        return self.running and not self.samples

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), None, ("STOP" if self.running else "GO", None, "go"), None, None]

    def key(self, app, k):
        if k == "back":
            app.pop()
        elif k in ("go", "ok"):
            if self.running:
                self.stop.set()
            else:
                self.start(app)

    def start(self, app):
        self.samples, self.mbps, self.bytes, self.secs = [], None, 0, 0.0
        self.result, self.error, self.running = None, None, True
        self.stop = threading.Event()

        def sample(mbps, total, secs):
            self.samples.append(mbps)
            self.mbps, self.bytes, self.secs = mbps, total, secs
            app.redraw.set()

        def work():
            try:
                self.result = net.speed_test(sample, self.stop)
                self.bytes = self.result["bytes"]
                self.secs = self.result["seconds"]
            except Exception as e:
                log.exception("speed")
                self.error = "NO CONNECTION" if isinstance(e, OSError) else "FAILED"
            finally:
                self.running = False
        bg(app, work)

    def draw(self, app, c, st):
        cap = net.SPEED_CAP // 1000000
        c.text(0, 0, "DOWNLOAD", ORANGE)
        c.text(W, 0, "CLOUDFLARE", MID, align="right")
        c.text(0, 9, "USES UP TO %d MB OF DATA" % cap, DIM)
        r = self.result
        big = r["mbps"] if r else self.mbps
        if self.error:
            c.text(0, 19, self.error, RED, scale=2)
        elif big is None:
            if self.running:
                draw_spinner(c, 8, 26)
                c.text(20, 23, "CONNECTING", MID)
            else:
                c.text(0, 19, "--", DIM, scale=2)
        else:
            s = fmt_mbps(big)
            c.text(0, 19, s, GREEN if r else WHITE, scale=2)
            c.text(text_width(s, 2) + 3, 26, "MBIT/S", MID)
        if r:
            c.text(W, 19, "AVERAGE", MID, align="right")
            c.text(W, 27, "1ST BYTE %sMS" % fmt_ms(r["ttfb_ms"]), MID, align="right")
        vmax = nice_max(max(self.samples) if self.samples else 10)
        graph(c, 0, 36, W, 25, self.samples, vmax, GREEN if r else ORANGE)
        c.text(2, 38, "%d" % vmax, DIM)
        c.text(0, 63, "%.1f/%d MB  %.1fS" % (self.bytes / 1e6, cap, self.secs), MID)
        if r:
            c.text(W, 63, "PEAK %s" % fmt_mbps(r["peak"]), MID, align="right")


# ---- info ----------------------------------------------------------------------------------------------

class InfoScreen(Table):
    TITLE = "INFO KEYS"
    HELP = (("F  X", "SCROLL"),
            ("8", "LOOK UP THE PUBLIC IP (ASKS CLOUDFLARE)"))
    ROW = 8
    TOP = 0

    def __init__(self):
        super().__init__()
        self.ifaces = None
        self.route = {}
        self.host = ""
        self.public = None          # None: not asked; "..." asking; dict or error str
        self.top = 0

    def on_enter(self, app):
        def read():
            self.host = net.hostname()
            self.route = net.default_route()
            self.ifaces = net.interfaces()
        bg(app, read)

    def ambient(self):
        return self.public == "..."

    def lines(self):
        out = [("HOST", self.host or "--", WHITE)]
        if self.route.get("gateway"):
            out.append(("ROUTE", "%s VIA %s" % (self.route.get("dev"), self.route["gateway"]), WHITE))
        p = self.public
        if p is None:
            out.append(("PUBLIC IP", "ON REQUEST", DIM))
        elif p == "...":
            out.append(("PUBLIC IP", "ASKING...", MID))
        elif isinstance(p, dict):
            out.append(("PUBLIC IP", "%s %s" % (p.get("ip") or "?", p.get("loc") or ""), GREEN))
        else:
            out.append(("PUBLIC IP", p, RED))
        for i in self.ifaces or []:
            up = i["state"] in ("UP", "UNKNOWN") and (i["ipv4"] or i["state"] == "UP")
            out.append((i["name"].upper(), i["state"], GREEN if up else MID))
            for a in i["ipv4"]:
                out.append(("  IPV4", a, WHITE))
            if i["mac"]:
                out.append(("  MAC", i["mac"], MID))
            for a in i["ipv6"][:1]:
                out.append(("  IPV6", a, DIM))
        return out

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), None, ("", icons.ARROW_DOWN, "down"),
                ("", icons.GLOBE, "public")]

    def _n(self):
        return AH() // self.ROW

    def key(self, app, k):
        n = len(self.lines())
        if k == "back":
            app.pop()
        elif k == "up":
            self.top = max(0, self.top - 1)
        elif k == "down":
            self.top = max(0, min(n - self._n(), self.top + 1))
        elif k == "public" and self.public != "...":
            self.public = "..."

            def ask():
                try:
                    self.public = net.public_ip()
                except Exception:
                    self.public = "NO ANSWER"
            bg(app, ask)

    def draw(self, app, c, st):
        if self.ifaces is None:
            c.text(W // 2, 30, "READING...", MID, align="center")
            return
        lines = self.lines()
        n = self._n()
        self.top = max(0, min(self.top, max(0, len(lines) - n)))
        scroll = len(lines) > n
        right = W - (5 if scroll else 0)
        for j, (label, value, color) in enumerate(lines[self.top:self.top + n]):
            y = j * self.ROW
            indent = label.startswith(" ")
            c.text(6 if indent else 0, y, label.strip(), DIM if indent else MID)
            lx = (6 if indent else 0) + text_width(label.strip()) + 6
            c.text(right, y, fit(value, right - lx), color, align="right")
        if scroll:
            c.sunken(W - 4, 0, 4, AH())
            th = max(6, (AH() - 2) * n // len(lines))
            ty = 1 + int((AH() - 2 - th) * self.top / max(1, len(lines) - n))
            c.raised(W - 3, ty, 2, th - 1, ORANGE)
