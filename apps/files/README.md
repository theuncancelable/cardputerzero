# Filer

A file manager for the CardputerZero in the flipkit pixel-art style. It replaces
M5's Files app. It's called **Filer** so it doesn't clash with M5's own "Files"
entry (`m5cardputerzero-files`, which stays installed).

```
./deploy.sh                                  # package on the device and install (HOST=dog@ip to override)
PYTHONPATH=src python3 -m filer --preview D  # render every screen to PNGs in D (Mac or device)
filer --root DIR                             # on the device: start somewhere other than ~
```

## Using it

It opens in the home folder. The first row goes up a level and shows where you are
(`~/Pictures`). Rows show an icon for the kind of file, then the size for a file or
the item count for a folder. A name that's too long scrolls sideways once it's selected.

| Key | |
|---|---|
| 4 / 5 / 6 / 7 / 8 | soft keys: back, up, OK, down, menu |
| F X Z C (or fn+them) | up, down, back a folder, open |
| Enter / Space | open |
| Esc | back a folder; at the start folder, twice to quit |
| = / - | page down / up |
| Fn+H | help: the keys for whatever screen you're on (Fn+H, Esc or OK closes it) |

Every screen lists its own keys on flipkit's Fn+H help screen: the browser, the
menu, the text box, both viewers and the yes/no dialog. Nothing lists keys at start-up.

**Open:** folders open as a new screen. Text and code files open in the text
viewer, and so do unknown files that look like text. Images open in the image
viewer. Anything else shows an info page. "Open as text" in the menu forces it.

**Menu (8):** Paste/Move here (first, when something's waiting), Open, Restore
(in the trash), Rename, Copy, Move, Delete, New folder, Info, Hidden files on/off
(remembered), Go to trash / Empty trash, Go home, Forget clipboard.

- **Copy / Move** puts the item on a clipboard. Then go to a folder and choose
  *Paste here* / *Move here*. A taken name gets a number (`photo 2.jpg`). Copies
  run in the background with a spinner. A folder can't go inside itself.
- **Delete** asks first, then moves the item to `~/.local/share/Trash`. That's the
  freedesktop trash, with a `.trashinfo` note per item, so *Restore* puts it back
  where it was. Nothing is removed for good except by *Delete forever* or *Empty
  trash* inside the trash, and both ask first and say it can't be undone.

**Text viewer:** full panel resolution (DejaVu Sans Mono 11 px, unsmoothed), about
48 columns × 11 lines, case kept, word-wrapped, first 1 MB. Up/down scroll a line,
left/right or 5/7 a page, 6 jumps to the top / end, and the label over 8 shows how far down you are.

**Image viewer:** the picture is scaled to fit above the soft keys on the canvas's
photo layer, honouring EXIF rotation. Tiny images are scaled up pixel-sharp.
Left/right (5/7) step through the folder's pictures, 6 rotates, and 8 or OK shows
the name, size and position.

## Typing

Rename and New folder use flipkit's `TextEntry` text box. While it's open, the kit's key
reader switches to typing mode:

- Every key types, including Shift and the Sym layer (read from the device's keymap file).
- Backspace deletes. Fn+Z/C move the cursor. Enter is OK and Esc cancels.
- Plain 4–8 type digits, so the soft keys move to fn+4..8. Fn+H lists the keys
  on a "TYPING KEYS" page.
- Filer's checks keep the box open with an error under it (`NO / IN NAMES`,
  `THAT NAME IS TAKEN`). Renaming puts the cursor before the extension.

File names keep their case everywhere (`keep_case=True`, `ListScreen.KEEP_CASE`).
Filer's delete dialogs use `Confirm` with `CLOSE_ALL = False`, so YES closes only
the dialog, not every open folder.

## Layout

```
src/filer/    __main__ (CLI, --preview, sample tree)  app (Files: App + actions)
              screens (Browser, Actions, Ask, Job, TextView, ImageView, Info)
              fsops (listing, trash, copy/move; no UI)  icons
src/flipkit -> ../../../flipkit/flipkit   (vendored on deploy: tar -h, stage.sh)
packaging/    meta.env build.sh stage.sh icon.png (tools/make_icon.py)
```

Measured on the device: a 1600×1000 JPEG opens in 0.11 s, `/usr/bin` (1,717 files)
lists in 0.28 s, and a list frame takes 14 ms.

Not done yet:
- Audio and video open the info page. M5's app plays them; `mpv` is on the device.
- No zoom or pan in the image viewer.
- No multi-select.
