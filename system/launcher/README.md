# fliplaunch: a Flipper-style home screen for the CardputerZero

A replacement for M5's stock launcher (APPLaunch), built on [flipkit](../flipkit).
It lists the same apps, starts them the same way, and is installed with a
systemd user drop-in, so switching back is one command.

![home](preview/1-home-orange.png) ![settings](preview/6-settings.png)

## Put the stock launcher back

```bash
rm ~/.config/systemd/user/APPLaunch.service.d/fliplaunch.conf && systemctl --user daemon-reload && systemctl --user restart APPLaunch.service
```

On the device itself: **⚙ → UNINSTALL** does the same (or **⚙ → STOCK LAUNCHER** for
just this boot). `switch.sh off` does it too (below). Restarting APPLaunch.service
closes any app started from the home screen, ZeroDesk included.

If fliplaunch fails to start, or crashes within 20 s three times in a row, its
wrapper starts the stock launcher instead, until the next reboot.

## Use

| Key | |
|---|---|
| arrows (fn + F/X/Z/C) | move around the icon grid (10 apps a page) |
| OK / Enter / Space | open the app |
| a letter | jump to the next app starting with it (not F, X, Z, C: those are the arrow keys) |
| 4 ⚙ · 5 ◀ · 6 OPEN · 7 ▶ · 8 🌐 | soft keys under the screen: settings, page, open, Wi-Fi |
| volume / brightness keys, `-` `=` | volume and brightness, anywhere on the home screen |
| hold ESC 3 s inside an app | stops a stuck app (SIGTERM to its process group, SIGKILL 3 s later) |
| **Fn+H** | help: the keys for whatever screen you're on (home, arrange, settings, Wi-Fi, password) |

There are no key hints on screen: Fn+H is the one place keys are listed (flipkit's
shared help, `App.HELP` / each screen's `HELP`). ESC on the home screen does nothing
(a launcher never quits); any other unused key shows "FN+H FOR HELP".

The status line shows the time, Wi-Fi signal and battery (green with a + while
charging). The battery is read every 2 s; the kernel driver (bq27xxx) re-reads the
gauge chip at most every 5 s, so plugging in shows within about 5 s. The dots in
the middle are the pages.

**Settings (⚙):** Wi-Fi (scan, join, type a password, radio on/off), brightness,
volume, screen sleep (30 s to never, dims first), icon style, about (IP address),
stock launcher, uninstall, restart, power off. On a row with a value, ◀ ▶ or the
`+` soft key change it.

**Arranging the home screen (⚙ → ARRANGE HOME):** the grid shows every app,
hidden ones faded. OK (or the MOVE key) picks the selected icon up; the arrows
move it; OK drops it. HIDE / SHOW (key 8, or H) hides an app from the home screen
without uninstalling it. DONE (key 4) or ESC returns. **⚙ → RESET LAYOUT** goes
back to A-Z with nothing hidden and only the MY APPS group. The layout is saved in
`~/.config/fliplaunch/config.json` (`order`, `hidden`, by each app's Exec line);
apps installed later appear after the ones you've arranged.

![arrange](preview/12-arrange-moving.png)

**Groups:** each group is a shelf: the two rows of icons, scrolled sideways with
◀ ▶ (pages of 10). Down from the bottom row goes to the next group's shelf, up from
the top row to the one before; the group's name is in the status line, its pages
are the marks under it. Apps in no group come last, as OTHER APPS. Your own apps
start in **MY APPS**: the apps whose .deb has the AppBuilder's maintainer,
`CardputerZero-Examples` (A1 Panel, AI Studio, Filer, Calculator, Recorder,
Terminal, Wiki, Tunes, Monitor); apps of yours installed later join it by
themselves. In Arrange mode, pick an app up and push it past the top or bottom row
to carry it into the next group, or press **G** for the groups menu: pick a group,
make a new one (type a name), take the app out of its group, or rename / ungroup
the group it's in. An emptied group disappears (MY APPS stays, ready for new apps).
Saved in `config.json` as `groups` (`[name, [Exec, ...]]`, shelf order), `own_group`
and `loose` (your apps taken out of MY APPS).

![groups](preview/28-group-home.png) ![other apps](preview/29-group-other.png)

**Hand-drawn icons:** the user's own apps (A1 Panel, Tunes, Monitor, Filer,
Calculator) plus the App Store and ZeroDesk use pixel art instead of their own
icons, in every icon style. The art's single source is `../../tools/appicons/`: edit
`appicons/art.py` (16×16 glyphs; `build.py` adds the 20×20 tile, bevel and shadow),
add the app's Exec line to `EXEC` in `appicons/build.py`, then run
`python3 build.py --install` to regenerate `src/fliplaunch/iconart.py`. Don't edit
`iconart.py` by hand. `customicons.py` only turns that art into images.

**Work / uni Wi-Fi (WPA-Enterprise, 802.1X):** these networks show **ENT** next to
their signal. OK opens a form: username, password, METHOD (PEAP or TTLS), INNER
(MSCHAPv2, PAP or GTC) and CHECK CERT (off: don't verify the server, like a phone's
"don't validate"; on: check it against the system CA certificates). PEAP + MSCHAPv2
covers eduroam and most offices. JOIN (key 8) saves a NetworkManager profile named
after the network and connects; later joins need nothing. If it fails, the profile is
removed again and nmcli's reason is shown (with the password masked). Certificate
login (EAP-TLS) isn't on the device; make that profile over SSH with
`nmcli con add ... 802-1x.eap tls 802-1x.client-cert ...`. Note: the password is
passed to `nmcli con add` on its command line for a moment while the profile is made.

![enterprise](preview/17-enterprise.png)

**Icon styles:** ORANGE (each app's icon redrawn in the kit's orange ramp,
dithered), COLOUR (the icon's colours at 20×20 chunky pixels) and PHOTO (the icon
at full panel resolution, 40×40, while the home screen is still).

## How it matches the stock launcher

Read from M5's MIT source, github.com/CardputerZero/launcher (`projects/APPLaunch`
and `ext_components/cp0_lvgl`):

- **App list:** every `/usr/share/APPLaunch/applications/*.desktop` with the same
  rules as `desktop_entry.cpp`: `[Desktop Entry]` only, Name and Exec required,
  `Hidden`/`NoDisplay`/`Type≠Application` hidden, duplicate Exec skipped. Icon: an
  absolute path, `share/images/x.png` under `/usr/share/APPLaunch`, or a bare
  `x.png` meaning `share/images/x.png`. The App Store and M5's calculator are built
  into the stock launcher (no .desktop), so they're added when their programs exist.
  The list is re-read when the folder changes and after every app, so new .debs
  appear by themselves. Sorted by name (the stock launcher uses install order).
- **Launching** (`cp0_external_app_runner.cpp`): the launcher becomes a child
  subreaper, runs `sh -c "<Exec>"` in its own process group as the same user, with
  `APPLAUNCH_LINUX_FBDEV_DEVICE` = `LV_LINUX_FBDEV_DEVICE` = `/dev/fb_lcd` and
  `APPLAUNCH_LINUX_KEYBOARD_DEVICE` = `LV_LINUX_KEYBOARD_DEVICE` =
  `/dev/input/by-path/platform-3f804000.i2c-event`. Working directory is
  `/usr/share/APPLaunch` (the service's). While the app runs the launcher draws
  nothing and ignores keys (the keyboard is shared, never grabbed), only watching
  for a 3 s ESC hold. It returns when the whole process group is gone, then
  redraws the whole screen, re-opens the keyboards (ZeroDesk adds its own) and
  sets its brightness again.
- **Sysplause** only affects `Terminal=true` apps in the stock launcher: after the
  program ends, its built-in terminal waits for an extra key so you can read the
  output. No installed app uses `Terminal=true`; fliplaunch has no terminal, so it
  says to use the stock launcher for such an app.
- **Not carried over:** the stock launcher's built-in pages (CLI, Python, SSH, IP
  panel, games, Bluetooth, software update, lock screen, screenshot keys). Use
  **⚙ → STOCK LAUNCHER** for those. There's no power-key handling in either
  launcher (systemd-logind owns that).

## Speed and memory (measured on the device)

- Start-up: 1.0 s from service start to the first frame (2.1 s on the very first
  run, while it converts the icons). 1.1 s of a cold start is Python importing Pillow and evdev.
- Idle: one frame a second, and only changed rows go to the panel (none, most seconds).
- ~32 MB resident (stock: ~12 MB). No numpy: the RGB565 conversion is done with
  Pillow (`display.py`), which saves ~15 MB. The `evdev` module flipkit's key
  reader imports costs ~8 MB of that (it pulls in asyncio).
- Icons are converted once and cached in `~/.cache/fliplaunch/icons/`.

## Tested on the device (29 Nov 2026)

Opened from the new home screen and back again: A1 Panel (ESC twice), Tunes
(its playback daemon is a separate user service and keeps running), ZeroDesk (web UI
answered on :8443, ESC quits back home), and ZClaw closed by holding ESC 3 s.
SSH stayed up throughout. Settings and the Wi-Fi list show live values. Not tried:
joining another network (it would drop SSH), restart/power off, UNINSTALL from
the menu (`switch.sh off` does the same thing).

The whole frame is re-sent every 30 s and on waking from sleep, in case the boot
console or a crashed app drew over the panel. At start it waits up to 30 s for
`/dev/fb_lcd`, in case the LCD driver loads late.

If the screen is black while `brightness` reads 100 and frames reach the panel
(`/sys/bus/spi/devices/spi0.0/statistics/bytes_tx` grows), it isn't the launcher.
On 29 Nov that happened with `auto_initramfs=0` in the boot config (LCD and
backlight drivers loading late). Setting it back to 1 fixed it. Don't use the
"actual" line in `/sys/kernel/debug/pwm` as a check: this driver always reports it disabled.

Keyboards are re-scanned whenever `/dev/input` changes, so a USB or Bluetooth
keyboard connected later works on the home screen too.

## Files

| | |
|---|---|
| `src/fliplaunch/apps.py` | .desktop parsing and icon paths |
| `src/fliplaunch/appicons.py` | the three icon styles, cache |
| `src/fliplaunch/customicons.py` | hand-drawn icons, from `iconart.py` (generated by `../../tools/appicons/build.py`) |
| `src/fliplaunch/runner.py` | launching apps, handing over screen and keys |
| `src/fliplaunch/system.py` | battery/Wi-Fi status, nmcli, wpctl, backlight, power, uninstall |
| `src/fliplaunch/ui.py` | home grid, status line, settings, Wi-Fi, password entry |
| `src/fliplaunch/display.py` | framebuffer output without numpy |
| `src/flipkit` | link to the shared kit (vendored into the .deb) |
| `packaging/fliplaunch.sh` | what the service runs; falls back to the stock launcher |
| `packaging/switch.sh` | `on` / `off` / `status`: the drop-in |

## Build, install, switch

```bash
python3 -m fliplaunch --preview ../preview --root <copy of /usr/share/APPLaunch>   # from src/, on the Mac
./deploy.sh                                   # builds and installs the .deb (doesn't switch)
ssh user@cardputer /usr/share/APPLaunch/apps/fliplaunch/switch.sh on      # make it the home screen
ssh user@cardputer /usr/share/APPLaunch/apps/fliplaunch/switch.sh off     # stock launcher back
```

The drop-in (`~/.config/systemd/user/APPLaunch.service.d/fliplaunch.conf`) only
replaces `ExecStart`, and falls back to the stock binary if fliplaunch is
uninstalled. Nothing under `/usr/lib` or in the applaunch package is changed.
Logs: `~/.cache/fliplaunch/fliplaunch.log`; settings: `~/.config/fliplaunch/config.json`.
