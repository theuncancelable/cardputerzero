"""IR Remote's screens: the menu, a remote's button grid, learning, the scanner
and the .ir file browser."""

import os
import time

from flipkit import icons
from flipkit.anim import now, since
from flipkit.gfx import BLACK, DIM, GREEN, MID, ORANGE, RED, W, WHITE, fit, text_width
from flipkit.textentry import TextEntry
from flipkit.ui import AH, FLASH, App, Confirm, ListScreen

from . import builtin, irfile
from .irproto import Signal

REMOTE_ICON = [".###.", "#...#", "#.#.#", "#...#", "#.#.#", "#...#", ".###."]
LEARN_ICON = ["#.....#", ".#...#.", "..#.#..", "...#...", ".......", "#######", "#######"]
TV_ICON = [".#...#.", "..#.#..", "#######", "#.....#", "#.....#", "#.....#", "#######"]
FOLDER_ICON = ["###....", "#######", "#.....#", "#.....#", "#.....#", "#.....#", "#######"]
FILE_ICON = ["####.", "#..##", "#...#", "#.#.#", "#...#", "#.#.#", "#####"]
UP_ICON = ["..#..", ".###.", "#.#.#", "..#..", "..#..", "..###", "....."]
SCAN_ICON = ["##.####", ".......", "##.####", ".......", "##.####", ".......", "##.####"]
POWER_ICON = ["...#...", ".#.#.#.", "#..#..#", "#..#..#", "#.....#", ".#...#.", "..###.."]
# The send indicator: an LED and up to three waves.
BEAM = [["##.....", "###....", "###....", "###....", "##....."],
        ["##..#..", "###..#.", "###..#.", "###..#.", "##..#.."],
        ["##..#.#", "###..#.", "###..#.", "###..#.", "##..#.#"]]

PRETTY = {"POWER": "POWER", "VOL_UP": "VOL +", "VOL_DN": "VOL -", "VOL_DOWN": "VOL -",
          "CH_NEXT": "CH +", "CH_PREV": "CH -", "CH_UP": "CH +", "CH_DN": "CH -",
          "MUTE": "MUTE"}
# Names offered after learning (Flipper's names first, so universal libraries match).
NAMES = [("POWER", "Power"), ("VOL +", "Vol_up"), ("VOL -", "Vol_dn"), ("MUTE", "Mute"),
         ("CH +", "Ch_next"), ("CH -", "Ch_prev"), ("OK", "Ok"), ("UP", "Up"), ("DOWN", "Down"),
         ("LEFT", "Left"), ("RIGHT", "Right"), ("BACK", "Back"), ("MENU", "Menu"),
         ("HOME", "Home"), ("INPUT", "Input"), ("PLAY", "Play"), ("PAUSE", "Pause"),
         ("NEXT", "Next"), ("PREV", "Prev")] + [(str(i), str(i)) for i in range(10)]


def pretty(name):
    return PRETTY.get(name.upper(), name.replace("_", " ").upper())


def name_ok(s):
    return None if s.strip() else "TYPE A NAME"


def draw_empty(c, icon, lines):
    c.bitmap(W // 2 - len(icon[0]) // 2, 18, icon, DIM)
    y = 30
    for i, ln in enumerate(lines):
        c.text(W // 2, y, fit(ln, W - 8), MID if i == 0 else DIM, align="center")
        y += 11


def draw_beam(c, x, y, hub, color=ORANGE):
    """The send indicator: waves that run while a send is going out."""
    frame = int(now() * 8) % 3 if hub.sending else 2
    c.bitmap(x, y, BEAM[frame], color if hub.sending else DIM)


# ---- a remote: the button grid ---------------------------------------------------------

class RemoteScreen:
    """A remote's buttons as a grid of keys. Arrows move, OK sends."""

    modal = False
    COLS = 3
    KEY_H = 13
    DEPTH = 2
    ROW = KEY_H + DEPTH + 1
    TOP = 11                          # the name line above the grid
    TITLE = "REMOTE"
    HELP = (("ARROWS", "PICK A BUTTON"), ("OK", "SEND IT"), ("ADD", "LEARN A BUTTON"),
            ("EDIT", "RENAME, DELETE"))

    def __init__(self, remote, preview=False):
        self.remote = remote
        self.preview = preview          # an .ir file not in the library yet: SAVE adds it
        self.sel = 0
        self.top = 0
        self.flash_t0 = -1e9
        self._shown_error = None

    def on_enter(self, app):
        if self.remote.skipped:
            n = self.remote.skipped
            app.toast("%d CODE%s CAN'T BE SENT" % (n, "S" if n > 1 else ""), icon=icons.WARN)

    def busy(self):
        return since(self.flash_t0) < FLASH

    def ambient(self):
        return bool(self.hub.sending) if hasattr(self, "hub") else False

    def softkeys(self, app, st):
        keys = [("", icons.BACK, "back"), None, ("SEND", None, "ok"), None, None]
        if not self.remote.buttons():
            keys[2] = None
        if self.preview:
            keys[4] = ("SAVE", None, "save")
        elif not self.remote.builtin:
            keys[1] = ("ADD", None, "add")
            if self.remote.buttons():
                keys[3] = ("EDIT", None, "edit")
        return keys

    def key(self, app, k):
        self.hub = app.hub
        names = self.remote.buttons()
        n = len(names)
        if k == "back":
            app.hub.cancel()
            app.pop()
        elif k == "add" and not self.remote.builtin and not self.preview:
            app.push(LearnScreen(self.remote))
        elif k == "save" and self.preview:
            self.remote.path = None
            irfile.save(self.remote)
            self.preview = False
            app.toast("SAVED TO REMOTES", icon=icons.CHECK)
        elif not n:
            if k not in ("up", "down", "left", "right"):
                app.overlay.show("FN+H FOR HELP", 2)
        elif k == "left":
            self.sel = (self.sel - 1) % n
        elif k == "right":
            self.sel = (self.sel + 1) % n
        elif k == "up":
            self.sel = self.sel - self.COLS if self.sel >= self.COLS else self.sel
        elif k == "down":
            self.sel = min(n - 1, self.sel + self.COLS) if self.sel + self.COLS < n or \
                self.sel // self.COLS < (n - 1) // self.COLS else self.sel
        elif k == "ok":
            name = names[min(self.sel, n - 1)]
            self.flash_t0 = now()
            if not app.hub.can_send:
                app.alert("NO IR TRANSMITTER", RED, icons.WARN)
            elif not app.hub.send(name, self.remote.codes(name)):
                pass                          # still sending the last one
        elif k == "edit" and not self.remote.builtin and not self.preview:
            app.push(ButtonMenu(self, names[min(self.sel, n - 1)]))
        else:
            app.overlay.show("FN+H FOR HELP", 2)

    def draw(self, app, c, st):
        self.hub = hub = app.hub
        names = self.remote.buttons()
        # The name line: remote on the left, the send indicator on the right.
        with c.region(0, 0, W, self.TOP - 1, "remote name"):
            right = ""
            if hub.sending:
                name, i, n = hub.sending
                right = "%d/%d" % (i + 1, n) if n > 1 else "SENDING"
            elif hub.error:
                right = "FAILED"
                if self._shown_error != hub.error:
                    self._shown_error = hub.error
                    app.alert(hub.error, RED, icons.WARN)
            elif names:
                right = "%d BUTTON%s" % (len(names), "S" if len(names) != 1 else "")
            rw = text_width(right) + 10
            c.text(1, 1, fit(self.remote.name, W - rw - 4, keep_case=True), ORANGE, keep_case=True)
            c.text(W - 10, 1, right, RED if hub.error and not hub.sending else MID, align="right")
            draw_beam(c, W - 7, 2, hub)
        if not names:
            draw_empty(c, REMOTE_ICON, ["NO BUTTONS YET", "ADD LEARNS ONE"])
            return
        self.sel = min(self.sel, len(names) - 1)
        rows = (AH() - self.TOP + 1) // self.ROW
        nrows = (len(names) + self.COLS - 1) // self.COLS
        r = self.sel // self.COLS
        if r < self.top:
            self.top = r
        elif r >= self.top + rows:
            self.top = r - rows + 1
        scroll = nrows > rows
        avail = (W - 6 if scroll else W) - self.DEPTH
        kw = (avail - (self.COLS - 1) * 3) // self.COLS
        flash = 1 - since(self.flash_t0) / FLASH if since(self.flash_t0) < FLASH else 0.0
        sending = hub.sending[0] if hub.sending else None
        for i in range(self.top * self.COLS, min(len(names), (self.top + rows) * self.COLS)):
            row, col = divmod(i - self.top * self.COLS, self.COLS)
            x, y = col * (kw + 3), self.TOP + row * self.ROW
            selected = i == self.sel
            p = 1.0 if selected else 0.0
            o = c.key_anim(x, y, kw, self.KEY_H, p, d=self.DEPTH,
                           flash=flash if selected else 0.0)
            fg = BLACK if selected else ORANGE
            label = pretty(names[i])
            icon = POWER_ICON if label == "POWER" else None
            with c.region(x + o, y + o, kw, self.KEY_H, "button", pad=2):
                if icon:
                    c.bitmap(x + o + (kw - 7) // 2, y + 3 + o, icon,
                             fg if names[i] != sending or selected else GREEN)
                else:
                    lab = fit(label, kw - 6, keep_case=True)
                    c.text(x + o + kw // 2, y + 3 + o, lab,
                           fg if names[i] != sending or selected else GREEN,
                           align="center", keep_case=True)
        if scroll:
            c.sunken(W - 4, self.TOP, 4, AH() - self.TOP)
            th = max(6, (AH() - self.TOP - 2) * rows // nrows)
            ty = self.TOP + 1 + int((AH() - self.TOP - 2 - th) * self.top / max(1, nrows - rows))
            c.raised(W - 3, ty, 2, th - 1, ORANGE)


class ButtonMenu(ListScreen):
    TITLE = "BUTTON"
    HELP = (("F X", "PICK"), ("OK", "DO IT"))

    def __init__(self, grid, name):
        super().__init__()
        self.grid, self.name = grid, name

    def items(self, app, st):
        r, name = self.grid.remote, self.name

        def rename(a):
            def done(a2, text):
                for s in r.signals:
                    if s.name == name:
                        s.name = text.strip()
                irfile.save(r)
                a2.pop()
            a.push(TextEntry("RENAME BUTTON", name, done, validate=name_ok))

        def relearn(a):
            a.pop()
            a.push(LearnScreen(r, replace=name))

        def delete(a):
            def gone(a2):
                r.signals = [s for s in r.signals if s.name != name]
                irfile.save(r)
                a2.pop()               # the menu; the grid is under it
                a2.toast("DELETED " + pretty(name))
            d = Confirm("DELETE BUTTON?", pretty(name), gone)
            d.CLOSE_ALL = False
            a.push(d)

        return [(None, "RENAME", pretty(name), rename),
                (LEARN_ICON, "LEARN AGAIN", None, relearn),
                (icons.WARN, "DELETE", None, delete)]


# ---- learning --------------------------------------------------------------------------

class LearnScreen:
    """Waits for a remote's button, shows what it was, then names and saves it."""

    modal = False
    keep_awake = True
    TITLE = "LEARN"
    HELP = (("OK", "SAVE THE BUTTON"), ("REDO", "LISTEN AGAIN"), ("TEST", "SEND IT BACK"))

    def __init__(self, remote, replace=None):
        self.remote = remote
        self.replace = replace          # relearning this button
        self.sig = None
        self.count = 0                  # buttons learned on this visit
        self.t0 = now()

    def on_enter(self, app):
        app.hub.listen(True)

    def on_exit(self, app):
        app.hub.listen(False)

    def busy(self):
        return False

    def ambient(self):
        return self.sig is None

    def softkeys(self, app, st):
        if self.sig is None:
            return [("", icons.BACK, "back"), None, None, None, None]
        return [("", icons.BACK, "back"), ("REDO", None, "again"), ("SAVE", None, "ok"),
                ("TEST", None, "test"), None]

    def key(self, app, k):
        if k == "back":
            app.pop()
        elif k == "again" and self.sig:
            self.sig = None
            app.hub.take()
        elif k == "test" and self.sig:
            app.hub.send("TEST", [self.sig])
        elif k == "ok" and self.sig:
            if self.replace:
                self._store(app, self.replace)
            else:
                app.push(NamePicker(self))
        else:
            app.overlay.show("FN+H FOR HELP", 2)

    def _store(self, app, name):
        sig = Signal(name, self.sig.protocol, self.sig.address, self.sig.command,
                     self.sig.frequency, self.sig.duty, list(self.sig.data))
        r = self.remote
        at = [i for i, s in enumerate(r.signals) if s.name == name]
        if at:
            r.signals[at[0]] = sig
            r.signals = [s for i, s in enumerate(r.signals) if s.name != name or i == at[0]]
        else:
            r.signals.append(sig)
        irfile.save(r)
        self.count += 1
        self.sig = None
        app.hub.take()
        app.toast("SAVED " + pretty(name), icon=icons.CHECK)
        if self.replace:
            app.pop()

    def draw(self, app, c, st):
        hub = app.hub
        if self.sig is None:
            got = [s for s in hub.take()]
            if got:
                self.sig = got[0]
                app.ui_sound("ok")
        if not hub.can_receive:
            draw_empty(c, icons.WARN, ["NO IR RECEIVER", "NEEDS THE GPIO-IR OVERLAY"])
            return
        with c.region(0, 0, W, 11, "learn title"):
            what = "LEARN " + pretty(self.replace) if self.replace else "ADD TO"
            c.text(1, 1, what, MID)
            if not self.replace:
                c.text(text_width(what) + 7, 1, fit(self.remote.name, W - text_width(what) - 8,
                                                     keep_case=True), ORANGE, keep_case=True)
        if self.sig is None:
            # Waves running in towards the receiver.
            k = int(since(self.t0) * 4) % 4
            cx, cy = W // 2, 30
            c.bitmap(cx - 7, cy - 7, LEARN_ICON, ORANGE, scale=2)
            for i in range(3):                       # outer wave first, running inwards
                col = ORANGE if i == k else DIM
                r = 30 - i * 7
                c.text(cx - r, cy - 7, "(", col, scale=2)
                c.text(cx + r - 10, cy - 7, ")", col, scale=2)
            c.text(W // 2, 46, "POINT A REMOTE AT IT", WHITE, align="center")
            c.text(W // 2, 57, "AND PRESS A BUTTON", MID, align="center")
            return
        proto, code = self.sig.describe()
        c.sunken(0, 12, W, 40)
        with c.region(2, 13, W - 4, 38, "captured code"):
            c.text(W // 2, 17, fit(proto, W - 8), GREEN, scale=2, align="center")
            c.text(W // 2, 37, code, WHITE, align="center")
        tip = "RAW: REPLAYED AS RECORDED" if self.sig.raw else "DECODED"
        c.text(W // 2, 57, tip, DIM, align="center")
        if hub.sending:
            draw_beam(c, W - 8, 57, hub)


class NamePicker(ListScreen):
    TITLE = "NAME THE BUTTON"
    HELP = (("F X", "PICK A NAME"), ("OK", "SAVE"))

    def __init__(self, learn):
        super().__init__()
        self.learn = learn

    def items(self, app, st):
        used = {s.name for s in self.learn.remote.signals}

        def pick(name):
            def go(a):
                a.pop()
                self.learn._store(a, name)
            return go

        def typed(a):
            def done(a2, text):
                a2.pop()
                self.learn._store(a2, text.strip())
            a.push(TextEntry("BUTTON NAME", "", done, validate=name_ok))

        return [(None, "TYPE A NAME", None, typed)] + [
            (POWER_ICON if label == "POWER" else None, label, "REPLACE" if name in used else None,
             pick(name)) for label, name in NAMES]


# ---- lists -------------------------------------------------------------------------------

class RemoteList(ListScreen):
    TITLE = "REMOTES"
    HELP = (("F X", "PICK"), ("OK", "OPEN"), ("MENU", "RENAME / DELETE"))
    KEEP_CASE = True

    def remotes(self):
        return irfile.library()

    def items(self, app, st):
        return [(REMOTE_ICON, r.name, str(len(r.buttons())), (lambda r: lambda a: a.push(RemoteScreen(r)))(r))
                for r in self.remotes()]

    def softkeys(self, app, st):
        keys = super().softkeys(app, st)
        if self.remotes():
            keys[4] = ("MENU", None, "menu")
        return keys

    def key(self, app, k):
        rs = self.remotes()
        if k == "menu" and rs:
            app.push(RemoteMenu(rs[min(self.sel, len(rs) - 1)]))
        else:
            super().key(app, k)

    def draw(self, app, c, st):
        if not self.remotes():
            draw_empty(c, REMOTE_ICON, ["NO REMOTES YET", "LEARN ONE, OR IMPORT .IR FILES"])
            return
        super().draw(app, c, st)


class RemoteMenu(ListScreen):
    TITLE = "REMOTE"
    HELP = (("F X", "PICK"), ("OK", "DO IT"))

    def __init__(self, remote):
        super().__init__()
        self.remote = remote

    def items(self, app, st):
        r = self.remote

        def rename(a):
            def done(a2, text):
                irfile.rename(r, text.strip())
                a2.pop()
            a.push(TextEntry("RENAME REMOTE", r.name, done, validate=name_ok))

        def delete(a):
            def gone(a2):
                try:
                    os.remove(r.path)
                except OSError:
                    pass
                a2.pop()
                a2.toast("DELETED")
            d = Confirm("DELETE REMOTE?", fit(r.name, W - 40, keep_case=True), gone)
            d.CLOSE_ALL = False
            a.push(d)

        return [(None, "RENAME", None, rename), (icons.WARN, "DELETE", None, delete)]


class Browser(ListScreen):
    """Folders and .ir files, for importing Flipper remotes (copy them over with
    ZeroDesk's file manager or scp, or the whole Flipper-IRDB)."""

    TITLE = "IMPORT .IR"
    HELP = (("F X", "PICK"), ("OK", "OPEN; SAVE KEEPS IT"))
    KEEP_CASE = True

    def __init__(self, path):
        super().__init__()
        self.path = path
        self._cache = None

    def entries(self):
        if self._cache is None:
            try:
                names = os.listdir(self.path)
            except OSError:
                names = []
            dirs = sorted((n for n in names if not n.startswith(".")
                           and os.path.isdir(os.path.join(self.path, n))), key=str.lower)
            files = sorted((n for n in names if n.lower().endswith(".ir")), key=str.lower)
            self._cache = (dirs, files)
        return self._cache

    def go_up(self, app):
        self.path, self._cache, self.sel, self.top = os.path.dirname(self.path), None, 0, 0

    def items(self, app, st):
        dirs, files = self.entries()
        out = []
        if self.path != "/":
            out.append((UP_ICON, "..", None, self.go_up))
        for d in dirs:
            out.append((FOLDER_ICON, d, None,
                        (lambda p: lambda a: a.push(Browser(p)))(os.path.join(self.path, d))))
        for f in files:
            out.append((FILE_ICON, irfile.display_name(f), None,
                        (lambda p: lambda a: open_file(a, p))(os.path.join(self.path, f))))
        return out

    def draw(self, app, c, st):
        dirs, files = self.entries()
        if not dirs and not files and self.path == os.path.expanduser("~"):
            draw_empty(c, FILE_ICON, ["NO .IR FILES HERE", "COPY FLIPPER .IR FILES TO ~"])
            return
        super().draw(app, c, st)


def open_file(app, path):
    try:
        r = irfile.load(path)
    except OSError:
        app.alert("CAN'T READ THE FILE", RED, icons.WARN)
        return
    if not r.signals:
        app.alert("NO CODES IT CAN SEND", RED, icons.WARN)
        return
    app.push(RemoteScreen(r, preview=os.path.dirname(path) != irfile.DIR))


# ---- scanner -------------------------------------------------------------------------------

LOG = os.path.join(irfile.DIR, "scan.log")


class Scanner:
    """Everything the receiver hears, decoded, newest first. Kept in scan.log."""

    modal = False
    keep_awake = True
    TITLE = "SCANNER"
    HELP = (("CLR", "EMPTY THE LOG"), ("F X", "SCROLL"))
    LINE = 9

    def __init__(self, entries=None):
        self.entries = entries if entries is not None else self._load()
        self.top = 0
        self.t0 = now()

    @staticmethod
    def _load():
        try:
            with open(LOG) as f:
                return [ln.rstrip("\n").split("\t") for ln in f.readlines()[-200:]][::-1]
        except OSError:
            return []

    def on_enter(self, app):
        app.hub.listen(True)

    def on_exit(self, app):
        app.hub.listen(False)

    def busy(self):
        return False

    def ambient(self):
        return True

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"),
                ("CLR", None, "clear") if self.entries else None,
                ("", icons.ARROW_DOWN, "down"), None]

    def key(self, app, k):
        if k == "back":
            app.pop()
        elif k == "up":
            self.top = max(0, self.top - 1)
        elif k == "down":
            self.top = min(max(0, len(self.entries) - 1), self.top + 1)
        elif k == "clear":
            self.entries = []
            self.top = 0
            try:
                os.remove(LOG)
            except OSError:
                pass
        else:
            app.overlay.show("FN+H FOR HELP", 2)

    def add(self, sig):
        proto, code = sig.describe()
        row = [time.strftime("%H:%M:%S", time.localtime(getattr(sig, "at", time.time()))),
               proto, code]
        self.entries.insert(0, row)
        self.top = 0
        try:
            os.makedirs(irfile.DIR, exist_ok=True)
            with open(LOG, "a") as f:
                f.write("\t".join(row) + "\n")
        except OSError:
            pass

    def draw(self, app, c, st):
        for s in app.hub.take():
            self.add(s)
            app.ui_sound("move")
        if not app.hub.can_receive:
            draw_empty(c, icons.WARN, ["NO IR RECEIVER", "NEEDS THE GPIO-IR OVERLAY"])
            return
        # Newest code big at the top, the log under it.
        c.sunken(0, 0, W, 22)
        with c.region(2, 1, W - 4, 20, "latest code"):
            if self.entries:
                t, proto, code = (self.entries[0] + ["", "", ""])[:3]
                c.text(4, 3, fit(proto, 70), GREEN, scale=2)
                c.text(W - 4, 3, t, DIM, align="right")
                c.text(W - 4, 12, code, WHITE, align="right")
            else:
                dots = "." * (int(since(self.t0) * 2) % 4)
                c.text(W // 2, 8, "LISTENING" + dots, MID, align="center")
        rows = (AH() - 25) // self.LINE
        for i, e in enumerate(self.entries[1 + self.top:1 + self.top + rows]):
            t, proto, code = (e + ["", "", ""])[:3]
            y = 25 + i * self.LINE
            short = code.replace("A ", "").replace("  C ", ":") if code.startswith("A ") else code
            c.text(1, y, t[:5], DIM)
            c.text(36, y, fit(proto, W - 36 - text_width(short) - 6), ORANGE)
            c.text(W - 1, y, short, MID, align="right")


# ---- home ----------------------------------------------------------------------------------

class Home(ListScreen):
    def items(self, app, st):
        n = len(irfile.library())
        tx = "" if app.hub.can_send else "NO TX"
        return [(REMOTE_ICON, "REMOTES", str(n) if n else "", lambda a: a.push(RemoteList())),
                (LEARN_ICON, "LEARN A REMOTE", "" if app.hub.can_receive else "NO RX", learn_new),
                (TV_ICON, "UNIVERSAL TV", tx,
                 lambda a: a.push(RemoteScreen(builtin.tv()))),
                (FILE_ICON, "IMPORT .IR FILES", None,
                 lambda a: a.push(Browser(os.path.expanduser("~")))),
                (SCAN_ICON, "SCANNER", None, lambda a: a.push(Scanner()))]


def learn_new(app):
    """A new remote, opened on its (empty) grid with learning on top: ESC from
    learning lands on the grid of what was learned."""
    r = irfile.Remote(irfile.free_name("REMOTE").title())
    grid = RemoteScreen(r)
    app.stack.append(grid)
    app.push(LearnScreen(r))


class IRApp(App):
    TITLE = "IR REMOTE"
    HELP = (("F X", "PICK"), ("OK", "OPEN"))

    def __init__(self, hub):
        super().__init__()
        self.hub = hub
        self.menu = Home()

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
