"""YouTube audio for the daemon: search, and download into ~/Music/YouTube.

Downloads, not streams: a file plays offline, survives a lossy Wi-Fi, and
the CPU only works once (yt-dlp solves YouTube's JavaScript challenge with
Node, ~10 s per video on the CM0). Finished files are ordinary local music.

yt-dlp runs as a child process whose output the daemon's poll loop reads, so
nothing blocks and downloads carry on after the screen app closes. One
download at a time; the rest wait in a queue.
"""

import json
import logging
import os
import re
import shutil
import signal
import subprocess
import time

from . import common

log = logging.getLogger("musicplayer.youtube")

YT_DIR = os.path.join(common.MUSIC_DIR, "YouTube")
SEARCH_COUNT = 15
# Node is already on this image; the challenge-solver scripts (yt-dlp "ejs")
# come from yt-dlp's GitHub releases on first use and are cached.
YTDLP_COMMON = ["--js-runtimes", "node", "--remote-components", "ejs:github",
                "--no-warnings", "--socket-timeout", "20", "--retries", "5"]


def ytdlp():
    return shutil.which("yt-dlp")


def find_downloaded(vid):
    try:
        for name in os.listdir(YT_DIR):
            if "[%s]" % vid in name and common.is_audio(name):
                return os.path.join(YT_DIR, name)
    except OSError:
        pass
    return None


class Proc:
    """A child process whose stdout lines reach on_line via the daemon's poll loop."""

    def __init__(self, d, args, on_line, on_exit):
        self.d = d
        self.on_line, self.on_exit = on_line, on_exit
        self.buf = b""
        self.err = []
        # Downloads (yt-dlp + Node) run at the lowest CPU and disk priority, so
        # they can't take time from the music that's playing.
        prefix = []
        if shutil.which("nice"):
            prefix += ["nice", "-n", "19"]
        if shutil.which("ionice"):
            prefix += ["ionice", "-c", "3"]
        self.p = subprocess.Popen(prefix + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, start_new_session=True,
                                  cwd=os.path.expanduser("~"))
        self.fd = self.p.stdout.fileno()
        os.set_blocking(self.fd, False)
        d.watch_fd(self.fd, self._readable)

    def _readable(self):
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if data:
            self.buf += data.replace(b"\r", b"\n")
            while b"\n" in self.buf:
                line, self.buf = self.buf.split(b"\n", 1)
                text = line.decode("utf-8", "replace")
                if text.strip():
                    self.err = (self.err + [text])[-20:]
                    self.on_line(text)
            return
        self.d.unwatch_fd(self.fd)
        self.p.stdout.close()
        try:
            rc = self.p.wait(5)
        except subprocess.TimeoutExpired:
            self.p.kill()
            rc = self.p.wait()
        self.on_exit(rc)

    def kill(self):
        if self.p.poll() is None:
            try:
                os.killpg(self.p.pid, signal.SIGTERM)
            except OSError:
                pass


class YouTube:
    def __init__(self, d):
        self.d = d
        self.search_proc = None
        self.query = ""
        self.results = []           # [{id, title, channel, duration, live}]
        self.search_error = ""
        self.jobs = []              # downloads, newest last
        self.current = None         # the job downloading now
        self.proc = None

    @property
    def available(self):
        return ytdlp() is not None

    # -- search --

    def search(self, query):
        query = " ".join(query.split())[:120]
        if not query or not self.available:
            return
        if self.search_proc:
            self.search_proc.kill()
        self.query, self.results, self.search_error = query, [], ""
        out = []

        def line(text):
            if text.startswith("{"):
                out.append(text)

        def done(rc):
            self.search_proc = None
            try:
                data = json.loads(out[-1]) if out else {}
            except ValueError:
                data = {}
            items = []
            for e in data.get("entries") or []:
                if not e or not e.get("id"):
                    continue
                items.append({"id": e["id"], "title": e.get("title") or e["id"],
                              "channel": e.get("channel") or e.get("uploader") or "",
                              "duration": e.get("duration"),
                              "live": e.get("live_status") in ("is_live", "is_upcoming")
                              or (e.get("duration") is None)})
            self.results = items
            if not items:
                self.search_error = "NO RESULTS" if rc == 0 else "SEARCH FAILED (NETWORK?)"
            log.info("search %r: %d results (rc %s)", query, len(items), rc)
            self.d.broadcast_extra({"t": "yt_results", "query": self.query, "items": self.results,
                                    "error": self.search_error})
            self.d.changed()

        args = [ytdlp(), "--flat-playlist", "-J", "--no-warnings", "--socket-timeout", "20",
                "ytsearch%d:%s" % (SEARCH_COUNT, query)]
        self.search_proc = Proc(self.d, args, line, done)
        log.info("search %r", query)
        self.d.changed()

    # -- downloads --

    def download(self, item, play=True):
        """Queue a download (or play it right away if it's already here)."""
        vid = item.get("id")
        if not vid or item.get("live"):
            self.d.error("LIVE STREAMS CAN'T BE SAVED")
            return
        path = find_downloaded(vid)
        if path:
            if play:
                self._play(path)
            return
        for j in self.jobs:
            if j["id"] == vid and j["status"] in ("queued", "downloading"):
                j["play"] = j["play"] or play
                return
        self.jobs.append({"id": vid, "title": item.get("title") or vid,
                          "channel": item.get("channel") or "", "status": "queued",
                          "pct": 0, "path": None, "play": play, "at": time.time()})
        self.jobs = self.jobs[-30:]
        self._next()
        self.d.changed()

    def cancel(self, vid):
        for j in self.jobs:
            if j["id"] == vid and j["status"] == "queued":
                j["status"] = "cancelled"
        if self.current and self.current["id"] == vid and self.proc:
            self.proc.kill()
            self.current["status"] = "cancelled"
        self.d.changed()

    def _next(self):
        if self.current:
            return
        job = next((j for j in self.jobs if j["status"] == "queued"), None)
        if not job:
            return
        os.makedirs(YT_DIR, exist_ok=True)
        job["status"] = "downloading"
        self.current = job
        tail = []
        args = [ytdlp(), *YTDLP_COMMON, "-f", "bestaudio[ext=m4a]/bestaudio",
                "--no-playlist", "--embed-metadata", "--no-mtime",
                "--parse-metadata", "%(channel,uploader|)s:%(meta_artist)s",
                "-o", os.path.join(YT_DIR, "%(title).90B [%(id)s].%(ext)s"),
                "--newline", "--progress",
                "--progress-template", "download:PCT %(progress._percent_str)s",
                "--print", "after_move:FILE %(filepath)s",
                "https://www.youtube.com/watch?v=" + job["id"]]

        def line(text):
            m = re.match(r"PCT\s+([\d.]+)%", text.strip())
            if m:
                pct = int(float(m.group(1)))
                if pct != job["pct"]:
                    job["pct"] = pct
                    self.d.changed()
            elif text.startswith("FILE "):
                job["path"] = text[5:].strip()
            elif "ERROR" in text:
                job["error"] = text.split("ERROR:", 1)[-1].strip()[:80]
            else:
                tail.append(text)
                del tail[:-5]

        def done(rc):
            self.proc = None
            self.current = None
            if job["status"] == "cancelled":
                pass
            elif rc == 0 and job["path"] and os.path.exists(job["path"]):
                job["status"], job["pct"] = "done", 100
                log.info("downloaded %s", job["path"])
                if job["play"]:
                    self._play(job["path"])
            else:
                job["status"] = "error"
                log.warning("download %s failed (rc %s): %s", job["id"], rc,
                            job.get("error") or " | ".join(tail))
                self.d.error("DOWNLOAD FAILED: " + (job.get("error") or "SEE LOG")[:40])
            self.d.changed()
            self._next()

        log.info("download %s %r", job["id"], job["title"])
        self.proc = Proc(self.d, args, line, done)
        self.d.changed()

    def _play(self, path):
        """Play the YouTube folder, starting at this file (newest downloads first)."""
        try:
            files = [os.path.join(YT_DIR, n) for n in os.listdir(YT_DIR) if common.is_audio(n)]
        except OSError:
            files = [path]
        files.sort(key=lambda p: -os.path.getmtime(p) if os.path.exists(p) else 0)
        start = files.index(path) if path in files else 0
        self.d.local.play_files(files, start)
        self.d.active = self.d.local

    # -- state --

    def public(self):
        jobs = [{k: j.get(k) for k in ("id", "title", "status", "pct", "error")}
                for j in self.jobs if j["status"] in ("queued", "downloading", "error", "done")]
        return {"available": self.available, "searching": self.search_proc is not None,
                "query": self.query, "jobs": jobs[-12:]}

    def shutdown(self):
        for p in (self.search_proc, self.proc):
            if p:
                p.kill()
