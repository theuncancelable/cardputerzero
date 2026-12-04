"""flipkit: the shared pixel-art UI for CardputerZero apps (Flipper / MK4S style).

  gfx     Canvas (2x pixel art, raised/pressed keys, wells, 5x7 font with
          lowercase via keep_case=True, maths symbols), colours,
          FramebufferDisplay (sends only changed rows: the panel has no tear sync)
  anim    frozen-able clock, easing, Tween
  ui      App base (screen stack + wipes, soft-key bar, banner, sleep/dim,
          frame pacing, Fn+H help), ListScreen, Confirm, HelpScreen, spinner, wrap
  textentry  TextEntry: a one-line text box dialog (typing mode, keeps case)
  icons   shared pixel icons
  keys    evdev input -> action names, per-app extras, typing mode, Sym layer
  device  backlight, battery gauge, speaker chimes (all fail quietly off-device)
  run     run(app) frame loop, Settings, logged(main), save_png for previews
"""

__version__ = "0.1.0"
