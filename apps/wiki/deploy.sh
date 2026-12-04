#!/usr/bin/env bash
# Package Wiki on the CardputerZero and install it, over SSH.
#
# Usage: ./deploy.sh              (the device in .device at the workspace root)
#        HOST=user@address ./deploy.sh
set -euo pipefail

HOST="${HOST:-$(cat "$(cd "$(dirname "$0")/../.." && pwd)/.device" 2>/dev/null || true)}"
[ -n "$HOST" ] || { echo "Which device? HOST=user@address ./deploy.sh, or put user@address in .device at the workspace root"; exit 1; }

# UI checks first (tools/uicheck): text that doesn't fit, screens that changed.
# SKIP_UICHECK=1 deploys anyway.
if [ -z "${SKIP_UICHECK:-}" ]; then
  here="$(cd "$(dirname "$0")" && pwd)"
  python3 "$here/../../tools/uicheck/uicheck.py" "$(basename "$here")" fuzz ||
    { echo "UI check failed: images in tools/uicheck/report (SKIP_UICHECK=1 to deploy anyway)"; exit 1; }
fi
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REMOTE_DIR="dev/wiki"

echo "==> Copying source to $HOST:~/$REMOTE_DIR"
ssh "$HOST" "rm -rf ~/$REMOTE_DIR && mkdir -p ~/$REMOTE_DIR"
# -h: src/flipkit is a link to the shared kit; send the real files.
COPYFILE_DISABLE=1 tar -h -C "$APP_DIR" --exclude=preview --exclude=dist --exclude=__pycache__ -cf - . |
  ssh "$HOST" "tar -C ~/$REMOTE_DIR -xf -"

echo "==> Packaging on the device"
ssh "$HOST" "cd ~/$REMOTE_DIR && ./scripts/pack-deb.sh . --output-dir dist | grep -E '^(==|-- built)'"

echo "==> Dependencies (python3-libzim from Debian)"
ssh "$HOST" "dpkg -s python3-libzim fonts-dejavu-core >/dev/null 2>&1 || sudo DEBIAN_FRONTEND=noninteractive apt-get install -y python3-libzim fonts-dejavu-core | tail -1"

echo "==> Installing"
ssh "$HOST" "set -o pipefail; sudo dpkg -i ~/$REMOTE_DIR/dist/flipwiki_*_arm64.deb | tail -1"

echo "==> Done. Open Wiki from the home screen (or ZeroDesk: Screen > Run an app)."
