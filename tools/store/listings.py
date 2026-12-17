#!/usr/bin/env python3
"""Store listings for the apps published to the CardputerZero AppStore.

  python3 tools/store/listings.py

For each app below this writes, in the app's folder:
  app-builder.json         packaging fields + the `store` section (docs: vendor/AppBuilder/docs/APP_BUILDER_JSON.md)
  store/screenshots/*.png  320x170, picked from the approved uicheck screens (orange theme)
  store/icon.png           256x256, the app's glyph in its own colour
and sets APP_NAME / PKG_MAINTAINER in packaging/meta.env, so the launcher name
matches the store title and the .deb isn't stamped with the template maintainer.
"""

import json
import os
import re
import shutil
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
GOLDEN = os.path.join(ROOT, "tools", "uicheck", "golden")
sys.path.insert(0, os.path.join(ROOT, "tools", "appicons"))
sys.path.insert(0, os.path.join(ROOT, "flipkit"))

AUTHOR = {"github": "theuncancelable", "display_name": "theuncancelable"}
REPO = "https://github.com/theuncancelable/cardputerzero"
MAINTAINER = "theuncancelable <194193291+theuncancelable@users.noreply.github.com>"
NOPERMS = dict(camera=False, microphone=False, imu=False, network=False,
               additional_hardware=False, background_service=False, external_display=False)
TAIL = ("\n\nPart of a family of Flipper-style pixel-art apps sharing one UI kit: a soft-key bar on "
        "keys 4-8 under the screen, orange / inverted / glass themes, UI sounds. Fn+H shows the "
        "keys on every screen.")

APPS = [
    dict(folder="calculator", check="calc", glyph="flipcalc", title="Flip Calculator", code="FCAL",
         cats=["Creative & Office"], shots=["4-result", "7-big", "11-history", "23-units", "27-bases-hex", "28-tip"],
         summary="Exact-decimal calculator with history, unit converter, bases and tip split",
         text="A calculator that gets decimals right (0.1 + 0.2 = 0.3), shows repeating decimals and "
              "fractions, and keeps a history you can reuse. Tools (Fn+8): a unit converter for length, "
              "mass, temperature, volume, speed, data and time; dec/hex/bin/oct bases; tip & split."),
    dict(folder="timer", check="timer", glyph="fliptimer", title="Flip Timer", code="FTIM",
         cats=["Lifestyle"], perms=dict(background_service=True),
         shots=["01-timers", "03-timer-single", "12-watch", "16-laps", "17-pomo-work", "11-alarm-banner"],
         summary="Countdowns, a lap stopwatch and Pomodoro that ring even after you leave",
         text="Several named countdowns with quick presets or typed times, a stopwatch with laps, and "
              "Pomodoro work/break cycles, in big pixel digits. A tiny helper keeps countdowns running "
              "when you leave the app and plays a chime when one ends; it exits when nothing is running."),
    dict(folder="rsvp", check="reader", glyph="fliprsvp", title="Flip Reader", code="FRDR",
         cats=["Education", "Lifestyle"], shots=["3-playing", "1-library", "6-paused-context", "7-chapters", "5-speed-changed"],
         summary="RSVP speed reader: books one word at a time, at 150-1000 words a minute",
         text="Reads .txt, .epub, .md and .html books from ~/Books one word at a time in the same spot, "
              "with the focus letter highlighted, so your eyes don't move. Speed changes live; pauses "
              "after punctuation; pause to step, rewind by sentence and see the context; chapters for "
              "epub. Remembers your place and speed per book. Includes a public-domain sample."),
    dict(folder="qr", check="qr", glyph="flipqr", title="Flip QR", code="FLQR",
         cats=["System Tools"], shots=["08-link", "01-home", "12-wifi", "15-ssh", "16-saved"],
         summary="Show text, links, your Wi-Fi or device info as a big, crisp QR code",
         text="Type text or a link, pick a saved item, share the current Wi-Fi network as a join code, "
              "or show the device's IP and SSH command, as the largest sharp QR code the screen allows. "
              "Other apps can open it with `flipqr --text`."),
    dict(folder="nettools", check="network", glyph="flipnet", title="Flip Network", code="FNET",
         cats=["System Tools"], perms=dict(network=True),
         shots=["01-menu", "03-wifi", "11-ping", "17-lan", "28-speed-done", "30-info"],
         summary="Wi-Fi scanner, ping graph, LAN devices, port check and speed test",
         text="Nearby Wi-Fi networks with signal, channel and security; your connection's details; ping "
              "with a live latency graph; the devices on your network; a TCP port check; a speed test "
              "with a small data cap; interfaces and public IP. Only scan networks you're allowed to."),
    dict(folder="sysmon", check="monitor", glyph="sysmon", title="Flip Monitor", code="FMON",
         cats=["System Tools"], shots=["01-home", "07-procs", "13-services", "19-service-info"],
         summary="System monitor: CPU, memory, battery, Wi-Fi, processes and services",
         text="One screen with CPU and memory graphs, battery, temperature, Wi-Fi and uptime; a process "
              "list by memory or CPU where you can end one; and systemd services you can start, stop "
              "and inspect, with the system's own services protected."),
    dict(folder="files", check="files", glyph="filer", title="Flip Files", code="FFIL",
         cats=["System Tools"], shots=["01-home", "02-pictures", "07-code", "08-image", "05-menu"],
         summary="File manager: browse, view text and pictures, rename, copy, move, trash",
         text="Browse your files, read text and code, view pictures, and rename, copy, move or delete "
              "with an undoable trash. Long names scroll; jobs show progress."),
    dict(folder="recorder", check="recorder", glyph="fliprec", title="Flip Recorder", code="FREC",
         cats=["Media"], perms=dict(microphone=True),
         shots=["2-recording", "1-ready", "5-list", "6-player"],
         summary="Voice recorder with a live waveform, list, playback, rename and delete",
         text="Record voice memos from the built-in microphone with a live level meter and waveform, "
              "then play them back, rename or delete them."),
    dict(folder="terminal", check="terminal", glyph="flipterm", title="Flip Terminal", code="FTRM",
         cats=["Development", "System Tools"], shots=["1-shell-size1", "4-htop", "6-nano", "2-shell-size2"],
         summary="bash in a real terminal: colours, htop and nano, three text sizes",
         text="A full terminal emulator for bash, sharp at the screen's native resolution, with colours, "
              "full-screen programs like htop and nano, scrollback, three text sizes and a sticky Ctrl key."),
    dict(folder="wiki", check="wiki", glyph="flipwiki", title="Flip Wiki", code="FWIK",
         cats=["Education"], shots=["10-article", "02-home", "05-search-select", "08-quick-answer", "13-sections"],
         summary="Offline Wikipedia from Kiwix .zim files: search, quick answers, links",
         text="Reads Wikipedia (or any Kiwix .zim) with no internet: search as you type, quick answers to "
              "questions, articles with sections, links, key facts and bookmarks. Put a .zim in ~/wiki; "
              "the full English Wikipedia without pictures is about 50 GB (see the README)."),
    dict(folder="aistudio", check="aistudio", glyph="aistudio", title="Flip AI Studio", code="FAIS",
         cats=["AI"], perms=dict(network=True),
         shots=["03-chat-bottom", "01-new-chat", "11-chats", "13-settings"],
         summary="Chat with Claude or Gemini, streamed, with saved chats (your own API key)",
         text="Type a question, read the answer as it streams in. Claude (Haiku or Sonnet) or Gemini, with "
              "saved chats. Bring your own API key: the app shows how to add it over SSH and never "
              "displays or logs it."),
    dict(folder="irremote", check="irremote", glyph="flipir", title="Flip IR Remote", code="FLIR",
         cats=["Hardware & IoT", "Radio & Comms"], perms=dict(additional_hardware=True),
         shots=["04-remote", "03-remotes", "10-learn-got-nec", "17-scanner", "07-universal"],
         summary="Learn buttons from real remotes, replay them, import Flipper .ir files",
         text="Point a remote at the CardputerZero to learn its buttons (NEC, RC5, RC6, Sony or raw), "
              "save them as remotes and send them back. Imports Flipper Zero .ir files and has a scanner "
              "that decodes whatever it sees."),
    dict(folder="steno", check="steno", glyph="flipsteno", title="Flip Steno", code="FSTN",
         cats=["Education"], license="GPL-2.0-only", perms=dict(additional_hardware=True),
         shots=["3-practice-typing", "2-practice-miss", "6-results", "7-lessons", "5-story-two-strokes"],
         summary="Practise Typey Type's steno course with a USB steno keyboard",
         text="All of Typey Type's lessons (fundamentals, drills, collections, stories) with stroke "
              "hints in Lapwing theory and a diagram on the EcoSteno's layout. Type with a steno "
              "keyboard that sends words over "
              "USB, like an EcoSteno in word mode; the device's own keys drive the app. Words are marked "
              "right or wrong as you type, steno undo works, and you get WPM, accuracy, results and "
              "seen / memorised word counts saved per lesson. Stroke hints: always, after a miss or "
              "never.\n\nLessons from Typey Type for Stenographers by Di Does Digital "
              "(didoesdigital.com), GPL-2.0. Stroke hints from the Lapwing dictionaries by Aerick "
              "(lapwing.aerick.ca), MIT. The app's own code is MIT."),
]


def icon256(glyph):
    import art
    import build
    img = build.render(art.GLYPHS[glyph], art.HUES[glyph]).convert("RGBA")
    img.putdata([(0, 0, 0, 0) if p[:3] == (0, 0, 0) else p for p in img.getdata()])
    big = img.resize((240, 240), Image.NEAREST)
    out = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    out.paste(big, (8, 8))
    return out


def meta_env(path):
    vals = {}
    for line in open(path):
        m = re.match(r'^([A-Z_]+)=(.*)$', line.strip())
        if m:
            vals[m.group(1)] = m.group(2).strip('"')
    return vals


def set_env(path, key, value):
    s = open(path).read()
    line = '%s="%s"' % (key, value)
    if re.search(r'^%s=.*$' % key, s, re.M):
        s = re.sub(r'^%s=.*$' % key, line, s, count=1, flags=re.M)
    else:
        s = s.rstrip("\n") + "\n" + line + "\n"
    open(path, "w").write(s)


def main():
    only = set(sys.argv[1:])                  # folders to write (default: every app)
    for a in APPS:
        if only and a["folder"] not in only:
            continue
        d = os.path.join(ROOT, "apps", a["folder"])
        env_path = os.path.join(d, "packaging", "meta.env")
        set_env(env_path, "APP_NAME", a["title"])
        set_env(env_path, "PKG_MAINTAINER", MAINTAINER)
        env = meta_env(env_path)
        store = os.path.join(d, "store")
        shutil.rmtree(store, ignore_errors=True)
        os.makedirs(os.path.join(store, "screenshots"))
        shots = []
        for i, name in enumerate(a["shots"]):
            im = Image.open(os.path.join(GOLDEN, a["check"], name + ".png")).convert("RGB")
            if im.size != (320, 170):
                im = im.resize((320, 170), Image.LANCZOS)
            rel = "store/screenshots/%d-%s.png" % (i + 1, name.split("-", 1)[-1])
            im.save(os.path.join(d, rel))
            shots.append(rel)
        icon256(a["glyph"]).save(os.path.join(store, "icon.png"))
        perms = dict(NOPERMS, **a.get("perms", {}))
        manifest = {
            "package_name": env["PKG_NAME"],
            "version": env["PKG_VERSION"],
            "app_name": a["title"],
            "bin_name": env["PKG_NAME"],
            "description": env.get("PKG_DESC", ""),
            "store": {
                "summary": a["summary"],
                "description": a["text"] + TAIL + "\n\nSource: %s/tree/main/apps/%s" % (REPO, a["folder"]),
                "categories": a["cats"],
                "screenshots": shots,
                "icon": "store/icon.png",
                "license": a.get("license", "MIT"),
                "source_repo": REPO,
                "author": AUTHOR,
                "share_code": a["code"],
                "permissions": perms,
            },
        }
        assert len(a["summary"]) <= 80, (a["title"], len(a["summary"]))
        with open(os.path.join(d, "app-builder.json"), "w") as f:
            json.dump(manifest, f, indent=2)
            f.write("\n")
        print("%-16s %-9s %d shots  %s" % (a["title"], env["PKG_NAME"], len(shots), ", ".join(
            k for k, v in perms.items() if v) or "no permissions"))


if __name__ == "__main__":
    main()
