"""Recording and playback, through PipeWire's ALSA plugin.

Recorder: `arecord -D pipewire` sends 32-bit mono samples on stdout; a thread
reads them, applies the gain (the built-in mic is quiet even with the codec's
PGA at +24 dB, and 32-bit capture keeps the low bits to boost), writes 16-bit
WAV, and keeps a short history of peak levels for the meter. The WAV header is
rewritten every second, so a crash or power cut loses at most a second.

Player: `aplay -D pipewire` fed from a thread, starting at any offset. Pause
stops aplay (sound stops at once) and remembers where it was; resume and seek
start a new aplay there. The position comes from the wall clock.

Both shell out to alsa-utils, so nothing here needs a C extension.
"""

import logging
import os
import signal
import struct
import subprocess
import threading
import time

import numpy as np

log = logging.getLogger("fliprec.audio")

DEVICE = os.environ.get("FLIPREC_ALSA", "pipewire")
CHUNK_S = 1 / 16                # level history: one peak per 1/16 s


# ---- WAV files ---------------------------------------------------------------------

def _header(rate, frames, channels=1, bits=16):
    data = frames * channels * bits // 8
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + data, b"WAVE", b"fmt ", 16, 1,
                       channels, rate, rate * channels * bits // 8, channels * bits // 8, bits,
                       b"data", data)


class WavWriter:
    """16-bit mono WAV whose header is kept up to date while it grows."""

    def __init__(self, path, rate):
        self.path, self.rate, self.frames = path, rate, 0
        self.f = open(path, "wb")
        self.f.write(_header(rate, 0))
        self._patched = time.monotonic()

    def write(self, pcm16):
        self.f.write(pcm16.tobytes())
        self.frames += len(pcm16)
        if time.monotonic() - self._patched > 1.0:
            self.patch()

    def patch(self):
        pos = self.f.tell()
        self.f.seek(0)
        self.f.write(_header(self.rate, self.frames))
        self.f.seek(pos)
        self.f.flush()
        self._patched = time.monotonic()

    def close(self):
        self.patch()
        os.fsync(self.f.fileno())
        self.f.close()


class WavInfo:
    """What's in a WAV file: rate, channels, sample width, where the data starts."""

    def __init__(self, path):
        self.path = path
        self.rate, self.channels, self.width, self.offset, self.frames = 16000, 1, 2, 44, 0
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(12)
            if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
                raise ValueError("NOT A WAV FILE")
            fmt_ok = False
            while True:
                ch = f.read(8)
                if len(ch) < 8:
                    raise ValueError("NO AUDIO DATA")
                cid, n = struct.unpack("<4sI", ch)
                if cid == b"fmt ":
                    fmt = f.read(n + (n & 1))
                    tag, self.channels, self.rate, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
                    self.width = bits // 8
                    if tag not in (1, 0xFFFE) or self.width not in (1, 2, 3, 4):
                        raise ValueError("UNSUPPORTED WAV")
                    fmt_ok = True
                elif cid == b"data":
                    if not fmt_ok:
                        raise ValueError("UNSUPPORTED WAV")
                    self.offset = f.tell()
                    # The size field is wrong in a file that was never closed
                    # (or 0/0xFFFFFFFF from a streaming writer): trust the file size.
                    real = size - self.offset
                    if n == 0 or n > real:
                        n = real
                    self.frames = n // (self.channels * self.width)
                    break
                else:
                    f.seek(n + (n & 1), 1)

    @property
    def seconds(self):
        return self.frames / self.rate if self.rate else 0.0

    def samples(self, start, count):
        """Mono float samples (-1..1) from frame `start`, up to `count` of them."""
        start = max(0, min(self.frames, start))
        count = max(0, min(self.frames - start, count))
        fw = self.channels * self.width
        with open(self.path, "rb") as f:
            f.seek(self.offset + start * fw)
            raw = f.read(count * fw)
        return decode(raw, self.width, self.channels)


def decode(raw, width, channels):
    n = len(raw) // (width * channels) * width * channels
    raw = raw[:n]
    if width == 2:
        a = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif width == 4:
        a = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648
    elif width == 1:
        a = (np.frombuffer(raw, "u1").astype(np.float32) - 128) / 128
    else:
        b = np.frombuffer(raw, "u1").reshape(-1, 3)
        a = ((b[:, 0].astype(np.int32) << 8 | b[:, 1].astype(np.int32) << 16
              | b[:, 2].astype(np.int32) << 24) >> 8).astype(np.float32) / 8388608
    if channels > 1:
        a = a.reshape(-1, channels).mean(axis=1)
    return a


def overview(info, columns):
    """Peak level (0-1) for each of `columns` slices of the file, reading only a
    few short blocks per slice, so an hour-long file costs the same as a short one."""
    out = np.zeros(columns, np.float32)
    if not info.frames:
        return out
    per = info.frames / columns
    block = int(min(per, info.rate // 20)) or 1
    for i in range(columns):
        peak = 0.0
        for j in range(3):
            a = info.samples(int(i * per + j * per / 3), block)
            if len(a):
                peak = max(peak, float(np.abs(a).max()))
        out[i] = peak
    return out


def db(level):
    return 20 * np.log10(max(level, 1e-6))


# ---- recording -------------------------------------------------------------------

class Recorder:
    """One recording at a time. Thread-safe enough for one UI thread."""

    def __init__(self, on_event=None):
        self.on_event = on_event           # called from the reader thread on an error
        self.proc = None
        self.thread = None
        self.writer = None
        self.path = None
        self.paused = False
        self.error = None
        self.levels = []                   # recent peaks, one per CHUNK_S, after gain
        self.peak_hold = (0.0, 0.0)        # (level, when)
        self.clipped_at = -1e9
        self.gain = 1.0
        self.rate = 16000
        self._lock = threading.Lock()
        self._stopping = False

    @property
    def active(self):
        return self.writer is not None

    @property
    def seconds(self):
        w = self.writer
        return w.frames / w.rate if w else 0.0

    def start(self, path, rate, gain_db):
        if self.active:
            return
        self.rate, self.gain = rate, 10 ** (gain_db / 20)
        self.error = None
        self.levels = []
        self.peak_hold = (0.0, 0.0)
        self.paused = False
        self._stopping = False
        self.path = path
        self.writer = WavWriter(path, rate)
        cmd = ["arecord", "-q", "-D", DEVICE, "-f", "S32_LE", "-r", str(rate), "-c", "1", "-t", "raw"]
        log.info("record %s: %s", path, " ".join(cmd))
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         start_new_session=True)
        except OSError as ex:
            self.writer.close()
            os.remove(path)
            self.writer = None
            raise RuntimeError("NO ARECORD: %s" % ex)
        self.thread = threading.Thread(target=self._read, args=(self.proc, self.writer), daemon=True)
        self.thread.start()

    def _read(self, proc, writer):
        chunk = int(self.rate * CHUNK_S) * 4
        try:
            while True:
                raw = proc.stdout.read(chunk)
                if not raw:
                    break
                a = np.frombuffer(raw[:len(raw) // 4 * 4], "<i4").astype(np.float32) / 2147483648
                a *= self.gain
                peak = float(np.abs(a).max()) if len(a) else 0.0
                np.clip(a, -1.0, 1.0, out=a)
                with self._lock:
                    if self.paused:
                        continue
                    if writer is self.writer:
                        writer.write((a * 32767).astype("<i2"))
                    self.levels.append(min(1.0, peak))
                    del self.levels[:-400]
                    t = time.monotonic()
                    if peak >= self.peak_hold[0] or t - self.peak_hold[1] > 1.5:
                        self.peak_hold = (min(1.0, peak), t)
                    if peak >= 0.999:
                        self.clipped_at = t
        except (OSError, ValueError) as ex:          # e.g. the disk is full
            log.error("recording failed: %s", ex)
            self.error = "DISK FULL?" if getattr(ex, "errno", None) == 28 else str(ex)[:60]
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except OSError:
                pass
            if self.on_event:
                self.on_event()
        rc = proc.wait()
        if rc not in (0, -signal.SIGTERM, -signal.SIGINT) and not self._stopping and not self.error:
            err = proc.stderr.read().decode(errors="replace").strip()
            self.error = (err.splitlines() or ["ARECORD FAILED %s" % rc])[-1][:60]
            log.error("arecord exited %s: %s", rc, err)
            if self.on_event:
                self.on_event()

    def pause(self, on):
        with self._lock:
            self.paused = on

    def stop(self):
        """Finish the file; returns (path, seconds) or None."""
        if not self.active:
            return None
        proc, thread = self.proc, self.thread
        self._stopping = True          # arecord exits 1 when killed: not an error
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except OSError:
            pass
        try:
            proc.wait(2)
        except subprocess.TimeoutExpired:
            proc.kill()
        thread.join(2)
        with self._lock:
            w, self.writer = self.writer, None
        w.close()
        self.proc = self.thread = None
        log.info("saved %s %.1fs", w.path, w.frames / w.rate)
        return w.path, w.frames / w.rate

    def discard(self):
        r = self.stop()
        if r:
            try:
                os.remove(r[0])
            except OSError:
                pass


# ---- playback --------------------------------------------------------------------

class Player:
    def __init__(self, on_end=None):
        self.on_end = on_end
        self.info = None
        self.proc = None
        self.thread = None
        self.pos0 = 0.0            # seconds into the file where this run started
        self.t0 = 0.0              # when this run started
        self.playing = False
        self.paused_at = 0.0
        self.error = None
        self._gen = 0

    def load(self, info):
        self.stop()
        self.info = info
        self.paused_at = 0.0

    @property
    def position(self):
        if not self.info:
            return 0.0
        if self.playing:
            return min(self.info.seconds, self.pos0 + time.monotonic() - self.t0)
        return self.paused_at

    def play(self, at=None):
        if not self.info:
            return
        at = self.position if at is None else at
        if at >= self.info.seconds - 0.05:
            at = 0.0
        self._kill()
        info = self.info
        cmd = ["aplay", "-q", "-D", DEVICE, "-t", "raw", "-f", "S16_LE", "-r", str(info.rate),
               "-c", "1"]
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                                         start_new_session=True)
        except OSError as ex:
            self.error = "NO APLAY: %s" % ex
            return
        self.error = None
        self._gen += 1
        self.pos0, self.t0, self.playing = at, time.monotonic(), True
        self.thread = threading.Thread(target=self._feed, args=(self.proc, info, at, self._gen),
                                       daemon=True)
        self.thread.start()

    def _feed(self, proc, info, at, gen):
        frame = int(at * info.rate)
        step = info.rate // 4
        try:
            while frame < info.frames:
                a = info.samples(frame, step)
                if not len(a):
                    break
                proc.stdin.write((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes())
                frame += len(a)
            proc.stdin.close()
        except (OSError, ValueError):
            return                              # stopped: aplay was killed
        proc.wait()
        if gen == self._gen and self.playing:   # reached the end by itself
            self.playing = False
            self.paused_at = 0.0
            if proc.returncode not in (0, None):
                self.error = "APLAY FAILED %s" % proc.returncode
            if self.on_end:
                self.on_end()

    def _kill(self):
        p, self.proc = self.proc, None
        self._gen += 1
        if p:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass
            try:
                p.wait(1)
            except subprocess.TimeoutExpired:
                p.kill()

    def pause(self):
        if self.playing:
            self.paused_at = self.position
            self.playing = False
            self._kill()

    def toggle(self):
        if self.playing:
            self.pause()
        else:
            self.play()

    def seek(self, delta):
        if not self.info:
            return
        at = max(0.0, min(self.info.seconds, self.position + delta))
        if self.playing:
            self.play(at)
        else:
            self.paused_at = at

    def stop(self):
        self.playing = False
        self.paused_at = 0.0
        self._kill()

    def level(self):
        """Peak level near the play position (for the meter while playing)."""
        if not (self.info and self.playing):
            return 0.0
        a = self.info.samples(int(self.position * self.info.rate), self.info.rate // 16)
        return float(np.abs(a).max()) if len(a) else 0.0


# ---- system volume (the PipeWire sink, same as Tunes) --------------------------------

def volume():
    try:
        out = subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], capture_output=True,
                             text=True, timeout=2).stdout
        parts = out.split()
        return float(parts[1]), "[MUTED]" in out
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None, False


def change_volume(step):
    try:
        subprocess.run(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@",
                        "%d%%%s" % (abs(step), "+" if step > 0 else "-")], timeout=2)
        subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"], timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return volume()[0]
