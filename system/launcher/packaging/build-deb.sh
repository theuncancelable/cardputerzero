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
# The console's auto-login shell on tty1 would get every key typed into the
# home screen and apps: switch that console's keyboard off once it has logged
# in (logging in resets it). Other terminals (SSH, Terminal app) are untouched.
mkdir -p "$STAGE/etc/profile.d"
cat > "$STAGE/etc/profile.d/fliplaunch-console.sh" <<'PROF'
# fliplaunch: the tty1 console is hidden behind the home screen; stop it taking keys.
if [ "$(tty 2>/dev/null)" = /dev/tty1 ] && [ -x /usr/share/APPLaunch/bin/fliplaunch ]; then
  python3 -c 'import fcntl; fcntl.ioctl(0, 0x4B45, 4)' 2>/dev/null   # KDSKBMODE K_OFF
fi
PROF

# The board can't cut its own power: after a power-off it stays on, backlight
# fully lit, until the switch is slid off. Leave a "powered off" picture on the
# LCD as the very last step (system-shutdown hooks run after every service has
# stopped; the home screen clears the screen as it stops).
PYTHONPATH=src python3 -m fliplaunch.offscreen "$APP/poweroff.fb"
mkdir -p "$STAGE/usr/lib/systemd/system-shutdown"
cat > "$STAGE/usr/lib/systemd/system-shutdown/fliplaunch-off" <<'HOOK'
#!/bin/sh
# fliplaunch: leave the powered-off picture (power icon, switch off then on) on the LCD.
[ "$1" = poweroff ] || exit 0
img=/usr/share/APPLaunch/apps/fliplaunch/poweroff.fb
fb=$(readlink -f /dev/fb_lcd 2>/dev/null)
[ -e "$fb" ] || fb=/dev/fb0
[ -f "$img" ] && cat "$img" > "$fb" 2>/dev/null
exit 0
HOOK
chmod 0755 "$STAGE/usr/lib/systemd/system-shutdown/fliplaunch-off"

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
