# Monitor (sysmon)

A system monitor for the CardputerZero, built on [flipkit](../flipkit). It is meant to
replace `pocket-sysmon` (which is still installed). In the launcher it's called **Monitor**,
and the package is `sysmon`.

```
./deploy.sh                          # package on the device and install (HOST=dog@ip to override)
PYTHONPATH=src python3 -m sysmon --preview preview   # render every screen to PNGs (Mac or device)
PYTHONPATH=src python3 -m sysmon --dump              # print one real sample as JSON (device)
```

## Screens

**Home** (everything at a glance; it updates once a second):

| Left | Right |
|---|---|
| CPU total, history graph (72 s), one bar per core | temperature |
| RAM used/total and bar, swap | battery %, bar, current (mA, − = discharging), time left / to full |
| uptime | charge now / full (mAh), Wi-Fi signal (dBm + bars), SSID, IP |

Colours: values turn orange, then red, when they get high (CPU 70/90 %, RAM 80/92 %,
temperature 65/75 °C, battery ≤15 %). The battery figures turn green while it charges.

**Processes**: every user-space process, sorted by memory (soft key 8 switches to CPU).
Python programs show their module or script name, e.g. `musicplayer` instead of `python3`.
END asks first, then sends SIGTERM, using `sudo` for root's or other users' processes. Processes are
**protected** (drawn dim, END refuses) when they are PID 1, systemd, sshd, NetworkManager,
dbus, wpa_supplicant or the APPLaunch launcher, or when they are this app or anything above it
(the launcher, ZeroDesk or the ssh session that started it).

**Services**: system daemons. A service is listed if it is running or failed now, or if it is
installed as enabled or disabled. One-shot jobs are left out, so you can't start a resize or
key-regeneration script by accident, and so is `debug-shell`. BOOT marks the ones enabled at boot.
RUN / STOP ask first, then run `sudo systemctl start|stop` in the background, showing WAIT on the row
until it finishes. INFO shows the description.
The app never offers to stop ssh, NetworkManager, APPLaunch, dbus, wpa_supplicant, `user@…`
or any `systemd-*` unit. They are listed dim while running and hidden otherwise.

## Keys

**Fn+H** opens the help for whatever screen you're on, listing that screen's keys plus the kit's
common rows. Fn+H, ESC or OK closes it. Nothing announces keys at start-up. An unused key on the
home screen shows "FN+H FOR HELP". The rows are the `HELP` tuples in `ui.py`.

| Key | Home | Processes / Services | Confirm |
|---|---|---|---|
| 4 (soft key) | Processes | back | NO |
| 5 | Services | up | |
| 6 | | END / RUN / STOP | |
| 7 | | down | |
| 8 | | sort CPU/MEM / INFO | YES |
| OK | Processes | act on the selected row (asks first) | answer |
| F / X (↑ ↓) | | move | |
| Z / C (← →) | Services / Processes | | switch NO / YES |
| ESC | twice to quit | back | NO |
| Fn+H | help | help | help |

## How it works

- `stats.py`: the readers. They use `/proc` and `/sys`, the bq27220 gauge at
  `/sys/class/power_supply/bq27220-0`, `/proc/net/wireless` for the signal, `nmcli --rescan no`
  for the SSID (every 15 s) and an ioctl for the IP. A `Collector` thread samples once a second
  and wakes the UI, so the app draws at about 1 fps when idle with no busy loop.
  Processes (~50 ms) and services are read only while their screen is open.
- Services use systemd over D-Bus (`busctl`): unit states take about 45 ms, read every 3 s.
  The unit-file list takes about 2.5 s, so it is read once, the first time the screen opens.
  `systemctl list-units` was too slow on the CM0 (about 1.5 s of CPU per call).
- `ui.py`: `Monitor(App)` home screen. `Table` is a dense 7-row list with instant scrolling,
  used for both lists. `AskFirst` is the kit's `Confirm`, except that YES returns to the list
  instead of the home screen.
- The kit is vendored as in A1 Panel: `src/flipkit` is a symlink, `deploy.sh` tars with `-h`,
  and `packaging/stage.sh` installs `src/flipkit/*.py`. The icon comes from `tools/make_icon.py`.
- Log: `~/.cache/sysmon/sysmon.log`. Settings: `~/.config/sysmon/config.json`. Only `"sleep"`
  (seconds before the screen turns off; 0 = never) is read. The default is the kit's 120 s.

## Measured on the device (Nov 29 2026)

- Idle: 1.07 frames/s, 5.4 % of one core over 30 s (including start-up). A frame renders in 11 ms.
- Actions tested on throwaway targets: SIGTERM to own and root processes, refusal for
  PID 1, self and its parent, start/stop of a temporary unit, refusal to stop ssh and
  NetworkManager, and rejection of bad unit names and actions.

## Compared with pocket-sysmon

Also in pocket-sysmon, not here: network speed graph, disk usage, load average, CPU
frequency and throttling, the IMU bubble level, the microphone meter. New here: services, battery
charge in mAh, protection for system processes, and sudo for ending root processes.
