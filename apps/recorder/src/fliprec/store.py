"""The recordings folder: listing, names, rename, delete (to the trash)."""

import datetime
import os
import shutil
import urllib.parse

from .audio import WavInfo

FOLDER = os.path.expanduser(os.environ.get("FLIPREC_DIR", "~/Recordings"))
BAD = '/\\\0'


class Rec:
    def __init__(self, path):
        self.path = path
        st = os.stat(path)
        self.size = st.st_size
        self.mtime = st.st_mtime
        self.key = (path, st.st_size, st.st_mtime)
        try:
            self.info = WavInfo(path)
            self.seconds = self.info.seconds
            self.error = None
        except (OSError, ValueError, Exception) as ex:   # a broken file still lists
            self.info, self.seconds, self.error = None, 0.0, str(ex)

    @property
    def name(self):
        return os.path.splitext(os.path.basename(self.path))[0]

    @property
    def when(self):
        return datetime.datetime.fromtimestamp(self.mtime)


def listing(folder=FOLDER, cache=None):
    """Recordings, newest first. cache: {path: Rec}, reused while the file is unchanged."""
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for n in names:
        if n.startswith(".") or not n.lower().endswith(".wav"):
            continue
        p = os.path.join(folder, n)
        try:
            st = os.stat(p)
        except OSError:
            continue
        r = cache.get(p) if cache is not None else None
        if r is None or r.key != (p, st.st_size, st.st_mtime):
            try:
                r = Rec(p)
            except OSError:
                continue
            if cache is not None:
                cache[p] = r
        out.append(r)
    out.sort(key=lambda r: r.mtime, reverse=True)
    return out


def next_name(folder=FOLDER):
    """REC 001, REC 002, ...: one more than the highest there."""
    top = 0
    try:
        for n in os.listdir(folder):
            stem = os.path.splitext(n)[0]
            if stem.upper().startswith("REC ") and stem[4:].isdigit():
                top = max(top, int(stem[4:]))
    except OSError:
        pass
    return "REC %03d" % (top + 1)


def new_path(folder=FOLDER):
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, next_name(folder) + ".wav")


def check_name(rec, name):
    """An error to show for this new name, or None."""
    name = name.strip()
    if not name:
        return "TYPE A NAME"
    if any(c in BAD for c in name) or name in (".", ".."):
        return "NO / IN NAMES"
    if len(name.encode()) > 200:
        return "TOO LONG"
    dst = os.path.join(os.path.dirname(rec.path), name + ".wav")
    if os.path.exists(dst) and os.path.normcase(dst) != os.path.normcase(rec.path):
        return "THAT NAME IS TAKEN"
    return None


def rename(rec, name):
    dst = os.path.join(os.path.dirname(rec.path), name.strip() + ".wav")
    if dst != rec.path:
        os.rename(rec.path, dst)       # keeps the date (mtime)
    return dst


def trash(path):
    """Move to the freedesktop trash (where Filer and desktops can restore it)."""
    base = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
                        "Trash")
    files, info = os.path.join(base, "files"), os.path.join(base, "info")
    os.makedirs(files, exist_ok=True)
    os.makedirs(info, exist_ok=True)
    stem, ext = os.path.splitext(os.path.basename(path))
    name, i = stem + ext, 1
    while os.path.exists(os.path.join(files, name)) or os.path.exists(
            os.path.join(info, name + ".trashinfo")):
        i += 1
        name = "%s %d%s" % (stem, i, ext)
    with open(os.path.join(info, name + ".trashinfo"), "w") as f:
        f.write("[Trash Info]\nPath=%s\nDeletionDate=%s\n" % (
            urllib.parse.quote(os.path.abspath(path)),
            datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")))
    try:
        os.rename(path, os.path.join(files, name))
    except OSError:
        shutil.move(path, os.path.join(files, name))


def free_bytes(folder=FOLDER):
    try:
        st = os.statvfs(folder if os.path.isdir(folder) else os.path.dirname(folder))
        return st.f_bavail * st.f_frsize
    except OSError:
        return 0


# ---- formatting ----------------------------------------------------------------------

def clock(seconds):
    s = int(seconds)
    if s >= 3600:
        return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60)
    return "%d:%02d" % (s // 60, s % 60)


def short_date(dt, today=None):
    today = today or datetime.date.today()
    if dt.date() == today:
        return dt.strftime("%H:%M")
    if dt.year == today.year:
        return "%d %s" % (dt.day, dt.strftime("%b").upper())
    return dt.strftime("%m/%y")


def long_date(dt, year=True):
    """29 NOV 2026  21:55 (the year left out if asked and it's this year)."""
    if year or dt.year != datetime.date.today().year:
        return "%d %s %d  %s" % (dt.day, dt.strftime("%b").upper(), dt.year, dt.strftime("%H:%M"))
    return "%d %s  %s" % (dt.day, dt.strftime("%b").upper(), dt.strftime("%H:%M"))


def size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" if unit == "B" or n >= 100 else "%.1f %s") % (n, unit)
        n /= 1024
