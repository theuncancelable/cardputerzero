# flipkit

The shared pixel-art UI for CardputerZero apps: Flipper Zero look, Prusa MK4S
layout, a soft-key bar on the physical keys 4–8. A1 Panel is built on it.

```
python3 -m flipkit --preview /tmp/kit    # render the gallery to PNGs (Mac or device)
python3 -m flipkit                       # run the gallery on the device
```

## What's in it

| Module | |
|---|---|
| `gfx` | `Canvas` (160×85 panel, 154×81 safe area, drawn 2×): raised / pressed / animated keys, wells, stripes, 5×7 font at any scale, a photo layer. Colours. `FramebufferDisplay` sends only changed rows. |
| `ui` | `App` base: screen stack with wipes, soft-key bar, centred banner (toast / alert), sleep and dim, ESC-twice-to-quit, frame pacing. `ListScreen`, `Confirm`, `draw_spinner`, `wrap`. |
| `icons` | Shared 7-ish px icons (BACK, CHECK, WARN, arrows, GEAR, BELL, BATTERY…). |
| `keys` | evdev → action names (`up`/`down`/`left`/`right`, `ok`, `back`, `s0`–`s4`, `plus`/`minus`) plus per-app extras. |
| `device` | Backlight, battery gauge, speaker chimes. All silently do nothing off-device. |
| `run` | `run(app)` frame loop, `Settings`, `logged(main, name)`, `save_png` for previews. |
| `lint` | Layout checks (off by default): text off-screen, too big for its box (`Canvas.region`), overlapping, or under the soft-key bar. Run across every app by `../tools/uicheck`. |

## Making an app

```python
from flipkit import icons
from flipkit.ui import App, ListScreen

class Home(App):
    TITLE = "HELLO KEYS"
    HELP = (("OK", "MENU"),)

    def draw_home(self, c, st):
        c.text(77, 30, "HELLO", (255, 122, 24), scale=2, align="center")

    def home_softkeys(self, st):
        return [("MENU", None, "ok"), None, None, None, ("", icons.BACK, "back")]

    def home_key(self, k):
        if k == "ok":
            self.push(MyMenu())
        else:
            super().home_key(k)       # ESC twice quits, other keys point to Fn+H
```

Other screens are plain objects with `draw(app, c, st)`, `key(app, k)`,
`busy()`, `softkeys(app, st)` and `modal`; subclass `ListScreen` for menus.
Hooks on `App`: `state()` (the data every draw gets), `update(st)` (once per
frame, raise alerts here), `busy()` / `ambient()` (how fast to draw).
Set `app.overlay.band = lambda: (top, bottom)` to centre banners in a gap
of your home screen.

**Keys are explained in one place: Fn+H.** Give the app `TITLE` and
`HELP = (("KEYS", "WHAT THEY DO"), ...)`, and any screen with its own keys its
own `HELP` (and `TITLE`). Fn+H (KEY_HELP) opens `HelpScreen` from anywhere with those rows
plus the common ones (4-8, ESC, Fn+H). Don't announce keys at launch or in
banners; an unused key on the home screen just says "FN+H FOR HELP".

**Typing.** Push `TextEntry(title, text, on_done, validate=None, hint=None,
secret=False)` (in `flipkit.textentry`) for a name, search or password. While a
screen with `wants_text = True` is on top, `run()`'s key reader types: printable
keys arrive as `"ch:x"` (Shift and the Sym layer applied, read from the device's
keymap file), Backspace `"del"`, the real arrows move, Enter `"ok"`, Esc `"back"`,
and the soft keys move to Fn+4-8 (plain 4-8 type digits). Fn+H still opens help.
Pass `run(app, keys=...)` to use your own reader instead.

**Case and symbols.** Text is upper-case by default. `c.text(..., keep_case=True)`
(also `text_width`, `fit`, `fit_middle`, `label`) draws lowercase with its own
glyphs, for file names and typed text; `ListScreen.KEEP_CASE = True` does it for a
list. The font also has × ÷ √ π ≈ ∞ → { } \\ ^ $ ` for maths and typing.

**Dialogs.** `Confirm` closes every screen on YES (back home: right for "stop the
print"). Set `CLOSE_ALL = False` on a subclass to close only the dialog (e.g.
"delete this file?" inside a folder).

Rules that keep the SPI panel from tearing: animate a band of rows, not the
whole screen (wipes, unfolds), and draw at 1 fps when nothing moves.

## Using it in an app

Each app ships its own copy, so apps never break each other:

1. `ln -s ../../../flipkit/flipkit src/flipkit` in the app (`apps/<app>/src`).
2. Its `deploy.sh` tars with `-h` so the real files go to the device.
3. Its `packaging/stage.sh` installs `src/flipkit/*.py` next to the app's package.

A fix here reaches an app on its next deploy. See `../a1panel` for a full example.
