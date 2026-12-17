# Third-party material

Everything in this repository is MIT-licensed (see `LICENSE`) except the
items below, which keep their own licences.

## UI sounds (`flipkit/flipkit/sounds/`)

- `move.wav`, `ok.wav`, `back.wav`: from M5Stack's CardputerZero launcher
  (APPLaunch), converted to 22.05 kHz mono. MIT License,
  Copyright (c) 2026 M5Stack Technology CO LTD. The MIT terms are the same
  as in `LICENSE`, with that copyright line.
- `type.wav`, `toast.wav`: from uisfx 0.4.0 (github.com/romainsimon/uisfx),
  CC0 1.0 (public domain).

## Packaging scripts (`apps/*/scripts/pack-deb.sh`)

Based on M5Stack CardputerZero AppBuilder's `pack-deb.sh`. MIT License,
Copyright (c) 2026 eggfly.

## Fonts (`tools/uicheck/fixtures/fonts/`)

DejaVu Sans and DejaVu Sans Mono, used only to render previews on a Mac (the
device has its own copy). DejaVu fonts licence (Bitstream Vera derivative,
free to use and redistribute): https://dejavu-fonts.github.io/License.html

## Steno lessons (Flip Steno, `apps/steno`): built, not included

The steno course comes from Typey Type for Stenographers by Di Does Digital
(DiDoesDigital): the lessons and their words in
github.com/didoesdigital/typey-type-data, GPL-2.0. The stroke hints come from
the Lapwing theory dictionaries by Aerick (github.com/aerickt/plover-lapwing-aio:
the Lapwing JSON dictionaries, Emily's symbols table and Jeff phrasing), MIT. Neither is in
this repository: `apps/steno/tools/build_data.py` downloads both at pinned
commits and writes the lesson words with their Lapwing outlines into
`apps/steno/data/`, which is git-ignored. The Flip Steno package ships that
data with both licences and a note of the source repositories and commits
(`/usr/share/APPLaunch/apps/flipsteno/data/`). No Typey Type code is used.
Of the dictionaries' code, only `jeff-phrasing.py` is loaded, at build time on
the Mac, for its reverse lookup; nothing of it is shipped or run on the device.

## Not included

- M5Stack's AppBuilder and Template: clone them into `vendor/` (see
  `vendor/README.md`).
- M5Stack's original boot splash: copy it from your device (see
  `system/bootsplash/README.md`).
