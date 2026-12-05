#!/bin/sh
# APPLaunch.service runs this (through the drop-in) instead of M5's launcher.
# If fliplaunch can't start, or crashes within 20 s three times in a row this
# boot, it hands the screen back to the stock launcher instead of looping.
STOCK=/usr/share/APPLaunch/bin/M5CardputerZero-APPLaunch
APP=/usr/share/APPLaunch/apps/fliplaunch
FAILS="${XDG_RUNTIME_DIR:-/tmp}/fliplaunch.fails"

[ -f "$APP/fliplaunch/__main__.py" ] || exec "$STOCK"
n=$(cat "$FAILS" 2>/dev/null || echo 0)
[ "$n" -ge 3 ] 2>/dev/null && exec "$STOCK"

# The LCD's driver can load after the session starts (no initramfs): wait for
# it (up to 15 s), then detach Linux's text console from it. Until then the
# boot log shows there; after, it would draw a cursor over the home screen.
i=0
while [ ! -e /dev/fb_lcd ] && [ "$i" -lt 150 ]; do sleep 0.1; i=$((i + 1)); done
sudo -n sh -c 'for v in /sys/class/vtconsole/vtcon*; do echo 0 > "$v/bind"; done' 2>/dev/null || true
# Without the initramfs the panel can end up switched off under a running
# framebuffer (black screen, backlight on). Power-cycle it once so it's
# initialised after everything above has loaded.
fb=$(basename "$(readlink -f /dev/fb_lcd 2>/dev/null)")
[ -n "$fb" ] && sudo -n sh -c "echo 4 > /sys/class/graphics/$fb/blank; sleep 0.2; echo 0 > /sys/class/graphics/$fb/blank" 2>/dev/null || true
# The console's login shell would also get every key typed into the home
# screen and the apps (they read the keyboard directly): switch its keyboard
# off (KDSKBMODE K_OFF; /etc/profile.d/fliplaunch-console.sh repeats it after the
# console logs in). `sudo kbd_mode -f -u -C /dev/tty1` turns it back on.
sudo -n python3 -c 'import fcntl, os; fcntl.ioctl(os.open("/dev/tty1", os.O_RDWR | os.O_NOCTTY), 0x4B45, 4)' 2>/dev/null || true

start=$(date +%s)
PYTHONPATH="$APP" python3 -B -m fliplaunch "$@"
rc=$?
if [ "$rc" -ne 0 ] && [ $(( $(date +%s) - start )) -lt 20 ]; then
  echo $((n + 1)) > "$FAILS"
else
  rm -f "$FAILS"
fi
exit "$rc"
