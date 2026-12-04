# A1 Panel

A remote for a Bambu Lab A1 on the M5Stack CardputerZero. It talks to Home
Assistant's Bambu Lab integration (ha-bambulab): it gets live updates over
Home Assistant's WebSocket API and sends commands over its REST API.

## Keys

| Key | Status screen | Menus / dialog |
| --- | --- | --- |
| OK / Enter | open menu | press the selected key |
| V | live camera view | (in the view) OK: fill / whole picture |
| T | temperatures | (in temps) ← → or +/- change by 5°, 1 PLA, 2 PETG, 0 off, OK sets |
| I | info page | |
| O | plate picture (during a print) | |
| P | pause / resume | |
| L | light on / off | |
| A | filament screen | |
| ↑ ↓ (fn+F / fn+X, or F / X) | | move |
| ← → (fn+Z / fn+C, or Z / C) | | switch NO / YES, change values |
| Move axes | | arrows X/Y, +/- Z, 1/2/3 step 1/10/50 mm, H home |
| ESC | press twice to exit | back / cancel |

## Button bar (prototype)

The number keys **4 5 6 7 8** sit right under the screen. With the button
bar on, a thin row of five labels (10 of the screen's 81 rows) sits above
them, and each screen sets what they do:

- status: MENU, CAM, TEMP, PAUSE or INFO, LIGHT (PIC while printing: the plate picture)
- lists: BACK, ▲, OK, ▼
- temperatures: BACK, −5, NOZ/BED, +5, SET
- camera: BACK, FIT/FILL, LIGHT
- move axes: BACK, STEP, HOME, Z+, Z−
- stop dialog: NO on the left, YES on the right

All the letter shortcuts still work. Switch the bar on or off under
**Menu → Settings → Button bar**; the choice is saved in `config.json` (`"softkeys"`).

## Screens

- **Menu:** pause/resume and stop during a print, then Camera, Temperatures,
  Controls (light, part fan, speed, move axes, extrude, sound), Filament
  (spool, load, unload), Info.
- **Camera:** shows the camera at the panel's full resolution, with a new
  frame about every 2 s. If the camera switch in Home Assistant is off,
  opening the view turns it on and leaving turns it off again, including when
  you quit the app.
- **Move, extrude, load and unload** are refused while a print is running.
  Stop print, load and unload ask first.
- **Plate** (the PIC key on the status screen while printing, O, or the
  menu): the slicer's picture of the plate, with the file name and how many
  objects are left. SKIP lists the objects; pick one to stop printing it (asks
  first, and won't skip the last one). Copies with the same name are numbered.
  While printing, the PIC key takes the light's place; the light is still in
  the camera view and Controls.
- **Errors** (menu, when there are any): the printer's HMS messages in full,
  coloured by severity. The status screen shows one in red on line 2 only while
  the printer is stopped by it (paused or failed); otherwise a small orange ⚠
  next to the status says there's something here. The printer keeps HMS
  messages listed long after they're dealt with and can't be told to forget
  them, so the app puts them away itself: resuming from a pause hides that
  pause's messages, and HIDE on this screen hides the rest. A hidden message
  comes back only if the printer drops it and reports it again.
- **Alerts:** when a print finishes, fails, or pauses by itself (e.g. filament
  runout), or a new error appears, the screen wakes, a banner opens in the
  middle of the screen for 10 s and the speaker chimes. Any key puts a banner away. Your own pause / stop from the app isn't announced.
  Low Cardputer battery (15 %, 5 %) is announced the same way.
- **Settings:** button bar on/off, screen off after 1 / 2 / 5 min or never
  (it dims 30 s before; any key wakes it and is otherwise ignored; the camera
  view keeps it on), alert sound on/off. Saved in `config.json` as
  `"softkeys"`, `"sleep"` (seconds, 0 = never) and `"alert_sound"`.
- **Info** ends with the Cardputer's battery level.

## Setup on the device

- `~/.config/a1panel/token`: a Home Assistant long-lived access token
  (Profile → Security), mode 600.
- `~/.config/a1panel/config.json`:

  ```json
  {
    "urls": ["http://homeassistant.local:8123", "https://ha.example.com"],
    "entities": {}
  }
  ```

  The app tries the URLs in order. The first one (LAN) gets a 1.5 s timeout,
  so start-up is quick away from home. While on a later URL, the app checks
  the first one every minute and moves back when it's reachable. Each switch
  shows "CONNECTED VIA LAN/WEB".
  It finds the printer's entities by itself. To pin a role to an entity,
  add it under `entities`, e.g. `"light": "light.a1_xxx_chamber_light"`.
  `"demo": true` runs with a sample printer.

## Development

```bash
./deploy.sh                                   # copy, package and install on the Cardputer over SSH
cd src && python3 -m a1panel --preview ../preview   # render every screen to PNGs (works on a Mac)
cd src && python3 -m a1panel --gif ../preview/gifs  # record the animations to GIFs
ssh user@cardputer /usr/share/APPLaunch/bin/a1panel --discover   # show matched entities + state
```

Launch it from ZeroDesk (Screen → Run an app → A1 Panel) or the home screen.
Launchers throw away output, so the app logs to `~/.cache/a1panel/a1panel.log`.

| File | What's in it |
| --- | --- |
| `src/a1panel/ui.py` | screens, layout grid, depth (raised / pressed keys), animations |
| `src/a1panel/anim.py` | animation clock, easing, tweens, frame rates (30 / 8 / 1 fps) |
| `src/a1panel/gfx.py` | 2× canvas, safe area, bevels, framebuffer output (RGB565, only changed rows) |

## Why animations are designed this way

The screen is an ST7789V on SPI (60 MHz) with no tearing-sync pin, mounted
rotated, so a full frame takes about 25 ms to arrive and shows a diagonal tear
while it does. Every app on the device has this problem. A1 Panel works around
it:

- **Only changed rows are sent.** The driver sends exactly the rows written.
  An idle screen sends nothing, and a key press sends about 50 of 170 rows.
- **Animations change a narrow band of rows per frame.** That means wipes
  instead of slides, a dialog that rolls down from its top edge, banners that
  open from their centre line, constant
  speed, and instant list scrolling. The driver merges all changed rows in an
  update into one block, so two far-apart changes cost as much as everything
  between them.
| `src/a1panel/font.py`, `icons.py` | 5×7 pixel font and pixel icons |
| `src/a1panel/ha.py` | Home Assistant connection, LAN/WEB fallback |
| `src/a1panel/printer.py` | entity discovery and the printer state model |
| `src/a1panel/sources.py` | live data from Home Assistant, or demo data |
| `src/a1panel/keys.py` | evdev keyboard input (the Cardputer's keys and ZeroDesk's) |
| `src/a1panel/device.py` | backlight (dim / off), battery gauge, speaker chimes |
| `packaging/` | AppBuilder packaging (meta.env, build.sh, stage.sh, icon) |
