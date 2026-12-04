# Tunes

A music player for the M5Stack CardputerZero, opened from the APPLaunch home
screen as **Tunes**. The package is `musicplayer`. The device already has
M5Stack's own "Music" app, hence the different name.

It plays **local files** and **YouTube audio** (searched on the device,
downloaded to `~/Music/YouTube`). Music keeps playing with the screen off and
after you leave the app.

The screens are built on **flipkit**
(`../flipkit`), the pixel UI shared with A1 Panel: the same keys, wipes,
banners, soft-key bar and lists.

## How it fits together

```
APPLaunch ──starts──> musicplayer (screen app: Python on flipkit)
                         │  Unix socket, JSON lines
                         ▼
          musicplayer --daemon  (systemd user service musicplayer.service)
             ├── mpv (native PipeWire output, JSON IPC)
             └── yt-dlp downloads (YouTube audio, at low priority)
```

- **Daemon:** it owns playback, so music doesn't depend on the screen app.
  - The app starts it with `systemctl --user start musicplayer.service`.
  - It sleeps in `poll()` and wakes only for messages and timers, such as a
    resume save every 15 s while playing.
  - It closes mpv after 10 idle minutes, and exits itself after 30 minutes
    with nothing going on.
- **Volume:** it's the PipeWire sink's (`wpctl`). The sink starts at 0% after
  a reboot, so the first play sets it to 35% if it's at 0.
  - USB headphones are much louder than the built-in jack (Apple's USB-C
    EarPods were much too loud at full), so on a USB sink Tunes' 100% is 40% of the
    sink (`Volume.USB_CAP` in `daemon.py`) and the whole bar is usable. Plug
    them into the left USB-C port with the USB switch on Host. PipeWire picks
    them as the output on its own and remembers each output's volume.
  - Headset buttons (`headset.py`): the daemon grabs any USB or Bluetooth
    media remote, so its buttons work with the screen off and aren't seen
    twice by the screen app. Volume keys step 5%; the centre button counts
    clicks: 1 play/pause, 2 next, 3 previous. Plugging in later is picked up
    through udev (`python3-pyudev`).
- **Screen app:** it runs flipkit's frame loop. A thread reads the daemon's
  messages and wakes the loop when something changes.
  - It draws once a second while music plays (the clock and the progress
    bar), and at 30 fps only while something animates.
  - It dims after about 22 s without keys and turns the backlight off after
    45 s. Any key wakes it.

Measured on the device while playing an MP3: mpv uses about 7% of one core,
the daemon about 0%, PipeWire about 1%. mpv's private memory is about 26 MB,
and the daemon's about 23 MB.

## Keys

**Fn+H** opens the help screen from anywhere. It lists the keys for the
screen you're on, followed by the common ones (4–8, ESC, Fn+H). Fn+H, ESC or
OK closes it. The app shows no key hints at launch; a key Now Playing doesn't
use brings up "FN+H FOR HELP".

The number keys **4 5 6 7 8** under the screen are soft keys. The bar above
them shows what each one does on the current screen.

| Screen | 4 | 5 | 6 | 7 | 8 |
| --- | --- | --- | --- | --- | --- |
| Now playing | LIB | prev | play/pause | next | MENU |
| YouTube | back | ▲ | OK (download + play) | ▼ | FIND |
| Lists | back | ▲ | OK | ▼ | ALL (folder: play everything below) / shuffle (queue) |

- **Arrows without fn:** Z, C, F and X work as ← → ↑ ↓. In the search box they
  type letters instead.
- **Long names:** in lists, a highlighted name that's too long scrolls
  sideways, and ← → jump a page.
- **YouTube titles:** they're shown without "(Official Video)", "[4K Remaster]"
  and the like. The files keep their full titles.

On the Now playing screen:

| Key | Action |
| --- | --- |
| Enter, Space, P | play / pause |
| Z / C (or ← →), + − | volume down / up (a banner shows the level) |
| headset + / − | volume up / down |
| headset centre ×1 / ×2 / ×3 | play-pause / next / previous |
| F / X (or ↑ ↓) | seek 10 s forward / back |
| N / B | next / previous |
| S / R | shuffle / repeat (off → all → one) |
| Q | queue |
| L / M | library / menu |
| O | screen off now |
| ESC twice | leave the app (music keeps playing) |

The menu has shuffle, repeat, volume (← →, OK mutes), screen off and pause.

## YouTube

Go to LIB → YOUTUBE → FIND (key 8), type a search and press Enter. Results
take about 7 s. Pick one with OK:

- The audio downloads in the background, with its progress shown on the row.
  It starts playing when it's in, typically 15–25 s for a song.
- A saved one (marked SAVED) plays at once.
- Live streams can't be saved.

Downloads continue if you leave the app. The daemon runs one at a time and
queues the rest.

- Files go to `~/Music/YouTube/<title> [<video id>].m4a`. They're AAC (about
  1 MB a minute), tagged with the title and with the channel as the artist.
  They're ordinary local files afterwards (MUSIC FILES → YouTube).
- It uses the system `yt-dlp` (2026.11.23, from pip) with **Node.js** (already
  installed) as the JavaScript runtime YouTube now requires. yt-dlp's
  challenge-solver scripts (`ejs`) are fetched from yt-dlp's GitHub on first
  use and cached. If YouTube changes again, update yt-dlp:

  ```bash
  sudo pip install -U --break-system-packages yt-dlp
  ```

- The code is in `youtube.py`. The yt-dlp processes are children of the
  daemon, and their output is read in its poll loop, so nothing blocks.

## Managing the library

- **MORE (key 8) in MUSIC FILES** acts on the selected song or folder:
  - play everything here, or play the folder
  - favourite / unfavourite
  - add to a playlist (or a new one)
  - rename (in the text box)
  - move to another folder under `~/Music` (or a new one)
  - delete
  - make a new folder here
- **Delete** asks NO / YES first and deletes for good: the device has no
  trash. Deleting a folder deletes everything in it.
- **Keeping things in step:** renames, moves and deletes also update every
  playlist and the player's queue. If the song that's playing is deleted,
  playback stops there.
- **Only inside `~/Music`:** library actions never touch anything outside it.
  USB sticks under `/media` can be played but not changed.
- **FAVOURITES and PLAYLISTS** are in the library:
  - OK plays a playlist from that song.
  - MORE plays it all or removes a song.
  - On the PLAYLISTS list, MORE renames or deletes a playlist. Its songs stay
    on disk.
- **Now Playing:** the menu can favourite the current song or add it to a
  playlist. A red heart on the top line marks a favourite.
- **Storage:** playlists are ordinary `.m3u` files in `~/Music/Playlists`, so
  other players can read them. Favourites is the playlist named
  "Favourites". The code is in `library.py`.

## Local files

Put music in `~/Music` on the device, in any folder layout. Mounted USB sticks
and SD cards under `/media` or `/mnt` also show up in the list. Supported
formats: mp3, flac, ogg/opus, m4a/aac, wav, aiff, wma, ape, mka, webm, wv.
For example, from the Mac:

```bash
scp -r "~/Music/Some Album" user@cardputer:Music/
```

ZeroDesk's Files tab works too. Picking a song plays its whole folder from
that song. ALL plays everything below the folder you're in.

Titles and artists come from the files' tags. Accented letters show as plain
letters (É becomes E). Scripts the pixel font doesn't have, such as CJK, show
as `?`.

**Resume:** the queue, the track, the position, shuffle and repeat are saved
in `~/.local/state/musicplayer/state.json`. After a restart, the Now playing
screen shows RESUME, and play continues where you stopped.

## Audio output

There's one PipeWire sink on the ES8389 codec (`hw:1`). The headphone jack has
detection ("Headphones Jack" in `amixer -c 1 contents`), and there's a
`Speaker` amp switch. **Not yet checked:** whether plugging in headphones
mutes the speaker on its own. A USB DAC shows up as its own PipeWire sink. To
make it the default:

```bash
wpctl status
```

```bash
wpctl set-default <id>
```

## Building and installing

```bash
./deploy.sh
```

Use `HOST=dog@<ip> ./deploy.sh` if the device's address changed. The script
copies the source to the device, builds the .deb there with AppBuilder's
`pack-deb.sh`, installs it, and restarts the daemon (which stops any music
playing).

Package contents:

- `/usr/share/APPLaunch/{applications/musicplayer.desktop,bin/musicplayer,apps/musicplayer/,share/images/musicplayer.png}`
- `/usr/lib/systemd/user/musicplayer.service`

Depends: `python3-pil python3-numpy python3-evdev mpv wireplumber pipewire-pulse`
(all were already installed on this image).

flipkit is vendored the way A1 Panel does it:

- `src/flipkit` is a link to `../../../flipkit/flipkit`.
- `deploy.sh` tars with `-h`, so the real files go to the device.
- `packaging/stage.sh` installs them next to the app's package.

A fix in the kit reaches Tunes on its next deploy.

Mac previews of every screen:

```bash
PYTHONPATH=src python3 -m musicplayer --preview preview
```

The previews need Pillow and numpy. They don't need evdev.

Logs on the device:

- `~/.cache/musicplayer/musicplayer.log` (the screen app)
- `~/.cache/musicplayer/daemon.log`
- `journalctl --user -u musicplayer`

`tools/fbshot.py` saves the device's screen as a PNG.

## Files

| File | What |
| --- | --- |
| `src/musicplayer/daemon.py` | player daemon: mpv, queue, shuffle/repeat, resume, volume |
| `src/musicplayer/youtube.py` | YouTube search and downloads (yt-dlp + Node) |
| `src/musicplayer/library.py` | playlists (.m3u), favourites, rename / move / delete |
| `src/musicplayer/ui.py` | screens on flipkit: Now Playing, library, file browser, queue, menu, YouTube, search box |
| `src/musicplayer/icons.py` | music icons, plus flipkit's shared ones |
| `src/musicplayer/client.py`, `common.py` | socket protocol, paths |
| `src/flipkit` → `../../../flipkit/flipkit` | the shared UI kit (canvas, App, lists, keys, frame loop) |
| `packaging/` | meta.env, build/stage scripts, systemd unit, icon |

## Keeping playback smooth

Measured on the device with PipeWire's own underrun counter (`pw-top`, ERR
column), with the sink muted:

| Case | Underruns |
| --- | --- |
| Downloading from YouTube during playback | 0 |
| All 4 CPU cores busy for 15–20 s | 0 |
| A 250 MB memory squeeze (mpv pushed into swap) | 0 |

The safeguards built in:

- **mpv buffers:** `--audio-buffer=1.0` (1 s decoded ahead) and
  `--pipewire-buffer=200` (200 ms queued in PipeWire). So a busy CPU, or
  mpv's code coming back from swap, doesn't drain the audio.
- **Downloads:** yt-dlp and Node run at `nice 19` and `ionice -c 3`.
- **CPU share:** the daemon's service has `CPUWeight=200`, double the share
  of other user programs.
- **PipeWire:** it runs at real-time priority already.
- **Screen:** the app draws only when something changes, so it adds no load.
- **Not done: keeping mpv out of swap entirely** (`MemorySwapMax=0`). It
  would need the memory cgroup controller delegated to user services, which
  is a system-wide systemd change. The measurements above don't call for it.

## Keyboard debounce

The keyboard chip sometimes reports one press twice. flipkit's `keys` drops a
second press of the same key only if it comes within 80 ms of releasing a
press that was held at least 15 ms, the way a finger holds a key. ZeroDesk
types into the same keyboard device but holds each key about 5 ms, so its
fast typing (the two n's in "gonna") gets through.

## Not done / ideas

- Gapless playback for local files (there's a short gap between tracks now).
- Internet radio and a Navidrome/Jellyfin source would slot in as more
  engines in the daemon.
- Spotify was tried (ncspot, reskinned) and removed. Playback failed on newer
  accounts because Spotify refuses audio keys to librespot (librespot issue
  #1649), and ncspot's look didn't fit.
- Bluetooth headphones (BlueZ and bluez-alsa are installed but untested).
