# Terminal (flipterm)

bash on the CardputerZero, in the flipkit look. Launcher name **Terminal**,
package `flipterm`.

```
./deploy.sh                          # copy, test (on the device), package, install
HOST=user@cardputer ./deploy.sh
cd src && FLIPTERM_FONT=/path/DejaVuSansMono.ttf python3 -m flipterm --preview ../preview   # Mac PNGs (pyte in a venv)
```

## What it does

- `bash -l -i` in a pty (`ptyprocess`), `TERM=xterm-256color`, started in `~`.
  `exit` / Ctrl+D closes the app and returns to the launcher.
- Emulated with `pyte` 0.8 (`term.py`), plus what pyte lacks: a 1000-line
  scrollback, the alternate screen (vim/htop/less give the shell's screen back on
  exit), resizing that keeps the cursor's line, and a filter for xterm's
  `CSI > …` sequences (pyte would read vim's `CSI >4;2m` as "underline on").
  A bad sequence resets the parser instead of killing the app.
- Drawn at the panel's native 320 px above the kit's soft-key bar (`view.py`,
  `display.py`) in DejaVu Sans Mono, 1-bit (no smoothing): **11 px in 7×13 cells
  → 45×11** (default), **12 px → 40×10**, **10 px → 53×12**; FONT cycles them.
  (The kit's pixel fonts, 80×24 / 53×18, were tried first and were unreadable on
  the 1.9" panel.) Box-drawing and block characters are drawn to fill the cell
  (`glyphs.py`). Only rows pyte marks dirty (plus the
  cursor's old/new row) are redrawn, only changed panel rows are sent, and frames
  are paced to 1.5× the last frame's cost (≥40 ms) while output streams.
- Colours: ANSI colours → the kit's warm palette (yellow = kit orange), plain text
  kit white, bold plain text orange, reverse plain text black on orange;
  256/true colour passes through. Block cursor in orange.
- Sleep: stays on while output arrived in the last 30 s; otherwise the kit's
  dim/sleep. Output never turns a sleeping screen back on.

## Keys (all in Fn+H)

Every key goes to the shell, ESC included; Ctrl/Alt combos, arrows, Home/End,
PgUp/PgDn, Fn+1-3 / Fn+9 / Fn+0 (F1-F3, F9, F10) become xterm bytes
(`keys.py`: the kit's reader with terminal translation, since the kit's typing
mode drops Ctrl+letter). Soft keys on **Fn+4..8**: CTRL (sticky, next key),
ESC, ▲ scrollback, FONT, ⮌ close (asks first). In scrollback: arrows a line,
Fn+4/5 a page, ESC or Fn+8 back; typing also returns and types.
F4–F8 therefore can't reach programs (htop's letter keys still work).

## Files

| | |
|---|---|
| `src/flipterm/app.py` | `TermApp`: soft keys, scrollback, sleep, drawing the view |
| `src/flipterm/term.py` | `TermScreen` (pyte + scrollback/alt screen), `Stream`, `Shell` (pty) |
| `src/flipterm/view.py` | palette and row drawing |
| `src/flipterm/glyphs.py` | the DejaVu cell fonts, box drawing (pixel fonts only as a fallback) |
| `src/flipterm/display.py` | full-panel compose + framebuffer, changed rows only |
| `src/flipterm/keys.py` | evdev → terminal bytes |
| `src/flipterm/__main__.py` | the frame loop (select on keys + pty) |
| `src/flipkit` | link to the shared kit (vendored at packaging) |

Logs: `~/.cache/flipterm/flipterm.log`. Settings (size): `~/.config/flipterm/config.json`.
