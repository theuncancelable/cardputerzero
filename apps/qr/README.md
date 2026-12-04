# QR (flipqr)

Shows text, links, the current Wi-Fi network or device info as a QR code on
the CardputerZero, as big and crisp as the 320×170 panel allows: drawn at the
panel's native resolution, pure black on white in every theme, with the
largest whole-pixel module size that fits and a quiet zone (4 modules where it
fits, never under 2).

- **Beside its text:** a 138 px well (up to version 12, ~287 bytes, at ≥ 2 px a module).
- **FULL (soft key / OK):** the whole 162 px height. Codes too big for the well
  (versions 13–15, up to 412 bytes) open in it directly. Any key leaves it.

## Sources

| | |
|---|---|
| TYPE TEXT | anything typed (case kept), up to 412 bytes; SAVE keeps it |
| WI-FI | the active NetworkManager Wi-Fi as a `WIFI:` join code. The password is read with `nmcli -s` (falling back to `sudo -n nmcli`) and goes only into the code: never shown, logged or saved |
| DEVICE | `ssh dog@<ip>`, the IP address, the ZeroDesk URL, the hostname |
| SAVED | `~/.local/share/flipqr/saved.json`, newest first; DEL / EDIT on each |

## For other apps

```
flipqr --text "https://..." [--title NAME]   # straight to the code; ESC quits back
printf %s "$secret" | flipqr --stdin --hide --title "GITHUB"   # secrets: not in argv/ps, not shown
flipqr --wifi | --device ssh|ip|zerodesk|hostname
flipqr --png out.png --text "..."           # just a PNG, no screen
```

- **Secrets:** pass them with `--stdin`, never `--text`. The log
  (`~/.cache/flipqr/flipqr.log`) records argv, and `ps` shows it. `--hide` shows
  only the title.
- **Calling from a flipkit app:** run `flipqr` with `subprocess.run` (it takes the
  screen and keyboard until ESC). Your app's evdev devices queue the keys pressed
  meanwhile, so drain them afterwards or the ESC lands in your app too.
- **Drawing codes inside your own app:** `flipqr/qr.py` + `flipqr/encoder.py` need
  only Pillow. `qr.picture(qr.matrix(text), side_px)` gives a black-and-white RGB
  image to put on the canvas's photo layer.

## Encoder

`encoder.py` is a compact built-in encoder: byte mode (UTF-8), EC level M,
versions 1–15, pure Python (≈ 0.1 s for the biggest code on a Mac). It is
module-for-module identical to Debian's python3-qrcode 8.2 for every mask
(`tests/qrcode_reference.json`, made on the device). It's built in so the
device, the Mac previews and uicheck's venv draw the same codes with no
dependency.

## Checks

```
python3 -m unittest discover -s tests   # reference match, decoding (OpenCV), layout, Wi-Fi escaping
python3 ../../tools/uicheck/uicheck.py qr        # every screen in orange / inverted / glass
HOST=user@cardputer ./deploy.sh      # uicheck + tests, package on the device, install
```

Previews: `cd src && python3 -m flipqr --preview /tmp/qr`.
