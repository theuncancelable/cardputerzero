"""Vault's screens: lock, the list of codes and passwords, one code, one
password, menus and the add / import / backup flows.

Secrets are only drawn on an explicit action: a password is shown on SHOW (and
hides itself again), a QR code only after a YES. TOTP codes are short-lived and
shown like any authenticator app. Locking clears every screen at once, with no
wipe animation, so nothing secret stays on the panel.
"""

import os
import threading
import time

from flipkit import icons
from flipkit.anim import now
from flipkit.gfx import BLACK, DIM, GREEN, MID, ORANGE, RED, W, WHITE, fit, text_width
from flipkit.textentry import TextEntry
from flipkit.ui import AH, App, Confirm, ListScreen

from . import totp
from .store import MIN_BACKUP, MIN_PIN, Corrupt, WrongPin

LOCK_ICON = [".###.", "#...#", "#...#", "#####", "##.##", "##.##", "#####"]
OPEN_ICON = [".###.", "#...#", "#....", "#####", "##.##", "##.##", "#####"]
CODE_ICON = [".###.", "#.#.#", "#.#.#", "#.###", "#...#", "#...#", ".###."]
KEY_ICON = [".##....", "#..#...", "#..####", ".##.#.#", "......."]
PLUS_ICON = ["..#..", "..#..", "#####", "..#..", "..#.."]
FILE_ICON = ["####.", "#..##", "#...#", "#.#.#", "#...#", "#####"]
USB_ICON = ["..#..", ".###.", "..#..", "#.#.#", "#.#.#", ".###.", "..#.."]
BIG_LOCK = ["..#####..", ".##...##.", ".#.....#.", ".#.....#.", "#########", "####.####",
            "###...###", "####.####", "####.####", "#########"]

LOCK_CHOICES = (30, 60, 120, 300)
REVEAL_SECONDS = 20
TYPE_WAIT = 3            # a code with fewer seconds left: wait for the next one


def lock_label(s):
    return "%d S" % s if s < 60 else "%d MIN" % (s // 60)


def entry_sort(e):
    return (e.get("kind") != "totp", e.get("name", "").lower())


# ---- a text box that scrolls long text (the kit's goes blank past ~25 chars) -------

class Entry(TextEntry):
    MAX = 200

    def draw(self, app, c, st):
        text, cur, inner = self.text, self.cur, W - 12 - 10 - 6
        shown = self._shown()
        i0 = 0
        while i0 < cur and text_width(shown[i0:cur], 1, True) > inner - 2:
            i0 += 1
        if not i0:
            return super().draw(app, c, st)
        self.text, self.cur, self.scroll = text[i0:], cur - i0, 0
        try:
            super().draw(app, c, st)
        finally:
            self.text, self.cur = text, cur


class PinEntry(Entry):
    """Unlock: tries the PIN on OK and stays open, cleared, when it's wrong."""
    TITLE = "UNLOCKING"

    def __init__(self):
        super().__init__("PIN OR PASSPHRASE", "", secret=True)

    def key(self, app, k):
        if k != "ok":
            return super().key(app, k)
        wait = app.limiter.wait()
        if wait:
            self.error = "WAIT %d S" % wait
            return
        if not self.text:
            return
        try:
            app.vault.unlock(self.text)
        except WrongPin:
            delay = app.limiter.failed()
            self.text, self.cur = "", 0
            self.error = "WRONG. WAIT %d S" % delay if delay else "WRONG PIN"
            return
        except (Corrupt, OSError):
            self.text, self.cur = "", 0
            self.error = "VAULT FILE DAMAGED"
            return
        self.text, self.cur = "", 0
        app.limiter.ok()
        app.pop()
        app.opened()


# ---- small helpers --------------------------------------------------------------------

def ring(c, cx, cy, r0, r1, p, color):
    import math
    lit, dark = [], []
    for y in range(-r1, r1 + 1):
        for x in range(-r1, r1 + 1):
            d = math.hypot(x, y)
            if r0 <= d <= r1:
                a = (math.atan2(x, -y) / (2 * math.pi)) % 1.0
                (lit if a < p else dark).append((cx + x, cy + y))
    if dark:
        c.d.point(dark, fill=DIM)
    if lit:
        c.d.point(lit, fill=color)


def wrap_text(s, w, lines):
    out = []
    for para in (s or "").splitlines() or [""]:
        cur = ""
        for word in para.split(" "):
            t = (cur + " " + word) if cur else word
            if text_width(t, 1, True) <= w:
                cur = t
                continue
            if cur:
                out.append(cur)
            while text_width(word, 1, True) > w:
                n = len(word)
                while n > 1 and text_width(word[:n], 1, True) > w:
                    n -= 1
                out.append(word[:n])
                word = word[n:]
            cur = word
        out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = fit(out[-1] + "....", w, keep_case=True)
    return out


class Menu(ListScreen):
    """A list of (icon, label, value, action) built by a function of the app."""
    KEEP_CASE = False

    def __init__(self, title, build, help_rows=(("F X", "PICK"), ("OK", "DO IT"))):
        super().__init__()
        self.TITLE, self.build, self.HELP = title, build, help_rows

    def items(self, app, st):
        return self.build(app)


def ask_text(app, title, text, done, validate=None, hint=None, secret=False):
    app.push(Entry(title, text, done, validate=validate, hint=hint, secret=secret))


# ---- the code ----------------------------------------------------------------------

class CodeScreen:
    modal = False
    TITLE = "CODE"
    HELP = (("OK TYPE", "TYPE IT OVER USB"), ("QR", "SECRET AS QR CODE"),
            ("MORE", "EDIT, DELETE"))

    def __init__(self, entry):
        self.e = entry

    def busy(self):
        return False

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("TYPE", None, "type"), ("QR", None, "qr"),
                ("MORE", None, "more"), None]

    def key(self, app, k):
        e = self.e
        if k == "back":
            app.pop()
        elif k in ("type", "ok"):
            app.type_code(e)
        elif k == "qr":
            app.ask_qr(e["name"], totp.make_uri(e))
        elif k == "more":
            app.push(code_menu(e))
        elif k in ("up", "down", "left", "right"):
            pass
        else:
            app.overlay.show("FN+H FOR HELP", 2)

    def draw(self, app, c, st):
        e = self.e
        if not e:
            return
        t = app.clock()
        code, left = totp.code(e, t)
        period = int(e.get("period") or 30)
        hot = left <= 5
        c.label(0, 0, CODE_ICON, fit(e["name"], W - 10, keep_case=True), ORANGE, keep_case=True)
        if e.get("account"):
            c.text(0, 11, fit(e["account"], W, keep_case=True), MID, keep_case=True)
        digits = len(code)
        scale = 3 if digits <= 6 else 2
        shown = totp.grouped(code)
        with c.region(0, 24, W - 26, 27, "code"):
            c.text(1, 27 if scale == 3 else 31, shown, RED if hot else WHITE, scale=scale)
        ring(c, W - 12, 35, 8, 11, left / period, RED if hot else ORANGE)
        c.text(W - 12, 32, str(int(left + 0.999)), RED if hot else ORANGE, align="center")
        y = 54
        if app.clock_ok is False:
            c.label(0, y, icons.WARN, "CLOCK NOT SYNCED", RED)
        elif left <= 7:
            nxt, _ = totp.code(e, t + left + 0.01)
            c.text(0, y, "NEXT " + totp.grouped(nxt), DIM)
        else:
            c.text(0, y, "%s  %d DIGITS  %d S" % (e.get("algo") or "SHA1", digits, period), DIM)


def code_menu(e):
    def build(app):
        def rename(a):
            def done(a, t):
                a.vault.update(e, name=t.strip())
            ask_text(a, "NAME", e["name"], done, validate=lambda t: None if t.strip() else "TYPE A NAME")

        def account(a):
            ask_text(a, "ACCOUNT", e.get("account", ""), lambda a, t: a.vault.update(e, account=t.strip()))

        def digits(a):
            a.vault.update(e, digits=8 if int(e.get("digits") or 6) == 6 else 6)

        def algo(a):
            order = list(totp.ALGOS)
            cur = e.get("algo") or "SHA1"
            a.vault.update(e, algo=order[(order.index(cur) + 1) % len(order)])

        def period(a):
            a.vault.update(e, period=60 if int(e.get("period") or 30) == 30 else 30)

        return [(None, "NAME", fit(e["name"], 60, keep_case=False), rename),
                (None, "ACCOUNT", fit(e.get("account", ""), 60), account),
                (None, "DIGITS", str(e.get("digits") or 6), digits),
                (None, "ALGORITHM", e.get("algo") or "SHA1", algo),
                (None, "PERIOD", "%d S" % int(e.get("period") or 30), period),
                (icons.WARN, "DELETE", None, lambda a: a.ask_delete(e))]
    return Menu("CODE OPTIONS", build, (("F X", "PICK"), ("OK", "CHANGE IT")))


# ---- a password ----------------------------------------------------------------------

class PassScreen:
    modal = False
    TITLE = "PASSWORD"
    HELP = (("OK", "TYPE THE PASSWORD"), ("TYPE", "TYPE IT OVER USB"), ("SHOW", "SHOW IT FOR 20 S"),
            ("QR", "SHOW IT AS QR"), ("MORE", "USER, EDIT, DELETE"))

    def __init__(self, entry):
        self.e = entry
        self.shown_at = None

    def busy(self):
        return False

    def revealed(self):
        return self.shown_at is not None and now() - self.shown_at < REVEAL_SECONDS

    def on_leave(self, app):
        self.shown_at = None

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("TYPE", None, "type"),
                ("HIDE" if self.revealed() else "SHOW", None, "reveal"), ("QR", None, "qr"),
                ("MORE", None, "more")]

    def key(self, app, k):
        e = self.e
        if k == "back":
            self.shown_at = None
            app.pop()
        elif k in ("type", "ok"):
            app.type_out(e.get("password", ""), "PASSWORD")
        elif k == "reveal":
            self.shown_at = None if self.revealed() else now()
        elif k == "qr":
            app.ask_qr(e["name"], e.get("password", ""))
        elif k == "more":
            self.shown_at = None
            app.push(pass_menu(e))
        elif k in ("up", "down", "left", "right"):
            pass
        else:
            app.overlay.show("FN+H FOR HELP", 2)

    def draw(self, app, c, st):
        e = self.e
        if not e:
            return
        c.label(0, 0, KEY_ICON, fit(e["name"], W - 12, keep_case=True), ORANGE, keep_case=True)
        x = 28
        c.text(0, 13, "USER", DIM)
        c.text(x, 13, fit(e.get("user") or "-", W - x, keep_case=True), WHITE, keep_case=True)
        c.text(0, 24, "PASS", DIM)
        pw = e.get("password", "")
        y = 24
        if self.revealed():
            lines = wrap_text(pw, W - x, 2)
            for ln in lines:
                c.text(x, y, ln, ORANGE, keep_case=True)
                y += 9
            left = REVEAL_SECONDS - (now() - self.shown_at)
            c.fill(x, y, int((W - x) * left / REVEAL_SECONDS), 1, DIM)
            y += 3
        else:
            c.text(x, y, "*" * min(len(pw), 18) if pw else "-", MID)
            y += 11
        notes = e.get("notes") or ""
        if notes:
            c.text(0, y, "NOTE", DIM)
            for ln in wrap_text(notes, W - x, max(1, (AH() - y) // 9)):
                c.text(x, y, ln, MID, keep_case=True)
                y += 9

    def ambient(self):
        return self.revealed()


def pass_menu(e):
    def build(app):
        def edit(field, title, secret=False):
            def go(a):
                ask_text(a, title, e.get(field, ""), lambda a, t: a.vault.update(e, **{field: t}),
                         secret=secret)
            return go

        def rename(a):
            ask_text(a, "NAME", e["name"], lambda a, t: a.vault.update(e, name=t.strip()),
                     validate=lambda t: None if t.strip() else "TYPE A NAME")

        def regen(a):
            def yes(a):
                a.vault.update(e, password=totp.generate(), changed=int(time.time()))
                a.toast("NEW PASSWORD SAVED", icon=icons.CHECK)
            d = Confirm("REPLACE THE PASSWORD?", "WITH A NEW RANDOM ONE", yes)
            d.CLOSE_ALL = False
            a.push(d)

        user = e.get("user") or ""
        return [(None, "TYPE USER", None, lambda a: a.type_out(user, "USER")),
                (None, "TYPE USER+PASS", None,
                 lambda a: a.type_out(user + "\t" + e.get("password", "") + "\n", "LOGIN")),
                (None, "NAME", None, rename),
                (None, "USER", None, edit("user", "USER")),
                (None, "PASSWORD", None, edit("password", "PASSWORD", secret=True)),
                (None, "NEW RANDOM PASSWORD", None, regen),
                (None, "NOTES", None, edit("notes", "NOTES")),
                (icons.WARN, "DELETE", None, lambda a: a.ask_delete(e))]
    return Menu("PASSWORD OPTIONS", build, (("F X", "PICK"), ("OK", "DO IT"),
                                            ("USER+PASS", "USER, TAB, PASS, ENTER")))


# ---- adding ----------------------------------------------------------------------------

def add_code(app):
    def named(a, name):
        def secret(a, s):
            e = {"kind": "totp", "name": name.strip(), "account": "", "issuer": "",
                 "secret": totp.clean_b32(s), "digits": 6, "algo": "SHA1", "period": 30}
            a.vault.add(e)
            a.toast("CODE ADDED", icon=icons.CHECK)

        def check(s):
            try:
                totp.clean_b32(s)
            except totp.BadSecret as err:
                return str(err)
            return None
        ask_text(a, "SECRET (BASE32)", "", secret, validate=check, hint="SPACES DON'T MATTER")
    ask_text(app, "NAME", "", named, validate=lambda t: None if t.strip() else "TYPE A NAME",
             hint="E.G. GITHUB")


def add_password(app):
    def named(a, name):
        def user(a, u):
            def save(a, pw, made):
                a.vault.add({"kind": "pass", "name": name.strip(), "user": u.strip(),
                             "password": pw, "notes": "", "changed": int(time.time())})
                a.pop_all()
                a.toast("PASSWORD MADE" if made else "PASSWORD SAVED", icon=icons.CHECK)

            def typed(a):
                ask_text(a, "PASSWORD", "", lambda a, pw: save(a, pw, False),
                         validate=lambda t: None if t else "TYPE A PASSWORD", secret=True)
            a.push(Menu("NEW PASSWORD", lambda a: [
                (PLUS_ICON, "MAKE ONE", "20 CHARS", lambda a: save(a, totp.generate(), True)),
                (None, "TYPE ONE IN", None, typed)]))
        ask_text(a, "USER OR EMAIL", "", user, hint="CAN BE EMPTY")
    ask_text(app, "NAME", "", named, validate=lambda t: None if t.strip() else "TYPE A NAME",
             hint="E.G. EMAIL")


IMPORT_DIRS = ("~", "~/Downloads", "~/import")


def import_files():
    """Text files in the home folder (and Downloads, import) holding otpauth:// links."""
    out = []
    for d in IMPORT_DIRS:
        d = os.path.expanduser(d)
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            p = os.path.join(d, n)
            if not n.lower().endswith((".txt", ".uri", ".csv")) or not os.path.isfile(p):
                continue
            try:
                if os.path.getsize(p) > 256 * 1024:
                    continue
                with open(p, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                continue
            n_uri = len(totp.find_uris(text))
            if n_uri:
                out.append((p, n_uri))
    return out


def shred(path):
    try:
        size = os.path.getsize(path)
        with open(path, "r+b", buffering=0) as f:
            f.write(bytes(size))
            os.fsync(f.fileno())
    except OSError:
        pass
    os.unlink(path)


def import_file(app, path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            uris = totp.find_uris(f.read())
    except OSError:
        app.alert("CAN'T READ THE FILE", RED, icons.WARN)
        return
    good, bad = [], 0
    for u in uris:
        try:
            good.append(totp.parse_uri(u))
        except (totp.BadSecret, ValueError):
            bad += 1
    have = {e.get("secret") for e in app.vault.entries}
    new = [e for e in good if e["secret"] not in have]
    if not new:
        app.alert("NOTHING NEW TO IMPORT" if good else "NO GOOD LINKS IN IT", RED, icons.WARN)
        return

    def yes(a):
        for e in new:
            a.vault.add(e)

        def gone(a):
            shred(path)
            a.toast("FILE DELETED", icon=icons.CHECK)
        d = Confirm("DELETE THE FILE NOW?", "IT HOLDS THE SECRETS", gone)
        a.push(d)
        a.toast("%d ADDED%s" % (len(new), " (%d BAD)" % bad if bad else ""), icon=icons.CHECK)
    d = Confirm("IMPORT %d CODE%s?" % (len(new), "" if len(new) == 1 else "S"),
                fit(os.path.basename(path), W - 40, keep_case=True), yes)
    d.CLOSE_ALL = False
    app.push(d)


class ImportList(ListScreen):
    TITLE = "IMPORT"
    HELP = (("F X", "PICK A FILE"), ("OK", "IMPORT ITS LINKS"))
    KEEP_CASE = True

    def __init__(self, files):
        super().__init__()
        self.files = files

    def items(self, app, st):
        return [(FILE_ICON, os.path.basename(p), "%d" % n, (lambda p: lambda a: import_file(a, p))(p))
                for p, n in self.files]

    def draw(self, app, c, st):
        if not self.files:
            c.bitmap(W // 2 - 2, 8, FILE_ICON, DIM)
            c.text(W // 2, 20, "NO OTPAUTH FILES FOUND", MID, align="center")
            c.text(W // 2, 32, "COPY A .TXT WITH", DIM, align="center")
            c.text(W // 2, 41, "OTPAUTH:// LINKS TO", DIM, align="center")
            c.text(W // 2, 50, "THE HOME FOLDER", DIM, align="center")
            return
        super().draw(app, c, st)


def backup(app):
    def first(a, pw):
        def again(a, pw2):
            stamp = time.strftime("%Y%m%d-%H%M", time.localtime(a.clock()))
            path = os.path.join(a.backup_dir, "flipvault-backup-%s.fvlt" % stamp)
            try:
                a.vault.export(path, pw)
            except OSError:
                a.alert("BACKUP FAILED", RED, icons.WARN)
                return
            a.alert("SAVED " + os.path.basename(path).upper(), GREEN, icons.CHECK)
        ask_text(a, "SAME AGAIN", "", again, secret=True,
                 validate=lambda t: None if t == pw else "NOT THE SAME")
    ask_text(app, "BACKUP PASSPHRASE", "", first, secret=True,
             validate=lambda t: None if len(t) >= MIN_BACKUP else "%d+ CHARACTERS" % MIN_BACKUP,
             hint="MAKE IT LONG")


def change_pin(app):
    def check_old(t):
        try:
            app.vault.verify_pin(t)
        except WrongPin:
            app.limiter.failed()
            return "WRONG PIN"
        except (OSError, Corrupt):
            return "CAN'T READ THE VAULT"
        return None

    def old_ok(a, _):
        new_pin(a, lambda a, pin: (a.vault.change_pin(pin), a.toast("PIN CHANGED", icon=icons.CHECK)))
    ask_text(app, "CURRENT PIN", "", old_ok, validate=check_old, secret=True)


def new_pin(app, done):
    def first(a, pin):
        ask_text(a, "SAME AGAIN", "", done, secret=True,
                 validate=lambda t: None if t == pin else "NOT THE SAME")
    ask_text(app, "NEW PIN OR PASSPHRASE", "", first, secret=True,
             validate=lambda t: None if len(t) >= MIN_PIN else "%d+ CHARACTERS" % MIN_PIN,
             hint="%d+ CHARACTERS" % MIN_PIN)


# ---- security keys -------------------------------------------------------------------

FOB_ICON = [".###.", "#...#", "#.#.#", "#...#", "#####", ".#.#.", ".###."]
BIG_FOB = ["..#####..", ".#.....#.", ".#.###.#.", ".#.#.#.#.", ".#.###.#.", ".#.....#.",
           ".#######.", "...#.#...", "...#.#...", "...###..."]


def log_key_error(what, e):
    """The exception's type and the code lines it came through (no values: tracebacks
    don't carry locals, and fido2's messages are error codes, never PINs or secrets)."""
    import logging
    import traceback
    frames = traceback.extract_tb(e.__traceback__)
    where = " <- ".join("%s:%d %s" % (os.path.basename(f.filename), f.lineno, f.name)
                        for f in reversed(frames[-6:]))
    logging.info("security key %s failed: %s %s at %s", what, type(e).__name__,
                 str(e)[:120], where)


class KeysScreen(ListScreen):
    TITLE = "SECURITY KEYS"
    HELP = (("F X", "PICK"), ("OK", "ADD ONE, OR REMOVE IT"))

    def items(self, app, st):
        out = [(FOB_ICON, name, None, (lambda c, n: lambda a: ask_remove_key(a, c, n))(cid, name))
               for cid, name in app.vault.keys()]
        out.append((PLUS_ICON, "ADD A KEY", None, start_add_key))
        return out

    def draw(self, app, c, st):
        super().draw(app, c, st)
        n = len(self.items(app, st))
        y = n * self.ROW + 4
        if n <= 3:
            c.text(W // 2, y, "TOUCH A KEY TO UNLOCK" if n > 1 else "ADD ONE: UNLOCK BY TOUCH",
                   MID, align="center")
            c.text(W // 2, y + 10, "THE PIN STILL WORKS TOO", DIM, align="center")


def ask_remove_key(app, cid, name):
    def yes(a):
        a.vault.remove_key(cid)
        a.keys_changed()
        a.toast("KEY REMOVED")
    d = Confirm("REMOVE %s?" % fit(name.upper(), W - 70), "THE PIN STILL WORKS", yes)
    d.CLOSE_ALL = False
    app.push(d)


def start_add_key(app):
    fk = app.fido
    if fk is None or not fk.available():
        app.alert("NEEDS PYTHON3-FIDO2", RED, icons.WARN)
        return
    dev = fk.find()
    if dev is None:
        app.alert("PLUG THE KEY INTO USB-A (USB-C UNPLUGGED)", RED, icons.WARN)
        return
    try:
        inf = fk.info(dev)
    except Exception:
        app.alert("CAN'T TALK TO THE KEY", RED, icons.WARN)
        return
    if not inf["hmac"]:
        app.alert("THIS KEY CAN'T (NO HMAC-SECRET)", RED, icons.WARN)
        return

    def go(a, pin):
        a.push(EnrollScreen(pin))
    if inf["pin_to_register"]:
        r = inf.get("retries")
        ask_text(app, "THE KEY'S OWN PIN", "", go, secret=True,
                 validate=lambda t: None if len(t) >= 4 else "4+ CHARACTERS",
                 hint="%d TRIES LEFT ON THE KEY" % r if r is not None else "THE PIN SET ON THE KEY")
    else:
        go(app, None)


class EnrollScreen:
    """Registering a key: two touches (make a credential, then read its secret)."""
    modal = False
    keep_awake = True
    TITLE = "ADDING A KEY"
    HELP = (("TOUCH", "THE KEY WHEN IT BLINKS"), ("ESC", "CANCEL"))

    def __init__(self, pin=None):
        self.pin = pin
        self.touches = 0
        self.error = None
        self.result = None
        self.cancel = threading.Event()

    def on_enter(self, app):
        if app.fido is None:
            return
        salt = app.vault.fido_salt()

        def run():
            fk = app.fido
            try:
                dev = fk.find()
                if dev is None:
                    raise fk.NoKey()
                self.result = fk.register(dev, salt, self.pin, cancel=self.cancel, on_made=self._touch)
            except fk.PinNeeded:
                self.error = "THE KEY WANTS ITS PIN"
            except fk.NoHmacSecret:
                self.error = "THIS KEY CAN'T (NO HMAC-SECRET)"
            except fk.NoKey:
                self.error = "KEY UNPLUGGED"
            except fk.Cancelled:
                self.error = None if self.cancel.is_set() else "NO TOUCH: TRY AGAIN"
            except fk.KeyError_ as e:
                self.error = str(e) or "KEY SAID NO"
            except Exception as e:
                log_key_error("register", e)
                self.error = fit("KEY ERROR: " + type(e).__name__.upper(), W)
            finally:
                self.pin = None
                if app.wake_event:
                    app.wake_event.set()
        threading.Thread(target=run, daemon=True).start()

    def _touch(self):
        self.touches += 1

    def on_leave(self, app):
        self.cancel.set()
        self.pin = None

    def tick(self, app):
        if self.result:
            cid, out = self.result
            self.result = None
            n = len(app.vault.keys()) + 1
            app.vault.add_key(cid, out, "KEY %d" % n)
            app.keys_changed()
            app.pop()
            app.alert("KEY %d ADDED: TOUCH IT TO UNLOCK" % n, GREEN, icons.CHECK)

    def busy(self):
        return False

    def ambient(self):
        return self.error is None

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), None, None, None, None]

    def key(self, app, k):
        if k == "back":
            app.pop()

    def draw(self, app, c, st):
        blink = int(now() * 2) % 2 == 0
        c.bitmap(W // 2 - 13, 2, BIG_FOB, ORANGE if (blink or self.error) else DIM, scale=3)
        if self.error:
            c.text(W // 2, 38, self.error, RED, align="center")
            c.text(W // 2, 50, "ESC, THEN TRY AGAIN", DIM, align="center")
        else:
            c.text(W // 2, 38, "TOUCH THE KEY", WHITE, scale=2, align="center")
            c.text(W // 2, 56, "%d OF 2" % min(2, self.touches + 1), MID, align="center")


class KeyWatch:
    """While locked: wait for one of the vault's keys, ask it for a touch, and
    hand the secret to the main thread (VaultApp.update unlocks with it)."""

    def __init__(self, app):
        self.app = app
        self.status = "insert"
        self.result = None
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def _set(self, status):
        if status != self.status:
            self.status = status
            if self.app.wake_event:
                self.app.wake_event.set()

    def run(self):
        from .hid import udc_state
        fk = self.app.fido
        while not self.stop.is_set():
            vault = self.app.vault
            creds = [c for c, _ in vault.keys()]
            salt = vault.fido_salt()
            if vault.unlocked or not creds or not salt:
                return
            dev = fk.find()
            if dev is None:
                self._set("usbc" if udc_state() == "configured" else "insert")
                self.stop.wait(0.7)
                continue
            self._set("touch")
            try:
                self.result = fk.assert_key(dev, creds, salt, cancel=self.stop)
                if self.app.wake_event:
                    self.app.wake_event.set()
                return
            except fk.Cancelled:
                continue
            except fk.NoKey:
                self._set("insert")
                self.stop.wait(1.0)
            except fk.KeyError_ as e:
                self._set("err:" + (str(e) or "KEY SAID NO"))
                self.stop.wait(3.0)
            except Exception as e:
                log_key_error("unlock", e)
                self._set("err:KEY ERROR: " + type(e).__name__.upper())
                self.stop.wait(3.0)


def more_menu():
    def build(app):
        def lock_time(a):
            cur = a.settings.get("lock_after", 60)
            nxt = LOCK_CHOICES[(LOCK_CHOICES.index(cur) + 1) % len(LOCK_CHOICES)] \
                if cur in LOCK_CHOICES else 60
            a.set_setting("lock_after", nxt)

        def usb_test(a):
            d = Confirm("TYPE A TEST LINE?", "INTO THE COMPUTER ON USB",
                        lambda a: a.type_out(TEST_LINE, "TEST LINE"))
            d.CLOSE_ALL = False
            a.push(d)
        clock = {True: "SYNCED", False: "NOT SYNCED", None: "..."}[app.clock_ok]
        nkeys = len(app.vault.keys())
        return [(CODE_ICON, "ADD CODE", None, add_code),
                (KEY_ICON, "ADD PASSWORD", None, add_password),
                (FILE_ICON, "IMPORT FILE", None, lambda a: a.push(ImportList(import_files()))),
                (None, "BACKUP", None, backup),
                (LOCK_ICON, "AUTO-LOCK", lock_label(app.settings.get("lock_after", 60)), lock_time),
                (FOB_ICON, "SECURITY KEYS", str(nkeys) if nkeys else "", lambda a: a.push(KeysScreen())),
                (None, "CHANGE PIN", None, change_pin),
                (USB_ICON, "USB TYPING TEST", None, usb_test),
                (None, "CLOCK", clock, None)]
    return Menu("VAULT MENU", build, (("F X", "PICK"), ("OK", "DO IT")))


TEST_LINE = "flipvault test 123"


# ---- home --------------------------------------------------------------------------

class Home(ListScreen):
    KEEP_CASE = True

    def items(self, app, st):
        out = []
        t = app.clock()
        for e in sorted(app.vault.entries, key=entry_sort):
            if e.get("kind") == "totp":
                try:
                    value = totp.grouped(totp.code(e, t)[0])
                except Exception:
                    value = "?"
                out.append((CODE_ICON, e["name"], value, (lambda e: lambda a: a.push(CodeScreen(e)))(e)))
            else:
                out.append((KEY_ICON, e["name"], e.get("user") or "",
                            (lambda e: lambda a: a.push(PassScreen(e)))(e)))
        return out


class VaultApp(App):
    TITLE = "VAULT"

    def __init__(self, vault, limiter, keyboard=None, clock=time.time, backup_dir=None, fido=None):
        super().__init__()
        self.fido = fido           # flipvault.fidokey (None: no security keys, e.g. previews)
        self.watch = None          # KeyWatch while locked
        self.key_status = "insert" # shown when there's no watcher (previews)
        self._has_keys = None
        self.vault, self.limiter, self.keyboard = vault, limiter, keyboard
        self.clock = clock
        self.backup_dir = backup_dir or os.path.expanduser("~")
        self.settings["lock_after"] = 60
        self.list = Home()
        self.clock_ok = None
        self.external = None       # set by the runner: run another app (QR) on the screen
        self.wake_event = None     # set by the runner: draw now (a background job finished)
        self._msgs = []            # banners from background jobs
        self._typing = False

    # ---- state

    @property
    def HELP(self):
        if self.vault.unlocked:
            return (("F X", "PICK"), ("OK", "OPEN"), ("LOCK", "LOCK NOW"),
                    ("MORE", "ADD, IMPORT, BACKUP"))
        if self.vault.exists():
            if self.has_keys():
                return (("KEY", "PLUG IN, THEN TOUCH"), ("OK", "TYPE THE PIN INSTEAD"))
            return (("OK", "TYPE THE PIN"),)
        return (("OK", "MAKE A NEW VAULT"),)

    def has_keys(self):
        if self._has_keys is None:
            self._has_keys = bool(self.vault.keys()) if self.vault.exists() else False
        return self._has_keys

    def keys_changed(self):
        self._has_keys = None

    def start(self):
        """At launch: straight to the PIN box (or wait for a security key)."""
        if self.vault.exists() and not self.has_keys():
            self.stack.append(PinEntry())
        else:
            self.overlay.until = 0

    def opened(self):
        self.list.sel = 0
        self.list.top = 0
        self.wake()
        self.check_clock()

    def check_clock(self):
        def look():
            self.clock_ok = clock_synced()
            if self.clock_ok is False:
                self.post("CLOCK NOT SYNCED: CODES MAY BE WRONG", RED)
        threading.Thread(target=look, daemon=True).start()

    def lock(self):
        """Lock now: forget the key and every decrypted entry, close every screen at once."""
        was = self.vault.unlocked
        self.vault.lock()
        for s in self.stack:
            if hasattr(s, "on_leave"):
                s.on_leave(self)
        self.stack.clear()
        self.trans = None
        self.overlay.dismiss()
        if was:
            self.keyboard_off()

    def keyboard_off(self):
        if self.keyboard and self.keyboard.turned_on and not self._typing:
            threading.Thread(target=self._kb_off, daemon=True).start()

    def _kb_off(self):
        try:
            self.keyboard.off()
        except Exception:
            pass

    def shutdown(self):
        if self.watch:
            self.watch.stop.set()
        self.vault.lock()
        super().shutdown()
        if self.keyboard and self.keyboard.turned_on:
            try:
                self.keyboard.off()
            except Exception:
                pass

    def post(self, text, color=ORANGE, icon=None):
        """A banner from a background thread, shown on the next frame."""
        self._msgs.append((text, color, icon))
        if self.wake_event:
            self.wake_event.set()

    def update(self, st):
        while self._msgs:
            text, color, icon = self._msgs.pop(0)
            self.alert(text, color, icon)
        top = self.stack[-1] if self.stack else None
        if hasattr(top, "tick"):
            top.tick(self)
        if self.vault.unlocked:
            if self.watch:
                self.watch.stop.set()
                self.watch = None
            idle = time.monotonic() - self.last_input
            if idle >= self.settings.get("lock_after", 60) or self.backlight_level() == 0:
                self.lock()
        elif self.fido is not None and self.vault.exists() and self.has_keys():
            w = self.watch
            if w and w.result:
                cid, out = w.result
                w.result = None
                self.watch = None
                try:
                    self.vault.unlock_key(cid, out)
                except (WrongPin, Corrupt):
                    self.alert("THAT KEY DOESN'T OPEN IT", RED, icons.WARN)
                    return
                self.limiter.ok()
                self.lock_stack_clear()
                self.opened()
                self.toast("UNLOCKED", icon=icons.CHECK)
            elif w is None or not w.thread.is_alive():
                self.watch = KeyWatch(self)

    def lock_stack_clear(self):
        for s in self.stack:
            if hasattr(s, "on_leave"):
                s.on_leave(self)
        self.stack.clear()
        self.trans = None

    # ---- actions

    def type_out(self, text, what):
        if not self.keyboard:
            self.alert("NO USB KEYBOARD HERE", RED, icons.WARN)
            return
        if self._typing:
            return
        from .hid import untypeable
        if not callable(text):
            if not text:
                self.alert("NOTHING TO TYPE", RED, icons.WARN)
                return
            if untypeable(text):
                self.alert("HAS CHARACTERS USB CAN'T TYPE", RED, icons.WARN)
                return
        self._typing = True
        self.overlay.show("TYPING " + what + "...", 8, ORANGE, USB_ICON)

        def go():
            from .hid import HidError, NotConnected
            try:
                self.keyboard.type(text)
                self.post("TYPED " + what, GREEN, icons.CHECK)
            except NotConnected:
                self.post("PLUG INTO A COMPUTER FIRST", RED, icons.WARN)
            except HidError as e:
                self.post("USB: " + str(e), RED, icons.WARN)
            except Exception:
                self.post("USB TYPING FAILED", RED, icons.WARN)
            finally:
                self._typing = False
        threading.Thread(target=go, daemon=True).start()

    def type_code(self, e):
        """Type a TOTP code; a code about to expire waits for the next one."""
        _, left = totp.code(e, self.clock())

        def fresh():
            t = self.clock()
            c, left = totp.code(e, t)
            if left < TYPE_WAIT:
                time.sleep(left + 0.05)
                c, _ = totp.code(e, self.clock())
            return c
        self.type_out(fresh, "CODE")

    def ask_qr(self, title, secret):
        def yes(a):
            if a.external:
                a.external(["flipqr", "--stdin", "--hide", "--title", title.upper()[:20]], secret)
        d = Confirm("SHOW AS A QR CODE?", "SECRET ON SCREEN", yes)
        d.CLOSE_ALL = False
        self.push(d)

    def ask_delete(self, e):
        def yes(a):
            a.vault.remove(e)
            a.toast("DELETED")
        self.push(Confirm("DELETE FOR GOOD?", fit(e["name"].upper(), W - 40), yes))

    # ---- home

    def draw_home(self, c, st):
        if self.vault.unlocked:
            if not self.vault.entries:
                c.bitmap(W // 2 - 2, 10, OPEN_ICON, DIM)
                c.text(W // 2, 24, "VAULT IS EMPTY", MID, align="center")
                c.text(W // 2, 36, "ADD CODES AND PASSWORDS", DIM, align="center")
                c.text(W // 2, 45, "FROM MORE", DIM, align="center")
                return
            self.list.draw(self, c, st)
            return
        c.bitmap(W // 2 - 13, 6, BIG_LOCK, ORANGE, scale=3)
        if self.vault.exists() and self.has_keys():
            st_ = self.watch.status if self.watch else self.key_status
            if st_ == "touch":
                blink = int(now() * 2) % 2 == 0
                c.text(W // 2, 44, "TOUCH THE KEY", WHITE if blink else ORANGE, scale=2, align="center")
            elif st_ == "usbc":
                c.text(W // 2, 42, "USB-C IS IN A COMPUTER", RED, align="center")
                c.text(W // 2, 52, "UNPLUG IT TO USE THE KEY", MID, align="center")
            elif st_.startswith("err:"):
                c.text(W // 2, 42, fit(st_[4:], W), RED, align="center")
                c.text(W // 2, 52, "OR USE THE PIN", MID, align="center")
            else:
                c.text(W // 2, 42, "PLUG IN YOUR KEY", WHITE, align="center")
                c.text(W // 2, 52, "USB-A PORT", MID, align="center")
        elif self.vault.exists():
            wait = self.limiter.wait()
            if wait:
                c.text(W // 2, 42, "TOO MANY WRONG PINS", RED, align="center")
                c.text(W // 2, 52, "TRY AGAIN IN %d:%02d" % (wait // 60, wait % 60), RED, align="center")
            else:
                c.text(W // 2, 46, "LOCKED", WHITE, scale=2, align="center")
        else:
            c.text(W // 2, 42, "NO VAULT YET", WHITE, align="center")
            c.text(W // 2, 52, "MAKE ONE WITH A PIN", MID, align="center")

    def ambient(self, st, screen):
        st_ = self.watch.status if self.watch else self.key_status
        return (screen is None and not self.vault.unlocked and self.has_keys()
                and st_ == "touch")

    def home_softkeys(self, st):
        if self.vault.unlocked:
            return [("", LOCK_ICON, "lock"), ("", icons.ARROW_UP, "up"), ("OK", None, "ok"),
                    ("", icons.ARROW_DOWN, "down"), ("MORE", None, "more")]
        if self.vault.exists() and self.has_keys():
            return [None, None, ("PIN", None, "ok"), None, None]
        return [None, None, ("OK", None, "ok"), None, None]

    def home_key(self, k):
        if self.vault.unlocked:
            if k == "lock":
                self.lock()
                self.toast("LOCKED", icon=LOCK_ICON)
            elif k == "more":
                self.push(more_menu())
            elif k in ("up", "down", "ok"):
                self.list.key(self, k)
            else:
                super().home_key(k)
            return
        if k == "ok":
            if self.vault.exists():
                self.push(PinEntry())
            else:
                def made(a, pin):
                    a.vault.create(pin)
                    a.opened()
                    a.toast("VAULT MADE", icon=icons.CHECK)
                new_pin(self, made)
        else:
            super().home_key(k)

    def busy(self):
        return self.list.busy() if self.vault.unlocked else False


def clock_synced():
    """True if NTP says the clock is synced, False if not, None if unknown."""
    import subprocess
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    if time.time() < 1767225600:          # before 2026: certainly wrong
        return False
    return {"yes": True, "no": False}.get(out)
