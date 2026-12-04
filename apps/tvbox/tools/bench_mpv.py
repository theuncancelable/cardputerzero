"""Play a file with mpv for N seconds and report CPU use and dropped frames.

  bench_mpv.py SECONDS FILE [mpv options...]
CPU is the mpv process's user+sys time over wall time (100% = one of the 4 cores).
"""
import re, resource, subprocess, sys, time
secs, path, extra = float(sys.argv[1]), sys.argv[2], sys.argv[3:]
cmd = ["mpv", "--no-config", "--really-quiet", "--no-audio", "--length=%g" % secs,
       "--term-status-msg=", "--term-playing-msg=", 
       "--script-opts=", "--msg-level=all=error",
       "--script=/tmp/stats.lua",
        
       *extra, path]
def cma_free():
    for line in open("/proc/meminfo"):
        if line.startswith("CmaFree"):
            return int(line.split()[1]) // 1024
t = time.time()
proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
low = cma_free()
while proc.poll() is None and time.time() - t < secs + 40:
    low = min(low, cma_free())
    time.sleep(0.5)
if proc.poll() is None:
    proc.kill()
out = proc.communicate()[0]
wall = time.time() - t
ru = resource.getrusage(resource.RUSAGE_CHILDREN)
stats = re.findall(r"STAT [^\r\n]*", out)
last = stats[-1] if stats else ("FAILED " + out.strip().replace("\n", " | ")[-200:])
print("%-58s cpu %5.1f%%  rss %3d MB  cma-low %2d MB  %s" % (" ".join(x for x in extra if "drm-device" not in x and "gpu-context" not in x and x != "--vo=gpu")[:58], (ru.ru_utime + ru.ru_stime) / wall * 100,
                                                  ru.ru_maxrss // 1024, low, last.strip()))
