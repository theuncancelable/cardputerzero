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

start=$(date +%s)
PYTHONPATH="$APP" python3 -B -m fliplaunch "$@"
rc=$?
if [ "$rc" -ne 0 ] && [ $(( $(date +%s) - start )) -lt 20 ]; then
  echo $((n + 1)) > "$FAILS"
else
  rm -f "$FAILS"
fi
exit "$rc"
