# IR Remote (flipir)

Learn buttons from real remotes and send them, Flipper Zero style, on the
CardputerZero. Package `flipir`, launcher name "IR Remote". Built on flipkit.

## Hardware (checked 2 Dec 2026)

`/boot/firmware/config.txt` loads both overlays:

| | overlay | GPIO | device | features |
|---|---|---|---|---|
| receiver | `gpio-ir,gpio_pin=13` | 13 | `/dev/lirc1` (rc1, `gpio_ir_recv`) | mode2 raw + kernel decoders |
| transmitter | `gpio-ir-tx,gpio_pin=12` | 12 | `/dev/lirc0` (rc2) | raw pulses, carrier, duty cycle |

Both devices are group `video` (dog is a member), so no root is needed. The
app finds them by LIRC features, not by number. No lircd runs. `/dev/lirc*`
gives every opener its own copy of what's received, so M5's IR Remote and IR
Chat (which use the same LIRC nodes) don't conflict. The app never changes
`/sys/class/rc/*/protocols` or the receive timeout.

The receiver can't see the board's own LED (they face the same way), so
loopback needs something to bounce off: a hand or white card about 5 cm in
front of the IR window.

The receiver is also a keyboard to Linux (the kernel's RC-6 MCE keymap), so the
app leaves that input device out of its key reader.

## How it works

- `irproto.py`: encode and decode NEC, NECext, Samsung32, SIRC/SIRC15/SIRC20,
  RC5/RC5X and RC6 with Flipper's names and numbering. Anything else is kept
  raw. Pure Python, tested by round-trips (`tests/`).
- `irfile.py`: Flipper `.ir` files. Saved remotes live in
  `~/.local/share/flipir/*.ir` in that same format.
- `lirc.py`: receive mode2 frames, and send by writing timings. Raw signals
  longer than the kernel's 500 ms or 1024 values per write are split at their
  longest gaps.
- `hub.py`: sender and receiver threads. It drops NEC repeat codes and repeats
  of a decoded code, merges frames of one press that the kernel split (long raw
  codes such as aircons), and ignores its own sends.
- `ui.py`: home menu, remote button grid, learning with name suggestions,
  universal TV, `.ir` import browser, and the scanner (log in
  `~/.local/share/flipir/scan.log`).

## Command line

    flipir                         the app
    flipir --send FILE.ir BUTTON   send a button (all codes under that name)
    flipir --scan                  print decoded codes as they arrive
    flipir --preview DIR           render every screen (Mac too)

## Importing

Copy `.ir` files (or the whole Flipper-IRDB) anywhere under `~` with ZeroDesk's
file manager or scp. Then use IMPORT .IR FILES, open one, and SAVE it to keep
it. Signals in protocols this app can't send (Kaseikyo, RCA, Pioneer,
NEC42...) are counted and skipped. Raw signals always work.

## Deploy

    HOST=user@cardputer ./deploy.sh
