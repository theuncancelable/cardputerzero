"""Every screen with sample data, as PNGs (works on a Mac): flipqr --preview DIR."""

import os
import tempfile


def preview(outdir):
    from flipkit import anim, icons
    from flipkit.gfx import panel_image

    from . import qr, sources
    from .ui import (DEVICE_ICON, QR_ICON, STAR_ICON, TEXT_ICON, WIFI_ICON, DeviceMenu, Entry,
                     QRApp, QRScreen, SavedList, show_wifi, text_too_long, type_text)

    os.makedirs(outdir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="flipqr-preview-")
    T0 = 1000.0
    IP = "192.168.1.226"
    WIFI = sources.Wifi("HomeNet", "HomeNet", "WPA", False)
    URL = "https://github.com/CardputerZero/CardputerZero-AppBuilder"
    LONG = ("Meet at the north entrance of the station at 7:30 on Saturday. Bring the "
            "spare battery, the USB-C cable and two sandwiches. Call me if the train is late, "
            "the number is on the fridge. ") * 2

    def shot(name, setup=lambda a: None, saved=(), wifi=WIFI, at=1.0):
        anim.freeze(T0)
        s = sources.Saved(os.path.join(tmp, name))
        for t in reversed(saved):
            s.add(t)
        app = QRApp(s, wifi=wifi, ip=IP)
        app.overlay.until = 0
        setup(app)
        app.trans = None
        anim.freeze(T0 + at)
        panel_image(app.render()).save(os.path.join(outdir, name + ".png"))
        return app

    def push(screen):
        return lambda a: a.push(screen)

    def text(t, **kw):
        return QRScreen("TEXT", t, TEXT_ICON, shown=t, savable=True, editable=True, **kw)

    some = ["https://example.com/menu", "Door code 4711", "ssh pi@10.0.0.12"]
    shot("01-home", saved=some)
    shot("02-home-looking", wifi=Ellipsis)
    shot("03-home-no-wifi", wifi=None)
    shot("04-home-down", lambda a: [a.key("down") for _ in range(3)], saved=some)

    def typing(a):
        type_text(a)
        a.stack[-1].text = URL
        a.stack[-1].cur = len(URL)
    shot("05-typing", typing)

    def too_long(a):
        a.push(Entry("TEXT OR LINK", LONG * 2, validate=text_too_long))
        a.key("ok")
    shot("06-typing-too-long", too_long)
    shot("07-short", push(text("hello")))
    shot("08-link", push(text(URL)))
    shot("09-long", push(text(LONG[:240])))

    def full(a):
        a.push(text(URL))
        a.key("s2")
    shot("10-full", full)
    shot("11-forced-full", push(text(LONG[:390])))
    shot("12-wifi", push(QRScreen("WI-FI", qr.wifi(WIFI.ssid, "not-the-real-one"), WIFI_ICON,
                                  shown=WIFI.ssid, detail=["PASSWORD IN CODE"])))
    shot("13-wifi-open", push(QRScreen("WI-FI", qr.wifi("Cafe Guest WiFi 5GHz"), WIFI_ICON,
                                       shown="Cafe Guest WiFi 5GHz",
                                       detail=["OPEN NETWORK", "HIDDEN SSID"])))
    shot("14-device", push(DeviceMenu(sources.device_items(IP, "dog", "cp0"))))
    ssh = "ssh dog@" + IP
    shot("15-ssh", push(QRScreen("SSH", ssh, DEVICE_ICON, shown=ssh)))
    shot("16-saved", push(SavedList()), saved=some + [URL, LONG[:80]])
    shot("17-saved-empty", push(SavedList()))
    shot("18-saved-code", push(QRScreen("SAVED", some[1], STAR_ICON, shown=some[1],
                                        editable=True, saved=True)), saved=some)

    def delete(a):
        a.push(QRScreen("SAVED", some[0], STAR_ICON, shown=some[0], editable=True, saved=True))
        a.key("s1")
    shot("19-delete", delete, saved=some)
    shot("20-hidden", push(QRScreen("TOTP GITHUB", "otpauth://totp/GitHub:dog?secret=JBSWY3DPEHPK3PXP",
                                    QR_ICON, shown=None, detail=["TEXT HIDDEN"])))

    def saved_toast(a):
        a.push(text("Door code 4711"))
        a.key("s1")
    shot("21-saved-toast", saved_toast, at=0.6)
    shot("22-help", lambda a: a.key("help"))
    shot("23-help-code", lambda a: (a.push(text("hi")), a.key("help")))
    shot("24-unused-key", lambda a: a.key("other"))
    shot("26-wifi-enterprise", lambda a: (setattr(a, "find_wifi", lambda: sources.Wifi(
        "School", "School", "EAP", False)), show_wifi(a)))
    shot("25-empty-text", push(QRScreen("TEXT", "", TEXT_ICON, shown="")))
    print("wrote previews to", outdir)
