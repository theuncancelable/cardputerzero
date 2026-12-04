#!/usr/bin/env python3
"""Build fixtures/applaunch-root: a stand-in for the device's /usr/share/APPLaunch
that the launcher's previews read (python3 tools/uicheck/make_fixture.py).

It holds this workspace's own apps (their packaged icons) plus made-up demo
apps with simple drawn icons, so the launcher's home pages, groups and icon
styles have something to show. No third-party apps or artwork.
"""

import os
import shutil

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(HERE, "fixtures", "applaunch-root")

# (name, exec name, packaged icon) for the workspace's own apps
OWN = [
    ("A1 Panel", "a1panel", "apps/a1panel"), ("Calculator", "flipcalc", "apps/calculator"),
    ("Files", "filer", "apps/files"), ("Monitor", "sysmon", "apps/sysmon"),
    ("Recorder", "fliprec", "apps/recorder"), ("Terminal", "flipterm", "apps/terminal"),
    ("Tunes", "musicplayer", "apps/musicplayer"),
]
DEMO = ["Snake", "Weather", "Notes", "Radio", "Maps", "Camera", "Chat", "Paint", "Clock",
        "Dice", "Synth", "Stars", "Garden", "Bus Times", "Habits", "Morse", "Tides",
        "Metronome", "Level", "Tuner", "Pong", "Mines", "Flashlight", "Sketch", "Quiz"]
COLORS = [(66, 135, 245), (240, 80, 80), (80, 200, 120), (250, 190, 40), (170, 100, 240),
          (40, 190, 200), (245, 120, 180), (140, 150, 170)]


def demo_icon(i):
    """100x100, transparent ground: a coloured tile with a simple white shape."""
    im = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((6, 6, 94, 94), 18, fill=COLORS[i % len(COLORS)] + (255,))
    w = (255, 255, 255, 255)
    shape = i % 5
    if shape == 0:
        d.ellipse((30, 30, 70, 70), fill=w)
    elif shape == 1:
        d.polygon([(50, 26), (76, 72), (24, 72)], fill=w)
    elif shape == 2:
        for k in range(3):
            d.rectangle((28 + k * 16, 70 - (k + 1) * 14, 38 + k * 16, 72), fill=w)
    elif shape == 3:
        d.rectangle((30, 30, 70, 70), outline=w, width=8)
    else:
        d.line((28, 50, 72, 50), fill=w, width=10)
        d.line((50, 28, 50, 72), fill=w, width=10)
    return im


def desktop(name, exe, icon):
    return ("[Desktop Entry]\nName=%s\nExec=/usr/share/APPLaunch/bin/%s\nTerminal=false\n"
            "Sysplause=true\nIcon=share/images/%s\nType=Application\n" % (name, exe, icon))


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    apps = os.path.join(OUT, "applications")
    images = os.path.join(OUT, "share", "images")
    os.makedirs(apps)
    os.makedirs(images)
    for name, exe, folder in OWN:
        shutil.copyfile(os.path.join(ROOT, folder, "packaging", "icon.png"),
                        os.path.join(images, exe + ".png"))
        with open(os.path.join(apps, exe + ".desktop"), "w") as f:
            f.write(desktop(name, exe, exe + ".png"))
    for i, name in enumerate(DEMO):
        exe = "demo-" + name.lower().replace(" ", "-")
        demo_icon(i).save(os.path.join(images, exe + ".png"))
        with open(os.path.join(apps, exe + ".desktop"), "w") as f:
            f.write(desktop(name, exe, exe + ".png"))
    print("wrote %d apps to %s" % (len(OWN) + len(DEMO), os.path.relpath(OUT, ROOT)))


if __name__ == "__main__":
    main()
