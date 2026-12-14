#!/usr/bin/env bash
# Package Steno on the CardputerZero and install it, over SSH or ADB.
#
# Usage: ./deploy.sh              (the device in .device at the workspace root)
#        ADB=1 ./deploy.sh        (over USB with adb, e.g. away from home Wi-Fi)
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REMOTE_DIR="dev/steno"

# UI checks first (tools/uicheck): text that doesn't fit, screens that changed.
# SKIP_UICHECK=1 deploys anyway.
if [ -z "${SKIP_UICHECK:-}" ]; then
  python3 "$APP_DIR/../../tools/uicheck/uicheck.py" "$(basename "$APP_DIR")" ||
    { echo "UI check failed: images in tools/uicheck/report (SKIP_UICHECK=1 to deploy anyway)"; exit 1; }
fi

# The course: Typey Type's lessons, downloaded and converted (not in git: GPL-2.0).
[ -f "$APP_DIR/data/index.json" ] || python3 "$APP_DIR/tools/build_data.py"

# run: a command as dog, in its home; root: as root; push FILE: to /tmp/flipsteno-src.tar
if [ -n "${ADB:-}" ]; then
  run() { adb shell "su - dog -c \"umask 022 && cd ~ && $1\""; }
  root() { adb shell "export TMPDIR=/tmp; $1"; }
  push() { adb push "$1" /tmp/flipsteno-src.tar >/dev/null && adb shell chown dog /tmp/flipsteno-src.tar; }
  WHERE="adb"
else
  HOST="${HOST:-$(cat "$APP_DIR/../../.device" 2>/dev/null || true)}"
  [ -n "$HOST" ] || { echo "Which device? HOST=user@address ./deploy.sh, ADB=1 ./deploy.sh, or user@address in .device"; exit 1; }
  run() { ssh "$HOST" "$1"; }
  root() { ssh "$HOST" "sudo sh -c \"$1\""; }
  push() { scp -q "$1" "$HOST:/tmp/flipsteno-src.tar"; }
  WHERE="$HOST"
fi

echo "==> Copying source to $WHERE:~/$REMOTE_DIR"
# -h: src/flipkit is a link to the shared kit; send the real files.
t=$(mktemp)
COPYFILE_DISABLE=1 tar -h -C "$APP_DIR" --exclude=./preview --exclude=./dist --exclude=./.cache \
  --exclude=__pycache__ -cf "$t" .
push "$t"
rm -f "$t"
run "rm -rf ~/$REMOTE_DIR && mkdir -p ~/$REMOTE_DIR && tar -C ~/$REMOTE_DIR -xf /tmp/flipsteno-src.tar && rm /tmp/flipsteno-src.tar"

echo "==> Packaging on the device"
run "cd ~/$REMOTE_DIR && ./scripts/pack-deb.sh . --output-dir dist | grep -E '^(==|-- built)'"

echo "==> Fonts (DejaVu)"
root "dpkg -s fonts-dejavu-core >/dev/null 2>&1 || DEBIAN_FRONTEND=noninteractive apt-get install -y fonts-dejavu-core | tail -1"

echo "==> Installing"
root "dpkg -i /home/dog/$REMOTE_DIR/dist/flipsteno_*_arm64.deb | tail -1"

echo "==> Done. Open Flip Steno from the home screen; plug the steno keyboard into USB."
