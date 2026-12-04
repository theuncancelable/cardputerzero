"""QR's screens: a menu of sources, and the code itself.

The code is drawn at the panel's native resolution through the canvas's photo
layer, pure black on white whatever the theme, at the largest whole-pixel
module size that fits: a 142 px well beside its text, or the whole 162 px
height in the full view (the soft-key bar hidden under it).
"""

from flipkit import icons
from flipkit.gfx import BLACK, DIM, MID, ORANGE, RED, SCALE, W, H, WHITE, fit, text_width
from flipkit.textentry import TextEntry
from flipkit.ui import AH, App, Confirm, ListScreen

from . import encoder, qr, sources

TEXT_ICON = ["#####", "#.#.#", "..#..", "..#..", "..#..", "..#..", ".###."]
WIFI_ICON = [".#####.", "#.....#", "..###..", ".#...#.", "...#...", "..#.#..", "...#..."]
DEVICE_ICON = ["#######", "#.....#", "#.#...#", "#..#..#", "#.#.###", "#.....#", "#######"]
STAR_ICON = ["...#...", "..###..", "#######", ".#####.", "..###..", ".##.##.", "##...##"]
QR_ICON = ["###.###", "#.#.#.#", "###.###", ".......", "###.#.#", "#.#..#.", "###.#.#"]

WELL = 71                      # the code's well beside the text (logical px, square)
COL = WELL + 4                 # the text column starts here
LINE = 9


def wrap_chars(s, max_w, max_lines):
    """Lines of s (case kept) that fit max_w px, broken at spaces where it can and
    anywhere in a long word (links). The last line ends in ".." if cut short."""
    lines = []
    for para in s.splitlines() or [""]:
        cur, space = "", -1
        for ch in para:
            cur += ch
            if ch in " /@?&=-":
                space = len(cur)
            if text_width(cur, 1, True) > max_w:
                if 0 < space < len(cur) and len(cur) - space < 8:
                    lines.append(cur[:space].rstrip())
                    cur = cur[space:]
                else:
                    lines.append(cur[:-1])
                    cur = ch
                space = -1
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = fit(lines[-1] + "....", max_w, keep_case=True)
    return [ln.replace("\t", " ") for ln in lines]


def text_too_long(s):
    if not s:
        return "TYPE SOMETHING"
    if encoder.pick_version(len(s.encode("utf-8"))) is None:
        return "TOO LONG FOR A CODE"
    return None


class Entry(TextEntry):
    """The kit's text box, for text longer than the screen: the kit draws the
    text on a screen-wide scratch canvas, so past ~25 characters the end of a
    link would be blank. Draw only a window of it around the cursor instead."""
    MAX = 400

    def draw(self, app, c, st):
        text, cur, inner = self.text, self.cur, W - 12 - 10 - 6
        i0 = 0
        while i0 < cur and text_width(text[i0:cur], 1, True) > inner - 2:
            i0 += 1
        if not i0:
            return super().draw(app, c, st)
        self.text, self.cur, self.scroll = text[i0:], cur - i0, 0
        try:
            super().draw(app, c, st)
        finally:
            self.text, self.cur = text, cur


# ---- the code ------------------------------------------------------------------------

class QRScreen:
    """One code. kind: its heading; text: what it says (None: hidden, e.g. a
    password from another app or a Wi-Fi join code); detail: lines shown instead."""

    modal = False
    keep_awake = True          # a dimmed screen is hard to scan
    TITLE = "QR CODE"
    HELP = (("FULL", "BIGGEST CODE"), ("ANY KEY", "LEAVES FULL VIEW"))

    def __init__(self, kind, code, icon=QR_ICON, shown=None, detail=(), savable=False,
                 editable=False, saved=False):
        self.kind, self.icon = kind, icon
        self.shown = shown            # the text shown beside the code (None: hidden)
        self.detail = list(detail)
        self.savable, self.editable, self.saved = savable, editable, saved
        self.full = False
        self.set_code(code)

    def set_code(self, code):
        self.code = code
        self.error = None
        try:
            self.version, self.m = qr.encode(code)
        except qr.TooLong:
            self.version, self.m, self.error = 0, None, "TOO LONG"
        except ValueError:
            self.version, self.m, self.error = 0, None, "EMPTY"
        # Too big for the well: only the full view can show it.
        self.forced = self.m is not None and not qr.fits(self.m, WELL * SCALE - 4)

    def busy(self):
        return False

    # ---- keys

    def softkeys(self, app, st):
        if self.full and not self.forced:
            return [("", None, "unzoom")] * 5      # hidden: any key comes back
        keys = [("", icons.BACK, "back"), None, None, None, None]
        if self.saved:
            keys[1] = ("DEL", None, "delete")
        elif self.savable:
            keys[1] = ("SAVE", None, "save")
        if self.m is not None and not self.forced:
            keys[2] = ("FULL", None, "zoom")
        if self.editable:
            keys[3] = ("EDIT", None, "edit")
        return keys

    def key(self, app, k):
        if self.full and not self.forced and k not in ("help",):
            self.full = False
            return
        if k == "back":
            if app.direct is self:
                app.quit = True
            else:
                app.pop()
        elif k in ("zoom", "ok") and self.m is not None:
            self.full = True
        elif k == "save" and self.savable:
            app.saved.add(self.code)
            self.saved = True
            app.toast("SAVED", icon=icons.CHECK)
        elif k == "delete" and self.saved:
            def gone(a):
                a.saved.remove(self.code)
                self.saved = False
                a.pop()               # back to the list, which no longer has it
                a.toast("DELETED")
            d = Confirm("DELETE THIS CODE?", fit(self.code, W - 40, keep_case=True), gone)
            d.CLOSE_ALL = False
            app.push(d)
        elif k == "edit" and self.editable:
            def done(a, text):
                was_saved = self.saved
                if was_saved and text != self.code:
                    a.saved.remove(self.code)
                    a.saved.add(text)
                self.shown = text
                self.set_code(text)
            app.push(Entry("EDIT TEXT", self.code, done, validate=text_too_long))
        elif k in ("up", "down", "left", "right"):
            pass
        elif k == "unzoom":
            self.full = False
        else:
            app.overlay.show("FN+H FOR HELP", 2)

    # ---- drawing

    def draw(self, app, c, st):
        if self.m is not None and (self.full or self.forced):
            self._draw_full(c)
            return
        c.sunken(0, 0, WELL, WELL)
        if self.m is None:
            c.text(WELL // 2, WELL // 2 - 3, self.error, RED, align="center")
        else:
            side = WELL * SCALE - 4
            c.photo = (qr.picture(self.m, side), (2, 2))
            c.photo_real = True
        self._draw_text(c)

    def _draw_full(self, c):
        from flipkit import theme
        from PIL import Image
        side = H * SCALE
        img = Image.new("RGB", (W * SCALE, side), theme.bg())    # the code itself stays B&W
        img.paste(qr.picture(self.m, side), ((W * SCALE - side) // 2, 0))
        c.photo = (img, (0, 0))
        c.photo_real = True

    def _draw_text(self, c):
        x, w = COL, W - COL
        with c.region(x - 2, 0, w + 2, WELL, "code text"):
            c.label(x, 1, self.icon, fit(self.kind, w - 10), ORANGE)
            y = 13
            room = (WELL - 10 - y) // LINE
            if self.shown is not None:
                for ln in wrap_chars(self.shown, w - 1, room - len(self.detail)):
                    c.text(x, y, ln, WHITE, keep_case=True)
                    y += LINE
            for ln in wrap_chars("\n".join(self.detail), w - 1, max(1, room - (y - 13) // LINE)):
                c.text(x, y, ln, MID)
                y += LINE
            if self.m is not None:
                n = len(self.m)
                c.text(x, WELL - 8, "%d×%d" % (n, n), DIM)
            if self.saved:
                c.bitmap(W - 8, WELL - 8, STAR_ICON, MID)


# ---- lists -----------------------------------------------------------------------------

class DeviceMenu(ListScreen):
    TITLE = "DEVICE CODES"
    HELP = (("F X", "PICK"), ("OK", "SHOW THE CODE"))

    def __init__(self, items):
        super().__init__()
        self.codes = items

    def items(self, app, st):
        def show(label, text):
            return lambda a: a.push(QRScreen(label, text, DEVICE_ICON, shown=text))
        return [(DEVICE_ICON, label, None, show(label, text)) for label, text in self.codes]


class SavedList(ListScreen):
    TITLE = "SAVED CODES"
    HELP = (("F X", "PICK"), ("OK", "SHOW THE CODE"))
    KEEP_CASE = True

    def items(self, app, st):
        def show(text):
            return lambda a: a.push(QRScreen("SAVED", text, STAR_ICON, shown=text,
                                             editable=True, saved=True))
        return [(STAR_ICON, i["title"] or i["text"].replace("\n", " "), None, show(i["text"]))
                for i in app.saved.load()]

    def draw(self, app, c, st):
        if not self.items(app, st):
            c.bitmap(W // 2 - 3, 20, STAR_ICON, DIM)
            c.text(W // 2, 32, "NOTHING SAVED YET", MID, align="center")
            c.text(W // 2, 44, "TYPE TEXT, THEN SAVE", DIM, align="center")
            return
        super().draw(app, c, st)


class Home(ListScreen):
    def items(self, app, st):
        wifi = app.wifi
        ssid = "..." if wifi is Ellipsis else (wifi.ssid if wifi else "OFF")
        n = len(app.saved.load())
        return [(TEXT_ICON, "TYPE TEXT", None, type_text),
                (WIFI_ICON, "WI-FI", ssid, show_wifi),
                (DEVICE_ICON, "DEVICE", app.ip or "", show_device),
                (STAR_ICON, "SAVED", str(n) if n else "", lambda a: a.push(SavedList()))]


def type_text(app):
    def done(a, text):
        a.push(QRScreen("TEXT", text, TEXT_ICON, shown=text, savable=True, editable=True,
                        saved=a.saved.has(text)))
    app.push(Entry("TEXT OR LINK", "", done, validate=text_too_long, hint="KEEPS CASE"))


def wifi_screen(app):
    """The join code for the current network, or None (with a banner saying why)."""
    w = app.find_wifi()
    if not w:
        app.alert("NOT ON WI-FI", RED, icons.WARN)
        return None
    if w.security == "EAP":
        app.alert("WORK/SCHOOL WI-FI: NO CODE", RED, icons.WARN)
        return None
    try:
        code = w.join_code()
    except OSError:
        app.alert("CAN'T READ THE PASSWORD", RED, icons.WARN)
        return None
    detail = ["PASSWORD IN CODE" if w.security != "nopass" else "OPEN NETWORK"]
    if w.hidden:
        detail.append("HIDDEN SSID")
    return QRScreen("WI-FI", code, WIFI_ICON, shown=w.ssid, detail=detail)


def show_wifi(app):
    s = wifi_screen(app)
    if s:
        app.push(s)


def show_device(app):
    app.push(DeviceMenu(sources.device_items(app.ip)))


class QRApp(App):
    TITLE = "QR"
    HELP = (("F X", "PICK A SOURCE"), ("OK", "SHOW ITS CODE"))

    def __init__(self, saved=None, wifi=Ellipsis, ip=None):
        super().__init__()
        self.saved = saved or sources.Saved()
        self.wifi = wifi            # Ellipsis: not looked up yet
        self.ip = ip
        self.menu = Home()
        self.direct = None          # a code opened from the command line: ESC on it quits

    def find_wifi(self):
        self.wifi = sources.current_wifi()
        return self.wifi

    def open_direct(self, screen):
        self.stack.append(screen)
        self.direct = screen

    def draw_home(self, c, st):
        self.menu.draw(self, c, st)

    def home_key(self, k):
        if k in ("up", "down", "ok"):
            self.menu.key(self, k)
        else:
            super().home_key(k)

    def home_softkeys(self, st):
        return self.menu.softkeys(self, st)

    def busy(self):
        return self.menu.busy()

    def ambient(self, st, screen):
        return screen is None and self.menu.ambient()
