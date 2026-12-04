"""Time a ytsearch and a stream extraction, and record peak memory of the JS runtime."""
import os, sys, time, threading, subprocess
import yt_dlp

RT = sys.argv[1]  # deno or node
D = os.path.expanduser("~/.local/share/tvbox")
rt = {"deno": {"path": D + "/bin/deno"}} if RT == "deno" else {"node": {}}
peak = {"js": 0}
stop = False

def watch():
    while not stop:
        try:
            out = subprocess.run(["ps", "-C", "deno,node", "-o", "rss="], capture_output=True, text=True).stdout
            v = sum(int(x) for x in out.split() if x.strip())
            peak["js"] = max(peak["js"], v)
        except Exception:
            pass
        time.sleep(0.1)

threading.Thread(target=watch, daemon=True).start()
t = time.time()
with yt_dlp.YoutubeDL({"quiet": True, "source_address": "0.0.0.0", "extract_flat": "in_playlist", "skip_download": True}) as y:
    r = y.extract_info("ytsearch10:" + sys.argv[2], download=False)
print("search %.1fs, %d results" % (time.time() - t, len(r["entries"])))
e0 = r["entries"][0]
print("first:", e0.get("id"), e0.get("title"), e0.get("channel"), e0.get("channel_id"), e0.get("duration"), e0.get("view_count"))
FMT = "bv*[vcodec^=avc1][height<=1080][fps<=30]+ba[ext=m4a]/bv*[vcodec^=avc1][height<=720]+ba[ext=m4a]/b[vcodec^=avc1]/b"
t = time.time()
with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "format": FMT, "js_runtimes": rt, "noplaylist": True, "source_address": "0.0.0.0"}) as y:
    info = y.extract_info("https://www.youtube.com/watch?v=" + e0["id"], download=False)
stop = True
print("extract %.1fs  peak js rss %d MB  self rss %d MB" % (time.time() - t, peak["js"] // 1024,
      int(open("/proc/self/status").read().split("VmHWM:")[1].split()[0]) // 1024))
for f in info.get("requested_formats") or [info]:
    print(" ", f["format_id"], f.get("vcodec"), f.get("acodec"), f.get("height"), f.get("fps"), f.get("protocol"), len(f["url"]))
avc = [f for f in info["formats"] if (f.get("vcodec") or "").startswith("avc1")]
print("avc1 formats:", sorted({(f.get("height"), f.get("fps")) for f in avc}))
