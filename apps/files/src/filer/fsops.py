"""File operations: listing, kinds, sizes, trash, copy / move, rename, new folder.

No UI here, so it can be tested anywhere. Deleting never removes anything: it
moves the item to the freedesktop trash (~/.local/share/Trash), the same one
desktop file managers use, with a .trashinfo note so it can be restored.
"""

import datetime
import os
import shutil
import stat
import urllib.parse

KINDS = {
    "text": "txt md log ini cfg conf toml yaml yml json csv tsv xml html htm css rst nfo env list "
            "desktop service timer srt sub",
    "code": "py sh bash zsh c h cc cpp hpp rs go js ts lua java kt rb pl php mk cmake",
    "image": "png jpg jpeg gif bmp webp tif tiff ppm pgm ico",
    "audio": "mp3 m4a aac wav flac ogg opus wma",
    "video": "mp4 mkv webm mov avi m4v",
    "archive": "zip tar gz tgz xz bz2 7z zst deb rar",
}
EXT_KIND = {ext: kind for kind, exts in KINDS.items() for ext in exts.split()}
TEXT_NAMES = {"makefile", "readme", "license", "dockerfile", "copying", "authors", ".bashrc",
              ".profile", ".gitignore", ".zshrc", ".bash_history", "config"}


def trash_dir():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "Trash")


class Entry:
    __slots__ = ("name", "path", "is_dir", "size", "mtime", "kind", "link", "count")

    def __init__(self, path, name=None):
        self.path = path
        self.name = name or os.path.basename(path)
        try:
            st = os.stat(path)
        except OSError:                 # a broken link
            st = os.lstat(path)
        self.link = os.path.islink(path)
        self.is_dir = stat.S_ISDIR(st.st_mode)
        self.size = st.st_size
        self.mtime = st.st_mtime
        self.kind = "dir" if self.is_dir else kind_of(self.name)
        self.count = None               # items inside a folder, filled in lazily

    @property
    def hidden(self):
        return self.name.startswith(".")


def kind_of(name):
    low = name.lower()
    if low in TEXT_NAMES:
        return "text"
    ext = low.rsplit(".", 1)[-1] if "." in low.lstrip(".") else ""
    return EXT_KIND.get(ext, "file")


def looks_like_text(path, n=2048):
    """For files with no known extension: no NUL bytes and valid UTF-8."""
    try:
        with open(path, "rb") as f:
            head = f.read(n)
    except OSError:
        return False
    if b"\0" in head:
        return False
    try:
        head.decode("utf-8")
        return True
    except UnicodeDecodeError as e:
        return e.start >= len(head) - 3      # cut in the middle of a character


def listdir(path, hidden=False):
    """Folders first, then files, each A-Z ignoring case."""
    out = []
    with os.scandir(path) as it:
        for d in it:
            if not hidden and d.name.startswith("."):
                continue
            try:
                out.append(Entry(d.path, d.name))
            except OSError:
                pass
    out.sort(key=lambda e: (not e.is_dir, e.name.lower()))
    return out


def count(entry, hidden=False):
    if entry.count is None:
        try:
            entry.count = sum(1 for n in os.listdir(entry.path) if hidden or not n.startswith("."))
        except OSError:
            entry.count = -1
    return entry.count


def human(n):
    """1023 -> '1023B', 1536 -> '1.5K', 12345678 -> '12M'."""
    for unit in ("B", "K", "M", "G", "T"):
        if n < 1024 or unit == "T":
            if unit == "B":
                return "%dB" % n
            return ("%.1f%s" % (n, unit)) if n < 10 else ("%d%s" % (n, unit))
        n /= 1024.0
    return "?"


def tree_size(path):
    """Bytes and number of files under path (path itself if it's a file)."""
    if not os.path.isdir(path) or os.path.islink(path):
        return os.lstat(path).st_size, 1
    total = files = 0
    for root, dirs, names in os.walk(path):
        for n in names:
            try:
                total += os.lstat(os.path.join(root, n)).st_size
                files += 1
            except OSError:
                pass
    return total, files


# ---- names ------------------------------------------------------------------

def bad_name(name):
    """Why name can't be a file name, or None."""
    if not name or name.strip() == "":
        return "EMPTY NAME"
    if "/" in name or "\0" in name:
        return "NO / IN NAMES"
    if name in (".", ".."):
        return "NOT A NAME"
    if len(name.encode()) > 255:
        return "TOO LONG"
    return None


def free_name(folder, name):
    """name, or 'stem 2.ext', 'stem 3.ext'... if that's taken in folder."""
    if not os.path.lexists(os.path.join(folder, name)):
        return name
    stem, dot, ext = name.rpartition(".") if "." in name.lstrip(".") else (name, "", "")
    for i in range(2, 10000):
        cand = "%s %d%s%s" % (stem, i, dot, ext)
        if not os.path.lexists(os.path.join(folder, cand)):
            return cand
    raise FileExistsError(name)


# ---- operations ---------------------------------------------------------------

def rename(path, new_name):
    err = bad_name(new_name)
    if err:
        raise ValueError(err)
    dst = os.path.join(os.path.dirname(path), new_name)
    if os.path.lexists(dst) and os.path.normcase(dst) != os.path.normcase(path):
        raise FileExistsError("NAME TAKEN")
    os.rename(path, dst)
    return dst


def mkdir(folder, name):
    err = bad_name(name)
    if err:
        raise ValueError(err)
    dst = os.path.join(folder, name)
    os.mkdir(dst)
    return dst


def inside(path, folder):
    """True if path is folder or somewhere under it."""
    p, f = os.path.realpath(path), os.path.realpath(folder)
    return p == f or p.startswith(f.rstrip("/") + "/")


def transfer(src, folder, move=False, progress=None):
    """Copy (or move) src into folder; returns the new path. A taken name gets
    a number. progress(files_done) is called as files are copied."""
    if os.path.isdir(src) and not os.path.islink(src) and inside(folder, src):
        raise ValueError("CAN'T PUT A FOLDER IN ITSELF")
    name = os.path.basename(src.rstrip("/"))
    if move and os.path.realpath(os.path.dirname(src)) == os.path.realpath(folder):
        return src                                 # moving to where it already is
    dst = os.path.join(folder, free_name(folder, name))
    done = [0]

    def copy(s, d, **kw):
        shutil.copy2(s, d, **kw)
        done[0] += 1
        if progress:
            progress(done[0])

    if move:
        try:
            os.rename(src, dst)                    # same disk: instant
            return dst
        except OSError:
            pass                                   # other disk: copy, then remove
    if os.path.isdir(src) and not os.path.islink(src):
        shutil.copytree(src, dst, symlinks=True, copy_function=copy)
    else:
        copy(src, dst, follow_symlinks=False)
    if move:
        if os.path.isdir(src) and not os.path.islink(src):
            shutil.rmtree(src)
        else:
            os.remove(src)
    return dst


def to_trash(path):
    """Move path into the trash, with a note saying where it came from."""
    t = trash_dir()
    files, info = os.path.join(t, "files"), os.path.join(t, "info")
    os.makedirs(files, exist_ok=True)
    os.makedirs(info, exist_ok=True)
    if inside(path, t):
        raise ValueError("ALREADY IN THE TRASH")
    name = free_name(files, os.path.basename(path.rstrip("/")))
    while os.path.exists(os.path.join(info, name + ".trashinfo")):
        name = free_name(files, name + "_")
    with open(os.path.join(info, name + ".trashinfo"), "w") as f:
        f.write("[Trash Info]\nPath=%s\nDeletionDate=%s\n" % (
            urllib.parse.quote(os.path.abspath(path)),
            datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")))
    dst = os.path.join(files, name)
    try:
        os.rename(path, dst)
    except OSError:
        dst = transfer(path, files, move=True)     # other disk
    return dst


def trash_origin(path):
    """Where a trashed item came from (None if unknown)."""
    name = os.path.basename(path)
    try:
        with open(os.path.join(trash_dir(), "info", name + ".trashinfo")) as f:
            for line in f:
                if line.startswith("Path="):
                    return urllib.parse.unquote(line[5:].strip())
    except OSError:
        pass
    return None


def restore(path):
    """Put a trashed item back where it came from (with a number if that's taken)."""
    origin = trash_origin(path)
    if not origin:
        raise ValueError("DON'T KNOW WHERE IT CAME FROM")
    folder = os.path.dirname(origin)
    os.makedirs(folder, exist_ok=True)
    dst = os.path.join(folder, free_name(folder, os.path.basename(origin)))
    try:
        os.rename(path, dst)
    except OSError:                                # other disk
        os.rename(transfer(path, folder, move=True), dst)
    try:
        os.remove(os.path.join(trash_dir(), "info", os.path.basename(path) + ".trashinfo"))
    except OSError:
        pass
    return dst


def empty_trash():
    """The one place anything is removed for good. Returns how many items went."""
    t = trash_dir()
    n = 0
    for sub in ("files", "info"):
        d = os.path.join(t, sub)
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            p = os.path.join(d, name)
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
            n += sub == "files"
    return n


def in_trash(folder):
    return inside(folder, os.path.join(trash_dir(), "files"))
