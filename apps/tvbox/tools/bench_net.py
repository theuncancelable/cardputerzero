"""Download speed from googlevideo for a 1080p avc1 stream (first 16 MB)."""
import os, sys, time, subprocess
import yt_dlp
from yt_dlp.extractor.youtube.jsc._builtin import ejs
ejs.EJSBaseJCP._ENABLE_PREPROCESSED_PLAYER_CACHE = True
D = os.path.expanduser("~/.local/share/tvbox")
opts = {"quiet": True, "no_warnings": True, "skip_download": True, "source_address": "0.0.0.0",
        "format": "bv*[vcodec^=avc1][height<=1080][fps<=30]+ba[ext=m4a]",
        "js_runtimes": {"deno": {"path": D + "/bin/deno"}}, "cachedir": D + "/cache"}
t = time.time()
with yt_dlp.YoutubeDL(opts) as y:
    info = y.extract_info("https://www.youtube.com/watch?v=" + sys.argv[1], download=False)
v = info["requested_formats"][0]
print("extract %.1fs %s %sp %s fps, tbr %s kbps" % (time.time() - t, v["format_id"], v["height"], v["fps"], v.get("tbr")))
r = subprocess.run(["curl", "-4", "-s", "-o", "/dev/null", "-r", "0-16777215", "--max-time", "40", "-w", "%{speed_download} %{time_total} %{http_code} %{size_download}",
                    "-A", v["http_headers"]["User-Agent"], v["url"]], capture_output=True, text=True).stdout.split()
print("download %.1f Mbit/s over %.1fs, http %s, %s bytes" % (float(r[0]) * 8 / 1e6, float(r[1]), r[2], r[3]))
