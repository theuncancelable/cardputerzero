"""The app's side of the SymPy worker: start it early, ask without blocking,
give up (kill it) when a question takes too long or is cancelled.

Brain(inline=True) answers in-process instead (previews, tests)."""

import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time

TIMEOUT = 25.0          # seconds before a question is abandoned and the worker restarted

log = logging.getLogger("calculator.brain")


class Brain:
    def __init__(self, inline=False):
        self.inline = inline
        self.proc = None
        self.ready = False
        self.out = queue.Queue()
        self.pending = None          # (id, asked at)
        self.next_id = 0
        self.result = None           # ("ok", Answer) / ("err", text) for inline mode

    # ---- the worker process -------------------------------------------------

    def warm(self):
        """Start the worker now so SymPy is loaded by the time it's needed."""
        if self.inline or (self.proc and self.proc.poll() is None):
            return
        env = dict(os.environ)
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env["PYTHONPATH"] = here + os.pathsep + env.get("PYTHONPATH", "")
        self.proc = subprocess.Popen([sys.executable, "-B", "-m", "calculator.worker"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1, env=env)
        self.ready = False
        out, proc = self.out, self.proc

        def reader():
            for line in proc.stdout:
                try:
                    out.put((proc, json.loads(line)))
                except ValueError:
                    pass
            out.put((proc, {"dead": True}))
        threading.Thread(target=reader, daemon=True).start()
        log.info("worker started (pid %d)", self.proc.pid)

    def kill(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            log.info("worker killed")
        self.proc = None
        self.ready = False
        self.pending = None

    # ---- questions ------------------------------------------------------------

    def ask(self, text, ans):
        ans_s = "%d/%d" % (ans.numerator, ans.denominator)
        if self.inline:
            from .calc import CalcError
            from .smart import answer
            try:
                self.result = ("ok", answer(text, ans))
            except CalcError as err:
                self.result = ("err", str(err))
            return
        self.warm()
        self.next_id += 1
        self.pending = (self.next_id, time.monotonic())
        self.proc.stdin.write(json.dumps({"id": self.next_id, "q": text, "ans": ans_s}) + "\n")
        self.proc.stdin.flush()

    @property
    def thinking(self):
        return self.pending is not None

    def cancel(self):
        if self.pending:
            self.kill()             # the only way to stop SymPy mid-sum

    def poll(self):
        """("ok", Answer) / ("err", text) when an answer is in, else None."""
        from .smart_types import answer_from_json
        if self.inline:
            r, self.result = self.result, None
            return r
        while True:
            try:
                proc, msg = self.out.get_nowait()
            except queue.Empty:
                break
            if proc is not self.proc:
                continue                       # a killed worker's leftovers
            if msg.get("ready"):
                self.ready = True
            elif msg.get("dead"):
                was = self.pending
                self.proc, self.ready, self.pending = None, False, None
                if was:
                    return ("err", "WORKER STOPPED: TRY AGAIN")
            elif self.pending and msg.get("id") == self.pending[0]:
                self.pending = None
                if "ok" in msg:
                    return ("ok", answer_from_json(msg["ok"]))
                return ("err", msg.get("err", "CAN'T DO THAT ONE"))
        if self.pending and time.monotonic() - self.pending[1] > TIMEOUT:
            self.kill()
            return ("err", "GAVE UP: TOOK OVER %d S" % TIMEOUT)
        return None

    def close(self):
        self.kill()
