# Timer

Stopwatch with laps, named countdowns and a Pomodoro mode for the
CardputerZero, on flipkit. Launcher name **Timer** (package `fliptimer`).

- Big pixel digits, progress rings, UI sounds; a chime when a timer ends.
- Countdowns keep running after you leave the app: a small background helper
  (`src/fliptimer/helper.py`) owns the running timers in
  `~/.local/share/fliptimer/` and plays the chime, then exits when nothing is
  running. The app is a view of it.

```
cd src && python3 -m fliptimer --preview ../preview    # Mac previews
./deploy.sh                                            # check, package on the device, install
```
