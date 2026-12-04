"""The music library on disk: playlists, favourites, and file operations.

Playlists are plain .m3u files in ~/Music/Playlists (one absolute path per
line), so other players can read them; favourites is the playlist named
"Favourites". Renaming, moving or deleting a file here also rewrites every
playlist that mentions it, and returns the path changes so the player's
queue can follow.
"""

import os
import shutil

from . import common

PLAYLIST_DIR = os.path.join(common.MUSIC_DIR, "Playlists")
FAVOURITES = "Favourites"
BAD_CHARS = '/\\\0'


def clean_name(name):
    name = "".join(c for c in (name or "") if c not in BAD_CHARS).strip().strip(".")
    return name[:80]


# ---- playlists ----------------------------------------------------------------------

def _path(name):
    return os.path.join(PLAYLIST_DIR, clean_name(name) + ".m3u")


def playlists():
    """Names, Favourites first, then alphabetical."""
    try:
        names = [n[:-4] for n in os.listdir(PLAYLIST_DIR) if n.lower().endswith(".m3u")]
    except OSError:
        names = []
    names.sort(key=str.lower)
    if FAVOURITES in names:
        names.remove(FAVOURITES)
    return [FAVOURITES] + names


def load(name):
    try:
        with open(_path(name), encoding="utf-8") as f:
            return [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    except OSError:
        return []


def save(name, paths):
    os.makedirs(PLAYLIST_DIR, exist_ok=True)
    tmp = _path(name) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for p in paths:
            f.write(p + "\n")
    os.replace(tmp, _path(name))


def exists(name):
    return os.path.exists(_path(name))


def create(name):
    name = clean_name(name)
    if not name:
        raise ValueError("NO NAME")
    if exists(name):
        raise ValueError("ALREADY EXISTS")
    save(name, [])
    return name


def add(name, paths):
    """Append paths not already in the playlist. Returns how many were added."""
    cur = load(name)
    new = [p for p in paths if p not in cur]
    save(name, cur + new)
    return len(new)


def remove(name, path):
    cur = load(name)
    if path in cur:
        cur.remove(path)
        save(name, cur)


def rename_playlist(old, new):
    new = clean_name(new)
    if not new or old == FAVOURITES:
        raise ValueError("CAN'T RENAME THAT")
    if exists(new):
        raise ValueError("ALREADY EXISTS")
    os.rename(_path(old), _path(new))
    return new


def delete_playlist(name):
    try:
        os.remove(_path(name))
    except FileNotFoundError:
        pass


def is_favourite(path):
    return path in load(FAVOURITES)


def toggle_favourite(path):
    """Returns True if it's a favourite now."""
    if is_favourite(path):
        remove(FAVOURITES, path)
        return False
    add(FAVOURITES, [path])
    return True


def _rewrite_all(fn):
    """Apply fn(path) -> new path or None (drop) to every playlist."""
    for name in playlists():
        cur = load(name)
        new = [q for q in (fn(p) for p in cur) if q]
        if new != cur:
            save(name, new)


# ---- files -------------------------------------------------------------------------

def _inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root + os.sep)


def _check(path):
    """Only touch things under ~/Music (and never the Music folder itself)."""
    if not _inside(path, common.MUSIC_DIR) or os.path.realpath(path) == os.path.realpath(common.MUSIC_DIR):
        raise ValueError("ONLY INSIDE ~/MUSIC")


def _mapper(old, new):
    """A function rewriting paths under old to new (a file or a whole folder)."""
    def fn(p):
        if p == old:
            return new
        if p.startswith(old + os.sep):
            return new + p[len(old):]
        return p
    return fn


def rename(path, new_name):
    """Rename a file or folder in place (a file keeps its extension). -> new path."""
    _check(path)
    new_name = clean_name(new_name)
    if not new_name:
        raise ValueError("NO NAME")
    if os.path.isfile(path):
        ext = os.path.splitext(path)[1]
        if not new_name.lower().endswith(ext.lower()):
            new_name += ext
    new = os.path.join(os.path.dirname(path), new_name)
    if os.path.exists(new):
        raise ValueError("ALREADY EXISTS")
    os.rename(path, new)
    _rewrite_all(_mapper(path, new))
    return new


def move(path, folder):
    """Move a file or folder into folder. -> new path."""
    _check(path)
    if not _inside(folder, common.MUSIC_DIR):
        raise ValueError("ONLY INSIDE ~/MUSIC")
    if os.path.isdir(path) and _inside(folder, path):
        raise ValueError("CAN'T MOVE A FOLDER INTO ITSELF")
    new = os.path.join(folder, os.path.basename(path))
    if os.path.realpath(new) == os.path.realpath(path):
        return path
    if os.path.exists(new):
        raise ValueError("ALREADY THERE")
    os.makedirs(folder, exist_ok=True)
    shutil.move(path, new)
    _rewrite_all(_mapper(path, new))
    return new


def delete(path):
    """Delete a file or a whole folder for good, and drop it from playlists."""
    _check(path)
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        os.remove(path)
    _rewrite_all(lambda p: None if (p == path or p.startswith(path + os.sep)) else p)


def make_folder(parent, name):
    name = clean_name(name)
    if not name:
        raise ValueError("NO NAME")
    if not _inside(parent, common.MUSIC_DIR):
        raise ValueError("ONLY INSIDE ~/MUSIC")
    p = os.path.join(parent, name)
    if os.path.exists(p):
        raise ValueError("ALREADY EXISTS")
    os.makedirs(p)
    return p


def folders(root=None):
    """Every folder under ~/Music (for moving things), Music itself first."""
    root = root or common.MUSIC_DIR
    out = [root]
    for dirpath, dirs, _ in os.walk(root):
        dirs[:] = sorted((d for d in dirs if not d.startswith(".")), key=str.lower)
        for d in dirs:
            p = os.path.join(dirpath, d)
            if os.path.realpath(p) != os.path.realpath(PLAYLIST_DIR):
                out.append(p)
        if len(out) > 500:
            break
    return out


def audio_under(path):
    """Audio files under a folder (or the file itself), in order."""
    if os.path.isfile(path):
        return [path] if common.is_audio(path) else []
    out = []
    for dirpath, dirs, files in os.walk(path):
        dirs.sort(key=str.lower)
        out += [os.path.join(dirpath, f) for f in sorted(files, key=str.lower) if common.is_audio(f)]
        if len(out) > 5000:
            break
    return out
