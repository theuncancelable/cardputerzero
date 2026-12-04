"""Paths and the JSON-lines protocol shared by the player daemon and the screen app."""

import json
import os

UID = os.getuid()
RUNTIME = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % UID, "musicplayer")
SOCK = os.path.join(RUNTIME, "ctl.sock")
MPV_SOCK = os.path.join(RUNTIME, "mpv.sock")
STATE_DIR = os.path.expanduser("~/.local/state/musicplayer")
STATE_FILE = os.path.join(STATE_DIR, "state.json")
LOG_DIR = os.path.expanduser("~/.cache/musicplayer")
DATA_DIR = os.path.expanduser("~/.local/share/musicplayer")
MUSIC_DIR = os.path.expanduser("~/Music")

AUDIO_EXT = {".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".mp4", ".aac", ".wav",
             ".wma", ".aiff", ".aif", ".ape", ".mka", ".webm", ".alac", ".wv"}




def is_audio(name):
    return os.path.splitext(name)[1].lower() in AUDIO_EXT


class Conn:
    """A non-blocking socket carrying one JSON object per line."""

    def __init__(self, sock):
        self.sock = sock
        self.inbuf = b""
        self.outbuf = b""
        self.closed = False

    def fileno(self):
        return self.sock.fileno()

    def send(self, obj):
        if self.closed:
            return
        self.outbuf += json.dumps(obj, separators=(",", ":")).encode() + b"\n"
        self.flush()

    def flush(self):
        while self.outbuf and not self.closed:
            try:
                n = self.sock.send(self.outbuf)
            except BlockingIOError:
                return
            except OSError:
                self.close()
                return
            self.outbuf = self.outbuf[n:]

    def read(self):
        """Messages that have arrived; [] if none. Sets .closed at EOF."""
        try:
            data = self.sock.recv(65536)
        except BlockingIOError:
            return []
        except OSError:
            data = b""
        if not data:
            self.close()
            return []
        self.inbuf += data
        out = []
        while b"\n" in self.inbuf:
            line, self.inbuf = self.inbuf.split(b"\n", 1)
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
        return out

    def close(self):
        if not self.closed:
            self.closed = True
            try:
                self.sock.close()
            except OSError:
                pass
