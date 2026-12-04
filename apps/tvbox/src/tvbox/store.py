"""Settings, subscriptions, history and recent searches, as small JSON files in ~/.config/tvbox."""

import json
import os
import threading

CONFIG_DIR = os.path.expanduser(os.environ.get("TVBOX_CONFIG", "~/.config/tvbox"))

DEFAULTS = {
    "quality": 720,          # max video height: 720 or 1080 (1080 only at <= 30 fps)
    "sponsorblock": True,
    "audio": "tv",           # "tv" (HDMI) or "device" (the Cardputer's own output)
    "cec": True,             # TV remote control and switching the TV to this input
    "volume": 80,
    "js": "deno",            # yt-dlp JS runtime: deno (faster) or quickjs (less memory)
}

_lock = threading.Lock()


def _path(name):
    return os.path.join(CONFIG_DIR, name + ".json")


def load(name, default):
    try:
        with open(_path(name)) as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def save(name, data):
    with _lock:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = _path(name) + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, _path(name))


class Store:
    def __init__(self, persist=True):
        self.persist = persist
        self.settings = dict(DEFAULTS)
        self.subs = []            # [{"id": channel_id, "name": ...}]
        self.history = []         # [Video json], newest first
        self.searches = []        # recent queries, newest first
        if persist:
            self.settings.update(load("settings", {}))
            self.subs = load("subscriptions", [])
            self.history = load("history", [])
            self.searches = load("searches", [])

    def _save(self, name, data):
        if self.persist:
            save(name, data)

    def set(self, key, value):
        self.settings[key] = value
        self._save("settings", self.settings)

    def subscribed(self, channel_id):
        return any(s["id"] == channel_id for s in self.subs)

    def subscribe(self, channel_id, name):
        if channel_id and not self.subscribed(channel_id):
            self.subs.append({"id": channel_id, "name": name})
            self.subs.sort(key=lambda s: s["name"].lower())
            self._save("subscriptions", self.subs)

    def unsubscribe(self, channel_id):
        self.subs = [s for s in self.subs if s["id"] != channel_id]
        self._save("subscriptions", self.subs)

    def add_history(self, video):
        self.history = [video.to_json()] + [h for h in self.history if h["id"] != video.id]
        del self.history[60:]
        self._save("history", self.history)

    def add_search(self, q):
        q = q.strip()
        if q:
            self.searches = [q] + [s for s in self.searches if s.lower() != q.lower()]
            del self.searches[12:]
            self._save("searches", self.searches)
