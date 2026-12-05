#!/usr/bin/env bash
set -euo pipefail

mkdir -p "$STAGE$APP_INSTALL_DIR/flipvault"
install -m 0644 src/flipvault/*.py "$STAGE$APP_INSTALL_DIR/flipvault/"
mkdir -p "$STAGE$APP_INSTALL_DIR/flipkit"
install -m 0644 src/flipkit/*.py "$STAGE$APP_INSTALL_DIR/flipkit/"   # the shared UI kit, vendored
install -d "$STAGE$APP_INSTALL_DIR/flipkit/sounds" && install -m 0644 src/flipkit/sounds/*.wav "$STAGE$APP_INSTALL_DIR/flipkit/sounds/"   # UI sounds
install -m 0755 packaging/flipvault-hid "$STAGE$APP_INSTALL_DIR/flipvault-hid"   # USB keyboard gadget (run with sudo)

tmp=$(mktemp)
cat >"$tmp" <<'EOS'
#!/bin/sh
# Let Vault lock its memory (keeps secrets out of swap); harmless if sudo says no.
sudo -n prlimit --pid $$ --memlock=unlimited:unlimited 2>/dev/null
PYTHONPATH=/usr/share/APPLaunch/apps/flipvault exec python3 -B -m flipvault "$@"
EOS
install -D -m 0755 "$tmp" "$STAGE$INSTALL_PREFIX/bin/$PKG_NAME"
rm -f "$tmp"

# Security keys on the USB-A port: readable by plugdev (see the rule).
install -D -m 0644 packaging/70-flipvault-fido.rules "$STAGE/etc/udev/rules.d/70-flipvault-fido.rules"

# Ship bytecode (built by the device's own Python) so the app starts without
# recompiling every module: the app runs with -B and can't cache it itself.
# unchecked-hash: never goes stale on timestamps; upgrades replace it with the .py.
python3 -m compileall -q --invalidation-mode unchecked-hash -s "$STAGE" "$STAGE$APP_INSTALL_DIR" >/dev/null
