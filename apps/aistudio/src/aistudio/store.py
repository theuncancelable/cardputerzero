"""Chats on disk: one JSON file each in ~/.local/share/aistudio/.

  {"id": "20261130-142501", "title": "...", "model": "claude-haiku-5-5",
   "created": 1764512701.0, "updated": ..., "messages": [{"role": "user", "text": "..."}, ...]}

Deleting moves the file to ~/.local/share/Trash (Filer can restore it).
"""

import json
import logging
import os
import time
from urllib.parse import quote

DATA_DIR = os.path.expanduser("~/.local/share/aistudio")
TRASH = os.path.expanduser("~/.local/share/Trash")

log = logging.getLogger("aistudio.store")


class Chat:
    def __init__(self, folder=DATA_DIR, model=None, data=None):
        self.folder = folder
        data = data or {}
        t = time.time()
        self.id = data.get("id") or time.strftime("%Y%m%d-%H%M%S", time.localtime(t))
        self.title = data.get("title", "")
        self.model = data.get("model", model)
        self.created = data.get("created", t)
        self.updated = data.get("updated", t)
        self.messages = list(data.get("messages", []))

    @property
    def path(self):
        return os.path.join(self.folder, self.id + ".json")

    def add(self, role, text):
        m = {"role": role, "text": text}
        self.messages.append(m)
        if role == "user" and not self.title:
            self.title = " ".join(text.split())[:60]
        return m

    def save(self):
        """Write it (only once it has a message: an empty chat leaves no file)."""
        if not self.messages:
            return
        self.updated = time.time()
        os.makedirs(self.folder, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"id": self.id, "title": self.title, "model": self.model,
                       "created": self.created, "updated": self.updated,
                       "messages": self.messages}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def exists(self):
        return os.path.exists(self.path)


def list_chats(folder=DATA_DIR):
    """Every saved chat, most recently used first."""
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for n in names:
        if not n.endswith(".json"):
            continue
        try:
            with open(os.path.join(folder, n)) as f:
                out.append(Chat(folder, data=json.load(f)))
        except (OSError, ValueError):
            log.info("skipped unreadable chat %s", n)
    out.sort(key=lambda c: c.updated, reverse=True)
    return out


def trash(chat):
    """Move a chat's file to the freedesktop Trash."""
    if not chat.exists():
        return
    files, info = os.path.join(TRASH, "files"), os.path.join(TRASH, "info")
    os.makedirs(files, exist_ok=True)
    os.makedirs(info, exist_ok=True)
    base = name = "aistudio-" + os.path.basename(chat.path)
    i = 1
    while os.path.exists(os.path.join(files, name)):
        i += 1
        name = base[:-5] + " (%d).json" % i
    with open(os.path.join(info, name + ".trashinfo"), "w") as f:
        f.write("[Trash Info]\nPath=%s\nDeletionDate=%s\n"
                % (quote(chat.path), time.strftime("%Y-%m-%dT%H:%M:%S")))
    os.replace(chat.path, os.path.join(files, name))


def when(t, now=None):
    """A short date for the list: 14:02 today, MON this week, 3 NOV, 3/11/25."""
    now = now or time.time()
    a, b = time.localtime(t), time.localtime(now)
    if a[:3] == b[:3]:
        return time.strftime("%H:%M", a)
    if now - t < 6 * 86400:
        return time.strftime("%a", a).upper()
    if a.tm_year == b.tm_year:
        return "%d %s" % (a.tm_mday, time.strftime("%b", a).upper())
    return time.strftime("%d/%m/%y", a)


# The app was called Claude (package claudechat) before 0.3.0. Its files move
# here once: (old path, new path). Files are renamed, never opened or copied, so
# a key's contents are never read; nothing already at the new path is replaced.
OLD_PATHS = (
    ("~/.config/claude-chat/api_key", "~/.config/aistudio/claude_key"),
    ("~/.config/claude-chat/gemini_key", "~/.config/aistudio/gemini_key"),
    ("~/.config/claudechat/config.json", "~/.config/aistudio/config.json"),
)
OLD_DIRS = (("~/.local/share/claude-chat", "~/.local/share/aistudio"),
            ("~/.config/claude-chat", None), ("~/.config/claudechat", None),
            ("~/.cache/claudechat", None))


def migrate(home=None):
    """Move the old app's keys, settings and chats to the new folders."""
    x = (lambda p: os.path.join(home, p[2:])) if home else os.path.expanduser
    moved = []
    for old, new in OLD_PATHS:
        old, new = x(old), x(new)
        if os.path.isfile(old) and not os.path.exists(new):
            os.makedirs(os.path.dirname(new), mode=0o700, exist_ok=True)
            os.rename(old, new)
            moved.append(new)
    for old, new in OLD_DIRS:
        old = x(old)
        if not os.path.isdir(old):
            continue
        if new:
            new = x(new)
            os.makedirs(new, exist_ok=True)
            for f in os.listdir(old):
                if f.endswith(".json") and not os.path.exists(os.path.join(new, f)):
                    os.rename(os.path.join(old, f), os.path.join(new, f))
                    moved.append(f)
        if old.endswith("claudechat") and ".cache" in old:
            for f in os.listdir(old):              # old logs: nothing secret in them
                os.remove(os.path.join(old, f))
        try:
            os.rmdir(old)                          # only if it's empty now
        except OSError:
            pass
    return moved

