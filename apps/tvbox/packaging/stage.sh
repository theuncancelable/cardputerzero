#!/usr/bin/env bash
set -euo pipefail

mkdir -p "$STAGE$APP_INSTALL_DIR/tvbox"
install -m 0644 src/tvbox/*.py "$STAGE$APP_INSTALL_DIR/tvbox/"
install -m 0755 setup.sh "$STAGE$APP_INSTALL_DIR/setup.sh"

tmp=$(mktemp)
cat >"$tmp" <<'WRAP'
#!/bin/sh
# Runs in the app's own venv (yt-dlp + yt-dlp-ejs, kept up to date from the app),
# which also sees the system's Pillow, numpy and evdev. Falls back to the system
# Python if setup hasn't run yet; the app then offers to run it.
PY="$HOME/.local/share/tvbox/venv/bin/python"
[ -x "$PY" ] || PY=python3
PYTHONPATH=/usr/share/APPLaunch/apps/tvbox exec "$PY" -B -m tvbox "$@"
WRAP
install -D -m 0755 "$tmp" "$STAGE$INSTALL_PREFIX/bin/$PKG_NAME"
rm -f "$tmp"

# Ship bytecode (built by the device's own Python) so the app starts without
# recompiling every module: the app runs with -B and can't cache it itself.
# unchecked-hash: never goes stale on timestamps; upgrades replace it with the .py.
python3 -m compileall -q --invalidation-mode unchecked-hash -s "$STAGE" "$STAGE$APP_INSTALL_DIR" >/dev/null
