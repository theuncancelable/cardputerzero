# Wiki (flipwiki)

Offline Wikipedia for the CardputerZero, read from Kiwix `.zim` files. Launcher
name **Wiki**, package `flipwiki`. Built on flipkit (`src/flipkit` links to
`../../../flipkit/flipkit`; `deploy.sh` vendors it with `tar -h`).

```
HOST=user@cardputer ./deploy.sh      # copy, package on the device, apt-get python3-libzim, dpkg -i
cd src && FLIPWIKI_FONTS=/dir/with/DejaVuSans.ttf python3 -m flipwiki --preview ../preview --zim FILE.zim
python3 packaging/make_icon.py          # packaging/icon.png from the glyph in that file
```

Mac previews need `libzim` (pip, in a venv) and DejaVuSans.ttf + DejaVuSans-Bold.ttf
(copied off the device); `preview/` has 22 screens from the 14 MB knots ZIM.

## Where the files go

Any `.zim` in **`~/wiki/`** or **`/srv/wiki/`** (or one folder below; `$FLIPWIKI_DIR`
first). The biggest one is used unless you pick another in MORE › LIBRARY (saved
in `~/.config/flipwiki/config.json`). With none there, the home screen says where to
put one and picks it up by itself within 5 s of it appearing.

### English Wikipedia without pictures (checked 30 Nov 2026)

`wikipedia_en_all_nopic_2026-06.zim`, 52,690,706,555 bytes (49 GB),
sha256 `441a56d9e05b2d98f8ae9acb7986a513ed47904d73852c92dc6b7d50baa122e5`,
<https://download.kiwix.org/zim/wikipedia/wikipedia_en_all_nopic_2026-06.zim>.
The device has ~101 GB free. Either fetch it on the device itself (resumable:
re-run the same command after a drop):

```
ssh user@cardputer 'mkdir -p ~/wiki && cd ~/wiki && nohup wget -c -q https://download.kiwix.org/zim/wikipedia/wikipedia_en_all_nopic_2026-06.zim >/dev/null 2>&1 &'
```

or download on the Mac and copy it over (both resume with the same command):

```
curl -L -C - -o ~/Downloads/wikipedia_en_all_nopic_2026-06.zim https://download.kiwix.org/zim/wikipedia/wikipedia_en_all_nopic_2026-06.zim
rsync --partial --append-verify --progress ~/Downloads/wikipedia_en_all_nopic_2026-06.zim user@cardputer:wiki/
```

While it's downloading Wiki ignores it (a `.zim` counts only once it's as long as
its header says); the next time Wiki starts after it finishes, it uses it.
Check it afterwards: `sha256sum ~/wiki/wikipedia_en_all_nopic_2026-06.zim` (takes a while on the CM0).
Remove the knots test file (`~/wiki/wikipedia_en_knots_maxi_2026-10.zim`) or the big
one wins anyway (biggest first).

## Screens and keys

Keys are only listed in Fn+H. Soft keys sit above 4–8.

- **Search (home)** — typing mode: letters go into the box and nothing is searched
  while you type. Enter opens the article with that title (~20 ms, Wikipedia's
  capitals tried: "eiffel tower" -> Eiffel Tower); without one it lists matches.
  LIST or Tab lists title matches (libzim's SuggestionSearcher) on demand, with
  full-text hits (dimmer orange) when titles run short. MORE › SUGGEST AS YOU TYPE
  turns live suggestions back on. An empty box lists recent articles.
  A question ("capital of france?", "what is a clove hitch", "origin of the reef knot")
  gets a **Quick answer** row on top. Fn+F/X choose, Enter opens, Esc clears (twice to quit).
  Soft keys (Fn+4–8 while typing): RAND · LIST · GO/ASK · bookmarks · MORE.
- **Article** — DejaVu Sans 1-bit at native resolution (11 px default; 10/12/14 with
  +/-, saved), ~55 letters × 10 lines. F/X scroll smoothly (a constant-speed glide of
  a couple of lines), Z/C page, OK or L links, T sections, B bookmark, R random,
  S search, Esc back through the pages you followed (then to search).
  Soft keys: back · TOC · LINK · bookmark · MORE.
- **Key facts** (the infobox) — moved below the article's first paragraph, as
  Wikipedia's app does, and listed in TOC. Fields are two columns (dim label,
  value), section headers orange with a rule, all inside a bar down the left;
  line breaks and lists inside a field are joined with " · ". Superscripts
  are kept (km², E=mc²); hidden coordinates, map switchers and "See list" dropped.
- **Sections** and **Links** — kit lists; links start at the first one on screen;
  a link to a section (`Knot#Capsizing`) jumps there, including mwoffliner's
  meta-refresh redirect pages (`Working_end` → `Knot#Components`).
- **Quick answer** — the article the question is about (the longest run of its key
  words that is a title, else full-text search), then the sentence or infobox row
  that best matches the remaining words ("what is X" → the opening sentence).
  OPEN reads the article from that spot. A heuristic, not AI.
- **MORE** — search, random, recent, bookmarks (DEL removes), text size, main page,
  library (pick a ZIM), about this file.

History: `~/.local/share/flipwiki/history.json` (40 recent, with the section you
were in, so reopening resumes there; bookmarks). Log: `~/.cache/flipwiki/flipwiki.log`.

## Memory

The HTML is parsed in a background thread, fed 32 KB at a time from libzim's buffer
(never one big decoded string), into text blocks; references, navboxes, hidden
elements and reference-type sections are dropped; articles stop at 400 k characters.
Lines are wrapped only a little past what's on screen and their pictures cached
(48 lines). Measured on the device with the knots ZIM: whole process ~51 MB RSS,
import 0.8 s, suggestions 3–70 ms, quick answer 0.35 s, "Knot" (150 KB HTML) parsed
and fully laid out in 0.8 s, ~24 ms to draw a frame.

## Device notes

- Debian's `python3-libzim` is 3.6.0: it has no `Archive.get_random_entry()`
  (pip's 3.7 does), so random picks entry ids itself.
- libzim holds Python's GIL while it works, and on all of English Wikipedia
  (19 M entries) opening takes 10-16 s (~130 MB) and a short title search seconds
  (one letter: 35 s). So the app process never imports libzim: `zimserver.py` runs
  it in a helper process; searches and quick answers run in a fork of the helper
  that is killed when you type on (live mode waits for a 0.25 s pause and 2 letters).
- Opening was slow because libzim maps the path and title indexes with
  MAP_POPULATE: 235 MB read off the SD card (10-14 s) before the first lookup.
  `native/nopopulate.c` (built on the device into `nopopulate.so`) drops that
  flag; it's preloaded into the helper through `/lib/ld-linux-aarch64.so.1
  --preload`, since Debian's python3.13 here has a file capability (cap_net_raw)
  and so ignores LD_PRELOAD. `ZIM_DIRENTLOOKUPCACHE=128` (default 1024) cuts the
  ~2,000 random reads libzim does at open; 0 hangs it. Measured cold: open 1.5 s
  instead of ~14 s, helper ~50 MB instead of 190 MB, lookups ~20 ms.
- Key actions are wrapped: a failing one shows "SORRY: THAT FAILED" and logs,
  instead of closing the app.

## Launcher icon

The icon (a magnifier over a W) is `GLYPHS["flipwiki"]` in `appicons/art.py` (with `EXEC`/`PACKAGED`
entries in `appicons/build.py`); `python3 appicons/build.py --install` writes
fliplaunch's icon table and `packaging/icon.png`. (`packaging/make_icon.py` renders the
same glyph on its own.) In fliplaunch since 30 Nov 2026.
