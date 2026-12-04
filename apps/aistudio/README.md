# AI Studio (aistudio)

Chat with Claude or Gemini on the CardputerZero, in the flipkit look. The launcher
shows it as **AI Studio**; the package is `aistudio`. Until 0.3.0 it was called Claude
(package `claudechat`): on first start it moves that app's keys, settings and chats to
the new folders (renaming the files, never reading them), and deploy.sh removes the
old package.

```
./deploy.sh                                   # copy, test (on the device), package, install
HOST=user@cardputer ./deploy.sh
cd src && AISTUDIO_FONTS=../../uicheck/fixtures/fonts python3 -m aistudio --preview ../preview   # Mac PNGs
cd src && PYTHONPATH=. python3 -m unittest discover -s ../tests                            # offline tests
```

## Adding the API keys

Claude (Anthropic) uses `~/.config/aistudio/claude_key`; Gemini (Google AI Studio)
uses `~/.config/aistudio/gemini_key`. Add either or both. The app reads a key only
when it sends a message. It never shows, logs or copies it, and it sets the file to mode 600 if
it's looser. Until the file exists, the app shows how to add it. From the Mac:

```
ssh user@cardputer 'mkdir -p ~/.config/aistudio && umask 077 && cat > ~/.config/aistudio/claude_key'
```

Paste the key, press Enter, then Ctrl+D. The app notices within 2 seconds. For Gemini,
the same with `gemini_key`. If only one key is there, the app starts on that provider.

## What it does

- **Chat screen** (home): the transcript scrolls above a 1–3 line input box. Your
  messages are on the right; the replies are white, on the left. Replies stream in over
  SSE as they're written, with a cursor at the end; three dots while waiting.
- **Plain text**: the system prompt asks for short, plain answers for a 48×9 screen,
  and `text.plain()` strips any markdown that slips through (headings, bold, code
  fences, links; bullets become •).
- **Chats are saved** in `~/.local/share/aistudio/<id>.json` after each reply. The
  list (soft key 4) shows them newest first, plus New chat. Delete asks first and moves
  the file to `~/.local/share/Trash` (Filer can restore it).
- **Settings** (soft key 7): model (**Haiku 5.5** `claude-haiku-5-5`, default,
  **Sonnet 5.5** `claude-sonnet-5-5`, or **Gemini 3.8 Flash** `gemini-3.8-flash`), the
  status of each key and how to set it, screen sleep. Any chat can carry on with any
  model: the history is sent in that provider's format.
- **Offline**: the app checks it can reach api.anthropic.com (every 60 s; every 10 s
  while offline). An empty chat then shows NO CONNECTION, and suggests the Wiki app if
  one is installed (any launcher entry with "wiki" in its name). A failed send shows the
  error in red, and REDO (soft key 6) sends it again.
- **Errors**: a rejected key (401), rate limits (429), overload (529), out of credit and
  lost connections each get a short message. Stop (soft key 6 while streaming) keeps
  the partial reply.

## Keys (all in Fn+H)

The chat screen types, using the kit's typing mode (as in Filer's text box): letters,
Shift, Sym, Del. Enter sends. Fn+Z/C move the cursor, Fn+F/X scroll the chat. Because
4–8 type digits here, the soft keys are on **Fn+4..8**: chats, NEW, stop/REDO,
settings, SEND. ESC twice quits. In the lists, plain 4–8 work as usual.

## How it works

| | |
|---|---|
| `src/aistudio/api.py` | Messages API and Gemini `streamGenerateContent` over `requests` (SSE), key file checks, network check, errors |
| `src/aistudio/app.py` | `ChatApp` (home = chat), `ChatList`, `DeleteChat`, `SettingsScreen`, `KeyInfo` |
| `src/aistudio/text.py` | DejaVu Sans 12 px and Mono 10 px, 1-bit; markdown to plain text; wrapping |
| `src/aistudio/store.py` | chats on disk, trash, short dates |
| `src/aistudio/icons.py` | list, trash, Wi-Fi icons, the 16×16 launcher logo (chat bubble with sparkles), the Claude spark and Gemini star |
| `src/flipkit` | link to the shared kit (vendored at packaging) |

- **Request**: `anthropic-version: 2026-10-21`, `stream: true`, `max_tokens` 2048,
  effort `low`, thinking off (`disabled` on Haiku 5.5; Sonnet 5.5 rejects that and
  takes `between_tools`), no sampling parameters. No SDK: `anthropic` would pull in
  httpx and pydantic; `requests` is already on the device.
- **Gemini request**: `v1beta/models/gemini-3.8-flash:streamGenerateContent?alt=sse`,
  key in the `x-goog-api-key` header (never the URL), `systemInstruction`,
  `maxOutputTokens` 4096 (it includes thinking), `thinkingLevel` LOW (3.8 Flash can't
  turn thinking off; MINIMAL is an error), no temperature (ignored on 3.6+). Thought
  parts are skipped; MAX_TOKENS and safety blocks map to the same states as Claude's.
- **Look**: the same style as the other flipkit apps (Wiki most of all): your
  messages are raised keys like the soft keys, with orange lettering; replies are white
  text with a small pixel spark (Claude) or star (Gemini) beside them; the input box is
  Wiki's 2 px search frame; a 2 px orange scrollbar shows where you are. Text is DejaVu
  Sans 12 px, 1-bit, and only the kit's palette is used, so the themes recolour it.
- **Drawing**: the transcript and input box are drawn at native 320 px into the kit
  canvas's photo layer, so the kit's soft keys, banners, wipes and dialogs work
  unchanged. 1 fps when idle, 8 fps while a reply streams (the screen stays on then).
- Memory: about 46 MB peak (Pillow, numpy, requests).
- Logs: `~/.cache/aistudio/aistudio.log` (status codes and error types only).
  Settings: `~/.config/aistudio/config.json`.
