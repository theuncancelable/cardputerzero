"""Extraction time and JS-runtime peak memory, per runtime (deno / quickjs), cache warm."""
import os, sys, time, threading, subprocess
import yt_dlp
from yt_dlp.extractor.youtube.jsc._builtin import ejs
ejs.EJSBaseJCP._ENABLE_PREPROCESSED_PLAYER_CACHE = True
D = os.path.expanduser("~/.local/share/tvbox")
RT = {"deno": {"deno": {"path": D + "/bin/deno"}}, "quickjs": {"quickjs": {"path": D + "/bin/qjs"}}}[sys.argv[1]]
peak = [0]
def watch():
    while True:
        out = subprocess.run(["ps", "-C", "deno,qjs", "-o", "rss="], capture_output=True, text=True).stdout
        peak[0] = max([peak[0]] + [int(x) for x in out.split()])
        time.sleep(0.1)
threading.Thread(target=watch, daemon=True).start()
opts = {"quiet": True, "no_warnings": True, "skip_download": True, "source_address": "0.0.0.0",
        "format": "bv*[vcodec^=avc1][height<=720]+ba[ext=m4a]", "js_runtimes": RT, "cachedir": D + "/cache",
        "extractor_args": {"youtube": {"skip": ["hls", "dash"]}}}
with yt_dlp.YoutubeDL(opts) as y:
    for v in sys.argv[2:]:
        t = time.time(); peak[0] = 0
        info = y.extract_info("https://www.youtube.com/watch?v=" + v, download=False)
        print("%s %s %.1fs %s js-peak %d MB" % (sys.argv[1], v, time.time() - t, info["format_id"], peak[0] // 1024), flush=True)
