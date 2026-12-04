"""Verbose extraction with timestamps, preprocessed-player cache on."""
import os, sys, time
import yt_dlp
from yt_dlp.extractor.youtube.jsc._builtin import ejs
ejs.EJSBaseJCP._ENABLE_PREPROCESSED_PLAYER_CACHE = True
D = os.path.expanduser("~/.local/share/tvbox")
T0 = time.time()
class L:
    def _p(self, m): print("%5.1f %s" % (time.time() - T0, m[:140]), flush=True)
    debug = info = warning = error = _p
opts = {"verbose": True, "logger": L(), "skip_download": True, "source_address": "0.0.0.0",
        "format": "bv*[vcodec^=avc1][height<=720]+ba[ext=m4a]",
        "js_runtimes": {"deno": {"path": D + "/bin/deno"}}, "cachedir": D + "/cache"}
with yt_dlp.YoutubeDL(opts) as y:
    for v in sys.argv[1:]:
        y.extract_info("https://www.youtube.com/watch?v=" + v, download=False)
