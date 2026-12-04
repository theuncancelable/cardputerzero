"""The Files app: a folder browser as the home screen, and its actions."""

import os
import threading

from flipkit.gfx import GREEN, ORANGE, RED
from flipkit.ui import App

from . import fsops, icons
from .screens import HOME, Ask, Browser, Job, short_path
from flipkit.textentry import TextEntry


class Files(App):
    TITLE = "FILER KEYS"
    HELP = Browser.HELP

    def __init__(self, start=HOME, settings=None):
        super().__init__()
        self.start = os.path.abspath(start)
        self.root = Browser(self.start)
        self.gen = 0                    # bumped after every change on disk: lists re-read
        self.clip = None                # (path, move?, bytes) waiting to be pasted
        self.wake_event = threading.Event()
        self.prefs = settings
        cfg = settings.load() if settings else {}
        self.hidden = bool(cfg.get("hidden", False))

    # ---- flipkit hooks ------------------------------------------------------------

    def update(self, st):
        top = self.stack[-1] if self.stack else None
        if isinstance(top, Job):
            top.check(self)

    def draw_home(self, c, st):
        self.root.draw(self, c, st)

    def home_softkeys(self, st):
        return self.root.softkeys(self, st)

    def home_key(self, k):
        self.root.key(self, k)

    def busy(self):
        return self.root.busy()

    def ambient(self, st, screen):
        fn = getattr(screen or self.root, "ambient", None)
        return bool(fn and fn())

    def root_back(self):
        """ESC on the bottom folder: up a level until the start folder, then
        ESC twice quits."""
        if self.root.path not in (self.start, "/") and not fsops.inside(self.start, self.root.path):
            self.root.go_up(self)
        else:
            App.home_key(self, "back")

    # ---- helpers ------------------------------------------------------------------

    def changed(self):
        self.gen += 1

    def browser(self):
        for s in reversed(self.stack):
            if isinstance(s, Browser):
                return s
        return self.root

    def toggle_hidden(self):
        self.hidden = not self.hidden
        if self.prefs:
            self.prefs.save("hidden", self.hidden)
        self.pop()
        self.changed()
        self.toast("HIDDEN FILES: " + ("SHOWN" if self.hidden else "HIDDEN"))

    def trash_count(self):
        try:
            return len(os.listdir(os.path.join(fsops.trash_dir(), "files")))
        except OSError:
            return 0

    def go_to(self, path):
        self.pop()                       # the menu
        os.makedirs(path, exist_ok=True) if path.endswith("/Trash/files") else None
        b = self.browser()
        if b.path == path:
            return
        self.push(Browser(path))

    # ---- actions (from the menu) ----------------------------------------------------

    def ask_rename(self, b, e):
        self.pop()
        stem = len(e.name) if e.is_dir or "." not in e.name.lstrip(".") else e.name.rfind(".")

        def validate(name):
            if name == e.name:
                return None
            err = fsops.bad_name(name)
            if err:
                return err
            if os.path.lexists(os.path.join(b.path, name)) and name.lower() != e.name.lower():
                return "THAT NAME IS TAKEN"
            return None

        def done(app, name):
            if name == e.name:
                return
            try:
                fsops.rename(e.path, name)
            except (OSError, ValueError) as err:
                app.alert("RENAME FAILED: " + _msg(err), RED, icons.WARN, "error")
                return
            app.changed()
            b.refresh(app)
            b.select(name)
            app.toast("RENAMED", GREEN, icons.CHECK)

        self.push(TextEntry("RENAME", e.name, done, validate, cursor=stem))

    def ask_mkdir(self, b):
        self.pop()

        def validate(name):
            err = fsops.bad_name(name)
            if err:
                return err
            if os.path.lexists(os.path.join(b.path, name)):
                return "THAT NAME IS TAKEN"
            return None

        def done(app, name):
            try:
                fsops.mkdir(b.path, name)
            except OSError as err:
                app.alert("CAN'T MAKE IT: " + _msg(err), RED, icons.WARN, "error")
                return
            app.changed()
            b.refresh(app)
            b.select(name)
            app.toast("FOLDER MADE", GREEN, icons.CHECK)

        self.push(TextEntry("NEW FOLDER", fsops.free_name(b.path, "New folder"), done, validate,
                            hint="IN " + short_path(b.path).upper()))

    def set_clip(self, e, move):
        self.pop()
        try:
            size = fsops.tree_size(e.path)[0] if not e.is_dir or fsops.count(e) < 2000 else 0
        except OSError:
            size = 0
        self.clip = (e.path, move, size)
        self.toast(("MOVE: " if move else "COPY: ") + e.name + "  MENU > " +
                   ("MOVE HERE" if move else "PASTE HERE"), ORANGE, icons.CUT if move else icons.COPY)

    def clear_clip(self):
        self.pop()
        self.clip = None
        self.toast("CLIPBOARD EMPTY")

    def paste(self, b):
        self.pop()
        src, move, _ = self.clip
        if not os.path.lexists(src):
            self.clip = None
            self.alert("GONE: " + os.path.basename(src), RED, icons.WARN, "error")
            return
        folder = b.path

        def work(job):
            return fsops.transfer(src, folder, move=move,
                                  progress=lambda n: setattr(job, "files", n))

        def done(app, dst):
            if move:
                app.clip = None
            b.refresh(app)
            b.select(os.path.basename(dst))
            app.toast(("MOVED" if move else "COPIED") + ": " + os.path.basename(dst), GREEN, icons.CHECK)

        self.push(Job("MOVING" if move else "COPYING", os.path.basename(src), work, done))

    def ask_delete(self, b, e):
        self.pop()

        def yes(app):
            try:
                fsops.to_trash(e.path)
            except (OSError, ValueError) as err:
                app.alert("DELETE FAILED: " + _msg(err), RED, icons.WARN, "error")
                return
            app.changed()
            app.toast("IN THE TRASH: " + e.name, GREEN, icons.TRASH)

        kind = "FOLDER" if e.is_dir else "FILE"
        self.push(Ask("DELETE THIS %s?" % kind, "IT GOES TO THE TRASH", yes))

    def ask_delete_forever(self, b, e):
        self.pop()

        def yes(app):
            def work(job):
                import shutil
                if e.is_dir and not e.link:
                    shutil.rmtree(e.path)
                else:
                    os.remove(e.path)
                info = os.path.join(fsops.trash_dir(), "info", e.name + ".trashinfo")
                if os.path.exists(info):
                    os.remove(info)
            app.push(Job("DELETING", e.name, work,
                         lambda a, r: a.toast("GONE FOR GOOD", GREEN, icons.CHECK)))

        self.push(Ask("DELETE FOREVER?", "CAN'T BE UNDONE", yes))

    def ask_empty_trash(self):
        self.pop()
        n = self.trash_count()
        if not n:
            self.toast("THE TRASH IS EMPTY")
            return

        def yes(app):
            app.push(Job("EMPTYING TRASH", "%d ITEMS" % n, lambda job: fsops.empty_trash(),
                         lambda a, r: a.toast("TRASH EMPTIED: %d ITEMS" % r, GREEN, icons.CHECK)))

        self.push(Ask("EMPTY THE TRASH?", "%d ITEMS, CAN'T BE UNDONE" % n, yes))

    def do_restore(self, b, e):
        self.pop()
        try:
            dst = fsops.restore(e.path)
        except (OSError, ValueError) as err:
            self.alert("RESTORE FAILED: " + _msg(err), RED, icons.WARN, "error")
            return
        self.changed()
        self.toast("RESTORED TO " + short_path(os.path.dirname(dst)), GREEN, icons.CHECK)


def _msg(err):
    return str(getattr(err, "strerror", None) or (err.args[0] if err.args else err)).upper()
