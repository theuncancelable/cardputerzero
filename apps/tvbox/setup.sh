#!/bin/sh
# Per-user setup for TV Box, in ~/.local/share/tvbox (no root needed):
#   venv/     Python venv with the newest yt-dlp and yt-dlp-ejs (sees the system's Pillow/numpy/evdev)
#   bin/deno  Deno, the JS runtime yt-dlp uses to solve YouTube's challenges
# Run again any time to update yt-dlp. The app runs it itself if it's missing.
set -eu
D="${TVBOX_DATA:-$HOME/.local/share/tvbox}"
DENO_VERSION="${DENO_VERSION:-v2.9.8}"
mkdir -p "$D/bin"

if [ ! -x "$D/venv/bin/python" ]; then
  echo "creating venv"
  python3 -m venv --system-site-packages "$D/venv"
fi
echo "installing yt-dlp"
"$D/venv/bin/pip" install -q --disable-pip-version-check -U "yt-dlp[default]"
"$D/venv/bin/python" -c "import yt_dlp, yt_dlp_ejs; print('yt-dlp', yt_dlp.version.__version__)"

if [ ! -x "$D/bin/deno" ]; then
  echo "downloading deno $DENO_VERSION"
  "$D/venv/bin/python" - "$D/bin" "$DENO_VERSION" <<'PY'
import io, os, sys, urllib.request, zipfile
dest, ver = sys.argv[1], sys.argv[2]
url = "https://github.com/denoland/deno/releases/download/%s/deno-aarch64-unknown-linux-gnu.zip" % ver
data = urllib.request.urlopen(url, timeout=120).read()
zipfile.ZipFile(io.BytesIO(data)).extract("deno", dest)
os.chmod(os.path.join(dest, "deno"), 0o755)
PY
fi
"$D/bin/deno" --version | head -1
echo "setup done"
