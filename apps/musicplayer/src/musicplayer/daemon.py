"""The player daemon: owns playback so music keeps going while the screen is
off or the app is closed. Runs as the systemd user service musicplayer.service.

Playback is mpv (JSON IPC) playing files: local music and YouTube audio
downloaded by youtube.py. The queue, shuffle, repeat and the resume point
are kept here and saved to ~/.local/state.

The screen app talks to it over a Unix socket, one JSON object per line.
Nothing here polls: it sleeps in select() until a socket has data or a timer
is due (a state save every 15 s while playing, idle shutdowns).
"""

import errno
import json
import logging
import os
import random
import re
import select
import shutil
import signal
import socket
import subprocess
import time

from . import common
from .common import Conn

log = logging.getLogger("musicplayer.daemon")

SAVE_EVERY = 15           # s, resume point while playing
MPV_IDLE_QUIT = 600       # s paused/stopped before mpv is closed (frees ~30 MB)
DAEMON_IDLE_EXIT = 1800   # s with nothing at all going on before the daemon exits
FIRST_VOLUME = 0.35       # the sink starts at 0% on this image; first play sets this



def _now():
    return time.time()


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def title_from_path(path):
    name = os.path.splitext(os.path.basename(path))[0]
    return re.sub(r"^\d{1,3}[\s._-]+", "", name).replace("_", " ").strip() or name


# ---- volume (system sink, shared by both engines) ---------------------------

class Volume:
    """The default sink's volume, in the player's own 0..1 scale.

    USB headphones (Apple's USB-C EarPods, for one) are far louder than the
    built-in jack: at 20% on the sink they were already uncomfortable. So on a
    USB sink the player's 100% is only USB_CAP of the sink, which spreads the
    usable range over the whole bar. Other sinks map 1:1."""

    USB_CAP = 0.40

    def __init__(self):
        self.ok = shutil.which("wpctl") is not None
        self.level, self.muted, self.cap, self.sink = None, False, 1.0, ""
        self._set_to = None     # the last level we set (wpctl reads back only 2 decimals)
        self.refresh()

    def _run(self, *args):
        try:
            return subprocess.run(["wpctl", *args], capture_output=True, text=True,
                                  timeout=3).stdout
        except (OSError, subprocess.SubprocessError):
            return ""

    def refresh(self):
        if not self.ok:
            return
        m = re.search(r'node\.name = "([^"]*)"', self._run("inspect", "@DEFAULT_AUDIO_SINK@"))
        self.sink = m.group(1) if m else ""
        self.cap = self.USB_CAP if self.sink.startswith("alsa_output.usb-") else 1.0
        out = self._run("get-volume", "@DEFAULT_AUDIO_SINK@")   # "Volume: 0.40 [MUTED]"
        m = re.search(r"([\d.]+)", out)
        if m:
            raw = float(m.group(1))
            if self._set_to is not None and abs(self._set_to * self.cap - raw) < 0.006:
                self.level = self._set_to
            else:
                self.level = min(1.0, raw / self.cap)
            self.muted = "MUTED" in out

    def _set(self, level):
        level = min(1.0, max(0.0, level))
        self._set_to = level
        self._run("set-volume", "@DEFAULT_AUDIO_SINK@", "%.4f" % (level * self.cap))

    def change(self, delta):
        if not self.ok:
            return
        self.refresh()
        if self.level is not None:
            self._set(round((self.level + delta) * 20) / 20)   # snap to the 5% steps
        if self.muted:
            self._run("set-mute", "@DEFAULT_AUDIO_SINK@", "0")
        self.refresh()

    def toggle_mute(self):
        if self.ok:
            self._run("set-mute", "@DEFAULT_AUDIO_SINK@", "toggle")
            self.refresh()

    def ensure_audible(self):
        """Playing into a sink at 0% sounds like a broken player."""
        self.refresh()
        if self.ok and self.level is not None and self.level < 0.01:
            log.info("sink volume is 0: setting %.0f%%", FIRST_VOLUME * 100)
            self._set(FIRST_VOLUME)
            self.refresh()


# ---- local files (mpv) ------------------------------------------------------

class Local:
    name = "local"

    def __init__(self, d):
        self.d = d
        self.proc = None
        self.conn = None
        self.req = 0
        self.waiting = {}            # request_id -> callback
        self.queue = []              # file paths
        self.order = []              # play order: indices into queue
        self.cur = 0                 # position in order
        self.shuffle = False
        self.repeat = "off"          # off | all | one
        self.loaded = False          # a file is open in mpv
        self.paused = True
        self.pos, self.pos_at = 0.0, _now()
        self.dur = None
        self.meta = {}
        self.seek_after_load = None
        self.idle_since = time.monotonic()
        self.errors = 0

    # -- state --

    @property
    def path(self):
        if self.order and 0 <= self.cur < len(self.order):
            return self.queue[self.order[self.cur]]
        return None

    @property
    def playing(self):
        return self.loaded and not self.paused

    def position(self):
        return self.pos + (_now() - self.pos_at if self.playing else 0.0)

    def info(self):
        p = self.path
        return {
            "title": self.meta.get("title") or (title_from_path(p) if p else ""),
            "artist": self.meta.get("artist") or self.meta.get("album_artist") or "",
            "album": self.meta.get("album") or (os.path.basename(os.path.dirname(p)) if p else ""),
            "playing": self.playing, "pos": self.pos, "at": self.pos_at, "dur": self.dur,
            "shuffle": self.shuffle, "repeat": self.repeat,
            "index": self.cur, "count": len(self.order), "loaded": self.loaded, "path": p,
            "loading": bool(p) and not self.loaded and not self.paused,
        }

    def to_saved(self):
        return {"queue": self.queue, "order": self.order, "cur": self.cur,
                "shuffle": self.shuffle, "repeat": self.repeat,
                "pos": round(self.position(), 1), "dur": self.dur,
                "meta": {k: self.meta.get(k) for k in ("title", "artist", "album") if self.meta.get(k)}}

    def from_saved(self, s):
        q = [p for p in s.get("queue", []) if isinstance(p, str)]
        order = [i for i in s.get("order", []) if isinstance(i, int) and 0 <= i < len(q)]
        if not q or len(order) != len(q):
            order = list(range(len(q)))
        self.queue, self.order = q, order
        self.cur = min(max(0, int(s.get("cur", 0))), max(0, len(order) - 1))
        self.shuffle = bool(s.get("shuffle"))
        self.repeat = s.get("repeat") if s.get("repeat") in ("off", "all", "one") else "off"
        self.pos, self.pos_at = float(s.get("pos") or 0), _now()
        self.dur = s.get("dur")
        self.meta = s.get("meta") or {}

    # -- mpv process --

    def _ensure_mpv(self):
        if self.conn and not self.conn.closed and self.proc and self.proc.poll() is None:
            return True
        self._kill()
        try:
            os.unlink(common.MPV_SOCK)
        except FileNotFoundError:
            pass
        # No config, scripts or OSC: an audio-only mpv is about half the memory.
        args = ["mpv", "--no-config", "--idle=yes", "--no-video", "--no-terminal",
                "--audio-display=no", "--load-scripts=no", "--osc=no", "--ytdl=no",
                "--input-default-bindings=no", "--input-ipc-server=" + common.MPV_SOCK,
                "--gapless-audio=weak", "--ao=pipewire,pulse,alsa", "--volume=100", "--replaygain=track",
                # Against stutter: 1 s decoded ahead in mpv and 200 ms queued in PipeWire,
                # so a busy CPU or a page-in from swap (352 MB RAM) doesn't drain the audio.
                # Costs nothing but a slightly slower pause/seek.
                "--audio-buffer=1.0", "--pipewire-buffer=200",
                "--cache=no", "--demuxer-max-bytes=4MiB"]
        try:
            self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
        except OSError as ex:
            log.error("mpv: %s", ex)
            self.d.error("MPV MISSING")
            return False
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        for _ in range(100):                        # mpv makes its socket in ~0.2 s
            try:
                s.connect(common.MPV_SOCK)
                break
            except OSError:
                if self.proc.poll() is not None:
                    break
                time.sleep(0.05)
        else:
            s.close()
            log.error("mpv socket never appeared")
            self._kill()
            return False
        if self.proc.poll() is not None:
            s.close()
            log.error("mpv exited at start")
            return False
        s.setblocking(False)
        self.conn = Conn(s)
        self.d.watch(self.conn, self._on_readable)
        for i, prop in enumerate(("pause", "duration", "metadata", "idle-active"), 1):
            self._cmd(["observe_property", i, prop])
        log.info("mpv started (pid %d)", self.proc.pid)
        return True

    def _kill(self):
        if self.conn:
            self.d.unwatch(self.conn)
            self.conn.close()
            self.conn = None
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        self.loaded = False

    def _cmd(self, args, cb=None):
        if not self.conn or self.conn.closed:
            return
        self.req += 1
        if cb:
            self.waiting[self.req] = cb
        self.conn.send({"command": args, "request_id": self.req})

    def _sample_pos(self):
        def got(msg):
            if msg.get("error") == "success" and isinstance(msg.get("data"), (int, float)):
                self.pos, self.pos_at = float(msg["data"]), _now()
                self.d.changed()
        self._cmd(["get_property", "time-pos"], got)

    def _on_readable(self):
        for msg in self.conn.read():
            if "request_id" in msg and msg.get("request_id") in self.waiting:
                self.waiting.pop(msg["request_id"])(msg)
            ev = msg.get("event")
            if ev == "property-change":
                self._prop(msg.get("name"), msg.get("data"))
            elif ev == "file-loaded":
                self.loaded = True
                self.errors = 0
                if self.seek_after_load:
                    self._cmd(["seek", self.seek_after_load, "absolute"])
                self.seek_after_load = None
                self._sample_pos()
                self.d.changed()
            elif ev == "playback-restart":
                self._sample_pos()
            elif ev == "end-file":
                self._end(msg.get("reason"))
        if self.conn and self.conn.closed:
            log.warning("mpv connection closed")
            self.d.unwatch(self.conn)
            self.conn = None
            self.loaded = False
            self.paused = True
            self.d.changed()

    def _prop(self, name, data):
        if name == "pause":
            self.paused = bool(data)
            self.idle_since = time.monotonic()
            self._sample_pos()
            if not self.paused and self.loaded:
                self.d.started(self)
            self.d.save_soon()
        elif name == "duration":
            self.dur = data
        elif name == "metadata":
            m = {str(k).lower(): v for k, v in (data or {}).items()}
            self.meta = {"title": m.get("title"), "artist": m.get("artist"),
                         "album": m.get("album"), "album_artist": m.get("album_artist")}
        elif name == "idle-active":
            if data:
                self.loaded = False
        self.d.changed()

    def _end(self, reason):
        log.info("end-file %s", reason)
        if reason == "eof":
            self.pos = 0.0
            if self.repeat == "one":
                self._load(0)
            else:
                self.next(manual=False)
        elif reason == "error":
            self.errors += 1
            if self.errors < min(10, len(self.order)):
                self.next(manual=False)
            else:
                self.d.error("CAN'T PLAY THESE FILES")
                self.loaded = False

    # -- playback --

    def _load(self, pos=0.0, pause=False):
        p = self.path
        if not p or not self._ensure_mpv():
            return
        self.d.volume.ensure_audible()
        self.meta = {}
        self.dur = None
        self.pos, self.pos_at = pos, _now()
        self.seek_after_load = pos if pos > 1 else None
        self._cmd(["set_property", "pause", pause])
        self._cmd(["loadfile", p, "replace"])
        self.paused = pause
        if not pause:
            self.d.started(self)
        self.d.changed()
        self.d.save_soon()

    def _make_order(self, first=None):
        n = len(self.queue)
        if self.shuffle:
            rest = [i for i in range(n) if i != first]
            random.shuffle(rest)
            self.order = ([first] if first is not None else []) + rest
            self.cur = 0
        else:
            self.order = list(range(n))
            self.cur = first or 0

    def play_files(self, files, start=0):
        files = [f for f in files if isinstance(f, str)]
        if not files:
            return
        self.queue = files
        start = min(max(0, start), len(files) - 1)
        self._make_order(start)
        self._load()

    def prewarm(self):
        """Tunes was opened: start mpv and load the resume track, paused, so
        pressing play is instant. mpv takes ~1.3 s to start and its audio
        output ~0.4 s to open, which otherwise all lands on the first press.
        An idle mpv is closed again after MPV_IDLE_QUIT as usual."""
        if self.loaded or not self.path or (self.proc and self.proc.poll() is None):
            return
        log.info("prewarming mpv")
        self.idle_since = time.monotonic()
        self._load(self.position() if self.pos else 0.0, pause=True)

    def toggle(self):
        if not self.path:
            return
        if not self.loaded:
            self._load(self.position() if self.pos else 0.0)       # resume
        else:
            self._cmd(["cycle", "pause"])

    def pause(self):
        if self.playing:
            self._cmd(["set_property", "pause", True])

    def next(self, manual=True):
        if not self.order:
            return
        if self.cur + 1 < len(self.order):
            self.cur += 1
        elif self.repeat == "all" or (self.repeat == "one" and manual):
            if self.shuffle:
                self._make_order()                 # a fresh shuffle each time round
            self.cur = 0
        else:                                      # end of the queue: back to the top, stopped
            self.cur = 0
            self._cmd(["stop"])
            self.loaded = False
            self.paused = True
            self.pos, self.pos_at = 0.0, _now()
            self.d.changed()
            self.d.save_soon()
            return
        self._load()

    def prev(self):
        if not self.order:
            return
        if self.loaded and self.position() > 3:
            self._cmd(["seek", 0, "absolute"])
            return
        self.cur = self.cur - 1 if self.cur > 0 else (len(self.order) - 1 if self.repeat == "all" else 0)
        self._load()

    def seek(self, by):
        if self.loaded:
            self._cmd(["seek", by, "relative"])
        elif self.path:
            self.pos = max(0.0, self.pos + by)
            self.d.changed()

    def jump(self, qi):
        if 0 <= qi < len(self.queue):
            self.cur = self.order.index(qi) if qi in self.order else 0
            self._load()

    def set_shuffle(self, on=None):
        on = (not self.shuffle) if on is None else bool(on)
        if on == self.shuffle:
            return
        current = self.order[self.cur] if self.order else None
        self.shuffle = on
        if self.queue:
            self._make_order(current)
        self.d.changed()
        self.d.save_soon()

    def cycle_repeat(self):
        self.repeat = {"off": "all", "all": "one", "one": "off"}[self.repeat]
        self.d.changed()
        self.d.save_soon()

    def forget(self, paths):
        """Files (or folders) were deleted: drop them from the queue."""
        def gone(p):
            return any(p == x or p.startswith(x.rstrip("/") + "/") for x in paths)
        if not self.queue:
            return
        cur_qi = self.order[self.cur] if self.order else None
        keep = [i for i, p in enumerate(self.queue) if not gone(p)]
        if len(keep) == len(self.queue):
            return
        remap = {old: new for new, old in enumerate(keep)}
        self.queue = [self.queue[i] for i in keep]
        self.order = [remap[i] for i in self.order if i in remap]
        if cur_qi in remap:
            self.cur = self.order.index(remap[cur_qi])
        else:                                   # the current track went: stop on the next one
            if self.loaded:
                self._cmd(["stop"])
            self.loaded, self.paused, self.pos, self.meta = False, True, 0.0, {}
            self.cur = min(self.cur, max(0, len(self.order) - 1))
        self.d.changed()
        self.d.save_soon()

    def moved(self, old, new):
        """A file or folder was renamed/moved: follow it in the queue."""
        def fn(p):
            if p == old:
                return new
            if p.startswith(old.rstrip("/") + "/"):
                return new + p[len(old):]
            return p
        q = [fn(p) for p in self.queue]
        if q != self.queue:
            self.queue = q
            self.d.changed()
            self.d.save_soon()

    def queue_items(self):
        return [{"i": qi, "title": title_from_path(self.queue[qi]),
                 "dir": os.path.basename(os.path.dirname(self.queue[qi]))} for qi in self.order]

    def tick(self):
        if self.proc and not self.playing and time.monotonic() - self.idle_since > MPV_IDLE_QUIT:
            log.info("mpv idle: closing it")
            self.pos = self.position()
            self._kill()
            self.d.changed()

    def shutdown(self):
        self._kill()


# ---- the daemon -------------------------------------------------------------

class Daemon:
    def __init__(self):
        os.makedirs(common.RUNTIME, exist_ok=True)
        os.makedirs(common.STATE_DIR, exist_ok=True)
        os.makedirs(common.LOG_DIR, exist_ok=True)
        self.poll = select.poll()
        self.handlers = {}           # fd -> callback
        self.timers = []             # (due monotonic, fn)
        self.clients = []
        self.volume = Volume()
        self.local = Local(self)
        from .youtube import YouTube
        self.yt = YouTube(self)
        self.active = None           # the engine that played last
        self.err = ("", 0.0)
        self._changed = False
        self._save_due = None
        self._last_sent = None
        self.quit = False
        self.last_activity = time.monotonic()
        # Other threads (the login helper) hand work to the loop through a pipe.
        self._soon = []
        self._wake_r, self._wake_w = os.pipe()
        os.set_blocking(self._wake_r, False)
        self.watch_fd(self._wake_r, self._run_soon)
        self._load()
        from .headset import Headsets
        self.headsets = Headsets(self, lambda msg: (self._command(None, msg), self.changed()))

    def call_soon(self, fn):
        """Run fn on the daemon thread (safe to call from any thread)."""
        self._soon.append(fn)
        try:
            os.write(self._wake_w, b"x")
        except OSError:
            pass

    def _run_soon(self):
        try:
            os.read(self._wake_r, 4096)
        except OSError:
            pass
        while self._soon:
            fn = self._soon.pop(0)
            try:
                fn()
            except Exception:
                log.exception("call_soon")

    # -- event loop plumbing --

    def watch_fd(self, fd, cb):
        self.handlers[fd] = cb
        self.poll.register(fd, select.POLLIN | select.POLLHUP | select.POLLERR)

    def unwatch_fd(self, fd):
        if fd in self.handlers:
            del self.handlers[fd]
            try:
                self.poll.unregister(fd)
            except (KeyError, ValueError):
                pass

    def watch(self, conn, cb):
        conn._fd = conn.fileno()
        self.watch_fd(conn._fd, cb)

    def unwatch(self, conn):
        fd = getattr(conn, "_fd", None)
        if fd is not None:
            self.unwatch_fd(fd)

    def at(self, delay, fn):
        self.timers.append((time.monotonic() + delay, fn))

    def changed(self):
        self._changed = True

    def save_soon(self):
        if self._save_due is None:
            self._save_due = time.monotonic() + 1.0

    def error(self, text):
        self.err = (text, _now())
        self.changed()

    def broadcast_extra(self, msg):
        for c in self.clients:
            c.send(msg)

    def started(self, engine):
        """An engine started playing (only local files now)."""
        if self.active is not engine:
            self.active = engine
            self.save_soon()
        self.changed()

    # -- state --

    def _load(self):
        try:
            with open(common.STATE_FILE) as f:
                s = json.load(f)
        except (FileNotFoundError, ValueError):
            return
        self.local.from_saved(s.get("local") or {})
        self.active = self.local if s.get("active") == "local" else None

    def _save(self):
        self._save_due = None
        s = {"active": self.active.name if self.active else None, "local": self.local.to_saved()}
        tmp = common.STATE_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(s, f)
        os.replace(tmp, common.STATE_FILE)

    def state(self):
        eng = self.active
        info = eng.info() if eng else {}
        return {"t": "state", "source": eng.name if eng else None, "now": info,
                "local": {"count": len(self.local.order), "index": self.local.cur,
                          "playing": self.local.playing},
                "yt": self.yt.public(),
                "volume": self.volume.level, "muted": self.volume.muted,
                "error": self.err[0] if _now() - self.err[1] < 6 else ""}

    def _broadcast(self):
        self._changed = False
        st = self.state()
        key = json.dumps({k: v for k, v in st.items()}, sort_keys=True, default=str)
        if key == self._last_sent:
            return
        self._last_sent = key
        for c in self.clients:
            c.send(st)

    # -- clients --

    def _accept(self):
        try:
            s, _ = self.listener.accept()
        except OSError:
            return
        s.setblocking(False)
        c = Conn(s)
        self.clients.append(c)
        self.watch(c, lambda c=c: self._client(c))
        c.send(self.state())

    def _client(self, c):
        for msg in c.read():
            try:
                self._command(c, msg)
            except Exception:
                log.exception("command %s", msg)
        if c.closed:
            self.unwatch(c)
            if c in self.clients:
                self.clients.remove(c)

    def _engine(self, msg):
        return self.local

    def _command(self, c, msg):
        cmd = msg.get("cmd")
        self.last_activity = time.monotonic()
        eng = self._engine(msg)
        if cmd == "hello":
            c.send(self.state())
            if c is not None:                   # a screen opened: get mpv ready
                self.at(0.05, self.local.prewarm)
        elif cmd == "toggle":
            eng.toggle()
            self.active = self.local
        elif cmd == "next":
            eng.next()
        elif cmd == "prev":
            eng.prev()
        elif cmd == "seek":
            eng.seek(int(msg.get("by", 10)))
        elif cmd == "shuffle":
            eng.set_shuffle(msg.get("on"))
        elif cmd == "repeat":
            eng.cycle_repeat()
        elif cmd == "play_files":
            self.local.play_files(msg.get("files") or [], int(msg.get("start", 0)))
            self.active = self.local
        elif cmd == "jump":
            self.local.jump(int(msg.get("i", 0)))
        elif cmd == "queue":
            c.send({"t": "queue", "items": self.local.queue_items(),
                    "cur": self.local.cur if self.local.loaded or self.local.path else None})
        elif cmd == "vol":
            self.volume.change(float(msg.get("by", 0.05)))
        elif cmd == "mute":
            self.volume.toggle_mute()
        elif cmd == "yt_search":
            self.yt.search(str(msg.get("q", "")))
        elif cmd == "yt_results":
            c.send({"t": "yt_results", "query": self.yt.query, "items": self.yt.results,
                    "error": self.yt.search_error})
        elif cmd == "yt_download":
            item = msg.get("item") or {}
            if isinstance(item, dict):
                self.yt.download(item, play=bool(msg.get("play", True)))
        elif cmd == "yt_cancel":
            self.yt.cancel(str(msg.get("id", "")))
        elif cmd == "forget":
            self.local.forget([str(p) for p in msg.get("paths") or []])
        elif cmd == "moved":
            self.local.moved(str(msg.get("old", "")), str(msg.get("new", "")))
        elif cmd == "stop_all":
            self.local.pause()
        self.changed()

    # -- main loop --

    def run(self):
        try:
            os.unlink(common.SOCK)
        except FileNotFoundError:
            pass
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(common.SOCK)
        os.chmod(common.SOCK, 0o600)
        self.listener.listen(8)
        self.listener.setblocking(False)
        self.watch_fd(self.listener.fileno(), self._accept)
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, "quit", True))
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)
        self.at(60, self._tick)
        log.info("daemon ready")
        try:
            while not self.quit:
                self._loop_once()
        finally:
            log.info("daemon stopping")
            try:
                self._save()
            except OSError:
                pass
            self.local.shutdown()
            self.yt.shutdown()
            try:
                os.unlink(common.SOCK)
            except OSError:
                pass

    def _loop_once(self):
        now = time.monotonic()
        due = [t for t in self.timers if t[0] <= now]
        if due:
            self.timers = [t for t in self.timers if t[0] > now]
            for _, fn in due:
                try:
                    fn()
                except Exception:
                    log.exception("timer")
        if self._save_due is not None and now >= self._save_due:
            try:
                self._save()
            except OSError as ex:
                log.error("save: %s", ex)
        if self._changed:
            self._broadcast()
        waits = [t[0] for t in self.timers]
        if self._save_due is not None:
            waits.append(self._save_due)
        timeout = max(0.0, min(waits) - time.monotonic()) if waits else None
        try:
            events = self.poll.poll(None if timeout is None else timeout * 1000)
        except InterruptedError:
            return
        except OSError as ex:
            if ex.errno == errno.EINTR:
                return
            raise
        for fd, _ in events:
            cb = self.handlers.get(fd)
            if cb:
                try:
                    cb()
                except Exception:
                    log.exception("handler")

    def _tick(self):
        """Once a minute: resume point, idle shutdowns."""
        self.at(SAVE_EVERY if self.local.playing else 60, self._tick)
        if self.local.playing:
            self.save_soon()
            self.last_activity = time.monotonic()
        self.local.tick()
        if self.clients or self.yt.current:
            self.last_activity = time.monotonic()
        if time.monotonic() - self.last_activity > DAEMON_IDLE_EXIT:
            log.info("idle for %d min: exiting", DAEMON_IDLE_EXIT // 60)
            self.quit = True


def main():
    os.makedirs(common.LOG_DIR, exist_ok=True)
    logging.basicConfig(filename=os.path.join(common.LOG_DIR, "daemon.log"), level=logging.INFO,
                        format="%(asctime)s %(name)s %(message)s")
    log.info("start pid %d", os.getpid())
    try:
        Daemon().run()
    except Exception:
        log.exception("crash")
        raise
    return 0
