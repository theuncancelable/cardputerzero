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

## Not included

- M5Stack's AppBuilder and Template: clone them into `vendor/` (see
  `vendor/README.md`).
- M5Stack's original boot splash: copy it from your device (see
  `system/bootsplash/README.md`).
