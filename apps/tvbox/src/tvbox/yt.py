"""YouTube without a browser or an account: search, stream URLs, channel feeds, SponsorBlock.

Search and stream extraction use yt-dlp in this process (one shared instance,
so its start-up cost is paid once). yt-dlp solves YouTube's JS challenges with
Deno; that's the slow part on a 1 GHz A53 (~6 s per video), so the
"preprocessed player" cache, off by default in yt-dlp, is switched on.

Channel feeds come from YouTube's public RSS feeds, so subscriptions need no
Google account. SponsorBlock is asked by hash prefix, so it never learns which
video is playing.
"""

import dataclasses
import hashlib
import json
import logging
import os
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

DATA = os.path.expanduser(os.environ.get("TVBOX_DATA", "~/.local/share/tvbox"))
DENO = os.path.join(DATA, "bin", "deno")
QJS = os.path.join(DATA, "bin", "qjs")
UA = "Mozilla/5.0 (X11; Linux aarch64) tvbox/0.1"

log = logging.getLogger("tvbox.yt")


def clean(s):
    """Plain ASCII for the 5x7 pixel font: accents dropped, emoji and symbols removed."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", str(s))
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", "-").replace("|", "-")
    s = "".join(ch for ch in s if 32 <= ord(ch) < 127)
    return re.sub(r"\s+", " ", s).strip()


@dataclasses.dataclass
class Video:
    id: str
    title: str
    channel: str = ""
    channel_id: str = ""
    duration: float = None        # seconds; None for live or unknown
    views: int = None
    published: float = None       # unix time (feeds), or None
    live: bool = False
    source: str = "youtube"       # which App.sources entry plays it (see README: adding a source)
    thumb: str = ""               # thumbnail URL for sources that aren't YouTube

    @property
    def url(self):
        return "https://www.youtube.com/watch?v=" + self.id

    @property
    def thumb_url(self):
        if self.source != "youtube":
            return self.thumb or None
        return "https://i.ytimg.com/vi/%s/mqdefault.jpg" % self.id

    def to_json(self):
        return dataclasses.asdict(self)

    @classmethod
    def from_json(cls, d):
        return cls(**{k: d.get(k) for k in (f.name for f in dataclasses.fields(cls)) if k in d})


@dataclasses.dataclass
class Stream:
    video_url: str
    audio_url: str = None         # None when the video URL has audio in it (HLS, progressive)
    title: str = ""
    channel: str = ""
    duration: float = None
    width: int = None
    height: int = None
    fps: float = None
    vcodec: str = ""
    acodec: str = ""
    format_id: str = ""
    user_agent: str = UA
    live: bool = False
    extract_s: float = 0.0        # how long yt-dlp took


def format_selector(max_height):
    """H.264 only (the only codec the BCM2710 decodes in hardware).

    1080p is taken only at <= 30 fps; 60 fps videos get 720p60 instead. AAC
    audio (m4a) is preferred: cheap to decode and always there.
    """
    h = int(max_height)
    sel = []
    if h > 720:
        sel.append("bv*[vcodec^=avc1][height<=%d][height>720][fps<=30]+ba[ext=m4a]" % h)
    sel += ["bv*[vcodec^=avc1][height<=720]+ba[ext=m4a]",
            "bv*[vcodec^=avc1][height<=720]+ba",
            "b[vcodec^=avc1][height<=720]",
            "bv*[vcodec^=avc1]+ba",
            "b"]
    return "/".join(sel)


class YT:
    def __init__(self, runtime="deno"):
        self.runtime = runtime
        self._lock = threading.Lock()
        self._ydl = None
        self._mod = None
        self._selectors = {}
        self.version = ""
        self.ready = threading.Event()

    # ---- yt-dlp ---------------------------------------------------------------

    def _load(self):
        """Import yt-dlp and build the shared instance (several seconds on the CM0)."""
        if self._ydl is not None:
            return self._ydl
        t = time.monotonic()
        import yt_dlp
        try:
            from yt_dlp.extractor.youtube.jsc._builtin import ejs
            ejs.EJSBaseJCP._ENABLE_PREPROCESSED_PLAYER_CACHE = True
        except Exception as e:          # layout changed in a newer yt-dlp: just slower
            log.info("no preprocessed-player cache: %s", e)
        runtimes = {}
        if self.runtime == "quickjs" and os.path.exists(QJS):
            runtimes["quickjs"] = {"path": QJS}
        elif os.path.exists(DENO):
            runtimes["deno"] = {"path": DENO}
        else:
            runtimes["deno"] = {}
        opts = {
            "quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True,
            "source_address": "0.0.0.0",          # no IPv6 route here; skip the failed tries
            "js_runtimes": runtimes,
            "cachedir": os.path.join(DATA, "cache"),
            "socket_timeout": 15,
            "logger": _YdlLog(),
        }
        self._mod = yt_dlp
        self._selectors = {}
        self._ydl = yt_dlp.YoutubeDL(opts)
        self.version = yt_dlp.version.__version__
        log.info("yt-dlp %s ready in %.1fs (js %s)", self.version, time.monotonic() - t, list(runtimes))
        self.ready.set()
        return self._ydl

    def warm(self):
        threading.Thread(target=self._safe_load, daemon=True, name="yt-warm").start()

    def _safe_load(self):
        try:
            with self._lock:
                self._load()
        except Exception:
            log.exception("loading yt-dlp failed")

    def _extract(self, url, **params):
        with self._lock:
            ydl = self._load()
            saved = {k: ydl.params.get(k) for k in params}
            saved_selector = ydl.format_selector
            ydl.params.update(params)
            if "format" in params:
                # YoutubeDL compiles its format selector once, at creation; a new
                # params["format"] alone is ignored (it would pick 4K AV1).
                if params["format"] not in self._selectors:
                    self._selectors[params["format"]] = ydl.build_format_selector(params["format"])
                ydl.format_selector = self._selectors[params["format"]]
            try:
                return ydl.extract_info(url, download=False)
            finally:
                ydl.format_selector = saved_selector
                ydl.params.update(saved)
                for k, v in saved.items():
                    if v is None:
                        ydl.params.pop(k, None)

    def search(self, query, n=20):
        t = time.monotonic()
        info = self._extract("ytsearch%d:%s" % (n, query), extract_flat="in_playlist")
        out = [v for v in (_video(e) for e in info.get("entries") or []) if v]
        log.info("search %r: %d results in %.1fs", query, len(out), time.monotonic() - t)
        return out

    def channel_videos(self, channel_id, n=30):
        """A channel's latest uploads (RSS first: quick and light; yt-dlp if that fails)."""
        try:
            return feed(channel_id)[:n]
        except Exception as e:
            log.info("feed %s failed (%s), asking yt-dlp", channel_id, e)
        info = self._extract("https://www.youtube.com/channel/%s/videos" % channel_id,
                             extract_flat="in_playlist", playlistend=n)
        return [v for v in (_video(e, info) for e in info.get("entries") or []) if v]

    def stream(self, video, max_height=720):
        """Direct stream URLs for mpv. Raises on failure."""
        t = time.monotonic()
        args = {"youtube": {"skip": ["dash"] if video.live else ["hls", "dash"]}}
        info = self._extract(video.url, format=format_selector(max_height), extractor_args=args)
        fmts = info.get("requested_formats") or [info]
        v = next((f for f in fmts if f.get("vcodec") not in (None, "none")), fmts[0])
        a = next((f for f in fmts if f is not v and f.get("acodec") not in (None, "none")), None)
        if not (v.get("vcodec") or "").startswith("avc1") and v.get("vcodec") not in (None, "none"):
            raise RuntimeError("NO H.264 VERSION (ONLY %s)" % (v.get("vcodec") or "?").split(".")[0].upper())
        ua = (v.get("http_headers") or {}).get("User-Agent") or UA
        s = Stream(video_url=v["url"], audio_url=a["url"] if a else None,
                   title=clean(info.get("title")) or video.title,
                   channel=clean(info.get("channel") or info.get("uploader")) or video.channel,
                   duration=info.get("duration"), width=v.get("width"), height=v.get("height"),
                   fps=v.get("fps"), vcodec=v.get("vcodec") or "", acodec=(a or v).get("acodec") or "",
                   format_id=info.get("format_id") or "", user_agent=ua,
                   live=info.get("live_status") == "is_live",
                   extract_s=time.monotonic() - t)
        log.info("stream %s: %s %sx%s@%s %s+%s in %.1fs", video.id, s.format_id, s.width, s.height,
                 s.fps, s.vcodec, s.acodec, s.extract_s)
        return s


class _YdlLog:
    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        log.info("yt-dlp: %s", msg)

    def error(self, msg):
        log.info("yt-dlp error: %s", msg)


def _video(e, parent=None):
    if not e or not e.get("id") or e.get("ie_key") not in (None, "Youtube"):
        return None
    if (e.get("url") or "").find("/shorts/") >= 0 and not e.get("duration"):
        pass                                  # shorts still play fine
    return Video(
        id=e["id"], title=clean(e.get("title")) or e["id"],
        channel=clean(e.get("channel") or e.get("uploader") or (parent or {}).get("channel")),
        channel_id=e.get("channel_id") or (parent or {}).get("channel_id") or "",
        duration=e.get("duration"), views=e.get("view_count"),
        published=e.get("timestamp"), live=e.get("live_status") == "is_live")


# ---- channel feeds (RSS) -------------------------------------------------------

NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
      "media": "http://search.yahoo.com/mrss/"}


def http_get(url, timeout=15, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def feed(channel_id, skip_shorts=True):
    """The latest ~15 uploads of a channel, newest first."""
    data = http_get("https://www.youtube.com/feeds/videos.xml?channel_id=" + urllib.parse.quote(channel_id))
    root = ET.fromstring(data)
    channel = clean(root.findtext("a:title", "", NS))
    out = []
    for en in root.findall("a:entry", NS):
        vid = en.findtext("yt:videoId", "", NS)
        link = (en.find("a:link", NS).get("href") if en.find("a:link", NS) is not None else "")
        if not vid or (skip_shorts and "/shorts/" in link):
            continue
        views = en.find("media:group/media:community/media:statistics", NS)
        out.append(Video(id=vid, title=clean(en.findtext("a:title", "", NS)),
                         channel=clean(en.findtext("a:author/a:name", "", NS)) or channel,
                         channel_id=channel_id,
                         views=int(views.get("views")) if views is not None and views.get("views", "").isdigit() else None,
                         published=_parse_time(en.findtext("a:published", "", NS))))
    return out


def channel_name(channel_id):
    data = http_get("https://www.youtube.com/feeds/videos.xml?channel_id=" + urllib.parse.quote(channel_id))
    return clean(ET.fromstring(data).findtext("a:title", "", NS))


def _parse_time(s):
    import datetime
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return None


def thumbnail(video, size=(128, 72)):
    """The video's thumbnail as a PIL image of the given size (scaled px), or None."""
    if not video.thumb_url:
        return None
    try:
        from PIL import Image
        import io
        img = Image.open(io.BytesIO(http_get(video.thumb_url, timeout=10))).convert("RGB")
        return img.resize(size, Image.BILINEAR)
    except Exception as e:
        log.info("thumbnail %s: %s", video.id, e)
        return None


# ---- SponsorBlock ----------------------------------------------------------------

SB_API = "https://sponsor.ajay.app/api/skipSegments/"
SB_CATEGORIES = ["sponsor", "selfpromo", "interaction", "intro", "outro", "music_offtopic"]


def sponsor_segments(video_id, categories=SB_CATEGORIES):
    """[(start, end, category)] to skip. Asks by the first 4 hex digits of the
    ID's SHA-256, so the server can't tell which video this is."""
    prefix = hashlib.sha256(video_id.encode()).hexdigest()[:4]
    q = urllib.parse.urlencode({"categories": json.dumps(categories), "actionType": "skip"})
    try:
        data = json.loads(http_get(SB_API + prefix + "?" + q, timeout=8))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return []                     # nothing for any video with this prefix
        raise
    for item in data:
        if item.get("videoID") == video_id:
            return sorted((s["segment"][0], s["segment"][1], s["category"])
                          for s in item.get("segments", [])
                          if s.get("actionType", "skip") == "skip" and s["segment"][1] > s["segment"][0])
    return []


# ---- formatting -------------------------------------------------------------------

def fmt_time(s):
    if s is None:
        return "--:--"
    s = int(max(0, s))
    h, m, sec = s // 3600, s // 60 % 60, s % 60
    return "%d:%02d:%02d" % (h, m, sec) if h else "%d:%02d" % (m, sec)


def fmt_count(n):
    if n is None:
        return ""
    for div, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= div:
            v = n / div
            return ("%.1f" % v).rstrip("0").rstrip(".") + suffix if v < 10 else "%d%s" % (v, suffix)
    return str(n)


def fmt_age(t, now=None):
    if not t:
        return ""
    d = (now or time.time()) - t
    for secs, unit in ((86400 * 365, "Y"), (86400 * 30, "MO"), (86400 * 7, "W"), (86400, "D"), (3600, "H"), (60, "M")):
        if d >= secs:
            return "%d%s AGO" % (d // secs, unit)
    return "NOW"
