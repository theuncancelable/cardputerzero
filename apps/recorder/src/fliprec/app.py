"""Recorder: the record screen (home), the recordings list, the player, settings."""

import logging
import os
import threading
import time

from flipkit.anim import now, since
from flipkit.gfx import (BLACK, DIM, DROP, GREEN, HI, KEY, MID, ORANGE, RED, W, WHITE, fit,
                         lerp, text_width)
from flipkit.ui import AH, App, Confirm, ListScreen

from . import audio, casefont, icons, store
from .textentry import TextEntry

log = logging.getLogger("fliprec")

GAINS = [0, 6, 12, 18, 24, 30]           # dB of digital boost
RATES = [(16000, "VOICE 16K"), (48000, "HI-FI 48K")]
FLOOR_DB = -60.0                         # bottom of the meters


def meter_level(peak):
    """0-1 on a dB scale: speech on this quiet mic still moves the bars."""
    return max(0.0, min(1.0, (audio.db(peak) - FLOOR_DB) / -FLOOR_DB))


# ---- drawing helpers -------------------------------------------------------------

def draw_meter(c, x, y, w, level, hold=0.0):
    """Segmented bar: orange, the top fifth (above -12 dBFS) red; a peak-hold tick."""
    seg, pitch = 2, 3
    n = (w + 1) // pitch
    lit = int(round(meter_level(level) * n))
    held = int(round(meter_level(hold) * n))
    for i in range(n):
        hot = i >= n * 0.8
        on = i < lit
        col = (RED if hot else ORANGE) if on else (lerp(RED, BLACK, 0.7) if hot else DROP)
        if i == held - 1 and held > lit:
            col = RED if hot else HI
        c.fill(x + i * pitch, y, seg, 5, col)


def draw_bars(c, x, y, w, h, levels, color, played=None, head=None):
    """Mirrored level bars (one per 2 px column), centred on the well's middle line."""
    mid = y + h // 2
    c.hline(x, mid, w, DROP)
    for i, lv in enumerate(levels[: w // 2]):
        half = int(round(meter_level(lv) * (h // 2 - 1)))
        if half <= 0:
            continue
        col = color if played is None or i < played else DIM
        c.vline(x + i * 2, mid - half, half * 2 + 1, col)
    if head is not None:
        c.vline(x + head, y + 1, h - 2, WHITE)


class Record(App):
    """The home screen is the recorder: one key starts, one stops."""

    TITLE = "RECORDER"
    HELP = (("OK / R", "RECORD / STOP"), ("P", "PAUSE / GO ON"),
            ("L / DOWN", "RECORDINGS"), ("+ / -", "VOLUME"))
    KEEP_BANNER = ("plus", "minus")

    def __init__(self, prefs=None, folder=None):
        super().__init__()
        self.prefs = prefs
        cfg = prefs.load() if prefs else {}
        self.gain_db = cfg.get("gain_db", 12) if cfg.get("gain_db", 12) in GAINS else 12
        self.rate = cfg.get("rate", 16000) if cfg.get("rate") in dict(RATES) else 16000
        self.folder = folder or store.FOLDER
        self.wake_event = threading.Event()
        self.rec = audio.Recorder(on_event=self.wake_event.set)
        self.player = audio.Player(on_end=self.wake_event.set)
        self.cache = {}
        self.last = None                 # the newest recording, shown when idle
        self._free = (0, -1e9)
        self._shown_error = None
        self.refresh()

    def text_mode(self):
        return bool(self.stack and getattr(self.stack[-1], "wants_text", False))

    def refresh(self):
        self.recs = store.listing(self.folder, self.cache)
        self.last = self.recs[0] if self.recs else None
        self._overview = None

    def save(self, key, value):
        if self.prefs:
            self.prefs.save(key, value)

    def free(self):
        if time.monotonic() - self._free[1] > 10:
            self._free = (store.free_bytes(self.folder), time.monotonic())
        return self._free[0]

    # ---- recording ----------------------------------------------------------------

    def start(self):
        self.player.stop()
        path = store.new_path(self.folder)
        try:
            self.rec.start(path, self.rate, self.gain_db)
        except (OSError, RuntimeError) as ex:
            self.alert("CAN'T RECORD: " + str(ex), RED, icons.WARN, "error")
            return
        self._shown_error = None

    def stop(self, quiet=False):
        r = self.rec.stop()
        if not r:
            return
        path, secs = r
        if secs < 0.3:                   # a stray double press: nothing worth keeping
            try:
                os.remove(path)
            except OSError:
                pass
            if not quiet:
                self.toast("TOO SHORT: NOT SAVED", MID)
        elif not quiet:
            self.toast("SAVED: %s  %s" % (os.path.splitext(os.path.basename(path))[0],
                                          store.clock(secs)), GREEN, icons.CHECK)
        self.refresh()

    def toggle_rec(self):
        if self.rec.active:
            self.stop()
        else:
            self.start()

    def toggle_pause(self):
        if self.rec.active:
            self.rec.pause(not self.rec.paused)

    def shutdown(self):
        self.stop(quiet=True)            # SIGTERM or quit: keep what was recorded
        self.player.stop()
        super().shutdown()

    # ---- flipkit hooks --------------------------------------------------------------

    def update(self, st):
        err = self.rec.error or self.player.error
        if err and err != self._shown_error:
            self._shown_error = err
            if self.rec.active:
                self.stop(quiet=True)
            self.alert("AUDIO ERROR: " + err, RED, icons.WARN, None)
            self.player.error = None

    def ambient(self, st, screen):
        if screen is None:
            return self.rec.active and not self.rec.paused      # meter + bars at 8 fps
        return False

    def busy(self):
        return False

    def home_softkeys(self, st):
        if self.rec.active:
            return [("STOP", None, "ok"),
                    ("", icons.PLAY if self.rec.paused else icons.PAUSE, "pause"),
                    None, None, None]
        return [("REC", None, "ok"), None, ("", icons.LIST, "list"), ("", icons.GEAR, "settings"),
                ("", icons.BACK, "back")]

    def home_key(self, k):
        if k in ("ok", "rec"):
            self.toggle_rec()
        elif k == "pause":
            self.toggle_pause()
        elif k in ("plus", "minus"):
            self.volume(k)
        elif self.rec.active:
            if k == "back":
                self.toast("RECORDING: STOP IT FIRST", RED)
            else:
                self.overlay.show("FN+H FOR HELP", 2)
        elif k in ("list", "down"):
            self.push(Recordings())
        elif k == "settings":
            self.push(Settings())
        else:
            super().home_key(k)

    def volume(self, k):
        v = audio.change_volume(5 if k == "plus" else -5)
        self.overlay.show("VOLUME %d%%" % round((v or 0) * 100) if v is not None else "NO VOLUME",
                          1.5, ORANGE, icons.SOUND)

    def draw_home(self, c, st):
        r = self.rec
        recording = r.active
        secs = r.seconds if recording else 0.0
        col = RED if recording and not r.paused else (ORANGE if recording else MID)
        c.text(W // 2, 3, store.clock(secs), col if recording else ORANGE, scale=3, align="center")

        # Status under the timer: a blinking dot while recording.
        if recording and r.paused:
            label, dot = "PAUSED", int(now()) % 2 == 0
        elif recording:
            label, dot = "RECORDING", int(now() * 2) % 2 == 0
        else:
            label, dot = "READY", False
        lw = text_width(label)
        lx = W // 2 - (lw + 8) // 2
        if recording:
            c.bitmap(lx, 28, icons.REC, RED if dot else DIM)
        else:
            c.bitmap(lx, 27, icons.MIC, MID)
        c.text(lx + 8, 27, label, col)

        # The well: live bars while recording, the newest recording when idle.
        x, y, w, h = 4, 37, W - 8, 22
        c.sunken(x, y, w, h)
        inner = w - 4
        if recording:
            cols = inner // 2
            lv = r.levels[:]
            # One bar per 1/8 s (the louder of two chunks), newest at the right.
            pairs = [max(lv[i:i + 2]) for i in range(len(lv) % 2, len(lv), 2)][-cols:]
            draw_bars(c, x + 2 + (cols - len(pairs)) * 2, y, inner, h, pairs,
                      DIM if r.paused else ORANGE)
            hold, held_at = r.peak_hold
            draw_meter(c, x, 62, W - 8 - 26, lv[-1] if lv else 0.0, hold)
            if time.monotonic() - r.clipped_at < 2:
                c.text(W - 4, 61, "CLIP", RED, align="right")
            else:
                c.text(W - 4, 61, "%+d" % self.gain_db, DIM, align="right")
        elif self.last:
            if self._overview is None or self._overview[0] != self.last.key:
                lv = audio.overview(self.last.info, inner // 2) if self.last.info else []
                self._overview = (self.last.key, list(lv))
            draw_bars(c, x + 2, y, inner, h, self._overview[1], DROP)
            label = "LAST: " + fit(self.last.name, inner - 64)
            dur = store.clock(self.last.seconds)
            for tx, t, al in ((x + 4, label, "left"), (x + w - 4, dur, "right")):
                tw = text_width(t.upper())
                bx = tx if al == "left" else tx - tw
                c.fill(bx - 2, y + 7, tw + 4, 10, BLACK)
                c.text(tx, y + 9, t, MID, align=al)
            self._info_line(c)
        else:
            c.text(W // 2, y + 9, "OK TO START RECORDING", DIM, align="center")
            self._info_line(c)

    def _info_line(self, c):
        free = self.free()
        bps = self.rate * 2
        left = free / bps / 3600 if bps else 0
        room = "99+ H" if left > 99 else ("%d H" % left) if left >= 1 else ("%d MIN" % (left * 60))
        n = len(self.recs)
        c.text(4, 62, "%d REC%s" % (n, "" if n == 1 else "S"), DIM)
        c.text(W - 4, 62, "%s  %s LEFT" % (dict(RATES)[self.rate].split()[1], room), DIM,
               align="right")


# ---- the list -----------------------------------------------------------------------

class Recordings(ListScreen):
    TITLE = "RECORDINGS"
    HELP = (("UP / DOWN", "PICK ONE"), ("OK", "PLAY"), ("RIGHT", "RENAME / DELETE"),
            ("DEL", "DELETE"), ("R", "NEW RECORDING"))
    def on_enter(self, app):
        app.refresh()

    def items(self, app, st):
        out = []
        for r in app.recs:
            value = "%s %s" % (store.short_date(r.when), "?" if r.error else store.clock(r.seconds))
            out.append((icons.WAVE if not r.error else icons.WARN, r.name, value,
                        lambda a, r=r: a.push(Player(r))))
        return out

    def current(self, app):
        return app.recs[self.sel] if app.recs and self.sel < len(app.recs) else None

    def softkeys(self, app, st):
        if not app.recs:
            return [("", icons.BACK, "back"), None, ("REC", None, "rec"), None, None]
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("", icons.PLAY, "ok"),
                ("", icons.ARROW_DOWN, "down"), ("", icons.MORE, "more")]

    def key(self, app, k):
        r = self.current(app)
        if k == "rec" or (k == "ok" and not r):
            app.pop()
            app.start()
        elif k in ("more", "right") and r:
            app.push(Actions(r))
        elif k == "del" and r:
            ask_delete(app, r)
        else:
            super().key(app, k)

    def draw(self, app, c, st):
        if not app.recs:
            c.bitmap(W // 2 - 2, 18, icons.MIC, DIM)
            c.text(W // 2, 32, "NO RECORDINGS YET", MID, align="center")
            c.text(W // 2, 44, "THEY GO IN ~/RECORDINGS", DIM, align="center")
            return
        super().draw(app, c, st)


class Actions(ListScreen):
    def __init__(self, rec):
        super().__init__()
        self.rec = rec

    def items(self, app, st):
        r = self.rec
        return [
            (icons.PLAY, "PLAY", store.clock(r.seconds), lambda a: (a.pop(), a.push(Player(r)))),
            (icons.PEN, "RENAME", "", lambda a: ask_rename(a, r)),
            (icons.TRASH, "DELETE", "", lambda a: ask_delete(a, r)),
            (icons.INFO, store.long_date(r.when, year=False), store.size(r.size), None),
        ]


def ask_rename(app, r):
    def done(a, text):
        old = r.path
        try:
            store.rename(r, text)
        except OSError as ex:
            a.alert("CAN'T RENAME: " + str(ex.strerror or ex), RED, icons.WARN)
            return
        a.cache.pop(old, None)
        a.refresh()
        a.pop_to_list()
        a.toast("RENAMED: " + text.strip(), GREEN, icons.CHECK)
    app.push(TextEntry("RENAME", r.name, done, validate=lambda t: store.check_name(r, t)))


def ask_delete(app, r):
    def yes(a):
        a.player.stop()
        try:
            store.trash(r.path)
        except OSError as ex:
            a.alert("CAN'T DELETE: " + str(ex.strerror or ex), RED, icons.WARN)
            return
        a.cache.pop(r.path, None)
        a.refresh()
        a.push(Recordings())         # Confirm pops everything: come back to the list
        a.trans = None
        a.toast("DELETED: " + r.name, GREEN, icons.CHECK)
    app.push(Confirm("DELETE %s?" % fit(r.name, 100), "GOES TO THE TRASH", yes))


def _pop_to_list(self):
    while self.stack and not isinstance(self.stack[-1], Recordings):
        self.pop()
    self.trans = None


Record.pop_to_list = _pop_to_list


# ---- the player ----------------------------------------------------------------------

class Player:
    modal = False
    TITLE = "PLAYER"
    HELP = (("OK", "PLAY / PAUSE"), ("LEFT / RIGHT", "BACK / ON 5 S"), ("UP", "TO THE START"),
            ("+ / -", "VOLUME"))
    SEEK = 5.0

    def __init__(self, rec):
        self.rec = rec
        self._ov = None

    @property
    def keep_awake(self):
        return self._app.player.playing if hasattr(self, "_app") else False

    def on_enter(self, app):
        self._app = app
        if self.rec.info:
            app.player.load(self.rec.info)
            app.player.play(0.0)

    def on_exit(self, app):
        app.player.stop()

    def busy(self):
        return False

    def ambient(self):
        return self._app.player.playing

    def softkeys(self, app, st):
        p = app.player
        return [("", icons.BACK, "back"), ("", icons.REW, "left"),
                ("", icons.PAUSE if p.playing else icons.PLAY, "ok"),
                ("", icons.FWD, "right"), ("", icons.MORE, "more")]

    def key(self, app, k):
        p = app.player
        if k == "back":
            app.pop()
        elif not self.rec.info:
            return
        elif k == "ok":
            p.toggle()
        elif k == "left":
            p.seek(-self.SEEK)
        elif k == "right":
            p.seek(self.SEEK)
        elif k == "up":
            p.seek(-p.position)
        elif k in ("plus", "minus"):
            app.volume(k)
        elif k == "more":
            p.pause()
            app.push(Actions(self.rec))

    def draw(self, app, c, st):
        r, p = self.rec, app.player
        name = r.name
        tw = casefont.width(name)
        casefont.text(c, max(4, W // 2 - tw // 2), 3, name if tw <= W - 8 else name[:28], WHITE)
        c.text(W // 2, 14, "%s  %s" % (store.long_date(r.when), store.size(r.size)), MID,
               align="center")
        x, y, w, h = 4, 24, W - 8, 25
        c.sunken(x, y, w, h)
        inner = w - 4
        if not r.info:
            c.text(W // 2, y + 9, fit(r.error or "CAN'T READ IT", inner), RED, align="center")
            return
        if self._ov is None:
            self._ov = list(audio.overview(r.info, inner // 2))
        total = r.info.seconds or 1
        pos = p.position
        head = int(round(pos / total * (inner - 1)))
        draw_bars(c, x + 2, y, inner, h, self._ov, ORANGE, played=(head + 1) // 2,
                  head=head if (p.playing or pos > 0) else None)
        c.text(x, 52, store.clock(pos), ORANGE if p.playing else MID)
        c.text(x + w, 52, store.clock(r.info.seconds), MID, align="right")
        c.label(W // 2, 52, icons.PLAY if p.playing else icons.PAUSE,
                "PLAYING" if p.playing else ("PAUSED" if pos > 0 else "READY"),
                ORANGE if p.playing else MID, align="center")
        draw_meter(c, x, 62, w - 1, p.level())


# ---- settings -----------------------------------------------------------------------

class Settings(ListScreen):
    def items(self, app, st):
        def gain(a):
            a.gain_db = GAINS[(GAINS.index(a.gain_db) + 1) % len(GAINS)]
            a.save("gain_db", a.gain_db)

        def rate(a):
            rates = [r for r, _ in RATES]
            a.rate = rates[(rates.index(a.rate) + 1) % len(rates)]
            a.save("rate", a.rate)

        mb_min = app.rate * 2 * 60 / 1e6
        return [
            (icons.MIC, "MIC BOOST", "%+d DB" % app.gain_db, gain),
            (icons.WAVE, "QUALITY", dict(RATES)[app.rate], rate),
            (icons.INFO, "SIZE", "%.1f MB/MIN" % mb_min, None),
            (icons.SOUND, "VOLUME", "+ / - KEYS", None),
        ]
