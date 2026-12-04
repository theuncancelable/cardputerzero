"""Recorder for the CardputerZero: record from the built-in mic, list, play,
rename and delete recordings in ~/Recordings.

  fliprec                 run on the device
  fliprec --preview DIR   render every screen to PNGs in DIR (works on a Mac):
                          makes sample recordings in DIR/_sample, touches nothing else
"""

import argparse
import os
import sys
import time


def sample_folder(base):
    """A few synthetic WAVs (speech-like bursts) to list and draw."""
    import numpy as np

    from .audio import WavWriter

    folder = os.path.join(base, "_sample")
    os.makedirs(folder, exist_ok=True)
    for f in os.listdir(folder):
        os.remove(os.path.join(folder, f))
    rng = np.random.default_rng(7)
    now = time.time()
    for i, (name, secs, age) in enumerate((("REC 001", 12, 86400 * 3), ("Shopping list", 47, 86400),
                                           ("REC 003", 185, 3600), ("Idea for the print bed", 8, 600))):
        rate = 16000
        t = np.arange(int(secs * rate)) / rate
        env = np.clip(np.sin(t * 2.1 + i) * np.sin(t * 0.7) + rng.normal(0, 0.2, 1)[0], 0, 1) ** 2
        env *= (np.sin(t * 9) > -0.3)
        sig = np.sin(2 * np.pi * 180 * t) * env * 0.4 + rng.normal(0, 0.002, len(t))
        path = os.path.join(folder, name + ".wav")
        w = WavWriter(path, rate)
        w.write((np.clip(sig, -1, 1) * 32767).astype("<i2"))
        w.close()
        os.utime(path, (now - age, now - age))
    return folder


def preview(outdir):
    import numpy as np

    from flipkit import anim
    from flipkit.run import save_png

    from . import app as A
    from .textentry import TextEntry

    os.makedirs(outdir, exist_ok=True)
    folder = sample_folder(outdir)
    T0 = 1000.0

    class FakeWriter:
        frames, rate = 16000 * 83, 16000

    def make():
        anim.freeze(T0)
        a = A.Record(folder=folder)
        a.overlay.until = 0
        return a

    def recording(a, paused=False):
        r = a.rec
        r.writer = FakeWriter()
        r.paused = paused
        t = np.arange(400)
        lv = np.abs(np.sin(t / 7.0) * np.sin(t / 23.0)) ** 1.5 * 0.5 + 0.004
        r.levels = list(lv)
        r.peak_hold = (0.6, time.monotonic())

    def shot(name, setup, at=0.5):
        a = make()
        setup(a)
        save_png(a, os.path.join(outdir, name + ".png"), at=T0 + at)
        a.rec.writer = None
        a.player.playing = False
        return a

    def player(a, playing=True):
        a.push(A.Recordings())
        rec = a.recs[1]
        p = A.Player(rec)
        a.stack.append(p)
        p._app = a
        a.player.info = rec.info
        if playing:
            a.player.playing, a.player.pos0, a.player.t0 = True, 17.0, time.monotonic()
            cls = type(a.player)                      # position pinned: the same every run
            a.player.__class__ = type(cls.__name__, (cls,), {"position": property(lambda s: 17.0)})
        else:
            a.player.paused_at = 17.0
        a.trans = None

    shot("1-ready", lambda a: None)
    empty = os.path.join(outdir, "_empty")
    os.makedirs(empty, exist_ok=True)
    a = A.Record(folder=empty)
    anim.freeze(T0)
    a.overlay.until = 0
    save_png(a, os.path.join(outdir, "1b-ready-empty.png"), at=T0 + 0.5)
    shot("2-recording", recording)
    shot("3-paused", lambda a: recording(a, True))
    shot("4-saved", lambda a: a.toast("SAVED: REC 004  1:23", A.GREEN, A.icons.CHECK), at=1.0)
    shot("5-list", lambda a: (a.push(A.Recordings()), setattr(a, "trans", None)))
    shot("5b-list-empty", lambda a: (setattr(a, "recs", []), a.push(A.Recordings()),
                                     setattr(a, "trans", None)))
    shot("6-player", player)
    shot("6b-player-paused", lambda a: player(a, False))

    def actions(a):
        a.push(A.Recordings())
        a.push(A.Actions(a.recs[1]))
        a.trans = None
    shot("7-actions", actions)

    def rename(a):
        actions(a)
        a.push(TextEntry("RENAME", a.recs[1].name, None))
    shot("8-rename", rename)

    def delete(a):
        actions(a)
        A.ask_delete(a, a.recs[1])
    shot("9-delete", delete)
    shot("10-settings", lambda a: (a.push(A.Settings()), setattr(a, "trans", None)))
    shot("12-help", lambda a: (a.key("help"), setattr(a, "trans", None)))
    shot("11-volume", lambda a: a.overlay.show("VOLUME 55%", 1.5, A.ORANGE, A.icons.SOUND), at=1.0)
    print("wrote previews to", outdir)


def main():
    p = argparse.ArgumentParser(prog="fliprec")
    p.add_argument("--preview", metavar="DIR")
    args = p.parse_args()
    if args.preview:
        preview(args.preview)
        return 0

    from evdev import ecodes as e
    from flipkit.run import Settings, logged

    from .app import Record
    from .keys import run

    def go():
        app = Record(Settings("fliprec"))
        run(app, app.wake_event, {e.KEY_P: "pause", e.KEY_L: "list", e.KEY_R: "rec",
                                  e.KEY_DELETE: "del"})
        return 0

    return logged(go, "fliprec")


if __name__ == "__main__":
    sys.exit(main())
