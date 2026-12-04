#!/usr/bin/env bash
# Package TV Box on the CardputerZero, install it, and set up yt-dlp + Deno, over SSH.
#
# Usage: ./deploy.sh              (the device in .device at the workspace root)
#        HOST=user@address ./deploy.sh
set -euo pipefail

HOST="${HOST:-$(cat "$(cd "$(dirname "$0")/../.." && pwd)/.device" 2>/dev/null || true)}"
[ -n "$HOST" ] || { echo "Which device? HOST=user@address ./deploy.sh, or put user@address in .device at the workspace root"; exit 1; }
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REMOTE_DIR="dev/tvbox"

echo "==> Copying source to $HOST:~/$REMOTE_DIR"
ssh "$HOST" "rm -rf ~/$REMOTE_DIR && mkdir -p ~/$REMOTE_DIR"
COPYFILE_DISABLE=1 tar -C "$APP_DIR" --exclude=preview --exclude=dist --exclude=__pycache__ --exclude=.git -cf - . |
  ssh "$HOST" "tar -C ~/$REMOTE_DIR -xf -"

echo "==> Packaging on the device"
ssh "$HOST" "cd ~/$REMOTE_DIR && ./scripts/pack-deb.sh . --output-dir dist | grep -E '^(==|-- built)'"

echo "==> Installing"
ssh "$HOST" "sudo apt-get install -y -q --reinstall ~/$REMOTE_DIR/dist/tvbox_*_arm64.deb 2>&1 | tail -1"

echo "==> Setting up yt-dlp and Deno (per user, ~/.local/share/tvbox)"
ssh "$HOST" "/usr/share/APPLaunch/apps/tvbox/setup.sh"

echo "==> Done. Open TV Box from the home screen (or ZeroDesk: Screen > Run an app)."
