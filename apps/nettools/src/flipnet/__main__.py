"""Network tools for the CardputerZero: Wi-Fi, ping, LAN devices, ports, speed, info.

  flipnet                       run on the device
  flipnet --preview D           render every screen with sample data to PNGs in D (works on a Mac)
  flipnet --tool wifi|link|ping HOST|lan [--force]|ports HOST [SPEC]|speed|info [--public]
                                run one tool headlessly and print JSON
"""

import argparse
import json
import os
import sys
import time

APP = "flipnet"


def run():
    from flipkit.run import Settings, run as run_app

    from .ui import NetApp

    settings = Settings(APP)
    cfg = settings.load()
    app = NetApp(cfg)
    app.save_setting = settings.save
    app.settings.update({k: cfg[k] for k in ("sleep",) if k in cfg})
    run_app(app, app.redraw)
    return 0


# ---- headless -----------------------------------------------------------------------

def tool(name, args, force=False, public=False):
    from flipkit.run import Settings

    from . import net
    from .ui import DEFAULTS

    out = {}
    if name == "wifi":
        out = {"networks": net.wifi_scan(rescan=True)}
    elif name == "link":
        out = net.link_info()
    elif name == "ping":
        host = args[0] if args else "1.1.1.1"
        s = net.PingSession(host, interval=0.5).start()
        time.sleep(0.5 * int(args[1]) if len(args) > 1 else 3.0)
        s.stop.set()
        out = {"host": host, "ip": s.ip, "error": s.error, "sent": s.sent, "recv": s.recv,
               "loss": s.loss, "min": s.min, "avg": s.avg, "max": s.max, "hist": s.hist}
    elif name == "lan":
        info = net.lan()
        if not info:
            return {"error": "no network"}
        cfg = Settings(APP).load()
        gw_mac = net.gateway_mac(info.get("gateway"), info["dev"])
        home = net.home_status(cfg.get("home_lans", DEFAULTS["home_lans"]), info["net"], gw_mac)
        sweep = home in ("home", "pin") or force
        t0 = time.monotonic()
        res = net.lan_devices(info, do_sweep=sweep)
        out = {"info": info, "gw_mac": gw_mac, "home": home, "swept": sweep,
               "seconds": round(time.monotonic() - t0, 1), "count": len(res["devices"]),
               "devices": res["devices"]}
        if not sweep:
            out["note"] = "not the home LAN: ARP table only (--force to sweep)"
    elif name == "ports":
        host = args[0] if args else "127.0.0.1"
        ports = net.parse_ports(args[1] if len(args) > 1 else "common")
        ip = net.resolve(host)
        res = {}
        t0 = time.monotonic()
        net.check_ports(ip, ports, lambda p, st, ms: res.__setitem__(p, (st, ms)))
        out = {"host": host, "ip": ip, "seconds": round(time.monotonic() - t0, 1),
               "open": sorted(p for p, (st, _) in res.items() if st == "open"),
               "results": {p: res[p] for p in sorted(res)}}
    elif name == "speed":
        samples = []
        out = net.speed_test(lambda m, b, s: samples.append(round(m, 1)))
        out["samples"] = samples
    elif name == "info":
        out = {"host": net.hostname(), "route": net.default_route(), "interfaces": net.interfaces()}
        if public:
            out["public"] = net.public_ip()
    else:
        raise SystemExit("unknown tool " + name)
    return out


# ---- previews ----------------------------------------------------------------------------

def preview(outdir):
    from flipkit import anim
    from flipkit.gfx import panel_image

    from . import net, ui

    os.makedirs(outdir, exist_ok=True)
    T0 = 1000.0

    def shot(name, setup=lambda a: None, at=1.0):
        anim.freeze(T0)
        app = ui.NetApp(offline=True)
        app.status = {"ssid": "HomeNet", "ip": "192.168.1.226", "net": "192.168.1.0/24",
                      "gateway": "192.168.1.1"}
        app.overlay.until = 0
        setup(app)
        anim.freeze(T0 + at)
        panel_image(app.render()).save(os.path.join(outdir, name + ".png"))

    def push(screen, fill=lambda s: None):
        def go(a):
            a.push(screen)
            fill(screen)
        return go

    NETS = [("HomeNet", 78, 2, 2417, "WPA2 WPA3", True), ("HomeNet", 61, 44, 5220, "WPA2 WPA3", False),
            ("Kotiverkko_5G", 55, 36, 5180, "WPA2", False), ("DIRECT-7a-HP Laser", 48, 6, 2437, "WPA2", False),
            ("", 40, 11, 2462, "WPA2", False), ("Telia-WiFi-A8F2", 32, 1, 2412, "WPA1 WPA2", False),
            ("FreeCafe", 22, 149, 5745, "", False), ("Very Long Network Name That Goes On", 12, 13, 2472,
                                                     "WPA2 802.1X", False), ("old-router", 9, 6, 2437, "WEP", False)]

    def nets(s):
        s.nets = [{"in_use": u, "ssid": n, "bssid": "2E:74:F5:1D:50:%02X" % i, "chan": ch, "freq": f,
                   "band": net.band(f), "signal": sig, "security": sec or "--", "sec": net.short_security(sec)}
                  for i, (n, sig, ch, f, sec, u) in enumerate(NETS)]

    LINK = {"dev": "wlan0", "ssid": "HomeNet", "ip": "192.168.1.226/24", "gateway": "192.168.1.1",
            "dns": ["192.168.1.1"], "rssi": -40, "signal": 78, "bssid": "2E:74:F5:1D:50:88", "chan": 2,
            "freq": 2417, "band": "2G", "security": "WPA2 WPA3", "mac": "02:00:00:5E:10:01"}

    def ping(s, n=60, lost=(17, 18, 41), paused=False):
        import math
        s.s.ip = "1.1.1.1" if s.host == "1.1.1.1" else "104.18.27.120"
        for i in range(n):
            s.s.record(None if i in lost else 9 + 4 * math.sin(i / 4.0) + (25 if i in (30, 31) else 0) + (i * 7 % 5))
        s.s.paused = paused

    DEVS = [(1, "28:74:F5:1D:50:7F", "router.lan", 2.1, "GW"), (12, "B8:27:EB:12:34:56", "octopi.lan", 4.0, ""),
            (23, "DC:A6:32:AA:BB:CC", "homeassistant.lan", 3.2, ""), (40, "00:11:32:9A:0B:1C", "", None, ""),
            (57, "A4:83:E7:01:02:03", "Dogs-MacBook-Air.lan", 6.4, ""), (88, "3C:22:FB:44:55:66", "", 12.0, ""),
            (101, "AC:BC:32:77:88:99", "bambu-a1.lan", 8.8, ""), (172, "FC:B2:14:88:84:1A", "dog-mac.lan", 1.9, ""),
            (226, "02:00:00:5E:10:01", "cp0", None, "ME")]

    def lan(s, state="done", show="name"):
        s.info = {"dev": "wlan0", "ip": "192.168.1.226", "net": "192.168.1.0/24", "gateway": "192.168.1.1"}
        s.net, s.state, s.show, s.home = "192.168.1.0/24", state, show, "home"
        s.devices = [{"ip": "192.168.1.%d" % n, "mac": m, "name": nm, "rtt": r, "tag": t}
                     for n, m, nm, r, t in DEVS]
        if state == "sweeping":
            s.progress, s.found = 0.6, 7

    def ports(s, running=False):
        s.host, s.ip = "192.168.1.1", "192.168.1.1"
        s.ports = list(net.COMMON_PORTS)
        res = {22: ("closed", 3.1), 53: ("open", 2.4), 80: ("open", 2.0), 443: ("open", 2.2),
               445: ("silent", None), 21: ("closed", 2.9), 23: ("closed", 2.5), 8080: ("error", None)}
        s.results = dict(list(res.items())[:4]) if running else res
        s.running = running

    def speed(s, done=True):
        import math
        s.samples = [20 + 30 * (1 - math.exp(-i / 6.0)) + (i * 13 % 7) for i in range(45 if done else 22)]
        s.mbps = s.samples[-1]
        s.bytes = 20_000_000 if done else 8_100_000
        s.secs = 11.3 if done else 4.2
        s.running = not done
        if done:
            s.result = {"mbps": 41.7, "peak": 55.3, "bytes": s.bytes, "seconds": s.secs, "ttfb_ms": 23.0}

    IFACES = [{"name": "wlan0", "state": "UP", "mac": "02:00:00:5E:10:01", "ipv4": ["192.168.1.226/24"],
               "ipv6": ["fe80::e605:6f4d:118:4682/64"]},
              {"name": "usb0", "state": "DOWN", "mac": "6E:1D:0A:22:33:44", "ipv4": [], "ipv6": []}]

    def info(s, public=None):
        s.host, s.route, s.ifaces, s.public = "cp0", {"gateway": "192.168.1.1", "dev": "wlan0"}, IFACES, public

    shot("01-menu")
    shot("02-menu-down", lambda a: [a.key("down") for _ in range(5)])
    shot("03-wifi", push(ui.WifiScreen(), nets))
    shot("04-wifi-scanning", push(ui.WifiScreen(), lambda s: setattr(s, "scanning", True)))
    shot("05-wifi-detail", lambda a: (push(ui.WifiScreen(), nets)(a), a.key("down"), a.key("down"), a.key("ok")))
    shot("06-wifi-scroll", lambda a: (push(ui.WifiScreen(), nets)(a), [a.key("down") for _ in range(8)]))
    shot("07-link", push(ui.LinkScreen(), lambda s: setattr(s, "info", LINK)))
    shot("08-link-off", push(ui.LinkScreen(), lambda s: setattr(s, "info", {"dev": "wlan0", "mac": LINK["mac"],
                                                                            "dns": []})))
    shot("09-hosts", push(ui.HostPicker("PING", ui.start_ping)))
    shot("10-host-typing", lambda a: (a.push(ui.HostPicker("PING", ui.start_ping)), a.key("ok")))
    shot("11-ping", push(ui.PingScreen("1.1.1.1"), ping))
    shot("12-ping-name", push(ui.PingScreen("a-really-long-hostname.example.org"), lambda s: ping(s, 140)))
    shot("13-ping-paused", push(ui.PingScreen("1.1.1.1"), lambda s: ping(s, 20, paused=True)))
    shot("14-ping-lost", push(ui.PingScreen("1.1.1.1"), lambda s: ping(s, 25, lost=range(20, 25))))
    shot("15-ping-resolving", push(ui.PingScreen("debian.org")))
    shot("16-ping-nohost", push(ui.PingScreen("nope.invalid"),
                                lambda s: setattr(s.s, "error", "CAN'T FIND HOST")))
    shot("17-lan", push(ui.LanScreen(), lan))
    shot("18-lan-mac", push(ui.LanScreen(), lambda s: lan(s, show="mac")))
    shot("19-lan-sweeping", push(ui.LanScreen(), lambda s: lan(s, "sweeping")))
    shot("20-lan-detail", lambda a: (push(ui.LanScreen(), lan)(a), a.key("ok")))

    def ask(a):
        s = ui.LanScreen()
        a.push(s)
        lan(s, "ask")
        s.ask(a)
    shot("21-lan-ask", ask)
    shot("22-ports", push(ui.PortScreen(), ports))
    shot("23-ports-running", push(ui.PortScreen(), lambda s: ports(s, True)))
    shot("24-ports-new", push(ui.PortScreen(), lambda s: setattr(s, "host", "192.168.1.1")))
    shot("25-ports-typing", lambda a: (push(ui.PortScreen(), ports)(a), a.key("s2")))
    shot("26-speed-idle", push(ui.SpeedScreen()))
    shot("27-speed-running", push(ui.SpeedScreen(), lambda s: speed(s, False)))
    shot("28-speed-done", push(ui.SpeedScreen(), speed))
    shot("29-speed-error", push(ui.SpeedScreen(), lambda s: setattr(s, "error", "NO CONNECTION")))
    shot("30-info", push(ui.InfoScreen(), info))
    shot("31-info-public", push(ui.InfoScreen(), lambda s: info(s, {"ip": "203.0.113.47", "loc": "FI"})))
    shot("32-info-scroll", lambda a: (push(ui.InfoScreen(), info)(a), [a.key("down") for _ in range(6)]))
    shot("33-help", lambda a: a.key("help"))
    shot("34-help-ports", lambda a: (push(ui.PortScreen(), ports)(a), a.key("help")))
    shot("35-unused-key", lambda a: a.key("other"))
    print("wrote previews to", outdir)


def main(argv=None):
    p = argparse.ArgumentParser(prog=APP)
    p.add_argument("--preview", metavar="DIR")
    p.add_argument("--tool", nargs="+", metavar="NAME")
    p.add_argument("--force", action="store_true", help="lan: sweep even off the home LAN")
    p.add_argument("--public", action="store_true", help="info: look up the public IP")
    a = p.parse_args(argv)
    if a.preview:
        preview(a.preview)
        return 0
    if a.tool:
        print(json.dumps(tool(a.tool[0], a.tool[1:], a.force, a.public), indent=1, default=str))
        return 0
    from flipkit.run import logged
    return logged(run, APP)


if __name__ == "__main__":
    sys.exit(main())
