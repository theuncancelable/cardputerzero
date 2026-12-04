"""mpv on the HDMI port, driven over its JSON IPC socket.

mpv draws straight to the TV through DRM/KMS on card0 (the LCD is card1), with
no desktop. Video is decoded by the Pi's hardware H.264 decoder
(bcm2835-codec, V4L2 M2M) and the decoded frames go to the GPU without a
copy (see README for the measurements behind the options).

One mpv runs while something is playing (or queued) and quits when playback
is stopped, so it holds no memory or HDMI output while the app is just browsing.
"""

import json
import logging
import os
import socket
import subprocess
import threading
import time

log = logging.getLogger("tvbox.player")

RUNTIME = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
SOCK = os.path.join(RUNTIME, "tvbox-mpv.sock")
HDMI_AUDIO = "alsa/hdmi:CARD=vc4hdmi,DEV=0"

OBSERVE = ["time-pos", "duration", "pause", "volume", "mute", "paused-for-cache", "idle-active",
           "demuxer-cache-duration", "frame-drop-count", "decoder-frame-drop-count",
           "estimated-vf-fps", "video-params/w", "video-params/h", "container-fps",
           "hwdec-current", "eof-reached", "seeking", "core-idle"]


def mpv_args(audio="tv", volume=80, hwdec="v4l2m2m", mode="1280x720"):
    """mpv's options. Measured on the device (README): zero-copy hardware decode
    (v4l2m2m, not v4l2m2m-copy) and a 720p HDMI mode with two scanout buffers
    keep 720p60 at ~26% of one core with no drops and use the least CMA memory
    (the 64 MB pool is shared by the decoder and the display, and 1080p doesn't fit)."""
    args = [
        "mpv", "--no-config", "--idle=yes", "--force-window=yes", "--no-terminal",
        "--input-ipc-server=" + SOCK, "--ytdl=no",
        # Straight to the TV: DRM/KMS on the vc4 HDMI card, no desktop.
        "--vo=gpu", "--gpu-context=drm", "--drm-device=/dev/dri/card0",
        "--drm-mode=" + mode, "--swapchain-depth=2",
        "--hwdec=" + hwdec, "--vd-lavc-threads=2",
        "--video-sync=audio", "--framedrop=vo",
        # Keep buffers small: only ~350 MB of RAM in all.
        "--cache=yes", "--demuxer-max-bytes=24MiB", "--demuxer-max-back-bytes=6MiB",
        "--demuxer-readahead-secs=20", "--cache-pause-wait=2",
        "--volume=%d" % volume, "--volume-max=130",
        "--osd-level=1", "--osd-duration=1500", "--osd-font-size=44", "--osd-bar-h=2.5",
        "--osd-playing-msg=${media-title}", "--osd-playing-msg-duration=3500",
        "--keep-open=no", "--reset-on-next-file=pause",
        "--network-timeout=20",
        # Ride out a flaky uplink: reconnect dropped HTTP streams instead of stopping.
        "--stream-lavf-o=reconnect=1,reconnect_streamed=1,reconnect_on_network_error=1,reconnect_delay_max=8",
    ]
    if audio == "tv":
        args += ["--ao=alsa", "--audio-device=" + HDMI_AUDIO]
    return args


def tv_connected():
    """Whether the HDMI port sees a display (mpv can't start without one)."""
    try:
        with open("/sys/class/drm/card0-HDMI-A-1/status") as f:
            return f.read().strip() != "disconnected"
    except OSError:
        return True               # can't tell: let mpv try


def display_modes():
    """The HDMI display's modes, e.g. ["1920x1080", "1280x720", ...] (from its EDID).

    A display whose EDID can't be read (no DDC through an adapter, or asleep)
    only gets the kernel's fallback modes, up to 1024x768."""
    try:
        with open("/sys/class/drm/card0-HDMI-A-1/modes") as f:
            return [m.strip() for m in f if m.strip()]
    except OSError:
        return []


def cma_total_mb():
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("CmaTotal:"):
                return int(line.split()[1]) // 1024
    except OSError:
        pass
    return 0


def edl(video_url, audio_url):
    """One mpv 'file' that plays a separate video and audio stream together."""
    def part(u):
        return "%%%d%%%s" % (len(u.encode()), u)
    if not audio_url:
        return video_url
    return "edl://!no_clip;!no_chapters;" + part(video_url) + ";!new_stream;!no_clip;!no_chapters;" + part(audio_url)


class Player:
    """mpv process + IPC. Property changes land in .props; events go to on_event(name, data)."""

    def __init__(self, on_event=None):
        self.on_event = on_event or (lambda name, data: None)
        self.proc = None
        self.sock = None
        self.props = {}
        self._rid = 0
        self._pending = {}
        self._wlock = threading.Lock()
        self._start_lock = threading.Lock()
        self.audio = "tv"
        self.volume = 80
        self.mode = "1280x720"         # HDMI mode; "preferred" for the TV's own choice
        self.started_at = 0.0
        self.last_error = ""

    # ---- process -----------------------------------------------------------------

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None and self.sock is not None

    def start(self):
        with self._start_lock:
            self._start()

    def _start(self):
        if self.running:
            return
        if not tv_connected():
            raise RuntimeError("NO TV: PLUG IN HDMI")
        self.stop_process()
        try:
            os.unlink(SOCK)
        except FileNotFoundError:
            pass
        log_path = os.path.expanduser("~/.cache/tvbox/mpv.log")
        mode = self.mode if self.mode in display_modes() or not display_modes() else "preferred"
        if mode != self.mode:
            log.info("display doesn't offer %s (modes: %s): using its preferred mode", self.mode,
                     ", ".join(display_modes()[:4]))
        args = mpv_args(self.audio, self.volume, mode=mode) + ["--log-file=" + log_path,
                                                                     "--msg-level=all=warn"]
        log.info("starting mpv: %s", " ".join(args))
        self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
        self.started_at = time.monotonic()
        # mpv can take 15-30 s to open its socket while yt-dlp/Deno run and the
        # system swaps (measured), so wait generously.
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError("MPV EXITED (%s)" % self.proc.returncode)
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(SOCK)
                self.sock = s
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.stop_process()
            raise RuntimeError("MPV DIDN'T START")
        self.props = {}
        threading.Thread(target=self._reader, daemon=True, name="mpv-ipc").start()
        for i, name in enumerate(OBSERVE):
            self.command("observe_property", i + 1, name)

    def stop_process(self):
        if self.sock is not None:
            try:
                self.command("quit")
            except OSError:
                pass
        if self.proc is not None:
            try:
                self.proc.wait(3)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(2)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.proc = None
        self.sock = None
        self.props = {}

    # ---- IPC ---------------------------------------------------------------------

    def _send(self, obj):
        data = (json.dumps(obj) + "\n").encode()
        with self._wlock:
            if self.sock is None:
                raise OSError("mpv not running")
            self.sock.sendall(data)

    def command(self, *args, wait=False, timeout=3):
        self._rid += 1
        rid = self._rid
        ev = threading.Event() if wait else None
        if wait:
            self._pending[rid] = [ev, None]
        self._send({"command": list(args), "request_id": rid})
        if wait:
            ev.wait(timeout)
            return self._pending.pop(rid, [None, None])[1]

    def named(self, **cmd):
        self._send({"command": cmd})

    def set(self, name, value):
        self.command("set_property", name, value)

    def _reader(self):
        buf = b""
        sock = self.sock
        while True:
            try:
                chunk = sock.recv(65536)
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                self._handle(msg)
        if sock is self.sock:
            log.info("mpv IPC closed")
            self.on_event("mpv-exit", None)

    def _handle(self, msg):
        ev = msg.get("event")
        if ev == "property-change":
            self.props[msg.get("name")] = msg.get("data")
            return
        if ev:
            self.on_event(ev, msg)
            return
        rid = msg.get("request_id")
        if rid in self._pending:
            self._pending[rid][1] = msg
            self._pending[rid][0].set()

    # ---- playback ----------------------------------------------------------------

    def load(self, stream, start=0):
        self.start()
        url = edl(stream.video_url, stream.audio_url)
        opts = {"force-media-title": stream.title, "user-agent": stream.user_agent, "pause": "no"}
        if start:
            opts["start"] = "%d" % start
        self.named(name="loadfile", url=url, flags="replace", options=opts)

    def show_text(self, text, ms=60000):
        if self.running:
            self.command("show-text", text, ms)

    def toggle_pause(self):
        self.command("cycle", "pause")

    def seek(self, secs):
        self.command("seek", secs, "relative+keyframes")

    def seek_to(self, secs):
        self.command("seek", secs, "absolute")

    def add_volume(self, d):
        self.volume = max(0, min(130, int(round((self.props.get("volume") or self.volume) + d))))
        self.set("volume", self.volume)

    def stop(self):
        """Stop the current video but keep mpv (and the TV picture) for the next one."""
        if self.running:
            self.command("stop")
