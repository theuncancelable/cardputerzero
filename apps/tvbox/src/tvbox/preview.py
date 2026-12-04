"""Render every screen with sample data to PNGs (no device, no network): tvbox --preview DIR."""

import os
import time

from PIL import Image, ImageDraw

from . import anim, icons, ui
from .app import App
from .gfx import ORANGE, RED, GREEN, panel_image
from .store import Store
from .yt import Stream, Video

NOW = time.time()

SAMPLES = [
    Video("aqz-KE-bpKQ", "Big Buck Bunny 60fps 4K - Official Blender Foundation Short Film", "Blender",
          "UCSMOQeBJ2RAnuFungnQOxLg", 635, 23600638, NOW - 86400 * 400),
    Video("jfKfPfyJRdk", "lofi hip hop radio - beats to relax/study to", "Lofi Girl", "UCSJ4gkVC6NrvII8umztf0Ow",
          None, 51000, None, live=True),
    Video("9bZkp7q19f0", "PSY - GANGNAM STYLE (Official Music Video)", "officialpsy", "UCrDkAvwZum-UTjHmzDI2iIw",
          253, 5_400_000_000, NOW - 86400 * 4000),
    Video("XqZsoesa55w", "Baby Shark Dance | Sing and Dance! | Animal Songs", "Pinkfong", "UCcdwLMPsaU2ezNSJU1nFoBQ",
          137, 16_000_000_000),
    Video("dQw4w9WgXcQ", "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)", "Rick Astley",
          "UCuAXFkgsw1L7xaCfnd5JJOw", 213, 1_700_000_000, NOW - 3600 * 5),
    Video("kJQP7kiw5Fk", "Luis Fonsi - Despacito ft. Daddy Yankee", "Luis Fonsi", "UCxoq-PAQeAdk_zyg8YS0JqA",
          282, 8_700_000_000, NOW - 86400 * 2),
    Video("M7lc1UVf-VE", "YouTube Developers Live: Embedded Web Player Customization", "Google for Developers",
          "UC_x5XG1OV2P6uZZ5FSM9Ttw", 1505, 2_800_000, NOW - 86400 * 30),
]


class FakePlayer:
    running = True

    def __init__(self, **props):
        self.props = {"time-pos": 83.4, "duration": 213.0, "pause": False, "volume": 80,
                      "demuxer-cache-duration": 21.0, "frame-drop-count": 3, "decoder-frame-drop-count": 0,
                      "estimated-vf-fps": 25.0}
        self.props.update(props)


def _thumb(video):
    """A stand-in thumbnail: a gradient with the video ID (previews have no network)."""
    img = Image.new("RGB", (128, 72))
    d = ImageDraw.Draw(img)
    for y in range(72):
        d.line((0, y, 127, y), fill=(40 + y, 60 + y // 2, 120 - y))
    d.ellipse((44, 16, 84, 56), fill=(230, 40, 30))
    d.polygon([(58, 26), (58, 46), (74, 36)], fill=(255, 255, 255))
    return img


def make(screen=None, current=None, queue=(), player=None, subs=True, loading=False, error=None, toast=None,
         stream=None, segments=()):
    store = Store(persist=False)
    store.searches = ["lofi hip hop", "blender open movie", "how to solder smd", "tom scott"]
    if subs:
        store.subs = [{"id": "UCSMOQeBJ2RAnuFungnQOxLg", "name": "Blender"},
                      {"id": "UCBa659QWEk1AI4Tg--mrJ2A", "name": "Tom Scott"},
                      {"id": "UCuAXFkgsw1L7xaCfnd5JJOw", "name": "Rick Astley"}]
    store.history = [v.to_json() for v in SAMPLES[2:6]]

    class Y:
        version = "2026.11.23"
    app = App(store=store, yt=Y())
    app.overlay.until = 0
    app.player = player
    app.current = current
    app.queue = list(queue)
    app.loading = loading
    app.loading_t0 = anim.now() - 4
    app.error = error
    app.segments = list(segments)
    app.current_stream = stream
    if current:
        app.thumb = (current.id, _thumb(current))
    if screen is not None:
        app.stack.append(screen)
    if toast:
        text, color, icon = toast
        app.overlay.show(text, 5, color, icon)
        app.overlay.t_in = anim.now() - 1
    return app


def render_all(outdir):
    os.makedirs(outdir, exist_ok=True)
    T0 = 1000.0
    anim.freeze(T0)
    for f in os.listdir(outdir):
        if f.endswith(".png"):
            os.remove(os.path.join(outdir, f))

    def results(items, sel=0, **kw):
        r = ui.Results("lofi")
        r.loading = None
        r.items = items
        r.sel = sel
        r.sel_t = T0 + 0.5
        return r

    def feed_app():
        a = make(ui.Feed())
        a.feed_cache = (NOW, sorted([v for v in SAMPLES if v.published], key=lambda v: -v.published))
        return a

    def searching():
        s = ui.SearchScreen("lofi gi")
        return s

    def recent_sel():
        s = ui.SearchScreen()
        s.sel = 1
        return s

    def loading_results():
        r = ui.Results("blender open movie")
        return r

    st720 = Stream("v", "a", "Rick", "Rick Astley", 213, 1280, 720, 25, "avc1.4D401F", "mp4a.40.2", "136+140")
    playing = dict(current=SAMPLES[4], player=FakePlayer(), stream=st720, queue=SAMPLES[:2],
                   segments=[(0, 6.5, "intro"), (180, 196, "sponsor")])
    shots = {
        "01-home": make(),
        "02-home-playing": make(current=SAMPLES[4], player=FakePlayer(), queue=SAMPLES[:2]),
        "03-search": make(searching()),
        "04-search-recent": make(recent_sel()),
        "05-searching": make(loading_results()),
        "06-results": make(results(SAMPLES)),
        "07-results-scrolling": make(results(SAMPLES, sel=4)),
        "08-results-playing": make(results(SAMPLES, sel=1), current=SAMPLES[0], player=FakePlayer()),
        "09-video-menu": make(ui.VideoMenu(SAMPLES[2])),
        "10-now-playing": make(ui.NowPlaying(), **playing),
        "11-now-paused": make(ui.NowPlaying(), current=SAMPLES[4], stream=st720,
                              player=FakePlayer(pause=True, **{"time-pos": 150.0})),
        "12-now-loading": make(ui.NowPlaying(), current=SAMPLES[0], loading=True, player=FakePlayer(**{"time-pos": None})),
        "13-now-error": make(ui.NowPlaying(), current=SAMPLES[0], error="VIDEO UNAVAILABLE: THIS VIDEO IS PRIVATE",
                             player=FakePlayer()),
        "14-now-live": make(ui.NowPlaying(), current=SAMPLES[1],
                            stream=Stream("v", None, "lofi", "Lofi Girl", None, 1280, 720, 30, "avc1", "mp4a",
                                          "95", live=True),
                            player=FakePlayer(duration=None, **{"time-pos": 3021.0})),
        "15-sponsor-skipped": make(ui.NowPlaying(), toast=("SKIPPED SPONSOR", GREEN, icons.SKIP), **playing),
        "16-queue": make(ui.QueueScreen(), current=SAMPLES[4], player=FakePlayer(), queue=SAMPLES[:4]),
        "17-queue-empty": make(ui.QueueScreen()),
        "18-feed": feed_app(),
        "19-feed-none": make(ui.Feed(), subs=False),
        "20-history": make(ui.HistoryScreen()),
        "21-settings": make(ui.SettingsScreen()),
        "22-channels": make(ui.ChannelsScreen()),
        "23-toast-queued": make(results(SAMPLES), toast=("QUEUED (3)", ORANGE, icons.PLUS)),
        "24-toast-error": make(results(SAMPLES), toast=("CAN'T REACH YOUTUBE", RED, icons.WARN)),
        "25-quit": make(ui.QuitMenu(), current=SAMPLES[4], player=FakePlayer()),
    }
    shots["26-now-stats"] = make(ui.NowPlaying(), **playing)
    shots["26-now-stats"].screen.stats = True
    feed_loading = make(ui.Feed())
    feed_loading.screen.loading = ("LOADING FEEDS", ["3 CHANNELS"])
    shots["27-feed-loading"] = feed_loading

    for name, app in shots.items():
        anim.freeze(T0 + 1.0)
        panel_image(app.render()).save(os.path.join(outdir, name + ".png"))
    anim.freeze(None)

    files = sorted(f for f in os.listdir(outdir) if f[0].isdigit())
    tiles = [Image.open(os.path.join(outdir, f)) for f in files]
    tw, th = tiles[0].size
    cols = 3
    sheet = Image.new("RGB", (cols * (tw + 8) + 8, ((len(tiles) + cols - 1) // cols) * (th + 8) + 8), (40, 40, 40))
    for i, t in enumerate(tiles):
        sheet.paste(t, (8 + (i % cols) * (tw + 8), 8 + (i // cols) * (th + 8)))
    sheet.save(os.path.join(outdir, "all-screens.png"))
    print("wrote %d screens to %s" % (len(shots), outdir))
