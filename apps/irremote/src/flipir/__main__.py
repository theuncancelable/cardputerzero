"""IR Remote for the CardputerZero: learn buttons from real remotes, send them,
import Flipper Zero .ir files, and a scanner that decodes whatever it hears.

  flipir                         the app
  flipir --send FILE.ir BUTTON   send one button (every code under that name) and exit
  flipir --scan                  print what the receiver hears (Ctrl+C stops)
  flipir --preview DIR           render every screen to PNGs (works on a Mac)
"""

import argparse
import sys
import threading

APP = "flipir"


def ignore_ir_keyboard():
    """The IR receiver is also a keyboard to Linux (the kernel's RC-6 decoder
    turns MCE remote presses into key events). Pointing a remote at the board
    while learning mustn't drive the app, so leave that device out."""
    from flipkit import keys
    original = keys.open_keyboards

    def keyboards(known=()):
        out = []
        for d in original(known):
            if d.name in ("gpio_ir_recv", "vc4-hdmi") or "ir_recv" in (d.phys or ""):
                d.close()
            else:
                out.append(d)
        return out
    keys.open_keyboards = keyboards


def run():
    from flipkit.run import Settings, run as run_app

    from . import lirc
    from .hub import Hub
    from .ui import IRApp

    ignore_ir_keyboard()
    wake = threading.Event()
    tx, rx = lirc.find()
    app = IRApp(Hub(tx, rx, wake))
    settings = Settings(APP)
    app.save_setting = settings.save
    cfg = settings.load()
    app.settings.update({k: cfg[k] for k in ("sleep",) if k in cfg})
    run_app(app, wake)
    return 0


def send(path, button):
    from . import irfile, lirc
    tx, _ = lirc.find()
    if not tx:
        print("no IR transmitter", file=sys.stderr)
        return 1
    r = irfile.load(path)
    codes = [s for s in r.signals if s.name.lower() == button.lower()]
    if not codes:
        print("no button %r; buttons: %s" % (button, ", ".join(r.buttons())), file=sys.stderr)
        return 1
    s = lirc.Sender(tx)
    for c in codes:
        s.send(c)
    return 0


def scan():
    import time
    from . import irproto, lirc
    _, rx = lirc.find()
    if not rx:
        print("no IR receiver", file=sys.stderr)
        return 1
    r = lirc.Receiver(rx)
    try:
        while True:
            for f in r.poll(0.2):
                if irproto.is_repeat(f):
                    continue
                p, code = irproto.decode(f).describe()
                print(time.strftime("%H:%M:%S"), p, code, "(%d timings)" % len(f), flush=True)
    except KeyboardInterrupt:
        return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog=APP, description="Learn and send IR remote buttons.")
    p.add_argument("--send", nargs=2, metavar=("FILE", "BUTTON"))
    p.add_argument("--scan", action="store_true")
    p.add_argument("--preview", metavar="DIR")
    a = p.parse_args(argv)
    if a.preview:
        from .preview import preview
        preview(a.preview)
        return 0
    if a.send:
        return send(*a.send)
    if a.scan:
        return scan()
    from flipkit.run import logged
    return logged(run, APP)


if __name__ == "__main__":
    sys.exit(main())
