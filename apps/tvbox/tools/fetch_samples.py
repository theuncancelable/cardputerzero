"""Download ~40 s of a few avc1 formats of one video, for decoder benchmarks."""
import os, sys, subprocess
import yt_dlp
from yt_dlp.extractor.youtube.jsc._builtin import ejs
ejs.EJSBaseJCP._ENABLE_PREPROCESSED_PLAYER_CACHE = True
D = os.path.expanduser("~/.local/share/tvbox")
OUT = os.path.expanduser("~/.cache/tvbox-bench")
os.makedirs(OUT, exist_ok=True)
opts = {"quiet": True, "no_warnings": True, "skip_download": True, "source_address": "0.0.0.0",
        "js_runtimes": {"deno": {"path": D + "/bin/deno"}}, "cachedir": D + "/cache",
        "extractor_args": {"youtube": {"skip": ["hls", "dash"]}}}
with yt_dlp.YoutubeDL(opts) as y:
    info = y.extract_info("https://www.youtube.com/watch?v=" + sys.argv[1], download=False)
for f in info["formats"]:
    if f["format_id"] in sys.argv[2:]:
        n = int((f.get("tbr") or 3000) * 1000 / 8 * 45)
        path = os.path.join(OUT, "%s-%s-%sp%s.mp4" % (sys.argv[1], f["format_id"], f.get("height"), f.get("fps")))
        subprocess.run(["curl", "-4", "-s", "-r", "0-%d" % n, "-o", path, "-A", f["http_headers"]["User-Agent"], f["url"]])
        if os.path.exists(path): print(path, os.path.getsize(path) // 1024, "KB", f.get("vcodec"), f.get("tbr"))
