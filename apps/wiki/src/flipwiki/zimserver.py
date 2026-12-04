"""libzim in a process of its own.

python3-libzim holds Python's GIL while it works, and on all of English Wikipedia
(19 M entries) opening the file takes 10-16 s and a short title search seconds.
In the app's own process that froze the screen and the keyboard. So the app
starts this helper instead (`python3 -m flipwiki.zimserver FILE`):

- quick calls (an article's HTML, a random page, the main page) are answered by
  the helper itself, in a few hundredths of a second;
- searches and quick answers run in a fork of the helper (cheap: the open
  archive is shared copy-on-write), which is killed as soon as a newer one comes,
  so typing never waits behind a search for an old prefix.

Messages both ways are a 4-byte length plus a pickle.
"""

import glob
import logging
import os
import pickle
import select
import signal
import struct
import subprocess
import sys
import threading

log = logging.getLogger("flipwiki.zimserver")
_HEAD = struct.Struct(">I")


def run_op(book, op, arg):
    """The slow jobs, run in a forked helper (or directly, for previews)."""
    if op == "search":
        return book.search(arg)
    if op == "answer":
        from . import answer
        return answer.find(book, arg) or False
    raise ValueError(op)


def _pack(obj):
    data = pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
    return _HEAD.pack(len(data)) + data


def _write_all(fd, data):
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


# ---------------------------------------------------------------------------
# The helper process


def serve(path):
    from .zimlib import Book

    out = os.dup(1)
    os.dup2(2, 1)                      # nothing stray may reach the message pipe
    send = lambda obj: _write_all(out, _pack(obj))
    try:
        book = Book(path)
    except Exception as ex:
        log.exception("open %s", path)
        send(("ready", None, str(ex)))
        return 1
    send(("ready", dict(title=book.title, count=book.count, has_fulltext=book.has_fulltext,
                        has_titles=book.has_titles), None))

    job = None                         # [pid, read fd, message id, bytearray]

    def stop_job():
        nonlocal job
        if job:
            try:
                os.kill(job[0], signal.SIGKILL)
            except OSError:
                pass
            os.waitpid(job[0], 0)
            os.close(job[1])
            job = None

    def start_job(mid, op, arg):
        nonlocal job
        stop_job()
        r, w = os.pipe()
        pid = os.fork()
        if pid == 0:                   # the search itself
            try:
                os.close(r)
                try:
                    value = run_op(book, op, arg)
                except Exception as ex:
                    value = RuntimeError("%s: %s" % (type(ex).__name__, ex))
                _write_all(w, pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL))
            finally:
                os._exit(0)
        os.close(w)
        job = [pid, r, mid, bytearray()]

    def quick(mid, op, args):
        try:
            if op == "content":
                got = book.content(*args)
                value = None if got is None else (got[0], got[1], bytes(got[2]), got[3])
            elif op in ("random", "main_path", "exact"):
                value = getattr(book, op)(*args)
            else:
                raise ValueError(op)
            send(("ok", mid, value))
        except Exception as ex:
            log.exception("%s %r", op, args)
            send(("err", mid, "%s: %s" % (type(ex).__name__, ex)))

    inbuf = bytearray()
    try:
        while True:
            fds = [0] + ([job[1]] if job else [])
            ready, _, _ = select.select(fds, [], [])
            if 0 in ready:
                chunk = os.read(0, 65536)
                if not chunk:          # the app has gone
                    break
                inbuf += chunk
                while len(inbuf) >= 4:
                    (n,) = _HEAD.unpack_from(inbuf)
                    if len(inbuf) < 4 + n:
                        break
                    mid, op, args = pickle.loads(bytes(inbuf[4:4 + n]))
                    del inbuf[:4 + n]
                    if op in ("search", "answer"):
                        start_job(mid, op, args)
                    elif op == "cancel":
                        stop_job()
                    else:
                        quick(mid, op, args)
            if job and job[1] in ready:
                chunk = os.read(job[1], 65536)
                if chunk:
                    job[3] += chunk
                else:
                    data, mid = bytes(job[3]), job[2]
                    stop_job()
                    try:
                        value = pickle.loads(data)
                    except Exception:
                        value = RuntimeError("the search stopped")
                    send(("job", mid, value))
    finally:
        stop_job()
    return 0


# ---------------------------------------------------------------------------
# The app's side


class RemoteBook:
    """A ZIM file opened by a helper process; the same calls as zimlib.Book.

    `ready` turns true once the helper has the file open (`error` if it couldn't).
    Slow jobs: submit() one (a newer one replaces it), then take() its result."""

    def __init__(self, path, wake=None):
        self.path = path
        self.name = os.path.basename(path)
        self.title = os.path.splitext(self.name)[0]
        self.size = os.path.getsize(path)
        self.count = 0
        self.has_titles = self.has_fulltext = False
        self.ready = False
        self.error = None
        self.wake = wake
        self._cv = threading.Condition()
        self._send_lock = threading.Lock()
        self._replies = {}
        self._next = 0
        self._job = None               # (message id, tag)
        self._result = None
        self.dead = False
        pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(p for p in (pkg_parent, env.get("PYTHONPATH")) if p)
        # A small dirent lookup table: libzim fills it with ~2 random reads per entry
        # at open (1024 entries: ~6 s on a cold SD card; 128: ~1 s, lookups ~20 ms).
        env.setdefault("ZIM_DIRENTLOOKUPCACHE", "128")
        cmd = [sys.executable, "-B", "-m", "flipwiki.zimserver", path]
        # native/nopopulate.c, preloaded through the dynamic loader itself (Debian's
        # python3 here has a file capability, so LD_PRELOAD would be ignored).
        shim = os.path.join(pkg_parent, "nopopulate.so")
        loader = sorted(glob.glob("/lib/ld-linux-*.so.1"))
        if os.path.exists(shim) and loader:
            cmd = [loader[0], "--preload", shim] + cmd
        self.proc = subprocess.Popen(cmd,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env,
                                     close_fds=True)
        threading.Thread(target=self._read, daemon=True).start()

    def _poke(self):
        if self.wake:
            self.wake.set()

    def _read(self):
        f = self.proc.stdout
        try:
            while True:
                head = f.read(4)
                if len(head) < 4:
                    break
                (n,) = _HEAD.unpack(head)
                kind, a, b = pickle.loads(f.read(n))
                with self._cv:
                    if kind == "ready":
                        if a:
                            self.title = a["title"] or self.title
                            self.count = a["count"]
                            self.has_titles, self.has_fulltext = a["has_titles"], a["has_fulltext"]
                            self.ready = True
                        else:
                            self.error = b or "can't open"
                    elif kind in ("ok", "err"):
                        self._replies[a] = (kind, b)
                    elif kind == "job" and self._job and self._job[0] == a:
                        self._result = (self._job[1], b)
                        self._job = None
                    self._cv.notify_all()
                self._poke()
        except Exception:
            log.exception("reading from the helper")
        with self._cv:
            self.dead = True
            if not self.ready and not self.error:
                self.error = "the helper stopped"
            self._job = None
            self._cv.notify_all()
        self._poke()

    def _send(self, op, args):
        with self._cv:
            self._next += 1
            mid = self._next
        with self._send_lock:
            self.proc.stdin.write(_pack((mid, op, args)))
            self.proc.stdin.flush()
        return mid

    def _call(self, op, *args, timeout=30):
        if not self.ready or self.dead:
            return None
        mid = self._send(op, args)
        with self._cv:
            self._cv.wait_for(lambda: mid in self._replies or self.dead, timeout)
            kind, value = self._replies.pop(mid, ("err", "no reply from the helper"))
        if kind == "err":
            raise RuntimeError(value)
        return value

    # ---- quick calls ----

    def content(self, path):
        got = self._call("content", path)
        return None if got is None else (got[0], got[1], memoryview(got[2]), got[3])

    def random(self):
        return self._call("random")

    def exact(self, q):
        return self._call("exact", q) or []

    def main_path(self):
        return self._call("main_path")

    # ---- slow jobs ----

    def submit(self, tag, op, arg):
        mid = self._send(op, arg)
        with self._cv:
            self._job, self._result = (mid, tag), None

    def busy(self, kind=None):
        j = self._job
        return bool(j) and (kind is None or j[1][0] == kind)

    def take(self):
        with self._cv:
            r, self._result = self._result, None
            return r

    def cancel(self):
        if self._job:
            self._job = None
            self._send("cancel", None)

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=1)
        except Exception:
            self.proc.kill()


def main():
    log_dir = os.path.expanduser("~/.cache/flipwiki")
    os.makedirs(log_dir, exist_ok=True)
    logging.basicConfig(filename=os.path.join(log_dir, "flipwiki.log"), level=logging.INFO,
                        format="%(asctime)s helper: %(message)s")
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    return serve(sys.argv[1])


if __name__ == "__main__":
    sys.exit(main())
