"""Extraction time with yt-dlp's preprocessed-player cache switched on (off by default)."""
import os, sys, time
import yt_dlp
from yt_dlp.extractor.youtube.jsc._builtin import ejs
ejs.EJSBaseJCP._ENABLE_PREPROCESSED_PLAYER_CACHE = True
D = os.path.expanduser("~/.local/share/tvbox")
opts = {"quiet": True, "skip_download": True, "source_address": "0.0.0.0", "noplaylist": True,
        "format": "bv*[vcodec^=avc1][height<=720]+ba[ext=m4a]",
        "js_runtimes": {"deno": {"path": D + "/bin/deno"}}, "cachedir": D + "/cache"}
with yt_dlp.YoutubeDL(opts) as y:
    for vid in sys.argv[1:]:
        t = time.time()
        info = y.extract_info("https://www.youtube.com/watch?v=" + vid, download=False)
        print("%s %.1fs %s" % (vid, time.time() - t, info["format_id"]))
