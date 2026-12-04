"""The Files screens: folder browser, actions menu, viewers, dialogs."""

import os
import stat
import threading
import time

from flipkit.anim import now, since
from flipkit.gfx import (BLACK, DIM, GREEN, HI, KEY_SH, MID, ORANGE, RED, SCALE, W, WHITE,
                         fit, fit_middle)
from flipkit.ui import AH, FLASH, Confirm, ListScreen, draw_spinner, wrap

from . import fsops, icons

HOME = os.path.expanduser("~")


def short_path(p):
    if p == HOME:
        return "~"
    if p.startswith(HOME + "/"):
        return "~" + p[len(HOME):]
    return p


# ---- browser -------------------------------------------------------------------

class Browser(ListScreen):
    """One folder. Opening a folder pushes another Browser (wipe in); ESC pops
    it (wipe back). The first row goes up a level and shows where you are."""

    KEEP_CASE = True          # file names keep their case; long ones scroll when selected

    HELP = (("OK C", "OPEN"), ("F X", "MOVE UP / DOWN"), ("Z", "UP A FOLDER"),
            ("8", "MENU"), ("MENU", "RENAME COPY MOVE"), ("MENU", "DELETE, NEW FOLDER"),
            ("= -", "PAGE DOWN / UP"))

    def __init__(self, path):
        super().__init__()
        self.path = os.path.abspath(path)
        self._gen = None
        self._items = []
        self.entries = []

    # ---- data

    def refresh(self, app):
        keep = self.current(app)
        try:
            self.entries = fsops.listdir(self.path, app.hidden)
        except OSError as e:
            self.entries = []
            app.toast("CAN'T READ: " + (e.strerror or "ERROR").upper(), RED, icons.WARN)
        self._gen = app.gen
        self._items = []
        if self.path != "/":
            self._items.append((icons.UP, short_path(self.path), "UP", lambda a: self.go_up(a)))
        for e in self.entries:
            if e.is_dir:
                n = fsops.count(e, app.hidden)
                value = "" if n < 0 else str(n)
            else:
                value = fsops.human(e.size)
            icon = icons.LINK if e.link and e.kind == "file" else icons.KIND[e.kind]
            self._items.append((icon, e.name, value, lambda a, e=e: self.open(a, e)))
        if keep is not None:
            self.select(keep.name)

    def items(self, app, st):
        if self._gen != app.gen:
            self.refresh(app)
        return self._items

    @property
    def offset(self):
        return 0 if self.path == "/" else 1

    def current(self, app=None):
        """The selected Entry (None on the 'up' row)."""
        i = self.sel - self.offset
        return self.entries[i] if 0 <= i < len(self.entries) else None

    def select(self, name):
        for i, e in enumerate(self.entries):
            if e.name == name:
                self.sel = i + self.offset
                return True
        return False

    # ---- actions

    def open(self, app, e):
        if e.is_dir:
            if not os.access(e.path, os.R_OK | os.X_OK):
                app.toast("NO ACCESS: " + e.name, RED, icons.WARN)
                return
            app.push(Browser(e.path))
        elif e.kind in ("text", "code") or (e.kind == "file" and fsops.looks_like_text(e.path)):
            open_viewer(app, TextView, e.path)
        elif e.kind == "image":
            open_viewer(app, ImageView, e.path)
        else:
            app.push(Info(e.path))

    def go_up(self, app):
        parent = os.path.dirname(self.path)
        if app.stack and app.stack[-1] is self and len(app.stack) >= 1:
            below = app.stack[-2] if len(app.stack) >= 2 else app.root
            if isinstance(below, Browser) and below.path == parent:
                below.select(os.path.basename(self.path))
                app.pop()
                return
        # Above where we started: this screen moves up in place.
        name = os.path.basename(self.path)
        self.path = parent
        self.sel, self.top = 0, 0
        self.refresh(app)
        self.select(name)

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("OK", None, "ok"),
                ("", icons.ARROW_DOWN, "down"), ("", icons.MENU, "menu")]

    def key(self, app, k):
        if k == "menu":
            app.push(Actions(self, self.current()))
        elif k == "right":
            self.key(app, "ok")
        elif k == "left":
            if self.path != "/":
                self.go_up(app)
        elif k == "back":
            if app.stack and app.stack[-1] is self:
                app.pop()
            else:
                app.root_back()
        elif k in ("up", "down", "ok"):
            super().key(app, k)
        elif k == "plus":        # page down / up
            self.sel = min(len(self._items) - 1, self.sel + 4)
        elif k == "minus":
            self.sel = max(0, self.sel - 4)


def open_viewer(app, cls, path):
    try:
        app.push(cls(path))
    except Exception as e:            # unreadable, corrupt, too big
        app.toast("CAN'T OPEN: " + str(e)[:60].upper(), RED, icons.WARN)


# ---- actions menu ----------------------------------------------------------------

class Actions(ListScreen):
    """What you can do with the selected item, or in this folder."""

    HELP = (("F X", "MOVE UP / DOWN"), ("OK", "DO IT"), ("DELETE", "GOES TO THE TRASH"))

    def __init__(self, browser, entry):
        super().__init__()
        self.b, self.e = browser, entry

    def items(self, app, st):
        b, e = self.b, self.e
        trash = fsops.in_trash(b.path)
        out = []
        if app.clip:          # first: it's why the menu was opened
            verb = "MOVE HERE" if app.clip[1] else "PASTE HERE"
            out.append((icons.PASTE, verb, fsops.human(app.clip[2]) if app.clip[2] else "",
                        lambda a: a.paste(b)))
        if e:
            out.append((icons.EYE, "OPEN", "", lambda a: (a.pop(), b.open(a, e))))
            if e.kind not in ("text", "code", "dir"):
                out.append((icons.TEXT, "OPEN AS TEXT", "",
                            lambda a: (a.pop(), open_viewer(a, TextView, e.path))))
            if trash and fsops.trash_origin(e.path):
                out.append((icons.UP, "RESTORE", "", lambda a: a.do_restore(b, e)))
            out.append((icons.PEN, "RENAME", "", lambda a: a.ask_rename(b, e)))
            out.append((icons.COPY, "COPY", "", lambda a: a.set_clip(e, move=False)))
            out.append((icons.CUT, "MOVE", "", lambda a: a.set_clip(e, move=True)))
        if e:
            if trash:
                out.append((icons.TRASH, "DELETE FOREVER", "", lambda a: a.ask_delete_forever(b, e)))
            else:
                out.append((icons.TRASH, "DELETE", "", lambda a: a.ask_delete(b, e)))
        out.append((icons.PLUS, "NEW FOLDER", "", lambda a: a.ask_mkdir(b)))
        if e:
            out.append((icons.INFO, "INFO", "", lambda a: (a.pop(), a.push(Info(e.path)))))
        out.append((icons.EYE, "HIDDEN FILES", "ON" if app.hidden else "OFF",
                    lambda a: a.toggle_hidden()))
        if trash:
            out.append((icons.TRASH, "EMPTY TRASH", "", lambda a: a.ask_empty_trash()))
        else:
            out.append((icons.TRASH, "GO TO TRASH", str(app.trash_count() or ""),
                        lambda a: a.go_to(os.path.join(fsops.trash_dir(), "files"))))
        out.append((icons.HOME, "GO HOME", "", lambda a: a.go_to(HOME)))
        if app.clip:
            out.append((icons.BACK, "FORGET CLIPBOARD", "", lambda a: a.clear_clip()))
        return out


class Ask(Confirm):
    """flipkit's Confirm, closing only itself (not every open folder)."""

    CLOSE_ALL = False


# ---- background work -------------------------------------------------------------

class Job:
    """Runs fn() in a thread with a spinner (copying can take a while), then
    closes and calls done(app, result) or shows the error."""

    modal = True
    keep_awake = True

    def __init__(self, title, name, fn, done):
        self.title, self.name, self.fn, self.done = title, name, fn, done
        self.result = self.error = None
        self.finished = False
        self.files = 0
        self.t0 = now()
        self.thread = None

    def on_enter(self, app):
        def work():
            try:
                self.result = self.fn(self)
            except Exception as e:      # shown to the user
                self.error = e
            self.finished = True
            app.wake_event.set()
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def busy(self):
        return True

    def softkeys(self, app, st):
        return [None] * 5

    def key(self, app, k):
        app.toast("WAIT: STILL " + self.title)

    def check(self, app):
        if not self.finished:
            return
        app.pop()
        app.changed()
        if self.error is not None:
            e = self.error
            msg = getattr(e, "strerror", None) or (e.args[0] if e.args else type(e).__name__)
            app.alert("FAILED: " + str(msg).upper(), RED, icons.WARN, "error")
        else:
            self.done(app, self.result)

    def draw(self, app, c, st):
        c.raised(10, 12, W - 20, 44, BLACK, ORANGE, None)
        c.text(W // 2, 18, self.title, WHITE, align="center")
        c.text(W // 2, 28, fit_middle(self.name, W - 34), MID, align="center", keep_case=True)
        draw_spinner(c, W // 2 - 20, 45, r=4)
        c.text(W // 2 - 10, 42, "%d FILES" % self.files if self.files else "...", ORANGE)


# ---- viewers ---------------------------------------------------------------------

def _mono_font(px):
    from PIL import ImageFont
    for p in (os.environ.get("FILER_MONO_FONT", ""),
              "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
              "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
              "/System/Library/Fonts/Menlo.ttc", "/Library/Fonts/Menlo.ttc"):
        if p and os.path.exists(p):
            try:
                return ImageFont.truetype(p, px)
            except OSError:
                pass
    return ImageFont.load_default(px)


class TextView:
    """A text file at the panel's full resolution, so lowercase and long lines
    stay readable: ~50 columns by 11 lines. Crisp, not smoothed, to match the
    pixel art. Up/down scroll a line, left/right (and 5 / 7) a page."""

    modal = False
    HELP = (("F X", "SCROLL A LINE"), ("Z C", "PAGE UP / DOWN"), ("5 7", "PAGE UP / DOWN"),
            ("6", "TOP / END"))
    MAX_BYTES = 1 << 20
    PX = 11
    LINE = 12

    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            raw = f.read(self.MAX_BYTES + 1)
        self.cut = len(raw) > self.MAX_BYTES
        text = raw[:self.MAX_BYTES].decode("utf-8", errors="replace")
        self.font = _mono_font(self.PX)
        self.pw, self.ph = W * SCALE, AH() * SCALE
        cw = max(1.0, self.font.getlength("M"))
        self.cols = max(10, int((self.pw - 12) // cw))
        self.rows = self.ph // self.LINE
        self.lines = self._wrap(text)
        self.top = 0
        self._cache = (None, None)

    def _wrap(self, text):
        out = []
        for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            line = line.expandtabs(4).rstrip()
            line = "".join(ch if ch.isprintable() else "�" for ch in line)
            if not line:
                out.append("")
            while line:
                cut = self.cols
                if len(line) > cut:             # break at a space if there's one near the end
                    sp = line.rfind(" ", self.cols * 2 // 3, self.cols + 1)
                    if sp > 0:
                        cut = sp + 1
                out.append(line[:cut].rstrip() if len(line) > cut else line[:cut])
                line = line[cut:]
        while len(out) > 1 and out[-1] == "":
            out.pop()
        return out

    def busy(self):
        return False

    def on_enter(self, app):
        if self.cut:
            app.toast("SHOWING THE FIRST 1 MB")

    def softkeys(self, app, st):
        last = max(1, len(self.lines) - self.rows)
        pct = "%d%%" % (100 * min(self.top, last) // last) if len(self.lines) > self.rows else "ALL"
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "pgup"), ("TOP", None, "home"),
                ("", icons.ARROW_DOWN, "pgdn"), (pct, None, None)]

    def key(self, app, k):
        last = max(0, len(self.lines) - self.rows)
        if k == "up":
            self.top -= 1
        elif k == "down":
            self.top += 1
        elif k in ("left", "pgup", "minus"):
            self.top -= self.rows - 1
        elif k in ("right", "pgdn", "plus", "ok"):
            self.top += self.rows - 1
        elif k == "home":
            self.top = 0 if self.top else last
        elif k == "back":
            app.pop()
        self.top = max(0, min(self.top, last))

    def page(self):
        if self._cache[0] == self.top:
            return self._cache[1]
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (self.pw, self.ph), BLACK)
        d = ImageDraw.Draw(img)
        d.fontmode = "1"               # no smoothing: crisp pixels like the rest
        for i, line in enumerate(self.lines[self.top:self.top + self.rows]):
            if line:
                d.text((4, 1 + i * self.LINE), line, font=self.font, fill=WHITE)
        if len(self.lines) > self.rows:   # scroll bar along the right edge
            d.rectangle((self.pw - 4, 0, self.pw - 1, self.ph - 1), fill=(20, 9, 1))
            th = max(10, self.ph * self.rows // len(self.lines))
            last = max(1, len(self.lines) - self.rows)
            ty = (self.ph - th) * self.top // last
            d.rectangle((self.pw - 3, ty, self.pw - 2, ty + th - 1), fill=ORANGE)
        self._cache = (self.top, img)
        return img

    def draw(self, app, c, st):
        c.photo = (self.page(), (0, 0))


class ImageView:
    """A picture scaled to fit above the soft keys (full resolution, on the
    canvas's photo layer). Left/right step through the folder's pictures."""

    modal = False
    HELP = (("Z C", "PREVIOUS / NEXT"), ("5 7", "PREVIOUS / NEXT"), ("6", "ROTATE"),
            ("OK 8", "NAME AND SIZE"))

    def __init__(self, path):
        self.folder = os.path.dirname(path)
        self.siblings = [e.path for e in fsops.listdir(self.folder) if e.kind == "image"]
        if path not in self.siblings:
            self.siblings.append(path)
        self.i = self.siblings.index(path)
        self.rot = 0
        self.load()

    @property
    def path(self):
        return self.siblings[self.i]

    def load(self):
        from PIL import Image, ImageOps
        bw, bh = W * SCALE, AH() * SCALE
        im = Image.open(self.path)
        self.size = im.size
        self.frames = getattr(im, "n_frames", 1)
        if im.format == "JPEG":
            im.draft("RGB", (bw * 2, bh * 2))   # decode at a reduced size: much faster
        im = ImageOps.exif_transpose(im)
        if self.rot:
            im = im.rotate(self.rot, expand=True)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (24, 11, 2, 255))   # transparency on dark
            bg.alpha_composite(im)
            im = bg
        im = im.convert("RGB")
        im.thumbnail((bw, bh), Image.LANCZOS if max(im.size) < 4000 else Image.BILINEAR)
        if im.width < bw // 2 and im.height < bh // 2:          # tiny: blow up, pixel-sharp
            k = max(1, min(bw // im.width, bh // im.height))
            im = im.resize((im.width * k, im.height * k), Image.NEAREST)
        self.img = im
        self.pos = ((bw - im.width) // 2, (bh - im.height) // 2)

    def busy(self):
        return False

    def softkeys(self, app, st):
        many = len(self.siblings) > 1
        return [("", icons.BACK, "back"), ("", icons.ARROW_LEFT, "left") if many else None,
                ("", icons.ROTATE, "rotate"), ("", icons.ARROW_RIGHT, "right") if many else None,
                ("", icons.INFO, "info")]

    def step(self, app, d):
        if len(self.siblings) < 2:
            return
        old = self.i
        self.i = (self.i + d) % len(self.siblings)
        self.rot = 0
        try:
            self.load()
        except Exception:
            self.i = old
            app.toast("CAN'T OPEN THAT ONE", RED, icons.WARN)

    def key(self, app, k):
        if k in ("left", "up"):
            self.step(app, -1)
        elif k in ("right", "down"):
            self.step(app, 1)
        elif k == "rotate":
            self.rot = (self.rot + 90) % 360
            self.load()
        elif k in ("info", "ok"):
            n = "%d OF %d  " % (self.i + 1, len(self.siblings)) if len(self.siblings) > 1 else ""
            app.toast("%s: %s%dx%d %s" % (fit(os.path.basename(self.path), 120), n,
                                          self.size[0], self.size[1],
                                          fsops.human(os.path.getsize(self.path))))
        elif k == "back":
            app.pop()

    def draw(self, app, c, st):
        c.photo = (self.img, self.pos)
        c.photo_real = True                 # a picture: themes leave it alone


class Info:
    """Name, size, kind, date and permissions."""

    modal = False

    def __init__(self, path):
        self.path = path
        st = os.lstat(path)
        self.is_dir = os.path.isdir(path)
        self.rows = []
        if self.is_dir:
            size, files = fsops.tree_size(path) if fsops.count(fsops.Entry(path)) < 5000 else (0, 0)
            self.rows.append(("SIZE", "%s IN %d FILES" % (fsops.human(size), files)))
        else:
            self.rows.append(("SIZE", "%s (%d B)" % (fsops.human(st.st_size), st.st_size)))
            self.rows.append(("KIND", fsops.kind_of(os.path.basename(path)).upper()))
        self.rows.append(("DATE", time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))))
        self.rows.append(("MODE", stat.filemode(st.st_mode)))
        if os.path.islink(path):
            self.rows.append(("LINK", os.readlink(path)))
        origin = fsops.trash_origin(path) if fsops.in_trash(os.path.dirname(path)) else None
        if origin:
            self.rows.append(("FROM", short_path(origin)))
        else:
            self.rows.append(("IN", short_path(os.path.dirname(path))))

    def busy(self):
        return False

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), None, None, None, None]

    def key(self, app, k):
        if k in ("back", "ok", "left"):
            app.pop()

    def draw(self, app, c, st):
        name = os.path.basename(self.path) or self.path
        icon = icons.FOLDER if self.is_dir else icons.KIND.get(fsops.kind_of(name), icons.FILE)
        c.bitmap(3, 3, icon, ORANGE)
        c.text(14, 3, fit_middle(name, W - 16), WHITE, keep_case=True)
        c.hline(0, 13, W, KEY_SH)
        y = 17
        for label, value in self.rows:
            c.text(3, y, label, MID)
            c.text(34, y, fit_middle(value, W - 36), ORANGE, keep_case=True)
            y += 10
