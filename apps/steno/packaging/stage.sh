#!/usr/bin/env bash
set -euo pipefail

mkdir -p "$STAGE$APP_INSTALL_DIR/flipsteno"
install -m 0644 src/flipsteno/*.py "$STAGE$APP_INSTALL_DIR/flipsteno/"
rm -f "$STAGE$APP_INSTALL_DIR/flipsteno/preview.py"    # Mac previews only
mkdir -p "$STAGE$APP_INSTALL_DIR/flipkit"
install -m 0644 src/flipkit/*.py "$STAGE$APP_INSTALL_DIR/flipkit/"   # the shared UI kit, vendored
install -d "$STAGE$APP_INSTALL_DIR/flipkit/sounds" && install -m 0644 src/flipkit/sounds/*.wav "$STAGE$APP_INSTALL_DIR/flipkit/sounds/"   # UI sounds
# Typey Type's course (GPL-2.0) with Lapwing stroke hints (MIT), built by
# tools/build_data.py, with both licences and where they came from.
install -d "$STAGE$APP_INSTALL_DIR/data"
install -m 0644 data/index.json data/lessons.bin data/LICENSE data/LICENSE-lapwing data/SOURCE.txt \
  "$STAGE$APP_INSTALL_DIR/data/"

tmp=$(mktemp)
cat >"$tmp" <<'EOS'
#!/bin/sh
PYTHONPATH=/usr/share/APPLaunch/apps/flipsteno exec python3 -B -m flipsteno "$@"
EOS
install -D -m 0755 "$tmp" "$STAGE$INSTALL_PREFIX/bin/$PKG_NAME"
rm -f "$tmp"

# Ship bytecode (built by the device's own Python) so the app starts without
# recompiling every module: the app runs with -B and can't cache it itself.
# unchecked-hash: never goes stale on timestamps; upgrades replace it with the .py.
python3 -m compileall -q --invalidation-mode unchecked-hash -s "$STAGE" "$STAGE$APP_INSTALL_DIR" >/dev/null
