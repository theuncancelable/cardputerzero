#!/bin/sh
# Build fliplaunch_<version>_all.deb into dist/ (run on the device: needs dpkg-deb).
# No .desktop file: the launcher must not list itself.
set -eu
cd "$(dirname "$0")/.."
VER=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' src/fliplaunch/__init__.py)
STAGE=$(mktemp -d)
APP="$STAGE/usr/share/APPLaunch/apps/fliplaunch"
mkdir -p "$APP/fliplaunch" "$APP/flipkit" "$STAGE/usr/share/APPLaunch/bin" "$STAGE/DEBIAN" dist
install -m 0644 src/fliplaunch/*.py "$APP/fliplaunch/"
install -m 0644 src/flipkit/*.py "$APP/flipkit/"            # the shared UI kit, vendored
install -d "$APP/flipkit/sounds" && install -m 0644 src/flipkit/sounds/*.wav "$APP/flipkit/sounds/"   # UI sounds
install -m 0755 packaging/switch.sh "$APP/switch.sh"
install -m 0755 packaging/fliplaunch.sh "$STAGE/usr/share/APPLaunch/bin/fliplaunch"
# Auto power-off (fliplaunch.autooff): a user service, on for every login.
mkdir -p "$STAGE/usr/lib/systemd/user/default.target.wants"
cat > "$STAGE/usr/lib/systemd/user/fliplaunch-autooff.service" <<UNIT
[Unit]
Description=Power off the CardputerZero when it's left alone (fliplaunch AUTO OFF)

[Service]
Environment=PYTHONPATH=/usr/share/APPLaunch/apps/fliplaunch
ExecStart=/usr/bin/python3 -B -m fliplaunch.autooff
Restart=on-failure
RestartSec=30
Nice=10

[Install]
WantedBy=default.target
UNIT
ln -sf ../fliplaunch-autooff.service "$STAGE/usr/lib/systemd/user/default.target.wants/fliplaunch-autooff.service"
# Ship bytecode built by the device's Python so the home screen starts without
# recompiling (it runs with -B); unchecked-hash never goes stale on timestamps.
python3 -m compileall -q --invalidation-mode unchecked-hash -s "$STAGE" "$APP" >/dev/null
cat > "$STAGE/DEBIAN/control" <<CTL
Package: fliplaunch
Version: $VER-1
Architecture: all
Maintainer: dog
Depends: python3, python3-pil, python3-evdev, network-manager, wireplumber
Description: Flipper-style home screen for the CardputerZero
 Replaces APPLaunch's home screen through a systemd user drop-in
 (see /usr/share/APPLaunch/apps/fliplaunch/switch.sh). Lists the same apps.
CTL
dpkg-deb --root-owner-group --build "$STAGE" "dist/fliplaunch_${VER}-1_all.deb" >/dev/null
rm -rf "$STAGE"
echo "-- built dist/fliplaunch_${VER}-1_all.deb"
