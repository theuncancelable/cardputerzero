# CardputerZero apps

Pixel-art apps, a home screen and a UI kit for the
[M5Stack CardputerZero](https://docs.m5stack.com/), a pocket Linux computer
with a 320×170 screen and a keyboard. Everything shares one look: Flipper
Zero-style pixel art, a soft-key bar on the number keys under the screen, and
three themes (orange, inverted, glass).

## Apps

| App | |
|---|---|
| [A1 Panel](apps/a1panel) | Remote for a Bambu Lab A1 3D printer, through Home Assistant |
| [AI Studio](apps/aistudio) | Chat with Claude or Gemini (bring your own API key) |
| [Calculator](apps/calculator) | Calculator with a unit converter, number bases and tip & split |
| [Files](apps/files) | File manager: browse, view, rename, copy, move, trash |
| [IR Remote](apps/irremote) | Learn buttons from real remotes and send them; imports Flipper `.ir` files |
| [Monitor](apps/sysmon) | System monitor: CPU, memory, battery, Wi-Fi, processes, services |
| [Network](apps/nettools) | Wi-Fi scan, ping, LAN devices, port check, speed test |
| [QR](apps/qr) | Show text, links, Wi-Fi logins or device info as a QR code |
| [Reader](apps/rsvp) | RSVP speed reader for `.txt` and `.epub` books |
| [Recorder](apps/recorder) | Voice recorder and player |
| [Terminal](apps/terminal) | bash in the pixel style |
| [Timer](apps/timer) | Stopwatch, countdowns and Pomodoro, alerting in the background |
| [Tunes](apps/musicplayer) | Music player for local files and YouTube audio, with playlists and favourites |
| [TV Box](apps/tvbox) | Ad-free YouTube on a TV over HDMI, with the Cardputer as the remote |
| [Vault](apps/vault) | TOTP 2FA codes and passwords, encrypted, with USB auto-typing |
| [Wiki](apps/wiki) | Offline Wikipedia from Kiwix `.zim` files |

**System:** [fliplaunch](system/launcher), a replacement home screen and
Settings (themes, icon styles, UI sounds, Wi-Fi, Bluetooth, updates), and a
[boot splash](system/bootsplash).

## Layout

| Folder | |
|---|---|
| `flipkit/` | The shared UI kit: canvas, screens, soft keys, themes, UI sounds, key repeat, layout lint. Every app vendors it (`src/flipkit` is a link). |
| `apps/` | One folder per app, each with its own `deploy.sh`, `packaging/` and README. |
| `system/` | The launcher and the boot splash. |
| `tools/uicheck/` | Renders every screen of every app in all three themes, checks text fits and compares with approved screenshots. `deploy.sh` runs it first. |
| `tools/appicons/` | The hand-drawn icon glyphs, built into each app's package and the launcher. |
| `vendor/` | Where M5Stack's AppBuilder and Template go (not included). |

## Deploying

Each app is packaged on the device and installed over SSH:

```
echo user@cardputer > .device          # your device, once (not committed)
cd apps/timer && ./deploy.sh
```

`HOST=user@address ./deploy.sh` works too. Apps run from the launcher
(stock or fliplaunch). Before deploying, the UI checks need a little Python
environment: see `tools/uicheck/README.md`.

## Licence

MIT, see `LICENSE`. Some sounds, fonts and scripts come from elsewhere: see
`THIRD_PARTY.md`.
