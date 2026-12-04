"""QR for the CardputerZero: show text, links, the Wi-Fi network or device info
as a QR code, as big and crisp as the panel allows.

  flipqr                          the menu
  flipqr --text "https://..."     straight to that code (ESC quits back to the caller)
  flipqr --stdin [--hide]         the text from standard input (secrets: not in argv/ps);
                                  --hide shows no text beside the code
  flipqr --title NAME             heading beside the code
  flipqr --wifi                   the current Wi-Fi network's join code
  flipqr --device ssh|ip|zerodesk|hostname
  flipqr --png FILE --text ...    write the code to a PNG instead (no screen needed)
  flipqr --preview DIR            render every screen to PNGs (works on a Mac)
"""

import argparse
import sys
import threading

APP = "flipqr"


def build(a, app):
    """The screen the command line asks for, or None for the menu."""
    from . import sources
    from .ui import DEVICE_ICON, QR_ICON, QRScreen, TEXT_ICON, wifi_screen

    text = a.text
    if a.stdin:
        text = sys.stdin.read().rstrip("\n")
    if text is not None:
        if a.hide:
            return QRScreen(a.title or "QR CODE", text, QR_ICON, shown=None, detail=["TEXT HIDDEN"])
        return QRScreen(a.title or "TEXT", text, TEXT_ICON, shown=text, savable=True,
                        editable=True, saved=app.saved.has(text))
    if a.wifi:
        return wifi_screen(app)
    if a.device:
        items = dict((k.lower().split()[0], (k, v)) for k, v in sources.device_items(app.ip))
        k, v = items.get(a.device, next(iter(items.values())))
        return QRScreen(k, v, DEVICE_ICON, shown=v)
    return None


def run(a):
    from flipkit.run import Settings, run as run_app

    from . import sources
    from .ui import QRApp

    app = QRApp(ip=sources.ip_address())
    settings = Settings(APP)
    app.save_setting = settings.save
    cfg = settings.load()
    app.settings.update({k: cfg[k] for k in ("sleep",) if k in cfg})
    first = build(a, app)
    if first is not None:
        app.open_direct(first)
    elif a.wifi:
        return 1

    wake = threading.Event()

    def look():                       # the SSID for the menu, without holding up the first frame
        app.find_wifi()
        wake.set()
    if app.wifi is Ellipsis:
        threading.Thread(target=look, daemon=True).start()
    run_app(app, wake)
    return 0


def write_png(a, path):
    from . import qr
    text = sys.stdin.read().rstrip("\n") if a.stdin else a.text
    if text is None:
        print("--png needs --text or --stdin", file=sys.stderr)
        return 2
    m = qr.matrix(text)
    px = max(4, 400 // (len(m) + 8))
    qr.picture(m, (len(m) + 8) * px).save(path)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog=APP, description="Show text as a QR code.")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--text", help="show this text or link")
    g.add_argument("--stdin", action="store_true", help="read the text from standard input")
    g.add_argument("--wifi", action="store_true", help="the current Wi-Fi network's join code")
    g.add_argument("--device", choices=("ssh", "ip", "zerodesk", "hostname"))
    p.add_argument("--title", help="heading beside the code")
    p.add_argument("--hide", action="store_true", help="don't show the text beside the code")
    p.add_argument("--png", metavar="FILE", help="write the code to a PNG and exit")
    p.add_argument("--preview", metavar="DIR")
    a = p.parse_args(argv)
    if a.preview:
        from .preview import preview
        preview(a.preview)
        return 0
    if a.png:
        return write_png(a, a.png)
    from flipkit.run import logged
    return logged(lambda: run(a), APP)


if __name__ == "__main__":
    sys.exit(main())
