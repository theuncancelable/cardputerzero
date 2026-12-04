"""The app: screen stack, the play queue, and what ties the LCD, yt-dlp, mpv and CEC together.

Slow work (search, stream extraction, feeds, thumbnails) runs on worker
threads; their results come back through post() and are applied on the main
thread between frames, so screens never see half-updated state.
"""

import logging
import queue
import subprocess
import threading
import time

from . import anim, icons, keys as keymod
from .anim import now
from .gfx import Canvas, GREEN, ORANGE, RED, W
from .store import Store
from .ui import (FLASH, Feed, Home, NowPlaying, Overlay, Results, draw_hint, draw_softkeys)
from .yt import YT, sponsor_segments, thumbnail

log = logging.getLogger("tvbox.app")

DIM_AFTER = 45          # LCD dims this long after the last key while a video plays
DIM_LEVEL = 0.15
MPV_IDLE_QUIT = 90      # mpv quits this long after the queue runs out (frees RAM and the TV)
PREFETCH_AT = 40        # extract the next video's stream this many seconds before the end
STREAM_TTL = 3 * 3600   # YouTube stream URLs last ~6 h; don't use prefetched ones older than this
FEED_TTL = 15 * 60

# What the TV remote's keys do (CEC, through the vc4-hdmi input device).
TV_KEYS = {"pause": "pause", "play": "play", "pausing": "pausing", "stop": "stop",
           "back10": -10, "fwd10": 10, "back30": -30, "fwd30": 30, "back60": -60, "fwd60": 60,
           "next": "next", "prev": "prev", "osd": "osd"}


class App:
    def __init__(self, store=None, yt=None, player=None, cec=None, backlight=None):
        self.store = store or Store()
        self.yt = yt or YT(self.store.settings.get("js", "deno"))
        self.player = player
        # Where videos come from. Each source has .stream(video, max_height) -> yt.Stream;
        # Video.source picks one. Later sources (LAN media, Jellyfin, Twitch, cameras...)
        # register here and add their screens to home_entries.
        self.sources = {"youtube": self.yt}
        self.home_entries = []        # extra Home rows: (icon, label, value_fn(app), on_select(app))
        self.cec = cec
        self.backlight = backlight
        self.stack = [Home()]
        self.overlay = Overlay()
        self.canvas = Canvas()
        self.quit = False
        self.restart = False          # quit, then the runner starts the app again (after setup)
        self._events = queue.Queue()
        self._soft_hit = (None, -1e9)
        self.last_input = time.monotonic()

        # Playback.
        self.current = None           # Video on the TV (or loading)
        self.current_stream = None
        self.queue = []               # upcoming Videos
        self.played = []              # earlier Videos, for PREV
        self.loading = False
        self.loading_t0 = 0.0
        self.error = None
        self.thumb = None             # (video id, PIL image)
        self.segments = []            # SponsorBlock [(start, end, category)]
        self._skipped = set()
        self._gen = 0                 # bumps on every new video; stale results are dropped
        self._prefetch = {}           # video id -> (Stream, time)
        self._prefetching = None
        self._idle_since = None
        self._load_t0 = 0.0
        self.feed_cache = None        # (time, [Video])
        self._feed_loading = False

    # ---- plumbing ----------------------------------------------------------------

    def post(self, fn):
        """Run fn on the main thread (called from worker threads)."""
        self._events.put(fn)

    def run_bg(self, work, done=None, name="work"):
        """work() on a thread, then done(ok, result) on the main thread."""
        def run():
            try:
                res, ok = work(), True
            except Exception as e:
                log.info("%s failed: %s", name, e, exc_info=not isinstance(e, (OSError, RuntimeError)))
                res, ok = _short_error(e), False
            if done:
                self.post(lambda: done(ok, res))
        threading.Thread(target=run, daemon=True, name=name).start()

    def toast(self, text, color=ORANGE, icon=None, seconds=2.5):
        self.overlay.show(text, seconds, color, icon)

    @property
    def screen(self):
        return self.stack[-1]

    def push(self, screen):
        self.stack.append(screen)
        if hasattr(screen, "on_enter"):
            screen.on_enter(self)

    def pop(self):
        if len(self.stack) > 1:
            self.stack.pop()

    @property
    def paused(self):
        return bool(self.player and self.player.props.get("pause"))

    # ---- input -------------------------------------------------------------------

    def key(self, k):
        """One key press from keys.Keys (or a plain action name)."""
        if isinstance(k, str):
            k = keymod.make(k)
        self.last_input = time.monotonic()
        if k.action == "tv":
            self.tv_key(k.char)
            return
        if k.action in ("next", "prev", "pause", "volup", "voldown") and not getattr(self.screen, "text_input", False):
            {"next": self.next, "prev": self.prev, "pause": self.toggle_pause,
             "volup": lambda: self.volume(5), "voldown": lambda: self.volume(-5)}[k.action]()
            return
        screen = self.screen
        if not getattr(screen, "text_input", False) and k.action == "char":
            if k.nav.startswith("s") and len(k.nav) == 2:
                self._soft(int(k.nav[1]))
                return
            k = keymod.Key(k.nav, k.char) if k.nav else k
        screen.key(self, k)

    def _soft(self, i):
        items = self.screen.softkeys(self) if hasattr(self.screen, "softkeys") else None
        if not items or i >= len(items) or not items[i]:
            return
        self._soft_hit = (i, now())
        self.screen.key(self, keymod.make(items[i][2]))

    def tv_key(self, name):
        act = TV_KEYS.get(name)
        if act is None or not self.current:
            return
        if isinstance(act, int):
            self.seek(act)
        elif act == "pause":
            self.toggle_pause()
        elif act in ("play", "pausing") and self.player and self.player.running:
            self.player.set("pause", act == "pausing")
        elif act == "stop":
            self.stop()
        elif act == "next":
            self.next()
        elif act == "prev":
            self.prev()
        elif act == "osd" and self.player and self.player.running:
            self.player.command("show-progress")

    # ---- playback ------------------------------------------------------------------

    def show_now_playing(self):
        if not isinstance(self.screen, NowPlaying):
            self.push(NowPlaying())

    def play_now(self, video):
        if self.current and self.current.id != video.id:
            self.played.append(self.current)
        self._start(video)
        self.show_now_playing()

    def enqueue(self, video, front=False):
        self.queue = [v for v in self.queue if v.id != video.id]
        if not self.current:
            self.play_now(video)
            return
        if front:
            self.queue.insert(0, video)
            self.toast("PLAYS NEXT", icon=icons.NEXT)
        else:
            self.queue.append(video)
            self.toast("QUEUED (%d)" % len(self.queue), icon=icons.PLUS)

    def play_from_queue(self, i):
        v = self.queue.pop(i)
        self.play_now(v)

    def next(self):
        if self.queue:
            v = self.queue.pop(0)
            if self.current:
                self.played.append(self.current)
            self._start(v)
        elif self.current:
            self.toast("END OF QUEUE")
            self.stop()

    def prev(self):
        pos = self.player.props.get("time-pos") if self.player else None
        if pos and pos > 8 or not self.played:
            if self.player and self.player.running and pos is not None:
                self.player.seek_to(0)
            return
        if self.current:
            self.queue.insert(0, self.current)
        self._start(self.played.pop())

    def stop(self):
        self._gen += 1
        self.current = self.current_stream = None
        self.loading = False
        self.error = None
        self.segments = []
        if self.player:
            threading.Thread(target=self.player.stop_process, daemon=True, name="mpv-stop").start()
        if isinstance(self.screen, NowPlaying):
            self.pop()

    def toggle_pause(self):
        if self.error and self.current:
            self._start(self.current)            # OK on an error retries
            return
        if self.player and self.player.running and not self.loading:
            self.player.toggle_pause()

    def seek(self, secs):
        if self.player and self.player.running and not self.loading:
            self.player.seek(secs)

    def volume(self, d):
        if self.player and self.player.running:
            self.player.add_volume(d)
            self.store.settings["volume"] = self.player.volume

    def _start(self, video):
        """Get the stream for video and hand it to mpv."""
        self._gen += 1
        gen = self._gen
        self.current, self.current_stream = video, None
        self.loading, self.loading_t0, self.error = True, now(), None
        self.segments, self._skipped = [], set()
        self._idle_since = None
        self.store.add_history(video)
        log.info("play %s %r", video.id, video.title)
        if not self.thumb or self.thumb[0] != video.id:
            self.run_bg(lambda: thumbnail(video),
                        lambda ok, img: setattr(self, "thumb", (video.id, img)) if ok and img else None,
                        name="thumb")
        if self.store.settings.get("sponsorblock") and not video.live and video.source == "youtube":
            def got_segments(ok, segs):
                if ok and gen == self._gen:
                    self.segments = segs
                    if segs:
                        log.info("sponsorblock: %d segments", len(segs))
            self.run_bg(lambda: sponsor_segments(video.id), got_segments, name="sponsorblock")
        if self.player:
            if self.cec and self.store.settings.get("cec") and not self.player.running:
                self.cec.take_over_tv()        # wake the TV, switch to our input (first video only)
            # Put the TV on a black screen with a message while yt-dlp works.
            def prepare():
                self.player.audio = self.store.settings.get("audio", "tv")
                self.player.volume = self.store.settings.get("volume", 80)
                self.player.start()
                self.player.show_text("Loading: " + video.title)
            # Only a head start: if it fails, loading the stream starts mpv again and reports errors.
            self.run_bg(prepare, None, name="mpv-start")

        cached = self._prefetch.pop(video.id, None)
        if cached and time.time() - cached[1] < STREAM_TTL:
            self.post(lambda: self._got_stream(gen, True, cached[0]))
            return
        quality = self.store.settings.get("quality", 720)
        self.run_bg(lambda: self._source(video).stream(video, quality), lambda ok, s: self._got_stream(gen, ok, s),
                    name="extract")

    def _got_stream(self, gen, ok, stream):
        if gen != self._gen:
            return
        if not ok:
            self._failed(gen, stream)
            return
        self.current_stream = stream
        if self.player:
            def load():
                self.player.start()
                self.player.load(stream)
            self._load_t0 = time.monotonic()
            self.run_bg(load, lambda ok, err: None if ok else self._failed(gen, err), name="mpv-load")
        else:
            self.loading = False

    def _failed(self, gen, err):
        if gen != self._gen:
            return
        self.loading = False
        self.error = str(err) or "PLAYBACK FAILED"
        self.toast(self.error, color=RED, icon=icons.WARN, seconds=4)

    def on_player_event(self, name, msg):
        """From mpv's IPC thread."""
        self.post(lambda: self._player_event(name, msg))

    def _player_event(self, name, msg):
        if name == "file-loaded":
            self.loading = False
            self.error = None
            log.info("playing after %.1fs (mpv load %.1fs)", now() - self.loading_t0,
                     time.monotonic() - self._load_t0)
        elif name == "end-file":
            reason = msg.get("reason")
            if reason == "eof":
                if self.queue:
                    self.next()
                else:
                    self.current, self.current_stream = None, None
                    self._idle_since = time.monotonic()
                    if self.player:
                        self.player.show_text("Queue finished", 5000)
                    if isinstance(self.screen, NowPlaying):
                        self.pop()
            elif reason == "error" and self.current:
                self._failed(self._gen, "PLAYBACK ERROR: %s" % (msg.get("file_error") or "?").upper())
        elif name == "mpv-exit":
            if self.current and not self.error:
                self._failed(self._gen, "PLAYER STOPPED")

    def tick(self):
        """Between frames: apply worker results, skip sponsors, prefetch, tidy up."""
        while True:
            try:
                fn = self._events.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                log.exception("event failed")
        p = self.player.props if self.player else {}
        pos = p.get("time-pos")
        if self.current and pos is not None and not self.loading:
            for seg in self.segments:
                a, b, cat = seg
                if a <= pos < b - 1 and seg not in self._skipped:
                    self._skipped.add(seg)
                    self.player.seek_to(b)
                    what = cat.replace("_", " ").replace("music offtopic", "non-music").upper()
                    self.player.show_text("Skipped " + what.lower(), 1500)
                    self.toast("SKIPPED " + what, color=GREEN, icon=icons.SKIP)
            dur = p.get("duration")
            if (dur and self.queue and dur - pos < PREFETCH_AT and self._prefetching is None
                    and self.queue[0].id not in self._prefetch):
                self._prefetch_next(self.queue[0])
        if self._idle_since and time.monotonic() - self._idle_since > MPV_IDLE_QUIT and not self.current:
            self._idle_since = None
            if self.player:
                threading.Thread(target=self.player.stop_process, daemon=True).start()

    def _prefetch_next(self, video):
        self._prefetching = video.id
        quality = self.store.settings.get("quality", 720)

        def done(ok, s):
            self._prefetching = None
            if ok:
                self._prefetch[video.id] = (s, time.time())
        self.run_bg(lambda: self._source(video).stream(video, quality), done, name="prefetch")

    def _source(self, video):
        src = self.sources.get(video.source)
        if src is None:
            raise RuntimeError("NO SOURCE: " + video.source.upper())
        return src

    # ---- library -----------------------------------------------------------------------

    def search(self, q):
        self.store.add_search(q)
        screen = Results(q)
        self.stack[-1:] = [screen]          # the search box goes; BACK returns home
        screen.start(self)

    def subscribe(self, v):
        self.store.subscribe(v.channel_id, v.channel)
        self.feed_cache = None
        self.toast("SUBSCRIBED: " + v.channel, color=GREEN, icon=icons.BELL)

    def unsubscribe(self, v):
        self.store.unsubscribe(v.channel_id)
        self.feed_cache = None
        self.toast("UNSUBSCRIBED", icon=icons.CHECK)

    def open_feed(self, force=False, push=True):
        screen = self.screen if not push else Feed()
        if push:
            self.push(screen)
        subs = list(self.store.subs)
        if not subs or self._feed_loading:
            return
        if self.feed_cache and not force and time.time() - self.feed_cache[0] < FEED_TTL:
            return
        self._feed_loading = True
        screen.loading = ("LOADING FEEDS", ["%d CHANNELS" % len(subs)])
        screen.error = None

        def work():
            from concurrent.futures import ThreadPoolExecutor
            from .yt import feed
            vids, failed = [], 0
            with ThreadPoolExecutor(4) as ex:
                for res in ex.map(lambda s: _try(feed, s["id"]), subs):
                    if res is None:
                        failed += 1
                    else:
                        vids += res
            if failed == len(subs):
                raise RuntimeError("CAN'T REACH YOUTUBE")
            vids.sort(key=lambda v: v.published or 0, reverse=True)
            return vids[:80], failed

        def done(ok, res):
            self._feed_loading = False
            screen.loading = None
            if ok:
                self.feed_cache = (time.time(), res[0])
                if res[1]:
                    self.toast("%d CHANNELS DIDN'T LOAD" % res[1], color=RED, icon=icons.WARN)
            else:
                screen.error = ("FEEDS DIDN'T LOAD", [str(res)[:40], "OK: TRY AGAIN"])
        self.run_bg(work, done, name="feeds")

    def change_setting(self, key, value):
        if key == "quality" and value > 720:
            from .player import cma_total_mb
            if 0 < cma_total_mb() < 100:
                # 1080p H.264 decode + scanout don't fit in a 64 MB CMA pool: the
                # decoder stalls. Needs cma-128 in config.txt (see README).
                self.toast("1080P NEEDS CMA-128: SEE README", color=RED, icon=icons.WARN, seconds=4)
                return
        self.store.set(key, value)
        if key == "js":
            self.yt.runtime = value
            self.yt._ydl = None              # rebuilt on next use with the other runtime
        if key == "audio" and self.player and self.player.running:
            self.toast("APPLIES TO THE NEXT VIDEO")

    def run_setup(self, screen):
        """setup.sh in the background, its output lines shown on screen."""
        import os
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "setup.sh")
        screen.running, screen.done, screen.lines = True, None, []

        def work():
            p = subprocess.Popen(["sh", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in p.stdout:
                line = line.strip()
                if line:
                    log.info("setup: %s", line)
                    self.post(lambda line=line: screen.lines.append(line.upper()))
            if p.wait():
                raise RuntimeError("SETUP EXITED %d" % p.returncode)

        def done(ok, err):
            screen.running, screen.done = False, ok
            if not ok:
                screen.lines.append(str(err))
        self.run_bg(work, done, name="setup")

    def update_ytdlp(self):
        """pip install -U yt-dlp[default] in the app's venv (YouTube changes often)."""
        import os
        from .yt import DATA
        pip = os.path.join(DATA, "venv", "bin", "pip")
        if not os.path.exists(pip):
            self.toast("NO VENV: RUN DEPLOY.SH SETUP", color=RED, icon=icons.WARN)
            return
        self.toast("UPDATING YT-DLP...", seconds=60)

        def work():
            r = subprocess.run([pip, "install", "-q", "-U", "yt-dlp[default]"], capture_output=True,
                               text=True, timeout=600)
            if r.returncode:
                raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1][:60])
            v = subprocess.run([os.path.join(DATA, "venv", "bin", "python"), "-c",
                                "import yt_dlp;print(yt_dlp.version.__version__)"],
                               capture_output=True, text=True).stdout.strip()
            return v

        def done(ok, v):
            if ok:
                self.toast("YT-DLP %s: RESTART APP TO USE" % v if v != self.yt.version else "YT-DLP IS UP TO DATE",
                           color=GREEN, icon=icons.CHECK, seconds=4)
            else:
                self.toast("UPDATE FAILED: %s" % v, color=RED, icon=icons.WARN, seconds=4)
        self.run_bg(work, done, name="update")

    # ---- drawing -------------------------------------------------------------------------

    def render(self):
        c = self.canvas
        c.clear()
        c.photo, c.over = None, []
        screen = self.screen
        screen.draw(self, c)
        items = screen.softkeys(self) if hasattr(screen, "softkeys") else None
        if items is not None:
            draw_softkeys(c, items, self._soft_hit)
        elif hasattr(screen, "hint"):
            draw_hint(c, screen.hint(self))
        if self.overlay.visible:
            h = self.overlay.draw(c)
            if c.photo is not None and h:
                c.keep_over_photo(0, 0, W, h)
        return c

    @property
    def frame_interval(self):
        if self.overlay.moving or anim.since(self._soft_hit[1]) < FLASH * 2:
            return anim.FAST
        candidates = [anim.IDLE]
        b = self.screen.busy() if hasattr(self.screen, "busy") else None
        if b:
            candidates.append(b)
        if self.overlay.visible:
            candidates.append(0.5)
        if not self._events.empty():
            candidates.append(0.02)
        return min(candidates)

    def backlight_level(self):
        if self.current and not self.loading and not self.paused and \
                time.monotonic() - self.last_input > DIM_AFTER:
            return DIM_LEVEL
        return 1.0

    def shutdown(self):
        self._gen += 1
        if self.store.persist:
            self.store.set("volume", self.store.settings.get("volume", 80))
        if self.player:
            self.player.stop_process()
        if self.cec:
            self.cec.close()


def _try(fn, *a):
    try:
        return fn(*a)
    except Exception as e:
        log.info("%s%s: %s", fn.__name__, a, e)
        return None


def _short_error(e):
    s = str(e).strip() or e.__class__.__name__
    s = s.replace("ERROR: ", "").replace("[youtube] ", "")
    if ": " in s and len(s) > 50:
        s = s.split(": ", 1)[1]
    return s.upper()[:80]
