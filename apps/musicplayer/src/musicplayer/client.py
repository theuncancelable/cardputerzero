"""The screen app's side of the daemon socket. Starts the daemon if needed."""

import logging
import os
import socket
import subprocess
import sys
import time

from . import common
from .common import Conn

log = logging.getLogger("musicplayer.client")

SERVICE = "musicplayer.service"


def _connect():
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.connect(common.SOCK)
    except OSError:
        s.close()
        return None
    s.setblocking(False)
    return s


def start_daemon():
    """systemd user service if it's installed, else a detached process."""
    try:
        r = subprocess.run(["systemctl", "--user", "start", SERVICE], timeout=10,
                           capture_output=True, text=True)
        if r.returncode == 0:
            return
        log.info("systemctl: %s", r.stderr.strip())
    except (OSError, subprocess.SubprocessError) as ex:
        log.info("systemctl: %s", ex)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    subprocess.Popen([sys.executable, "-B", "-m", "musicplayer", "--daemon"], env=env,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


class Client:
    def __init__(self):
        self.conn = None
        self.state = {}
        self.queue = None
        self.yt_results = None
        self.on_message = None

    def connect(self, wait=8.0):
        s = _connect()
        if s is None:
            start_daemon()
            t0 = time.monotonic()
            while s is None and time.monotonic() - t0 < wait:
                time.sleep(0.1)
                s = _connect()
        if s is None:
            return False
        self.conn = Conn(s)
        self.send(cmd="hello")
        return True

    @property
    def ok(self):
        return self.conn is not None and not self.conn.closed

    def fileno(self):
        return self.conn.fileno()

    def send(self, **msg):
        if self.ok:
            self.conn.send(msg)

    def read(self):
        """Handle what arrived. Returns True if anything did."""
        if not self.ok:
            return False
        msgs = self.conn.read()
        for m in msgs:
            t = m.get("t")
            if t == "state":
                self.state = m
            elif t == "queue":
                self.queue = m
            elif t == "yt_results":
                self.yt_results = m
        return bool(msgs) or self.conn.closed
