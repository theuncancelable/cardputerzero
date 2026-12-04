#!/bin/sh
# Make fliplaunch the home screen, or put M5's stock launcher back.
#   switch.sh on     install the systemd user drop-in and restart APPLaunch.service
#   switch.sh off    remove it and restart (the stock launcher comes back)
#   switch.sh status
# Nothing under /usr/lib is touched: the drop-in lives in ~/.config.
# Restarting APPLaunch.service closes any app started from the home screen
# (ZeroDesk included).
set -e
DIR="$HOME/.config/systemd/user/APPLaunch.service.d"
CONF="$DIR/fliplaunch.conf"
case "$1" in
  on)
    mkdir -p "$DIR"
    cat > "$CONF" <<'CONF'
# fliplaunch replaces M5's home screen. Undo:
#   rm ~/.config/systemd/user/APPLaunch.service.d/fliplaunch.conf && systemctl --user daemon-reload && systemctl --user restart APPLaunch.service
[Service]
ExecStart=
ExecStart=/bin/sh -c 'if [ -x /usr/share/APPLaunch/bin/fliplaunch ]; then exec /usr/share/APPLaunch/bin/fliplaunch; else exec /usr/share/APPLaunch/bin/M5CardputerZero-APPLaunch; fi'
CONF
    rm -f "${XDG_RUNTIME_DIR:-/tmp}/fliplaunch.fails"
    systemctl --user daemon-reload
    systemctl --user restart APPLaunch.service
    ;;
  off)
    rm -f "$CONF"
    rmdir "$DIR" 2>/dev/null || true
    systemctl --user daemon-reload
    systemctl --user restart APPLaunch.service
    ;;
  status)
    if [ -f "$CONF" ]; then echo "fliplaunch is the home screen ($CONF)"; else echo "stock launcher"; fi
    systemctl --user show APPLaunch.service -p ExecStart --value | head -c 200; echo
    ;;
  *) echo "usage: $0 on|off|status" >&2; exit 2 ;;
esac
