"""Every screen with sample data, as PNGs (works on a Mac): flipir --preview DIR."""

import os
import tempfile


class FakeHub:
    """The hub without hardware: states are set by hand."""

    def __init__(self, tx=True, rx=True):
        self.can_send, self.can_receive = tx, rx
        self.sending = None
        self.error = None
        self.queue = []

    def send(self, name, codes):
        self.sending = (name, 0, len(codes))
        return True

    def cancel(self):
        pass

    def listen(self, on):
        pass

    def take(self):
        out, self.queue = self.queue, []
        return out


def preview(outdir):
    from flipkit import anim
    from flipkit.gfx import panel_image

    from . import builtin, irfile, ui
    from .irproto import Signal

    os.makedirs(outdir, exist_ok=True)
    lib = tempfile.mkdtemp(prefix="flipir-preview-")
    irfile.DIR = lib
    ui.irfile.DIR = lib
    ui.LOG = os.path.join(lib, "scan.log")
    T0 = 1000.0

    tv = irfile.Remote("Living room TV", [
        Signal("Power", "NECext", 0x7F00, 0xEA15), Signal("Vol_up", "NEC", 4, 2),
        Signal("Vol_dn", "NEC", 4, 3), Signal("Mute", "NEC", 4, 9), Signal("Ch_next", "NEC", 4, 0),
        Signal("Ch_prev", "NEC", 4, 1), Signal("Input", "NEC", 4, 0x0B),
        Signal("Netflix", "RAW", data=[9000, 4500, 560]), Signal("Home", "NEC", 4, 0x7C),
        Signal("Ok", "NEC", 4, 0x44), Signal("Up", "NEC", 4, 0x40), Signal("Down", "NEC", 4, 0x41),
        Signal("Left", "NEC", 4, 0x07), Signal("Right", "NEC", 4, 0x06)])
    irfile.save(tv, lib)
    irfile.save(irfile.Remote("Aircon", [Signal("Power", "RAW", data=[3400, 1700, 430])]), lib)
    irfile.save(irfile.Remote("Soundbar", [Signal("Power", "Samsung32", 7, 2)]), lib)

    def shot(name, setup=lambda a, h: None, at=1.0, hub=None):
        anim.freeze(T0)
        h = hub or FakeHub()
        app = ui.IRApp(h)
        app.overlay.until = 0
        setup(app, h)
        app.trans = None
        anim.freeze(T0 + at)
        panel_image(app.render()).save(os.path.join(outdir, name + ".png"))
        return app

    def push(make):
        return lambda a, h: a.push(make())

    shot("01-home")
    shot("02-home-no-hw", hub=FakeHub(False, False))
    shot("03-remotes", push(ui.RemoteList))

    def grid(a, h):
        a.push(ui.RemoteScreen(irfile.library(lib)[1]))
    shot("04-remote", grid)

    def grid_down(a, h):
        grid(a, h)
        for k in ("down", "down", "down", "right"):
            a.key(k)
    shot("05-remote-scrolled", grid_down)

    def sending(a, h):
        grid(a, h)
        a.key("right")
        a.key("ok")
    shot("06-sending", sending, at=0.05)
    shot("07-universal", lambda a, h: (a.push(ui.RemoteScreen(builtin.tv())), a.key("ok"),
                                       setattr(h, "sending", ("Power", 2, 5))), at=0.3)
    shot("08-remote-empty", push(lambda: ui.RemoteScreen(irfile.Remote("Remote 1"))))

    def learn(a, h):
        ui.learn_new(a)
    shot("09-learn-waiting", learn)

    def learned(a, h):
        learn(a, h)
        h.queue = [Signal("", "NEC", 0x04, 0x08)]
    shot("10-learn-got-nec", learned)

    def learned_raw(a, h):
        learn(a, h)
        h.queue = [Signal("", "RAW", data=[3456, 1728] + [432, 432] * 48 + [432])]
    shot("11-learn-got-raw", learned_raw)

    def naming(a, h):
        learned(a, h)
        a.render()
        a.key("ok")
    shot("12-name-picker", naming)
    shot("13-button-menu", lambda a, h: (grid(a, h), a.key("s3")))
    shot("14-remote-menu", lambda a, h: (a.push(ui.RemoteList()), a.key("s4")))

    os.makedirs(os.path.join(lib, "import", "Flipper-IRDB", "TVs"), exist_ok=True)
    with open(os.path.join(lib, "import", "Samsung_BN59.ir"), "w") as f:
        f.write(irfile.dump(irfile.Remote("x", [Signal("Power", "Samsung32", 7, 2)])))
    with open(os.path.join(lib, "import", "tv.ir"), "w") as f:
        f.write(irfile.dump(builtin.tv()) + "# \nname: Power\ntype: parsed\nprotocol: Kaseikyo\n"
                "address: 80 02 20 00\ncommand: D0 03 00 00\n")
    shot("15-import", push(lambda: ui.Browser(os.path.join(lib, "import"))))

    def imported(a, h):
        ui.open_file(a, os.path.join(lib, "import", "tv.ir"))
    shot("16-import-preview", imported, at=0.4)

    scan = [["14:02:11", "NEC", "A 04  C 08"], ["14:02:09", "SAMSUNG32", "A 07  C 02"],
            ["14:01:58", "RC6", "A 00  C 0C"], ["14:01:40", "RAW", "99 TIMINGS"],
            ["14:01:31", "SIRC", "A 01  C 15"], ["14:01:30", "NECEXT", "A 7F00  C EA15"]]
    shot("17-scanner", push(lambda: ui.Scanner(list(scan))))
    shot("18-scanner-empty", push(lambda: ui.Scanner([])))
    shot("19-help", lambda a, h: (grid(a, h), a.key("help")))
    shot("20-send-error", lambda a, h: (grid(a, h), setattr(h, "error", "SEND FAILED: BUSY")))
    shot("21-unused-key", lambda a, h: a.key("other"))
    print("wrote previews to", outdir)
