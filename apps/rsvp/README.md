# Reader (fliprsvp)

An RSVP speed reader for the CardputerZero. It shows one word at a time in the same spot. The ORP letter is in the accent colour, under a fixed notch.

- **Books:** `~/Books` (3 levels deep), plus the top level of `~/Documents` and `~/Downloads`, plus the bundled sample (`src/fliprsvp/sample/welcome.md`).
- **Formats:** .epub (zip + OPF + NCX/nav, standard library only), .txt (Gutenberg header and footer stripped, CHAPTER lines become chapters), .md, .html.
- **State:** `~/.local/share/fliprsvp/state.json` (position, wpm, word total per book). Parsed books are cached in `~/.cache/fliprsvp/`.
- **Timing:** each word gets a weight (word length, plus a pause after commas, sentences and paragraphs), and the weights are normalised to a mean of 1 over the book. So the set WPM is the real average. `Player` keeps an absolute schedule, so drawing time never adds up as drift.
- **Frames:** `Reader.frame_interval` is the time to the next word. While playing, only the word band changes (about 29 panel rows per word).
- **Drawing:** the big word and the paused context are DejaVu Sans drawn 1-bit at native resolution (photo layer, already themed, `photo_real`).

```
PYTHONPATH=src python3 -m fliprsvp --preview preview      # screens (Mac)
python3 tests/test_reader.py                              # parser / timing tests
python3 tools/timing.py [BOOK] 300 600 1000               # headless WPM check (Mac or device)
HOST=user@cardputer ./deploy.sh                        # uicheck, package, install
```

Keys are listed in Fn+H.
