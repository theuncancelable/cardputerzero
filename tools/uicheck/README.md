# uicheck

Automatic UI checks for every flipkit app, run on the Mac in a few seconds.

```
python3 uicheck/uicheck.py               # every app
python3 uicheck/uicheck.py tunes files   # some (app names or project folders)
python3 uicheck/uicheck.py --approve     # accept today's screens as the goldens
python3 uicheck/uicheck.py --warnings    # also list text shortened with "~"
```

It runs each app's own `--preview` with `flipkit.lint` on, so every piece of
text drawn is checked: **off-screen**, **overflow** (too big for its soft key,
banner, dialog, list row, help key), **overlap** with other text, and
**under-bar** (hidden by the soft-key bar). The kit's widgets are also
**fuzzed** with nasty text (long, unbroken, empty, lowercase, digits).

Every screen is also compared with its approved PNG in `golden/<app>/`. A
change fails until you look at it and run `--approve`. `report/<app>/` gets
`old | new | diff` images for changed screens and a copy with red boxes round
faulty text (yellow for shortened text).

Every app's `deploy.sh` runs it for that app plus the fuzz set first and stops
on a failure (`SKIP_UICHECK=1 ./deploy.sh` to deploy anyway).

Setup, once (Terminal's previews need pyte, Wiki's need libzim):

```
python3 -m venv uicheck/.venv && uicheck/.venv/bin/pip install pillow numpy pyte libzim
```

`fixtures/` has what previews need: a copy of the device's APPLaunch folder
(launcher), a 14 MB test ZIM (Wiki) and DejaVu fonts (Terminal, Wiki).
Clocks are frozen, so screens are the same on every run.

Limits: in an app's own drawing only off-screen, overlap and under-bar are
checked, since the checker doesn't know its boxes. Wrap a box in
`with c.region(x, y, w, h, "name"):` to get the overflow check there too.
Text drawn with a TrueType font (Terminal, Wiki articles) isn't seen, only
the goldens cover it.
