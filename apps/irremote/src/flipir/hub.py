"""Background IR work: a sender thread (a send takes 0.1-0.6 s) and a receiver
thread while a screen listens. Both set the app's wake event so the screen
redraws at once."""

import collections
import os
import queue
import threading
import time

from . import irproto

MERGE = 0.15        # frames closer than this belong to one press (split by the kernel timeout)
ECHO = 0.25         # s after our own send during which received frames are ignored


class Hub:
    def __init__(self, tx=None, rx=None, wake=None):
        self.tx, self.rx = tx, rx
        self.wake = wake or threading.Event()
        self.sending = None          # (button name, i, n) while a send runs
        self.sent_at = -1e9
        self.error = None            # last send error (shown by the remote screen)
        self.got = collections.deque(maxlen=20)   # decoded Signals for the listening screen
        self._q = queue.Queue()
        self._cancel = threading.Event()
        self._toggle = 0
        self._sender = None
        self._listen = None
        self._listeners = 0
        self._lock = threading.Lock()

    # ---- sending

    @property
    def can_send(self):
        return bool(self.tx)

    def send(self, name, codes):
        """Queue codes (one button: one code, or several for a universal remote)."""
        if not self.tx:
            self.error = "NO IR TRANSMITTER"
            return False
        if self.sending:
            return False              # one press at a time: a held key doesn't pile up
        self._toggle ^= 1             # RC5/RC6: a new press flips the toggle bit
        self._cancel.clear()
        self.sending = (name, 0, len(codes))
        self._q.put((name, list(codes), self._toggle))
        if not self._sender:
            self._sender = threading.Thread(target=self._send_loop, daemon=True)
            self._sender.start()
        return True

    def cancel(self):
        self._cancel.set()

    def _send_loop(self):
        from .lirc import Sender
        s = Sender(self.tx)
        while True:
            name, codes, tog = self._q.get()
            self.error = None
            for i, sig in enumerate(codes):
                if self._cancel.is_set():
                    break
                self.sending = (name, i, len(codes))
                self.wake.set()
                try:
                    s.send(sig, tog)
                except irproto.Unsupported as e:
                    self.error = str(e)
                except OSError as e:
                    self.error = "SEND FAILED: %s" % (os.strerror(e.errno) if e.errno else e)
                self.sent_at = time.monotonic()
                if len(codes) > 1:
                    time.sleep(0.12)  # a gap between brands
            self.sending = None
            self.sent_at = time.monotonic()
            self.wake.set()

    # ---- receiving

    @property
    def can_receive(self):
        return bool(self.rx)

    def listen(self, on):
        with self._lock:
            self._listeners += 1 if on else -1
            if self._listeners > 0 and not self._listen and self.rx:
                self._stop = threading.Event()
                self._listen = threading.Thread(target=self._recv_loop, args=(self._stop,),
                                                daemon=True)
                self._listen.start()
            elif self._listeners <= 0 and self._listen:
                self._listeners = 0
                self._stop.set()
                self._listen = None
        self.got.clear()

    def _recv_loop(self, stop):
        from .lirc import Receiver
        try:
            r = Receiver(self.rx)
        except OSError as e:
            self.error = "RECEIVER: %s" % os.strerror(e.errno or 0)
            self.wake.set()
            return
        pending, last = None, 0.0
        try:
            while not stop.is_set():
                for f in r.poll(0.05):
                    t = time.monotonic()
                    if self.sending or t - self.sent_at < ECHO or irproto.is_repeat(f):
                        continue
                    if pending and t - last < MERGE:
                        if not irproto.decode(pending).raw:
                            last = t          # repeats of a known code (Sony sends 3+)
                            continue
                        if len(pending) < 600:
                            # One press the kernel split in parts (long frames, aircons):
                            # keep it whole as raw, with the gap between.
                            gap = int((t - last) * 1e6 - sum(f))
                            pending = pending + [max(gap, 15000)] + f
                    else:
                        if pending:
                            self._emit(pending)
                        pending = f
                    last = t
                if pending and time.monotonic() - last >= MERGE:
                    self._emit(pending)
                    pending = None
        finally:
            r.close()

    def _emit(self, frame):
        sig = irproto.decode(frame)
        sig.at = time.time()
        self.got.append(sig)
        self.wake.set()

    def take(self):
        """The signals received since the last call."""
        out = []
        while self.got:
            out.append(self.got.popleft())
        return out
