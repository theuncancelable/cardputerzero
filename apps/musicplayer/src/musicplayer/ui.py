"""Tunes' screens, on flipkit (the shared pixel UI: A1 Panel's look).

flipkit provides the canvas, the screen stack with wipes, the soft-key bar,
the centred banner, list keys, sleep/dim and frame pacing. This module adds
what's Tunes': Now Playing as the home screen, the library, file browser,
queue, menu, YouTube search, and the glue to the player daemon (whose state
every screen reads through App.state()).

Redraws are rare: once a second while music plays (the clock and the
progress bar, a narrow band of rows), 30 fps only while something animates.
"""

import os
import re
import time

from flipkit import ui as kit
from flipkit.anim import now, since
from flipkit.gfx import (BLACK, DROP, HI, KEY, MID, ORANGE, RED, SH, W, WHITE, fit, text_width)
from flipkit.ui import AH, Confirm, ListScreen, draw_spinner

from . import common, icons, library

OFF_AFTER = 45            # s without keys before the screen goes off (music keeps playing)
TOAST = 2.0               # s a short message stays up
VOLUME_BANNER = 1.2


def fmt_time(s):
    if s is None:
        return "-:--"
    s = int(max(0, s))
    h, m, sec = s // 3600, s // 60 % 60, s % 60
    return "%d:%02d:%02d" % (h, m, sec) if h else "%d:%02d" % (m, sec)


def wrap_title(s, max_w, max_lines=2):
    """A title on up to max_lines lines; "~~~~" at the end if it doesn't all fit."""
    words, lines, cur = s.upper().split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if text_width(t) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
        if len(lines) == max_lines:
            break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if lines:
        rest = " ".join(words)
        if text_width(" ".join(lines)) < text_width(rest) - 1 and len(lines) == max_lines:
            lines[-1] = fit(lines[-1] + " ~~~~", max_w)
        lines = [fit(ln, max_w) for ln in lines]
    return lines


_NOISE = re.compile(
    r"\s*[\(\[](?:[^\)\]]*\b(?:official|video|audio|lyrics?|visuali[sz]er|remaster(?:ed)?|"
    r"hd|hq|4k|mv|m/v|clip|live performance)\b[^\)\]]*)[\)\]]", re.I)


def clean_title(t):
    """YouTube-style titles without "(Official Video)", "[4K Remaster]" and the like."""
    out = _NOISE.sub("", t or "").strip(" -|")
    return out or (t or "")


def position(nowinfo):
    """Where the track is now, extrapolated from the daemon's last sample."""
    if not nowinfo:
        return 0.0
    p = nowinfo.get("pos") or 0.0
    if nowinfo.get("playing"):
        p += time.time() - (nowinfo.get("at") or time.time())
    d = nowinfo.get("dur")
    return min(p, d) if d else p


LIB_VERSION = [0]      # bumped by every change to files or playlists: lists rescan


def changed():
    LIB_VERSION[0] += 1


_fav = {"mtime": None, "set": set()}


def favourites():
    """The favourite paths, re-read only when the playlist file changes."""
    try:
        m = os.path.getmtime(library._path(library.FAVOURITES))
    except OSError:
        m = None
    if m != _fav["mtime"]:
        _fav["mtime"], _fav["set"] = m, set(library.load(library.FAVOURITES))
    return _fav["set"]


def draw_message(c, title, lines=(), color=ORANGE, icon=None, spinner=False):
    """A centred message: an icon (or spinner), a title, a few lines."""
    block = 9 + len(lines) * 10 + (16 if (icon or spinner) else 0)
    top = max(0, (AH() - block) // 2)
    if spinner:
        draw_spinner(c, W // 2, top + 6)
        top += 16
    elif icon:
        c.bitmap(W // 2 - len(icon[0]), top, icon, color, scale=2)
        top += 16
    c.text(W // 2, top, title, color, align="center")
    for i, ln in enumerate(lines):
        c.text(W // 2, top + 11 + i * 10, fit(ln, W - 4), WHITE if i == 0 else MID, align="center")


# ---- the app ------------------------------------------------------------------

class App(kit.App):
    """Now Playing is the home screen; everything else is pushed on top."""

    TITLE = "TUNES"
    # Fn+H on Now Playing (the kit adds 4-8, ESC and Fn+H).
    HELP = (("OK P", "PLAY / PAUSE"),
            ("Z C", "VOLUME DOWN / UP"),
            ("F X", "SEEK +10 / -10 S"),
            ("N B", "NEXT / PREVIOUS"),
            ("S R", "SHUFFLE / REPEAT"),
            ("L Q M", "LIBRARY, QUEUE, MENU"),
            ("O", "SCREEN OFF"))
    HOME_KEYS = {"ok": "play", "left": "vol-", "right": "vol+", "up": "seek+", "down": "seek-"}
    ACTIONS = {"play", "next", "prev", "vol+", "vol-", "plus", "minus", "mute", "shuffle",
               "repeat", "queue", "library", "menu", "screenoff", "home"}
    KEEP_BANNER = ("vol+", "vol-", "plus", "minus")   # their banner shows the level

    def __init__(self, client):
        super().__init__()
        self.client = client
        self.settings["sleep"] = OFF_AFTER
        # Banners sit between the top line and the progress bar on Now Playing,
        # covering whole text lines.
        self.overlay.band = lambda: (11, 52)
        self.screen_off = False              # turned off by hand (O)
        self._vol_guess, self._vol_t = 0.0, -1e9
        self._last_err = ""
        self.reentered = False               # set by the client thread after a reconnect

    # -- daemon --

    def state(self):
        return self.client.state or {}

    def send(self, **kw):
        self.client.send(**kw)

    def say(self, text, seconds=TOAST, color=ORANGE, icon=None):
        self.overlay.show(text, seconds, color, icon)

    def update(self, st):
        err = st.get("error") or ""
        if err and err != self._last_err:
            self.say(err, 3, RED, icons.WARN)
        self._last_err = err
        if self.reentered:                   # the daemon came back: screens ask again
            self.reentered = False
            if self.stack and hasattr(self.stack[-1], "on_enter"):
                self.stack[-1].on_enter(self)

    # -- sleep: the kit's dimming, plus O for screen off now --

    def backlight_level(self):
        return 0.0 if self.screen_off else super().backlight_level()

    def wake(self):
        self.screen_off = False
        super().wake()

    # -- home: Now Playing --

    def draw_home(self, c, st):
        if not self.client.ok:
            draw_message(c, "STARTING PLAYER", spinner=True)
            return
        NowPlaying.draw(c, st)

    def home_softkeys(self, st):
        playing = (st.get("now") or {}).get("playing")
        return [("LIB", None, "library"), ("", icons.PREV, "prev"),
                ("", icons.PAUSE if playing else icons.PLAY, "play"),
                ("", icons.NEXT, "next"), ("MENU", None, "menu")]

    def home_key(self, k):
        if k == "back":
            if now() - self._esc_at < 2:
                self.quit = True             # music keeps playing
            else:
                self._esc_at = now()
                self.say("ESC AGAIN TO EXIT: MUSIC KEEPS PLAYING")
        elif k in self.HOME_KEYS or k in self.ACTIONS:
            self.do(self.HOME_KEYS.get(k, k))
        else:
            super().home_key(k)              # a key Tunes doesn't use: "FN+H FOR HELP"

    def ambient(self, st, screen):
        return not self.client.ok and screen is None     # the start-up spinner

    # -- actions that mean the same everywhere --

    def do(self, action):
        st = self.state()
        now_ = st.get("now") or {}
        if action == "play":
            if not st.get("source") and not now_.get("title"):
                self.push(Library())
            else:
                self.send(cmd="toggle")
        elif action == "next":
            self.send(cmd="next")
        elif action == "prev":
            self.send(cmd="prev")
        elif action == "seek+":
            self.send(cmd="seek", by=10)
        elif action == "seek-":
            self.send(cmd="seek", by=-10)
        elif action in ("vol+", "vol-", "plus", "minus"):
            d = 0.05 if action in ("vol+", "plus") else -0.05
            self.send(cmd="vol", by=d)
            # Say the new level now; the daemon's own figure follows a moment later.
            base = self._vol_guess if since(self._vol_t) < 1.5 else (st.get("volume") or 0.0)
            self._vol_guess = min(1.0, max(0.0, round((base + d) * 20) / 20))
            self._vol_t = now()
            self.say("VOLUME %d%%" % round(self._vol_guess * 100), VOLUME_BANNER,
                     icon=icons.SOUND if self._vol_guess > 0 else icons.MUTE)
        elif action == "mute":
            self.send(cmd="mute")
        elif action == "shuffle":
            self.send(cmd="shuffle")
            self.say("SHUFFLE " + ("OFF" if now_.get("shuffle") else "ON"), icon=icons.SHUFFLE)
        elif action == "repeat":
            nxt = {"off": "ALL", "all": "ONE", "one": "OFF"}.get(now_.get("repeat") or "off")
            self.send(cmd="repeat")
            self.say("REPEAT " + nxt, icon=icons.REPEAT)
        elif action == "queue":
            self.push(Queue())
        elif action == "library":
            self.push(Library())
        elif action == "menu":
            self.push(Menu())
        elif action == "screenoff":
            self.screen_off = True
        elif action == "home":
            self.pop_all()


# ---- Now Playing -----------------------------------------------------------------

class NowPlaying:
    @staticmethod
    def draw(c, st):
        info = st.get("now") or {}
        src = st.get("source")
        # Top line: source on the left, shuffle / repeat / volume on the right.
        if src == "local":
            n, i = info.get("count") or 0, (info.get("index") or 0) + 1
            w = c.label(0, 0, icons.NOTE, "FILES" + ("  %d/%d" % (i, n) if n else ""), ORANGE)
            if info.get("path") and info["path"] in favourites():
                c.bitmap(w + 5, 0, icons.HEART, RED)
        x = W
        vol = st.get("volume")
        if vol is not None:
            vt = "MUTE" if st.get("muted") else "%d%%" % round(vol * 100)
            x -= c.label(x, 0, icons.MUTE if st.get("muted") else icons.SOUND, vt,
                         RED if st.get("muted") or vol < 0.01 else MID, align="right") + 6
        rep = info.get("repeat") or "off"
        if rep == "one":
            x -= c.text(x, 0, "1", ORANGE, align="right") + 1
        c.bitmap(x - 7, 0, icons.REPEAT, ORANGE if rep != "off" else DROP)
        x -= 13
        c.bitmap(x - 7, 0, icons.SHUFFLE, ORANGE if info.get("shuffle") else DROP)
        c.hline(0, 10, W, DROP)

        title = clean_title(info.get("title") or "")
        if not title:
            draw_message(c, "NOTHING PLAYING", ["LIB (KEY 4): PICK MUSIC",
                                                "FILES GO IN ~/MUSIC"], icon=icons.NOTE)
            return
        y = 15
        for ln in wrap_title(title, W, 2):
            c.text(0, y, ln, WHITE)
            y += 10
        if info.get("artist"):
            c.text(0, y + 1, fit(info["artist"], W), ORANGE)
            y += 10
        if info.get("album"):
            c.text(0, y + 1, fit(info["album"], W), MID)

        # Progress: a well cut into the surface, filled from the left.
        pos, dur = position(info), info.get("dur")
        by = 53
        c.sunken(0, by, W, 6)
        if dur:
            fw = int((W - 2) * min(1.0, pos / dur))
            if fw > 0:
                c.fill(1, by + 1, fw, 4, ORANGE)
                c.hline(1, by + 1, fw, HI)
                c.hline(1, by + 4, fw, SH)
        ty = by + 9
        c.text(0, ty, fmt_time(pos), WHITE)
        c.text(W, ty, fmt_time(dur) if dur else "", MID, align="right")
        icon = icons.PAUSE if info.get("playing") else icons.PLAY
        if info.get("loading"):
            c.text(W // 2, ty, "LOADING", MID, align="center")
        elif not info.get("playing") and not info.get("loaded") and src == "local":
            c.text(W // 2, ty, "RESUME", MID, align="center")
        else:
            c.bitmap(W // 2 - 2, ty, icon, ORANGE if info.get("playing") else MID)


# ---- lists ------------------------------------------------------------------------

class List(ListScreen):
    """The kit's list keys, plus: a message when empty, ←/→ jump a page, a fifth
    soft key per screen, and keys a list doesn't use mean what they mean
    on Now Playing (play, next, volume...)."""

    empty = ("NOTHING HERE", [])
    keep_awake = False
    HELP = (("F X", "UP / DOWN"),
            ("Z C", "PAGE UP / DOWN"),
            ("OK", "CHOOSE"),
            ("P N B", "PLAY, NEXT, PREVIOUS"))

    def softkeys(self, app, st):
        return super().softkeys(app, st)[:4] + [self.extra_key(app)]

    def extra_key(self, app):
        return None

    def key(self, app, k):
        if k in ("up", "down", "ok", "back"):
            if k in ("up", "down"):
                self.moved(app)
            super().key(app, k)
        elif k in ("left", "right"):
            n = len(self.items(app, app.state()))
            if n:
                self.sel = (self.sel + (4 if k == "right" else -4)) % n
                self.moved(app)
        else:
            app.do(k)

    def moved(self, app):
        """The selection was moved by hand."""

    def draw(self, app, c, st):
        if not self.items(app, st):
            self._mq_on = False
            t, lines = self.empty
            draw_message(c, t, lines, icon=icons.FOLDER)
            return
        super().draw(app, c, st)


class Library(List):
    def items(self, app, st):
        n = (st.get("local") or {}).get("count") or 0
        yt = st.get("yt") or {}
        busy = [j for j in yt.get("jobs") or [] if j.get("status") in ("downloading", "queued")]
        ytv = ("%d%%" % (busy[0].get("pct") or 0)) if busy else ""
        nf = len(favourites())
        return [
            (icons.FOLDER, "MUSIC FILES", "", lambda a: a.push(Browser(common.MUSIC_DIR))),
            (icons.HEART, "FAVOURITES", str(nf) if nf else "",
             lambda a: a.push(PlaylistView(library.FAVOURITES))),
            (icons.LIST, "PLAYLISTS", "", lambda a: a.push(Playlists())),
            (icons.YT, "YOUTUBE", ytv, lambda a: a.push(YouTubeScreen())),
            (icons.PLAY, "QUEUE", str(n) if n else "", lambda a: a.do("queue")),
        ]


def _mounts():
    out = []
    for base in ("/media/" + os.environ.get("USER", "dog"), "/media", "/mnt"):
        try:
            for e in sorted(os.scandir(base), key=lambda e: e.name):
                if e.is_dir() and os.path.ismount(e.path):
                    out.append(e.path)
        except OSError:
            pass
    return out


def _natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


class Browser(List):
    empty = ("NO MUSIC HERE", ["COPY FILES TO ~/MUSIC", "(SCP OR ZERODESK FILES)"])
    HELP = (("OK", "PLAY FROM THIS SONG"),
            ("8 MORE", "FILE ACTIONS"),) + List.HELP[:2]

    def __init__(self, path):
        super().__init__()
        self.path = path
        self._dirs, self._files = [], []
        self._entries = None

    def on_enter(self, app):
        self.scan()

    def scan(self):
        self._ver = LIB_VERSION[0]
        self.app_seen = True
        dirs, files = [], []
        try:
            if self.path == common.MUSIC_DIR:
                os.makedirs(self.path, exist_ok=True)
            for e in os.scandir(self.path):
                if e.name.startswith("."):
                    continue
                if e.is_dir():
                    dirs.append(e.path)
                elif common.is_audio(e.name):
                    files.append(e.path)
        except OSError:
            pass
        dirs.sort(key=lambda p: _natural(os.path.basename(p)))
        files.sort(key=lambda p: _natural(os.path.basename(p)))
        if self.path == common.MUSIC_DIR:
            dirs = [d for d in dirs if os.path.realpath(d) != os.path.realpath(library.PLAYLIST_DIR)]
            dirs += [m for m in _mounts() if m not in dirs]
        self._dirs, self._files = dirs, files

    def items(self, app, st):
        if getattr(self, "_ver", None) != LIB_VERSION[0] and self.app_seen:
            self.scan()                      # something was renamed, moved or deleted
        fav = favourites()
        key = (id(self._files), len(fav), LIB_VERSION[0])
        if self._entries is None or getattr(self, "_for", None) != key:
            out = []
            for d in self._dirs:
                out.append((icons.FOLDER, os.path.basename(d), "",
                            lambda a, d=d: a.push(Browser(d))))
            for i, f in enumerate(self._files):
                name = os.path.splitext(os.path.basename(f))[0]
                out.append((icons.HEART if f in fav else icons.NOTE, name, "",
                            lambda a, i=i: self.play(a, i)))
            self._entries, self._for = out, key
        return self._entries

    app_seen = False

    def selected_path(self):
        """The folder or file under the selection (None if the list is empty)."""
        paths = self._dirs + self._files
        return paths[self.sel] if 0 <= self.sel < len(paths) else None

    def more(self, app):
        app.push(Actions.for_path(self.selected_path(), self.path))

    def play(self, app, i):
        app.send(cmd="play_files", files=self._files, start=i)
        app.pop_all()

    def play_all(self, app):
        files = []
        for root, ds, fs in os.walk(self.path):
            ds[:] = sorted((d for d in ds if not d.startswith(".")), key=_natural)
            files += [os.path.join(root, f) for f in sorted(fs, key=_natural) if common.is_audio(f)]
            if len(files) > 5000:
                break
        if not files:
            app.say("NO MUSIC IN THIS FOLDER", color=RED)
            return
        app.send(cmd="play_files", files=files, start=0)
        app.say("PLAYING %d TRACKS" % len(files), icon=icons.NOTE)
        app.pop_all()

    def extra_key(self, app):
        return ("MORE", None, self.more)


class Queue(List):
    empty = ("QUEUE IS EMPTY", ["LIB: PICK MUSIC"])
    HELP = (("OK", "PLAY THIS ONE"),
            ("8", "SHUFFLE ON / OFF"),) + List.HELP[:2]

    def __init__(self):
        super().__init__()
        self._index = None
        self._follow = True          # keep the playing track selected until moved by hand

    def on_enter(self, app):
        app.client.queue = None
        app.send(cmd="queue")
        self._index = None

    def items(self, app, st):
        q = app.client.queue
        if not q:
            return []
        local = st.get("local") or {}
        if self._index != local.get("index"):           # the track moved on: ask again
            if self._index is not None:
                app.send(cmd="queue")
            self._index = local.get("index")
            if self.sel == 0 or self._follow:
                self.sel = local.get("index") or 0
        cur = local.get("index")
        out = []
        for pos, it in enumerate(q["items"]):
            out.append((icons.PLAY if pos == cur else None, it["title"], "",
                        lambda a, i=it["i"]: a.send(cmd="jump", i=i)))
        return out

    def moved(self, app):
        self._follow = False

    def extra_key(self, app):
        on = (app.state().get("now") or {}).get("shuffle")
        return ("SHUF" if not on else "", icons.SHUFFLE if on else None, "shuffle")


class Menu(List):
    HELP = (("OK", "TOGGLE / MUTE / CHOOSE"),
            ("Z C", "VOLUME (ON ITS ROW)"),
            ("F X", "UP / DOWN"))

    def items(self, app, st):
        info = st.get("now") or {}
        vol = st.get("volume")
        return [
            (icons.SHUFFLE, "SHUFFLE", "ON" if info.get("shuffle") else "OFF",
             lambda a: a.send(cmd="shuffle")),
            (icons.REPEAT, "REPEAT", (info.get("repeat") or "off").upper(),
             lambda a: a.send(cmd="repeat")),
            (icons.SOUND, "VOLUME  < >", "MUTE" if st.get("muted") else
             ("%d%%" % round(vol * 100) if vol is not None else "-"), lambda a: a.send(cmd="mute")),
            (icons.HEART, "UNFAVOURITE" if info.get("path") in favourites() else "FAVOURITE",
             "", lambda a: toggle_fav(a, info.get("path"))),
            (icons.PLUS, "ADD TO PLAYLIST", "",
             lambda a: a.push(PlaylistPicker([info["path"]])) if info.get("path") else None),
            (icons.MOON, "SCREEN OFF", "O", lambda a: (a.pop_all(), a.do("screenoff"))),
            (icons.PAUSE, "PAUSE", "", lambda a: (a.send(cmd="stop_all"), a.pop_all())),
        ]

    def key(self, app, k):
        if self.sel == 2 and k in ("left", "right"):     # on VOLUME, ← → change it
            app.do("vol-" if k == "left" else "vol+")
            return
        super().key(app, k)


class SearchBox:
    """Type a search; Enter hands it to submit(app, text). The number keys type
    digits here, so the soft-key bar shows a hint instead."""

    modal = False
    raw_keys = True
    keep_awake = True
    HELP = (("TYPE", "WHAT TO SEARCH FOR"),
            ("ENTER", "SEARCH"),
            ("DEL", "DELETE A LETTER"))

    def __init__(self, title, submit, icon=None, text=""):
        self.text = text
        self.t0 = now()
        self.heading = title
        self.submit = submit
        self.icon = icon or icons.SEARCH

    def softkeys(self, app, st):
        return [None] * 5

    ENTER = "SEARCH"

    def bar_text(self, app, st):
        return "ENTER: %s   ESC: CANCEL" % self.ENTER

    def busy(self):
        return False

    def ambient(self):
        return True                  # the blinking caret

    def key(self, app, k):
        t = getattr(k, "term", None)
        if k == "back" and t == "\x1b":
            app.pop()
        elif t == "\x7f":
            self.text = self.text[:-1]
        elif t == "\r":
            q = self.text.strip()
            app.pop()
            if q:
                self.submit(app, q)
        elif t and len(t) == 1 and t.isprintable():
            if len(self.text) < 60:
                self.text += t

    def draw(self, app, c, st):
        below = app.stack[-2] if len(app.stack) > 1 else None
        y = 18
        if below is not None:
            below.draw(app, c, st)
        c.fill(4, y - 2, W - 8, 34, BLACK)
        c.raised(4, y - 2, W - 10, 32, KEY, ORANGE, SH, d=2)
        c.label(9, y + 2, self.icon, self.heading, ORANGE)
        c.sunken(9, y + 12, W - 20, 12)
        shown = self.text.upper()
        while shown and text_width(shown) > W - 30:
            shown = shown[1:]
        tx = 12
        c.text(tx, y + 15, shown, WHITE)
        if int((now() - self.t0) * 2) % 2 == 0:
            cx = tx + text_width(shown) + (1 if shown else 0)
            c.fill(cx, y + 14, 1, 9, HI)


# ---- YouTube ------------------------------------------------------------------------

def fmt_dur(sec):
    return fmt_time(sec) if sec else ""


class YouTubeScreen(List):
    """Search YouTube, pick a result: its audio downloads to ~/Music/YouTube
    (in the background) and plays when it's in. Saved ones play at once."""

    empty = ("YOUTUBE", [])
    HELP = (("8 FIND", "SEARCH YOUTUBE"),
            ("OK", "DOWNLOAD + PLAY"),
            ("F X", "UP / DOWN"))

    def __init__(self):
        super().__init__()
        self.app = None

    def on_enter(self, app):
        self.app = app
        if app.client.yt_results is None:
            app.send(cmd="yt_results")

    def open_search(self, app):
        def go(a, q):
            a.client.yt_results = None
            a.send(cmd="yt_search", q=q)
            self.sel = 0
        app.push(SearchBox("SEARCH YOUTUBE", go, icons.YT))

    def items(self, app, st):
        from .youtube import find_downloaded
        yt = st.get("yt") or {}
        jobs = {j["id"]: j for j in yt.get("jobs") or []}
        r = app.client.yt_results or {}
        q = yt.get("query") if yt.get("searching") else r.get("query")
        out = [(icons.SEARCH, ("SEARCH: " + q) if q else "SEARCH YOUTUBE",
                "." * (1 + int(now() * 3) % 3) if yt.get("searching") else "", self.open_search)]
        if r.get("error") and not yt.get("searching"):
            out.append((icons.WARN, r["error"], "", None))
        for it in r.get("items") or []:
            j = jobs.get(it["id"])
            status = j.get("status") if j else None
            if status == "downloading":
                val, icon = "%d%%" % (j.get("pct") or 0), icons.ARROW_DOWN
            elif status == "queued":
                val, icon = "WAIT", icons.ARROW_DOWN
            elif status == "error":
                val, icon = "FAILED", icons.WARN
            elif status == "done" or find_downloaded(it["id"]):
                val, icon = "SAVED", icons.NOTE
            elif it.get("live"):
                val, icon = "LIVE", None
            else:
                val, icon = fmt_dur(it.get("duration")), None
            out.append((icon, clean_title(it["title"]), val, lambda a, it=it: self.pick(a, it)))
        return out

    def pick(self, app, it):
        from .youtube import find_downloaded
        if it.get("live"):
            app.say("LIVE STREAMS CAN'T BE SAVED", color=RED, icon=icons.WARN)
            return
        app.send(cmd="yt_download", item=it, play=True)
        if find_downloaded(it["id"]):
            app.pop_all()
        else:
            app.say("DOWNLOADING, PLAYS WHEN READY", 3, icon=icons.ARROW_DOWN)

    def extra_key(self, app):
        return ("FIND", None, self.open_search)

    def ambient(self):
        """Live while searching or downloading (dots, percentages)."""
        st = self.app.state() if self.app else {}
        yt = st.get("yt") or {}
        if yt.get("searching") or any(j.get("status") == "downloading" for j in yt.get("jobs") or []):
            return True
        return super().ambient()

    def draw(self, app, c, st):
        super().draw(app, c, st)
        yt = st.get("yt") or {}
        if yt.get("searching") and not (app.client.yt_results or {}).get("items"):
            draw_spinner(c, W // 2, 40)


# ---- library management ------------------------------------------------------------

def toggle_fav(app, path):
    if not path:
        return
    on = library.toggle_favourite(path)
    changed()
    app.say("FAVOURITE" if on else "NOT A FAVOURITE", icon=icons.HEART, color=RED if on else ORANGE)


def ask_text(app, title, initial, done, icon=None):
    """A text box with Enter = OK, for names."""
    box = SearchBox(title, done, icon or icons.PENCIL, text=initial)
    box.ENTER = "OK"
    box.HELP = (("TYPE", "THE NAME"), ("ENTER", "OK"), ("DEL", "DELETE A LETTER"))
    app.push(box)


def attempt(app, fn, ok_text=None):
    """Run a library change; say what went wrong in a red banner if it failed."""
    try:
        r = fn()
    except (ValueError, OSError) as ex:
        msg = str(ex) if isinstance(ex, ValueError) else (ex.strerror or str(ex))
        app.say("CAN'T: " + msg.upper(), 3, RED, icons.WARN)
        return None
    changed()
    if ok_text:
        app.say(ok_text, icon=icons.CHECK if hasattr(icons, "CHECK") else None)
    return r


def short(path):
    """A folder as the user knows it: MUSIC, MUSIC/YOUTUBE..."""
    rel = os.path.relpath(path, common.MUSIC_DIR)
    return "MUSIC" if rel == "." else ("MUSIC/" + rel if not rel.startswith("..") else path)


class Ask(Confirm):
    """NO / YES that returns to the list it came from, not to Now Playing."""
    CLOSE_ALL = False


class Actions(List):
    """What can be done with one file or folder (the MORE key)."""

    HELP = (("OK", "DO IT"), ("F X", "UP / DOWN"))

    def __init__(self, rows):
        super().__init__()
        self.rows = rows

    def extra_key(self, app):
        return None

    def items(self, app, st):
        return self.rows

    @classmethod
    def for_path(cls, path, folder):
        rows = []
        if folder:
            rows.append((icons.PLAY, "PLAY ALL HERE", "", lambda a: play_paths(a, library.audio_under(folder))))
        if path and os.path.isfile(path):
            rows += [
                (icons.HEART, "UNFAVOURITE" if path in favourites() else "FAVOURITE", "",
                 lambda a: (toggle_fav(a, path), a.pop())),
                (icons.PLUS, "ADD TO PLAYLIST", "", lambda a: (a.pop(), a.push(PlaylistPicker([path])))),
            ]
        elif path and os.path.isdir(path):
            rows += [
                (icons.PLAY, "PLAY THIS FOLDER", "", lambda a: play_paths(a, library.audio_under(path))),
                (icons.PLUS, "ADD FOLDER TO PLAYLIST", "",
                 lambda a: (a.pop(), a.push(PlaylistPicker(library.audio_under(path))))),
            ]
        if path and not path.startswith(("/media", "/mnt")):
            name = os.path.basename(path)
            if os.path.isfile(path):
                name = os.path.splitext(name)[0]
            rows += [
                (icons.PENCIL, "RENAME", "", lambda a: (a.pop(), ask_text(a, "RENAME", name,
                                                                           lambda a2, n: do_rename(a2, path, n)))),
                (icons.ARROW_RIGHT, "MOVE TO...", "", lambda a: (a.pop(), a.push(FolderPicker(path)))),
                (icons.WARN, "DELETE", "", lambda a: (a.pop(), confirm_delete(a, path))),
            ]
        if folder:
            rows.append((icons.FOLDER, "NEW FOLDER HERE", "",
                         lambda a: (a.pop(), ask_text(a, "NEW FOLDER", "",
                                                      lambda a2, n: attempt(a2, lambda: library.make_folder(folder, n),
                                                                            "FOLDER MADE"), icons.FOLDER))))
        return cls(rows)


def play_paths(app, paths):
    if not paths:
        app.say("NO MUSIC HERE", color=RED)
        return
    app.send(cmd="play_files", files=paths, start=0)
    app.say("PLAYING %d TRACKS" % len(paths), icon=icons.NOTE)
    app.pop_all()


def do_rename(app, path, name):
    new = attempt(app, lambda: library.rename(path, name), "RENAMED")
    if new:
        app.send(cmd="moved", old=path, new=new)


def confirm_delete(app, path):
    what = "FOLDER" if os.path.isdir(path) else "SONG"
    n = len(library.audio_under(path)) if os.path.isdir(path) else 1

    def yes(a):
        if attempt(a, lambda: library.delete(path), "DELETED") is not None or not os.path.exists(path):
            a.send(cmd="forget", paths=[path])
    detail = fit(os.path.basename(path), W - 30) if what == "SONG" else "%d SONGS INSIDE" % n
    app.push(Ask("DELETE THIS %s?" % what, detail, yes))


class FolderPicker(List):
    """Where to move a file or folder: every folder under ~/Music, or a new one."""

    HELP = (("OK", "MOVE IT HERE"), ("F X", "UP / DOWN"), ("Z C", "PAGE UP / DOWN"))

    def __init__(self, path):
        super().__init__()
        self.path = path
        self.dirs = None

    def on_enter(self, app):
        self.dirs = [d for d in library.folders()
                     if not (os.path.isdir(self.path) and (d == self.path or d.startswith(self.path + os.sep)))]

    def extra_key(self, app):
        return ("NEW", None, self.new)

    def new(self, app):
        def made(a, name):
            p = attempt(a, lambda: library.make_folder(common.MUSIC_DIR, name))
            if p:
                self.go(a, p)
        ask_text(app, "NEW FOLDER IN ~/MUSIC", "", made, icons.FOLDER)

    def go(self, app, folder):
        new = attempt(app, lambda: library.move(self.path, folder), "MOVED")
        if new:
            app.send(cmd="moved", old=self.path, new=new)
            while app.stack and app.stack[-1] is not self and isinstance(app.stack[-1], SearchBox):
                app.pop()
            if app.stack and app.stack[-1] is self:
                app.pop()

    def items(self, app, st):
        if self.dirs is None:
            self.on_enter(app)
        return [(icons.FOLDER, short(d), "", lambda a, d=d: self.go(a, d)) for d in self.dirs]


class PlaylistPicker(List):
    """Add songs to a playlist (or a new one)."""

    HELP = (("OK", "ADD TO THIS PLAYLIST"), ("8 NEW", "NEW PLAYLIST"))

    def __init__(self, paths):
        super().__init__()
        self.paths = paths

    def extra_key(self, app):
        return ("NEW", None, self.new)

    def new(self, app):
        def made(a, name):
            n = attempt(a, lambda: library.create(name))
            if n:
                self.add(a, n)
        ask_text(app, "NEW PLAYLIST", "", made, icons.LIST)

    def add(self, app, name):
        k = attempt(app, lambda: library.add(name, self.paths))
        if k is not None:
            app.say("ADDED %d TO %s" % (k, name.upper()) if k else "ALREADY IN " + name.upper(),
                    icon=icons.LIST)
            if self in app.stack:
                while app.stack and app.stack[-1] is not self:
                    app.pop()
                app.pop()

    def items(self, app, st):
        out = [(icons.PLUS, "NEW PLAYLIST", "", self.new)]
        for name in library.playlists():
            out.append((icons.HEART if name == library.FAVOURITES else icons.LIST, name,
                        str(len(library.load(name))), lambda a, n=name: self.add(a, n)))
        return out


class Playlists(List):
    """Every playlist; OK opens one, MORE renames or deletes it."""

    empty = ("NO PLAYLISTS", ["8: NEW PLAYLIST"])
    HELP = (("OK", "OPEN"), ("8 MORE", "PLAY, RENAME, DELETE"), ("F X", "UP / DOWN"))

    def items(self, app, st):
        LIB_VERSION[0]          # (re-read every frame: cheap, the folder is small)
        out = [(icons.PLUS, "NEW PLAYLIST", "", self.new)]
        for name in library.playlists():
            out.append((icons.HEART if name == library.FAVOURITES else icons.LIST, name,
                        str(len(library.load(name))), lambda a, n=name: a.push(PlaylistView(n))))
        return out

    def new(self, app):
        def made(a, name):
            n = attempt(a, lambda: library.create(name), "PLAYLIST MADE")
            if n:
                a.push(PlaylistView(n))
        ask_text(app, "NEW PLAYLIST", "", made, icons.LIST)

    def extra_key(self, app):
        return ("MORE", None, self.more)

    def more(self, app):
        items = self.items(app, app.state())
        if self.sel == 0 or self.sel >= len(items):
            return
        name = items[self.sel][1]
        rows = [(icons.PLAY, "PLAY", "", lambda a: play_paths(a, existing(library.load(name))))]
        if name != library.FAVOURITES:
            rows += [
                (icons.PENCIL, "RENAME", "", lambda a: (a.pop(), ask_text(
                    a, "RENAME PLAYLIST", name,
                    lambda a2, n: attempt(a2, lambda: library.rename_playlist(name, n), "RENAMED")))),
                (icons.WARN, "DELETE PLAYLIST", "", lambda a: (a.pop(), a.push(Ask(
                    "DELETE THIS PLAYLIST?", fit(name.upper(), W - 30) + " (SONGS STAY)",
                    lambda a2: attempt(a2, lambda: library.delete_playlist(name), "DELETED"))))),
            ]
        app.push(Actions(rows))


def existing(paths):
    return [p for p in paths if os.path.exists(p)]


class PlaylistView(List):
    """One playlist's songs; OK plays the playlist from that song."""

    HELP = (("OK", "PLAY FROM HERE"), ("8 MORE", "REMOVE, PLAY ALL"), ("F X", "UP / DOWN"))

    def __init__(self, name):
        super().__init__()
        self.name = name

    @property
    def empty(self):
        return (self.name.upper() + " IS EMPTY",
                ["FILES: 8 MORE, ADD TO PLAYLIST"] if self.name != library.FAVOURITES
                else ["FILES: 8 MORE, FAVOURITE"])

    def items(self, app, st):
        paths = library.load(self.name)
        self._paths = paths
        out = []
        for i, p in enumerate(paths):
            ok = os.path.exists(p)
            out.append((icons.NOTE if ok else icons.WARN, os.path.splitext(os.path.basename(p))[0],
                        "" if ok else "GONE", lambda a, i=i: self.play(a, i)))
        return out

    def play(self, app, i):
        paths = self._paths
        ok = existing(paths)
        if not ok:
            app.say("NO SONGS FOUND", color=RED)
            return
        start = ok.index(paths[i]) if paths[i] in ok else 0
        app.send(cmd="play_files", files=ok, start=start)
        app.pop_all()

    def extra_key(self, app):
        return ("MORE", None, self.more)

    def more(self, app):
        paths = getattr(self, "_paths", [])
        rows = [(icons.PLAY, "PLAY ALL", "", lambda a: play_paths(a, existing(paths)))]
        if 0 <= self.sel < len(paths):
            p = paths[self.sel]
            rows.append((icons.WARN, "REMOVE FROM " + ("FAVOURITES" if self.name == library.FAVOURITES
                                                       else "PLAYLIST"), "",
                         lambda a: (attempt(a, lambda: library.remove(self.name, p), "REMOVED"), a.pop())))
        app.push(Actions(rows))
