#!/usr/bin/env bash
# Package AI Studio on the CardputerZero and install it, over SSH.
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
REMOTE_DIR="dev/aistudio"

echo "==> Copying source to $HOST:~/$REMOTE_DIR"
ssh "$HOST" "rm -rf ~/$REMOTE_DIR && mkdir -p ~/$REMOTE_DIR"
# -h: src/flipkit is a link to the shared kit; send the real files.
COPYFILE_DISABLE=1 tar -h -C "$APP_DIR" --exclude=preview --exclude=dist --exclude=__pycache__ -cf - . |
  ssh "$HOST" "tar -C ~/$REMOTE_DIR -xf -"

echo "==> Testing (offline: a fake API on localhost)"
ssh "$HOST" "cd ~/$REMOTE_DIR/src && PYTHONPATH=. python3 -B -m unittest discover -s ../tests -q"

echo "==> Packaging on the device"
ssh "$HOST" "cd ~/$REMOTE_DIR && ./scripts/pack-deb.sh . --output-dir dist | grep -E '^(==|-- built)'"

echo "==> Installing"
ssh "$HOST" "set -o pipefail; sudo dpkg -i ~/$REMOTE_DIR/dist/aistudio_*_arm64.deb | tail -1"

# Before 0.3.0 this app was "Claude" (package claudechat): remove that one. Its
# keys, settings and chats move over the first time AI Studio starts.
ssh "$HOST" "if dpkg -s claudechat >/dev/null 2>&1; then sudo dpkg -r claudechat | tail -1; fi; rm -rf ~/dev/claudechat"

echo "==> Done. Open AI Studio from the home screen."
