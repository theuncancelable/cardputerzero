#!/usr/bin/env bash
# Package Vault on the CardputerZero and install it, over SSH.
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
REMOTE_DIR="dev/vault"

echo "==> Testing (RFC 6238 vectors, crypto)"
(cd "$APP_DIR" && python3 -W ignore::ResourceWarning -m unittest discover -s tests -q)

echo "==> Copying source to $HOST:~/$REMOTE_DIR"
ssh "$HOST" "rm -rf ~/$REMOTE_DIR && mkdir -p ~/$REMOTE_DIR"
# -h: src/flipkit is a link to the shared kit; send the real files.
COPYFILE_DISABLE=1 tar -h -C "$APP_DIR" --exclude=preview --exclude=dist --exclude=__pycache__ -cf - . |
  ssh "$HOST" "tar -C ~/$REMOTE_DIR -xf -"

echo "==> Testing on the device (cryptography version there)"
ssh "$HOST" "cd ~/$REMOTE_DIR && python3 -W ignore::ResourceWarning -m unittest discover -s tests -q 2>&1 | tail -2"

echo "==> Packaging on the device"
ssh "$HOST" "cd ~/$REMOTE_DIR && ./scripts/pack-deb.sh . --output-dir dist | grep -E '^(==|-- built)'"

echo "==> Installing"
ssh "$HOST" "set -o pipefail; sudo dpkg -i ~/$REMOTE_DIR/dist/flipvault_*_arm64.deb | tail -1"

echo "==> Done. Open Vault from ZeroDesk (Screen > Run an app) or the home screen."
