#!/usr/bin/env bash
set -euo pipefail

mkdir -p "$STAGE$APP_INSTALL_DIR/fliptimer"
install -m 0644 src/fliptimer/*.py "$STAGE$APP_INSTALL_DIR/fliptimer/"
mkdir -p "$STAGE$APP_INSTALL_DIR/flipkit"
install -m 0644 src/flipkit/*.py "$STAGE$APP_INSTALL_DIR/flipkit/"   # the shared UI kit, vendored
install -d "$STAGE$APP_INSTALL_DIR/flipkit/sounds" && install -m 0644 src/flipkit/sounds/*.wav "$STAGE$APP_INSTALL_DIR/flipkit/sounds/"   # UI sounds

tmp=$(mktemp)
cat >"$tmp" <<'EOS'
#!/bin/sh
PYTHONPATH=/usr/share/APPLaunch/apps/fliptimer exec python3 -B -m fliptimer "$@"
EOS
install -D -m 0755 "$tmp" "$STAGE$INSTALL_PREFIX/bin/$PKG_NAME"
rm -f "$tmp"

# At login, a helper that rings timers left running across a reboot (it exits
# straight away when nothing is running).
cat >"$tmp" <<'EOS'
[Unit]
Description=Timer: ring countdowns left running across a reboot

[Service]
Type=simple
Environment=PYTHONPATH=/usr/share/APPLaunch/apps/fliptimer
ExecStart=/usr/bin/python3 -B -m fliptimer.helper

[Install]
WantedBy=default.target
EOS
install -D -m 0644 "$tmp" "$STAGE/usr/lib/systemd/user/fliptimer-boot.service"
install -d "$STAGE/usr/lib/systemd/user/default.target.wants"
ln -sf ../fliptimer-boot.service "$STAGE/usr/lib/systemd/user/default.target.wants/fliptimer-boot.service"
rm -f "$tmp"

# Ship bytecode (built by the device's own Python) so the app starts without
# recompiling every module: the app runs with -B and can't cache it itself.
# unchecked-hash: never goes stale on timestamps; upgrades replace it with the .py.
python3 -m compileall -q --invalidation-mode unchecked-hash -s "$STAGE" "$STAGE$APP_INSTALL_DIR" >/dev/null
