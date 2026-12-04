# Recorder (fliprec)

Voice recorder for the CardputerZero, on flipkit. Replaces M5's "Rec".
The launcher shows it as **Recorder**. The package is `fliprec`, because M5's
package already owns `recorder.desktop`.

- **Record** from the built-in mic (ES8389) through PipeWire. While it records, the
  screen shows a scrolling level graph and a segmented meter with a peak hold and a
  CLIP mark, at 8 fps. Otherwise it draws at 1 fps.
- **Pause and resume** a recording. ESC won't quit while recording: stop it first.
  Quitting or SIGTERM saves what was recorded.
- **Recordings list**, newest first, with the date (or the time, for today) and the
  length. OK opens the player: a waveform with a playhead, play/pause, and ±5 s seek.
- **Rename**: Filer's text box. **Delete** asks first, then moves the file to
  `~/.local/share/Trash`, so Filer can restore it.
- **Settings**: mic boost (+0 to +30 dB, default +12) and quality (16 kHz voice, or 48 kHz).
  The +/- keys change the system volume.
- **Keys**: Fn+H shows them all. OK or R records/stops, P pauses, L or ↓ opens the list.
  The soft keys 4–8 cover everything too.

Files go to `~/Recordings/REC 001.wav` and so on, as 16-bit mono WAV. The header is
rewritten every second, so a crash loses at most a second.

## How it works

- `audio.py`: `arecord -D pipewire -f S32_LE` → gain in numpy → `WavWriter`. The mic is
  quiet: a silent room reads about -74 dBFS at +12 dB, even with the codec PGA at +24 dB.
  32-bit capture keeps the low bits so they can be boosted. The mixer is not changed.
- Playback feeds `aplay -D pipewire` from a thread. Pause and seek restart it at an offset.
- `store.py`: listing, names, rename, trash. `app.py`: the screens.
- `textentry.py`, `keys.py` and `casefont.py` are copied from `../files`. They are
  candidates for moving into flipkit.

## Develop

```
PYTHONPATH=src python3 -m fliprec --preview preview   # PNGs of every screen (Mac OK)
./deploy.sh                                           # build the .deb on the device, install
```

Measured on the device: a frame takes about 16 ms to render, and arecord uses about 2% CPU.
The log is at `~/.cache/fliprec/fliprec.log`.
