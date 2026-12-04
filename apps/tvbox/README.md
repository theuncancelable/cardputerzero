# TV Box

Ad-free YouTube on a TV for the M5Stack CardputerZero. The Cardputer's
320×170 screen and keyboard are the remote: search, subscriptions, queue,
now playing. Video plays full screen on the TV over HDMI, with no desktop and
no browser.

- **Playback:** yt-dlp finds the stream (H.264 only, since that's all the
  Pi's hardware decodes). mpv plays it straight to HDMI through DRM/KMS,
  using the hardware decoder (bcm2835-codec, V4L2 M2M) with zero-copy
  output to the GPU.
- **No account:** search goes through yt-dlp (`ytsearch`). Subscriptions are
  YouTube's public channel RSS feeds, kept in `~/.config/tvbox/`.
- **SponsorBlock:** sponsor, self-promo, "like and subscribe", intro, outro
  and off-topic music segments are skipped. The query uses a 4-character hash
  prefix, so the SponsorBlock server never learns which video you're watching.
- **TV remote over HDMI-CEC:** play/pause, seek, next and stop. Starting a
  video wakes the TV and switches it to the Cardputer's input.
- Same look as A1 Panel: pixel art, a soft-key bar over keys 4–8, and
  row-diffed framebuffer writes.

![screens](preview/all-screens.png)

## Install

```bash
./deploy.sh                  # HOST=user@ip ./deploy.sh for another device
```

This copies the source to the device, builds the `.deb` there
(`scripts/pack-deb.sh`), installs it with apt (pulling in `mpv`,
`v4l-utils` and `python3-venv`), and then runs the per-user setup.

`setup.sh` runs as the user and needs no root. It installs into
`~/.local/share/tvbox/`:

| Path | What |
|---|---|
| `venv/` | Python venv with the newest `yt-dlp[default]` and `yt-dlp-ejs`. It also sees the system's Pillow, numpy and evdev. |
| `bin/deno` | Deno 2.9.8, the JS runtime yt-dlp uses to solve YouTube's challenges |
| `cache/` | yt-dlp's cache, including the preprocessed player (see below) |

If you install the `.deb` some other way (ZeroDesk, the store), the app shows
a **first-time setup** screen and runs `setup.sh` itself. **Settings › Update
yt-dlp** runs `pip install -U` in the venv. YouTube breaks old yt-dlp
versions every few weeks, so update when playback stops working.

Debian's own `yt-dlp` (2025.04.30) is too old to use. Node 20 is installed on
the device, but yt-dlp needs Node 22 or newer, so it uses Deno instead.

## Keys

| Screen | Keys |
|---|---|
| Everywhere | fn+F/X/Z/C (or the arrow keys) move, OK/Enter selects, Esc goes back. Keys 4–8 are the five soft keys shown along the bottom. |
| Home | Search, Subscriptions, Queue, History, Settings. While a video plays, *Now playing* is at the top and soft key 8 jumps to it. Esc quits; while playing, it asks first. |
| Search | Type, then Enter. ↑↓ pick a recent search. Tab clears the box. Keys 4–8 type digits here, so the bar shows hints instead. |
| Video lists | OK plays now. **+Q** adds to the queue. **…** opens *play next*, *subscribe/unsubscribe* and *more from this channel*. ←→ move a page. |
| Now playing | OK or space pauses. ←→ seek 10 s. ↑↓ change the volume. Soft keys: stop, −10, pause, +10, next. **i** shows stats (resolution, dropped frames, cache). **q** opens the queue. Esc goes back to browsing; the video keeps playing. |
| TV remote (CEC) | OK/play/pause pause. ←→ seek 10 s, ↑↓ seek 60 s, ⏪⏩ seek 30 s. ⏭/ch+ plays the next video, ⏮/ch− the previous one. Stop stops. Back/exit shows the progress bar on the TV. |

The LCD dims to 15% after 45 s without a key press while a video plays.

## Settings

| Setting | |
|---|---|
| Quality | 720p (default). 1080p only works with a bigger CMA pool; see *Limits*. |
| SponsorBlock | on/off |
| Audio | **TV** (HDMI, ALSA `hdmi:CARD=vc4hdmi`) or **Cardputer** (the default PipeWire output) |
| TV remote (CEC) | on/off. Controls the TV remote keys and whether starting a video wakes the TV and switches its input. |
| Channels | your subscriptions; **DEL** unsubscribes |
| JS engine | **Deno** (faster) or **QuickJS** (less memory; `bin/qjs` is extracted from Debian's `quickjs` package, without installing it) |
| Update yt-dlp | shows the installed version |

Settings, subscriptions, history and recent searches are JSON files in
`~/.config/tvbox/`. The log is `~/.cache/tvbox/tvbox.log`, and mpv's own log
is `~/.cache/tvbox/mpv.log`.

## How it plays

1. **Extract.** yt-dlp runs in the app's own process; the single
   `YoutubeDL` instance is created once, in the background, at start-up. It
   asks for `bv*[vcodec^=avc1][height<=720]+ba[ext=m4a]`, which takes
   720p60 when the video has it. It skips HLS and DASH manifests, which
   saves about 3.5 s.
2. **Play.** mpv is started (once per viewing session) with:
   - `--vo=gpu --gpu-context=drm --drm-device=/dev/dri/card0 --drm-mode=1280x720 --swapchain-depth=2 --hwdec=v4l2m2m`
   - small demuxer buffers (24 MiB ahead, 6 MiB back)
   - JSON IPC on `$XDG_RUNTIME_DIR/tvbox-mpv.sock`

   The separate video and audio streams are joined with an `edl://` URL,
   like mpv's own ytdl hook does it, so no second yt-dlp process runs.
3. **Wait.** While yt-dlp works, the TV shows black with a "Loading: …" OSD
   message. The LCD shows a spinner and counts the seconds.
4. **Queue.** About 40 s before a video ends, the next queued video's stream
   is extracted in the background, so the queue plays on without a pause.
   90 s after the queue runs out, mpv quits, which frees about 100 MB and the
   HDMI output.

## Performance (measured on the device, Nov 2026)

**These numbers were measured without a TV.** The HDMI port was empty, so
the connector was forced on with a generated 1080p EDID:

```
echo on > /sys/kernel/debug/dri/0/HDMI-A-1/force
cat tools/edid > .../edid_override
```

The vc4 display pipeline ran for real: mpv drove the HDMI encoder at 60 Hz,
so frame timing and drops are real. Audio was off in these runs.
`tools/bench_mpv.py` reports CPU (100% = one of the four cores), dropped
frames and the lowest free CMA seen. Each run is 20–30 s of local files
from YouTube.

### Hardware decode alone (`--vo=null`)

| Stream | `v4l2m2m-copy` | software |
|---|---|---|
| 720p25 (itag 136) | 12% CPU, 0 drops | 75% |
| 1080p25 (137) | 13%, 0 drops | 175% |
| 720p60 (298) | 18%, 0 drops | 154%, 4 drops |
| 1080p60 (299) | 19%, 0 drops | 326%, **710 drops** |

### To the TV (`--vo=gpu`, DRM)

| Stream, TV mode | Options | CPU | Dropped frames |
|---|---|---|---|
| 720p25 @ 1080p | `v4l2m2m-copy` | 61% | 69 / 500 |
| 720p25 @ 1080p | `v4l2m2m` (zero-copy) | 20–22% | 0–3 / 500 |
| 720p25 @ 720p | `v4l2m2m` | 19% | 4 / 500 |
| 720p60 @ 1080p | `v4l2m2m` | 34% | 0–9 / 1800 |
| 720p60 @ 720p | `v4l2m2m` | 27% | 5–16 / 1800 |
| **720p60 @ 720p** | **`v4l2m2m --swapchain-depth=2`** (the app's setting) | **26%** | **0 / 1800** |
| 1080p25 or 1080p60, any mode | `v4l2m2m` | — | **decoder stalls**: `dma alloc … failed`, `V4L2 capture poll unexpected timeout` |

mpv itself takes about 90–110 MB RSS while playing.

### Getting to the first frame

| Step | Time |
|---|---|
| Importing yt-dlp and creating the instance | ~5 s, done in the background at start-up |
| Search (`ytsearch20`) | 2–4 s (10 s for the very first one) |
| Stream extraction, cache warm | **8–13 s**: webpage ~2 s, player API ~1 s, Deno solving the JS challenge ~6 s |
| Stream extraction, first ever (cold player cache) | 22–45 s |
| Deno peak memory while solving | ~100–130 MB (QuickJS: ~57 MB, but ~13 s per video) |
| Download speed from googlevideo over the Cardputer's Wi-Fi | ~5 Mbit/s. A 720p stream needs 1–2 Mbit/s; 1080p25 needs ~3. |

yt-dlp's *preprocessed player cache* is off by default
(`_ENABLE_PREPROCESSED_PLAYER_CACHE`); the app switches it on. Without it,
Deno re-parses the whole 2.5 MB player for every video, which takes about
24 s on this CPU instead of 6.

### Real display (computer monitor, Nov 28)

The first real-display test used a computer monitor whose EDID couldn't be
read over DDC: `/dev/i2c-2`, address 0x50, returns EIO. Without an EDID the
kernel only offers its fallback modes, up to 1024×768.

- **Picture:** the app fell back to the monitor's 1024×768 mode
  (`Player.mode` falls back to `preferred` when 1280×720 isn't offered).
  720p60 H.264 (itag 298) + AAC played with `hwdec=v4l2m2m` at 60 fps,
  0 dropped frames.
- **Sound:** none. With no EDID, vc4 drives the port as DVI, and ALSA HDMI
  fails with error 524.
- **CEC:** not tested. Physical address `f.f.f.f`; monitors don't do CEC.
- **Time to first frame:** about 50 s. The internet uplink was dropping
  15–40% of packets at the time (the Mac saw 30%), and the first connection
  to googlevideo timed out. mpv's `--stream-lavf-o=reconnect…` options got
  it going. On a clean connection, expect extraction (~10 s) + mpv start
  (~3 s) + buffering.
- **Memory while playing:** mpv about 75–100 MB RSS, about 70–90 MB
  available system-wide. The CMA pool ran down to 0–4 MB free, but nothing
  failed.

### Real TV (Nov 28)

**On this Cardputer, the HDMI port's DDC line doesn't work.** A TV and a
monitor both gave no EDID (`/dev/i2c-2`, address 0x50, returns EIO). So the
kernel falls back to a 1024×768 DVI output with no audio, and CEC has no
physical address. **The TV showed nothing at 1024×768** even though mpv was
playing.

The workaround is a generated TV EDID: `tools/make_edid.py` writes
1280×720@60 preferred plus 1080p, an HDMI VSDB, stereo LPCM audio and CEC
address 1.0.0.0. It's loaded at runtime and lasts until reboot:

```bash
python3 tools/make_edid.py > edid.bin && scp edid.bin user@cardputer:/tmp/
ssh user@cardputer 'sudo sh -c "cat /tmp/edid.bin > /sys/kernel/debug/dri/0/HDMI-A-1/edid_override; echo detect > /sys/class/drm/card0-HDMI-A-1/status"'
```

With the override, the whole flow ran from the app (launched through
ZeroDesk, keys sent through ZeroDesk): search, then OK on the first
result.

| | |
|---|---|
| Search ("big buck bunny blender", 20 results) | 2.3–3.8 s |
| OK → first frame on the TV | 37 s: extraction 18.7 s and mpv start 18 s, both slowed by swapping. A run with the system already swapping hard took 48 s. |
| Stream | itag 298 + 258 (720p60 H.264 + AAC), `hwdec=v4l2m2m`, 1280×720 output |
| Dropped frames | 19–26, all in the first seconds; none after that |
| CPU | mpv ~38% of one core; the app ~8% on the now-playing screen |
| Memory while playing | 33–43 MB available, ~220–250 MB of swap in use |
| HDMI audio | opens (`current-ao: alsa`) once the EDID declares audio |

Things this test found and fixed:
- yt-dlp ignored a per-call format and picked 4K AV1.
- `deploy.sh` didn't reinstall when the version was unchanged.
- The key debounce ate fast typing from ZeroDesk.
- mpv took up to 30 s to open its socket while the system swapped, so the
  app gave up too early and left a stale error on screen.

Still to check: whether the TV actually shows the 720p picture and plays
sound, and whether CEC works with the override's guessed physical address.
To repeat the test headless:

```bash
ssh user@cardputer '~/.local/share/tvbox/venv/bin/python -B -m tvbox --play "big buck bunny"' 
```

## Limits

- **720p is the ceiling** with the device's current `dtoverlay=vc4-kms-v3d,cma-64`.
  The 64 MB CMA pool is shared by the H.264 decoder's buffers, mpv's
  scanout buffers and the GPU; about 44 MB is free before mpv starts. 1080p
  frames don't fit, and the decoder stalls rather than failing cleanly. The
  app refuses 1080p while CmaTotal is under 100 MB. Switching to `cma-128`
  in `/boot/firmware/config.txt` (then rebooting) should allow 1080p30; this
  is untested. CMA memory is lent to the page cache while unused, but with
  only 352 MB of RAM that's still a trade-off.
- **The TV is set to 1280×720** for the least CMA use and GPU work. Change
  `Player.mode` to `"preferred"` to use the TV's own mode.
- **VP9 and AV1 aren't decoded in hardware** on this chip, so H.264 is the
  only option. Some videos (very new uploads, a few music videos) offer
  only 360p H.264 or none at all; those play at whatever H.264 exists.
- **Live streams** play from HLS (H.264 ≤720p). They're untested.
- **Shorts** are left out of subscription feeds.
- **Memory:** extraction (Deno ~100 MB) and playback (mpv ~100 MB) on top
  of the app (~90 MB with yt-dlp loaded) push the system into swap on the
  eMMC. Pre-fetching the next video while one plays is the worst case.
  QuickJS (Settings › JS engine) halves the extraction peak.
- **HDMI-CEC is untested:** no TV was connected. It relies on the vc4 CEC
  adapter's kernel RC passthrough (remote keys arrive on the `vc4-hdmi`
  input device) plus `cec-follower` to answer the TV. Some TVs need CEC
  (Anynet+, Bravia Sync, SimpLink…) turned on in their menus.
- **HDMI audio is untested** for the same reason. If there's no sound,
  switch Settings › Audio to *Cardputer* to rule out the video side, and
  check `~/.cache/tvbox/mpv.log`. PipeWire may be holding the HDMI device
  open.

## Adding a source

YouTube is one entry in `App.sources`. Every `yt.Video` has a `source` name
(default `"youtube"`). To play a video, the app calls
`app.sources[video.source].stream(video, max_height)`, which returns a
`yt.Stream`: a URL mpv can open, plus an optional separate audio URL, the
title and a live flag. The queue, history, now-playing screen, CEC, TV
remote and prefetch then work unchanged. A new source:

1. Write a module with a class that has `stream(video, max_height)`. It
   also needs a way to list videos: `search()`, a feed, or a folder walk,
   returning `Video(..., source="name", thumb=url)`.
2. Register it with `app.sources["name"] = MySource()`.
3. Add its screen to `app.home_entries` as
   `(icon, label, value_fn, on_select)`. A `VideoList` subclass whose
   `videos()` returns the source's list is usually enough.

SponsorBlock only runs for `source == "youtube"`.

## Roadmap (after the YouTube MVP)

These were judged reliable on this hardware (H.264-only decode, 352 MB RAM).
None is built yet.

- **Local and LAN media:** H.264 files from USB, or an SMB/NFS share on the
  homelab, played with mpv. Flag HEVC files: they decode in software and
  will struggle.
- **Jellyfin/Plex** through jellyfin-mpv-shim or plex-mpv-shim, with the
  server transcoding to H.264. This is the most reliable path for films,
  including 4K HEVC sources.
- **Twitch and other live streams:** streamlink → mpv. 720p60 is safe;
  1080p60 isn't guaranteed.
- **Music** (low power): Spotify Connect (librespot), AirPlay audio
  (shairport-sync), internet radio, music from the server.
- **Cameras on the TV:**
  - the Bambu A1 camera, reusing A1 Panel's Home Assistant code
  - RTSP H.264 doorbell and security cameras, played with mpv
- **Print alerts** (finished / failed / paused) shown over whatever is
  playing, reusing A1 Panel's alert logic.
- **Photo slideshow** from a server folder.
- **Comfort:** resume position, a watch-later list, a sleep timer.
  HDMI-CEC and SponsorBlock are already in.
- **Lower priority, with limits:**
  - RetroArch: 8/16-bit and most PS1, with a Bluetooth controller
  - Moonlight game streaming: 720p60 or 1080p30 H.264; Wi-Fi adds lag
  - a DLNA "play to" renderer

**Out of scope** (unreliable here):
- Netflix, Disney+ and Prime (DRM)
- browser-based apps
- 4K and HDR
- 1080p60 YouTube
- VP9, AV1 and HEVC from the internet
- Chromecast or AirPlay video

Any of these that would install a system service (librespot,
shairport-sync, the mpv shims) or touch `config.txt` needs the user's OK
first.

## Development

```bash
PYTHONPATH=src python3 -m tvbox --preview preview   # every screen to PNGs (works on a Mac)
ssh user@cardputer '~/.local/share/tvbox/venv/bin/python -B -m tvbox --search "lofi"'   # after deploy, PYTHONPATH=/usr/share/APPLaunch/apps/tvbox
```

`tools/` holds the benchmarks behind the numbers above (`bench_*.py`,
`bench_hdmi.sh`, `stats.lua`), the EDID generator and the icon drawing.

| Module | |
|---|---|
| `app.py` | screen stack, play queue, worker threads, SponsorBlock skipping, prefetch |
| `ui.py` | every screen |
| `yt.py` | yt-dlp (search, streams), RSS feeds, SponsorBlock, thumbnails |
| `player.py` | mpv process and JSON IPC |
| `cec.py` | HDMI-CEC set-up, TV wake and input switching |
| `keys.py` | evdev keyboard, ZeroDesk and TV remote |
| `gfx.py`, `font.py`, `anim.py`, `icons.py` | from A1 Panel |
