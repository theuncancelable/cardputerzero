"""Which YouTube player clients give avc1 streams without solving JS challenges, and how fast."""
import os, sys, time
import yt_dlp
D = os.path.expanduser("~/.local/share/tvbox")
vid = sys.argv[1]
for client in sys.argv[2:]:
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "source_address": "0.0.0.0", "noplaylist": True,
            "format": "bv*[vcodec^=avc1][height<=1080][fps<=30]+ba[ext=m4a]/bv*[vcodec^=avc1][height<=720]+ba[ext=m4a]/b",
            "js_runtimes": {"deno": {"path": D + "/bin/deno"}}, "cachedir": D + "/cache",
            "extractor_args": {"youtube": {"player_client": [client]}}}
    t = time.time()
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info("https://www.youtube.com/watch?v=" + vid, download=False)
        avc = sorted({(f.get("height"), f.get("fps")) for f in info["formats"] if (f.get("vcodec") or "").startswith("avc1")})
        print("%-14s %5.1fs  picked %-8s avc1=%s" % (client, time.time() - t, info["format_id"], avc))
    except Exception as ex:
        print("%-14s %5.1fs  FAILED %s" % (client, time.time() - t, str(ex)[:120]))
