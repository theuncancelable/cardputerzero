"""The timers themselves: one JSON file that the app and the background helper share.

  ~/.local/share/fliptimer/state.json    countdowns, stopwatch, pomodoro, recent events
  ~/.local/share/fliptimer/state.lock    flock held while anyone reads-modifies-writes it
  ~/.local/share/fliptimer/helper.lock   flock held by the running helper (its pid inside)

Times are wall-clock seconds (time.time()), because two processes share them.
The helper (helper.py) owns firing while the app is closed; the app fires too
while it's open, whoever gets there first. Firing = tick(): due countdowns go
to "done", the pomodoro moves to its next phase, and an event is logged. The
app shows events with a banner and the device chime; the helper chimes only
when no app is watching (state["viewer"]), so nothing rings twice.

Pure standard library: the helper imports this and must stay small (no numpy).
"""

import contextlib
import fcntl
import json
import os
import re
import signal
import subprocess
import time

DIR = os.environ.get("FLIPTIMER_DIR") or os.path.expanduser("~/.local/share/fliptimer")
MAX_TIMERS = 8
MAX_LAPS = 99
EVENTS_KEPT = 12

POMO_DEFAULTS = {"work": 25 * 60, "short": 5 * 60, "long": 15 * 60, "every": 4}


def empty():
    return {
        "timers": [],
        "next_id": 1,
        "watch": {"run": False, "t0": 0.0, "acc": 0.0, "laps": []},
        "pomo": dict(POMO_DEFAULTS, phase="work", state="idle", end=None, left=POMO_DEFAULTS["work"],
                     count=0, today=0, day=""),
        "events": [],
        "viewer": None,
    }


# ---- durations ------------------------------------------------------------------

def parse_duration(s):
    """Seconds from what someone typed, or None.
    "5" -> 5 min, "4:30" -> 4 min 30 s, "1:20:00", "1h20m", "90s", "2m30s", "1.5h"."""
    s = s.strip().lower().replace(" ", "")
    if not s:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", s):
        v = float(s) * 60
    elif re.fullmatch(r"\d+(:\d{1,2}){1,2}", s):
        parts = [int(p) for p in s.split(":")]
        if any(p >= 60 for p in parts[1:]):
            return None
        v = 0
        for p in parts:
            v = v * 60 + p
    else:
        m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?:in)?)?(?:(\d+)s)?", s)
        if not m or not any(m.groups()):
            return None
        h, mi, se = (float(g) if g else 0 for g in m.groups())
        v = h * 3600 + mi * 60 + se
    v = int(round(v))
    return v if 1 <= v <= 24 * 3600 - 1 else None


def fmt(sec, tenths=False):
    """M:SS, H:MM:SS; with tenths M:SS.T (under an hour)."""
    sec = max(0.0, sec)
    if tenths and sec < 3600:
        t = int(sec * 10)
        return "%d:%02d.%d" % (t // 600, t // 10 % 60, t % 10)
    s = int(sec)
    if s >= 3600:
        return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60)
    return "%d:%02d" % (s // 60, s % 60)


def short_name(sec):
    """A default name for a typed duration: 90 -> "1M 30S", 3600 -> "1 HOUR"."""
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    if h and not m and not s:
        return "%d HOUR%s" % (h, "" if h == 1 else "S")
    out = []
    if h:
        out.append("%dH" % h)
    if m:
        out.append("%dM" % m if (h or s) else "%d MIN" % m)
    if s:
        out.append("%dS" % s if (h or m) else "%d SEC" % s)
    return " ".join(out)


# ---- the rules ------------------------------------------------------------------

def remaining(t, now):
    if t["state"] == "run":
        return max(0.0, t["end"] - now)
    if t["state"] == "done":
        return 0.0
    return t["left"]


def pomo_remaining(p, now):
    if p["state"] == "run":
        return max(0.0, p["end"] - now)
    return p["left"]


def watch_elapsed(w, now):
    return w["acc"] + (max(0.0, now - w["t0"]) if w["run"] else 0.0)


def phase_len(p, phase):
    return p[phase] if phase in ("work", "short", "long") else p["work"]


def _event(st, now, title, detail, chime, kind):
    st["events"].append({"at": now, "title": title, "detail": detail, "chime": chime, "kind": kind})
    del st["events"][:-EVENTS_KEPT]


def pomo_advance(st, now, counted):
    """Move the pomodoro to its next phase (it keeps running if it was)."""
    p = st["pomo"]
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    if p.get("day") != day:
        p["day"], p["today"] = day, 0
    if p["phase"] == "work":
        if counted:
            p["count"] += 1
            p["today"] += 1
        nxt = "long" if p["count"] >= p["every"] else "short"
    else:
        if p["phase"] == "long":
            p["count"] = 0
        nxt = "work"
    p["phase"] = nxt
    p["left"] = phase_len(p, nxt)
    p["end"] = now + p["left"] if p["state"] == "run" else None
    return nxt


def tick(st, now):
    """Fire whatever is due. Returns the events it added (also logged in st)."""
    before = len(st["events"])
    for t in st["timers"]:
        if t["state"] == "run" and t["end"] <= now:
            t["state"], t["left"], t["done_at"] = "done", 0.0, now
            _event(st, now, "TIME'S UP", t["name"], "done", "timer")
    p = st["pomo"]
    if p["state"] == "run" and p["end"] <= now:
        was = p["phase"]
        nxt = pomo_advance(st, now, counted=True)
        if was == "work":
            _event(st, now, "BREAK TIME", "LONG BREAK" if nxt == "long" else "SHORT BREAK", "done", "pomo")
        else:
            _event(st, now, "BACK TO WORK", "POMODORO %d" % (p["count"] + 1), "alert", "pomo")
    return st["events"][before:]


def next_due(st):
    """The soonest end of anything running, or None when nothing runs."""
    ends = [t["end"] for t in st["timers"] if t["state"] == "run"]
    if st["pomo"]["state"] == "run":
        ends.append(st["pomo"]["end"])
    return min(ends) if ends else None


# ---- countdown edits (all take the state and now) ---------------------------------

def add_timer(st, now, name, dur, start=True):
    if len(st["timers"]) >= MAX_TIMERS:
        return None
    t = {"id": st["next_id"], "name": name.upper()[:16], "dur": dur, "left": float(dur),
         "state": "idle", "end": None, "done_at": None}
    st["next_id"] += 1
    st["timers"].append(t)
    if start:
        start_timer(t, now)
    return t


def start_timer(t, now):
    if t["state"] == "done" or t["left"] <= 0:
        t["left"] = float(t["dur"])
    t["state"], t["end"] = "run", now + t["left"]


def pause_timer(t, now):
    if t["state"] == "run":
        t["left"], t["state"], t["end"] = max(0.0, t["end"] - now), "pause", None


def toggle_timer(t, now):
    if t["state"] == "run":
        pause_timer(t, now)
    else:
        start_timer(t, now)


def reset_timer(t):
    t["state"], t["left"], t["end"], t["done_at"] = "idle", float(t["dur"]), None, None


def nudge_timer(t, now, delta):
    """+/- a minute. A finished timer gets a fresh minute (snooze)."""
    if t["state"] == "done":
        if delta > 0:
            t["left"] = float(delta)
            t["state"], t["end"] = "run", now + delta
        return
    left = remaining(t, now)
    new = max(1.0, left + delta) if delta < 0 else min(24 * 3600 - 1.0, left + delta)
    t["dur"] = int(max(1, min(24 * 3600 - 1, t["dur"] + (new - left))))
    if t["state"] == "run":
        t["end"] = now + new
    else:
        t["left"] = new


# ---- stopwatch -------------------------------------------------------------------

def watch_toggle(w, now):
    if w["run"]:
        w["acc"], w["run"] = watch_elapsed(w, now), False
    else:
        w["t0"], w["run"] = now, True


def watch_lap(w, now):
    if w["run"] and len(w["laps"]) < MAX_LAPS:
        w["laps"].append(watch_elapsed(w, now))


def watch_reset(w):
    w.update(run=False, t0=0.0, acc=0.0, laps=[])


def lap_times(w):
    """Each lap's own length (not the running total)."""
    out, prev = [], 0.0
    for total in w["laps"]:
        out.append(total - prev)
        prev = total
    return out


# ---- pomodoro --------------------------------------------------------------------

def pomo_toggle(p, now):
    if p["state"] == "run":
        p["left"], p["state"], p["end"] = max(0.0, p["end"] - now), "pause", None
    else:
        if p["left"] <= 0:
            p["left"] = phase_len(p, p["phase"])
        p["state"], p["end"] = "run", now + p["left"]


def pomo_reset(p):
    p.update(phase="work", state="idle", end=None, left=float(p["work"]), count=0)


# ---- the file --------------------------------------------------------------------

class Store:
    """state.json with a lock. load() is cached on the file's mtime (cheap per frame)."""

    def __init__(self, folder=DIR):
        self.dir = folder
        self.path = os.path.join(folder, "state.json")
        self._cache = (None, None)

    def _read(self):
        try:
            with open(self.path) as f:
                st = json.load(f)
        except (OSError, ValueError):
            return empty()
        base = empty()
        base.update(st)
        for k, v in empty()["pomo"].items():
            base["pomo"].setdefault(k, v)
        return base

    def load(self):
        try:
            m = os.stat(self.path).st_mtime_ns
        except OSError:
            m = None
        if m is None or m != self._cache[0]:
            self._cache = (m, self._read())
        return self._cache[1]

    def save(self, st):
        os.makedirs(self.dir, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(st, f)
        os.replace(tmp, self.path)
        self._cache = (None, None)

    @contextlib.contextmanager
    def lock(self):
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, "state.lock"), "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    @contextlib.contextmanager
    def edit(self):
        """with store.edit() as st: change it; saved (and the helper told) at the end."""
        with self.lock():
            st = self._read()
            yield st
            self.save(st)
            ensure_helper(self.dir, start=next_due(st) is not None)


# ---- the helper process ----------------------------------------------------------

def helper_pid(folder=DIR):
    """The running helper's pid, or None (it holds helper.lock while it runs)."""
    path = os.path.join(folder, "helper.lock")
    try:
        f = open(path, "r")
    except OSError:
        return None
    with f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            try:
                return int(f.read().strip() or 0) or None
            except ValueError:
                return None
        fcntl.flock(f, fcntl.LOCK_UN)
        return None


HELPER_CMD = ["/usr/bin/python3", "-B", "-m", "fliptimer.helper"]


def ensure_helper(folder=DIR, start=True):
    """Wake the helper, or start one (if start). Called with the state lock held, so a helper
    that's deciding to exit either sees our change or has already let go."""
    if os.environ.get("FLIPTIMER_NO_HELPER"):
        return
    pid = helper_pid(folder)
    if pid:
        try:
            os.kill(pid, signal.SIGUSR1)
            return
        except OSError:
            pass
    if not start:
        return
    env_path = os.environ.get("PYTHONPATH") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # Its own transient systemd user unit, so it outlives the app and a launcher
    # restart (which kills everything in APPLaunch.service's cgroup).
    try:
        r = subprocess.run(["systemd-run", "--user", "--quiet", "--collect",
                            "--unit=fliptimer-helper",
                            "--description=Timer background alarms",
                            "-E", "PYTHONPATH=" + env_path, "-E", "FLIPTIMER_DIR=" + folder]
                           + HELPER_CMD, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        if r.returncode == 0:
            return
    except (OSError, subprocess.SubprocessError):
        pass
    env = dict(os.environ, PYTHONPATH=env_path, FLIPTIMER_DIR=folder)
    subprocess.Popen(HELPER_CMD, env=env, start_new_session=True, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def viewer_alive(st):
    pid = st.get("viewer")
    if not pid:
        return False
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            cmd = f.read()
        return b"fliptimer" in cmd and b"fliptimer.helper" not in cmd
    except OSError:
        return False
