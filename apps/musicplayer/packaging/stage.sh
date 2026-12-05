#!/usr/bin/env bash
set -euo pipefail

mkdir -p "$STAGE$APP_INSTALL_DIR/musicplayer"
install -m 0644 src/musicplayer/*.py "$STAGE$APP_INSTALL_DIR/musicplayer/"
mkdir -p "$STAGE$APP_INSTALL_DIR/flipkit"
install -m 0644 src/flipkit/*.py "$STAGE$APP_INSTALL_DIR/flipkit/"   # the shared UI kit, vendored
install -d "$STAGE$APP_INSTALL_DIR/flipkit/sounds" && install -m 0644 src/flipkit/sounds/*.wav "$STAGE$APP_INSTALL_DIR/flipkit/sounds/"   # UI sounds

tmp=$(mktemp)
cat >"$tmp" <<'EOS'
#!/bin/sh
PYTHONPATH=/usr/share/APPLaunch/apps/musicplayer exec python3 -B -m musicplayer "$@"
EOS
install -D -m 0755 "$tmp" "$STAGE$INSTALL_PREFIX/bin/$PKG_NAME"
rm -f "$tmp"

# The player daemon: a systemd *user* service, started on demand by the app.
install -D -m 0644 packaging/musicplayer.service "$STAGE/usr/lib/systemd/user/musicplayer.service"

# Ship bytecode (built by the device's own Python) so the app starts without
# recompiling every module: the app runs with -B and can't cache it itself.
# unchecked-hash: never goes stale on timestamps; upgrades replace it with the .py.
python3 -m compileall -q --invalidation-mode unchecked-hash -s "$STAGE" "$STAGE$APP_INSTALL_DIR" >/dev/null
