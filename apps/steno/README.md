# Steno (flipsteno)

Practise Typey Type's steno course on the CardputerZero with a steno keyboard
that types words over USB, such as a Nolltronics EcoSteno in word-output mode
(it translates on its own and sends ordinary HID keystrokes; steno undo is
Backspace). The CardputerZero's own keys drive the app; the steno keyboard only
types into the practice field.

- **Course:** all 470 lessons of Typey Type for Stenographers by Di Does Digital
  (fundamentals, drills, collections, stories), each word with its suggested
  strokes. The data is GPL-2.0 and not in git: `tools/build_data.py` downloads
  typey-type-data at a pinned commit and writes `data/index.json` and
  `data/lessons.bin` (zlib'd `word<TAB>stroke` records per lesson), plus the
  licence and source note. `deploy.sh` builds it if it's missing.
- **Steno keyboard:** any input device named like a steno keyboard
  (`stenoinput.STENO_NAMES`), or any USB keyboard with letter keys. It's grabbed
  and read without the kit's key map, so its letters never move the UI. Hot-plug
  works (rescanned every 3 s).
- **Matching** (like Typey Type's defaults): spaces ignored, case-insensitive
  (a setting), simple typography (curly quotes, dashes, ellipses, accents). A
  word is missed as soon as the typed text stops being the start of it. Typed
  text that matches counts once the keyboard's burst is over (`course.SETTLE`,
  0.15 s, or the next word's space), so a misstroke that starts with the word
  ("there" for "the") is a miss, not a right word plus junk. Each burst is
  logged to `~/.cache/flipsteno/flipsteno.log` with its timing.
- **Practice:** 45 words at a time, each set three times (settings: 15/45/100/all,
  1/3/5; stories run once). Stroke hints always, after a miss, or never; the HINT
  soft key shows them anyway. The diagram is drawn from the outline (Plover
  notation) on the EcoSteno's own layout (two halves, a 4-segment number bar,
  split S-, four star keys, thumbs under the inner columns; from Nolltronics'
  layer diagram and the noll/ecosteno QMK keymap). One stroke gets a lettered
  diagram.
- **Progress:** `~/.local/share/flipsteno/progress.json`. Words typed right 1-29
  times are *seen*, 30+ *memorised* (Typey Type's thresholds). Each lesson keeps
  where it's up to, its best WPM and accuracy, and whether it's been finished.
  Leaving a story part way resumes at that word.

```
python3 tools/build_data.py                               # download + convert the course
PYTHONPATH=src python3 -m flipsteno --preview preview     # screens (Mac)
python3 tests/test_steno.py                               # matching / progress tests
./deploy.sh            (or ADB=1 ./deploy.sh over USB)    # uicheck, package, install
```

Keys are listed in Fn+H.
