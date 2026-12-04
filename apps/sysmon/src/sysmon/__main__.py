"""System Monitor for the CardputerZero.

  sysmon               run on the device
  sysmon --preview D   render every screen with sample data to PNGs in D (works on a Mac)
  sysmon --dump        print one sample as JSON (checks the readers on the device)
"""

import argparse
import json
import os
import sys
import threading
import time

APP = "sysmon"


def run():
    from flipkit.run import Settings, run as run_app

    from .stats import Collector
    from .ui import Monitor

    wake = threading.Event()
    collector = Collector(wake)
    collector.start()
    app = Monitor(collector)
    settings = Settings(APP)
    app.save_setting = settings.save
    cfg = settings.load()
    app.settings.update({k: cfg[k] for k in ("sleep",) if k in cfg})
    run_app(app, wake)
    return 0


def dump():
    from .stats import Collector

    c = Collector(threading.Event())
    c.want = {"procs", "services"}
    c.sample(time.monotonic())
    time.sleep(1.0)
    snap = c.sample(time.monotonic() + 10)
    snap["procs"] = sorted(snap["procs"] or [], key=lambda p: -p["rss"])[:8]
    print(json.dumps(snap, indent=1, default=str))
    return 0


# ---- previews ------------------------------------------------------------------

def demo_snap():
    import math
    hist = [18 + 14 * math.sin(i / 6.0) + (30 if 40 < i < 48 else 0) + (i * 7 % 9) for i in range(72)]
    procs = [
        ("python3", "musicplayer", 1000, 61.2, 1.0), ("M5CardputerZero", "M5CardputerZero-APPLaunch", 1000, 38.4, 2.1),
        ("python3", "a1panel", 1000, 34.9, 3.5), ("python3", "sysmon", 1000, 22.1, 4.2),
        ("NetworkManager", "NetworkManager", 0, 14.8, 0.0), ("pipewire", "pipewire", 1000, 9.6, 0.7),
        ("bluetoothd", "bluetoothd", 0, 6.2, 0.0), ("systemd", "systemd", 0, 5.9, 0.0),
        ("wireplumber", "wireplumber", 1000, 5.1, 0.0), ("sshd-session", "sshd-session", 1000, 4.8, 0.3),
        ("cron", "cron", 0, 1.9, 0.0),
    ]
    rows = []
    for i, (comm, name, uid, rss, cpu) in enumerate(procs):
        rows.append({"pid": 400 + i * 97, "comm": comm, "name": name, "rss": rss, "cpu": cpu, "uid": uid,
                     "mine": uid == 1000,
                     "protected": comm in ("M5CardputerZero", "NetworkManager", "systemd", "sshd-session")
                     or name == "sysmon"})
    svc = [("bluealsa", "active", "enabled", "BlueALSA service"), ("bluetooth", "active", "enabled", "Bluetooth service"),
           ("cron", "active", "enabled", "Regular background program processing daemon"),
           ("dbus", "active", "", "D-Bus System Message Bus"), ("NetworkManager", "active", "enabled", "Network Manager"),
           ("ssh", "active", "enabled", "OpenBSD Secure Shell server"),
           ("systemd-journald", "active", "", "Journal Service"), ("upower", "active", "", "Daemon for power management"),
           ("hciuart", "failed", "enabled", "Configure Bluetooth Modems connected by UART"),
           ("lightdm", "inactive", "disabled", "Light Display Manager"), ("rsync", "inactive", "disabled", "fast remote file copy")]
    from .stats import protected_unit
    services = [{"unit": n + ".service", "name": n, "active": a, "sub": "running" if a == "active" else "dead",
                 "enabled": e, "desc": d, "protected": protected_unit(n + ".service")} for n, a, e, d in svc]
    return {"ready": True, "cpu": [27.0, 41.0, 12.0, 19.0, 36.0], "history": hist,
            "mem": {"total": 352, "used": 241, "swap_total": 511, "swap_used": 87},
            "temp": 48.3, "bat": {"pct": 53, "ma": -319.0, "now": 710, "full": 1750, "status": "discharging",
                                  "eta": 2.2 * 3600},
            "ssid": "Hotspot", "ip": "172.20.10.4", "dbm": -52.0, "uptime": 3 * 86400 + 4 * 3600 + 720,
            "load": 0.62, "procs": rows, "services": services}


class FakeCollector:
    def __init__(self, snap):
        self.snap = snap
        self.want = set()

    def refresh(self, what=None):
        pass


def preview(outdir):
    from flipkit import anim, icons
    from flipkit.gfx import GREEN, RED, panel_image

    from .ui import AskFirst, Monitor, ProcScreen, ServiceScreen

    os.makedirs(outdir, exist_ok=True)
    T0 = 1000.0

    def shot(name, setup=lambda a: None, **changes):
        anim.freeze(T0)
        snap = demo_snap()
        snap.update(changes)
        app = Monitor(FakeCollector(snap))
        app.overlay.until = 0
        setup(app)
        anim.freeze(T0 + 1.0)
        panel_image(app.render()).save(os.path.join(outdir, name + ".png"))

    def procs(a, sel=0, by="mem"):
        s = ProcScreen()
        s.by, s.sel = by, sel
        a.push(s)
        return s

    def services(a, sel=0):
        s = ServiceScreen()
        s.sel = sel
        a.push(s)
        return s

    shot("01-home")
    shot("02-home-charging", bat={"pct": 87, "ma": 512.0, "now": 1520, "full": 1750, "status": "charging", "eta": 1640})
    shot("03-home-busy", cpu=[96.0, 99.0, 94.0, 97.0, 93.0], temp=71.4,
         bat={"pct": 9, "ma": -480.0, "now": 150, "full": 1750, "status": "discharging", "eta": 1100},
         mem={"total": 352, "used": 334, "swap_total": 511, "swap_used": 402})
    shot("04-home-no-wifi", ssid=None, ip=None, dbm=None)
    shot("05-home-starting", ready=False)
    shot("06-help", lambda a: a.key("help"))
    shot("07-procs", lambda a: procs(a, 2))
    shot("08-procs-by-cpu", lambda a: procs(a, 0, "cpu"))
    shot("09-procs-scrolled", lambda a: procs(a, 9))

    def confirm(a):
        s = procs(a, 2)
        s.activate(a, s.selected(a))
    shot("10-end-confirm", confirm)

    def refused(a):
        s = procs(a, 1)
        s.activate(a, s.selected(a))
    shot("11-end-protected", refused)
    shot("12-end-done", lambda a: (procs(a, 2), a.toast("SENT STOP: A1PANEL", GREEN, icons.CHECK)))
    shot("13-services", lambda a: services(a, 2))
    shot("14-services-protected", lambda a: services(a, 4))

    def stop(a):
        s = services(a, 2)
        s.activate(a, s.selected(a))
    shot("15-stop-confirm", stop)

    def start(a):
        s = services(a, 9)
        s.activate(a, s.selected(a))
    shot("16-start-confirm", start)

    def pending(a):
        s = services(a, 2)
        s.pending["cron.service"] = "stop"
    shot("17-stopping", pending)
    shot("18-stop-failed", lambda a: (services(a, 2), a.toast("CRON: ACCESS DENIED", RED, icons.WARN)))
    shot("19-service-info", lambda a: (lambda s: s.other_key(a, "info"))(services(a, 8)))
    shot("20-services-reading", lambda a: services(a), services=None)
    shot("21-help-procs", lambda a: (procs(a, 2), a.key("help")))
    shot("22-help-services", lambda a: (services(a, 2), a.key("help")))
    shot("23-help-confirm", lambda a: (confirm(a), a.key("help")))
    shot("24-unused-key", lambda a: a.key("other"))
    print("wrote previews to", outdir)


def main(argv=None):
    p = argparse.ArgumentParser(prog=APP)
    p.add_argument("--preview", metavar="DIR")
    p.add_argument("--dump", action="store_true")
    a = p.parse_args(argv)
    if a.preview:
        preview(a.preview)
        return 0
    if a.dump:
        return dump()
    from flipkit.run import logged
    return logged(run, APP)


if __name__ == "__main__":
    sys.exit(main())
