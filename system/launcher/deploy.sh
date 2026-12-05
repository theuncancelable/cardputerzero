#!/usr/bin/env bash
# Package fliplaunch on the CardputerZero and install the .deb, over SSH.
# Installing doesn't switch the home screen; that's `switch.sh on` (see README).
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
REMOTE_DIR="dev/fliplaunch"

echo "==> Copying source to $HOST:~/$REMOTE_DIR"
ssh "$HOST" "rm -rf ~/$REMOTE_DIR && mkdir -p ~/$REMOTE_DIR"
# -h: src/flipkit is a link to the shared kit; send the real files.
COPYFILE_DISABLE=1 tar -h -C "$APP_DIR" --exclude=preview --exclude=dist --exclude=__pycache__ -cf - . |
  ssh "$HOST" "tar -C ~/$REMOTE_DIR -xf -"
echo "==> Packaging on the device"
ssh "$HOST" "cd ~/$REMOTE_DIR && sh packaging/build-deb.sh"
echo "==> Installing"
# No "| tail" here: it would hide a failed install (e.g. dpkg's lock held by apt).
ssh "$HOST" "out=\$(sudo dpkg -i ~/$REMOTE_DIR/dist/fliplaunch_*_all.deb 2>&1) || { echo \"\$out\"; exit 1; }; echo \"\$out\" | tail -1"
ssh "$HOST" "/usr/share/APPLaunch/apps/fliplaunch/switch.sh status"
# The auto power-off service restarts now (it's a separate process; the home
# screen itself only picks up new code when APPLaunch restarts).
ssh "$HOST" "systemctl --user daemon-reload && systemctl --user restart fliplaunch-autooff && systemctl --user is-active fliplaunch-autooff"
