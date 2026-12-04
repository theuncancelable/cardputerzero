"""Files for the CardputerZero: browse, open, rename, copy / move, trash.

  filer                 run on the device, starting in the home folder
  filer --root DIR      start somewhere else
  filer --preview DIR   render every screen to PNGs in DIR (works on a Mac):
                        builds a sample tree in DIR/_sample and touches
                        nothing else (its trash goes there too)
"""

import argparse
import os
import sys


def sample_tree(base):
    """A small folder tree with one of every kind of file, for previews and tests."""
    from PIL import Image, ImageDraw

    home = os.path.join(base, "home")
    for d in ("Documents/Notes", "Pictures/Holiday 2026", "Music", "Downloads", "dev/hello", ".config"):
        os.makedirs(os.path.join(home, d), exist_ok=True)
    w = lambda p, s: open(os.path.join(home, p), "w").write(s)
    w("Documents/todo.txt", "Things to do\n============\n\n- Print the new nozzle holder\n"
      "- Back up the SD card\t(weekly)\n- Reply to Sam about the café meetup\n"
      "- Try the Files app on the Cardputer: rename, copy, move, trash\n\n"
      + "\n".join("%2d. a line of filler text to scroll through" % i for i in range(1, 40)) + "\n")
    w("Documents/Notes/ideas.md", "# Ideas\n\nA *tiny* pixel file manager.\n")
    w("dev/hello/main.py", 'import sys\n\n\ndef main():\n    print("Hello, CardputerZero!")\n'
      '    return 0\n\n\nif __name__ == "__main__":\n    sys.exit(main())\n')
    w("dev/hello/Makefile", "all:\n\tpython3 main.py\n")
    w("Music/Night drive (extended mix) - The Long Name Band.mp3", "x" * 4_400_000)
    w("Downloads/firmware-v2.3.1-cardputerzero-arm64.deb", "x" * 1_250_000)
    w("Downloads/photos.zip", "x" * 23_000_000)
    w(".config/settings.json", "{}\n")
    w(".bashrc", "# bashrc\n")
    for i, (name, hue) in enumerate((("sunset.jpg", (255, 120, 30)), ("lake.png", (40, 120, 220)),
                                     ("forest.jpg", (40, 160, 70)))):
        img = Image.new("RGB", (1600, 1000), (10, 10, 30))
        d = ImageDraw.Draw(img)
        for y in range(1000):
            t = y / 1000
            d.line((0, y, 1600, y), fill=tuple(int(c * (1 - t) + 20 * t) for c in hue))
        d.ellipse((600 + i * 150, 250, 1000 + i * 150, 650), fill=(255, 230, 160))
        d.polygon([(0, 1000), (500, 520), (900, 800), (1300, 450), (1600, 1000)], fill=(25, 20, 30))
        img.save(os.path.join(home, "Pictures/Holiday 2026", name), quality=88)
    Image.new("RGB", (64, 64), (255, 122, 24)).save(os.path.join(home, "Pictures", "icon.png"))
    return home


def preview(outdir):
    from flipkit import anim
    from flipkit.run import save_png

    from . import fsops
    from .app import Files
    from .screens import Actions, Ask, Browser, ImageView, Info, Job, TextView
    from flipkit.textentry import TextEntry

    os.makedirs(outdir, exist_ok=True)
    base = os.path.join(outdir, "_sample")       # scratch: rebuilt every time
    if os.path.isdir(base):
        import shutil
        shutil.rmtree(base)
    os.environ["XDG_DATA_HOME"] = os.path.join(base, "share")
    home = sample_tree(base)
    import filer.screens as scr
    scr.HOME = home
    T0 = 1000.0
    n = [0]

    def shot(name, setup, dt=1.0):
        anim.freeze(T0)
        app = Files(home)
        app.overlay.until = 0
        setup(app)
        app.render()
        n[0] += 1
        save_png(app, os.path.join(outdir, "%02d-%s.png" % (n[0], name)), at=T0 + dt)
        return app

    def into(app, *names):
        for nm in names:
            b = app.browser()
            b.items(app, None)
            b.select(nm)
            b.open(app, b.current())
            app.trans = None

    def sel(app, nm):
        b = app.browser()
        b.items(app, None)
        b.select(nm)

    shot("home", lambda a: sel(a, "Documents"))
    shot("pictures", lambda a: (into(a, "Pictures"), sel(a, "Holiday 2026")))
    shot("long-name", lambda a: (into(a, "Music"), sel(a, os.listdir(os.path.join(home, "Music"))[0])),
         dt=2.2)
    shot("downloads", lambda a: into(a, "Downloads"))
    shot("menu", lambda a: (into(a, "Documents"), sel(a, "todo.txt"),
                            a.push(Actions(a.browser(), a.browser().current())), setattr(a, "trans", None)))
    shot("text", lambda a: (into(a, "Documents", "todo.txt")))
    shot("code", lambda a: (into(a, "dev", "hello", "main.py")))
    shot("image", lambda a: (into(a, "Pictures", "Holiday 2026", "sunset.jpg")))
    shot("image-info", lambda a: (into(a, "Pictures", "Holiday 2026", "lake.png"), a.key("info")),
         dt=1.5)

    def rename(a):
        into(a, "Documents")
        sel(a, "todo.txt")
        a.ask_rename(a.browser(), a.browser().current())
        a.trans = None
        for ch in "-old":
            a.key("ch:" + ch)
    shot("rename", rename)

    def rename_err(a):
        rename(a)
        a.stack[-1].text = "bad/name"
        a.key("ok")
    shot("rename-error", rename_err)

    def mkdir(a):
        a.push(Actions(a.root, a.root.current()))
        a.ask_mkdir(a.root)
        a.trans = None
    shot("new-folder", mkdir)

    def delete(a):
        into(a, "Documents")
        sel(a, "todo.txt")
        a.push(Actions(a.browser(), a.browser().current()))
        a.ask_delete(a.browser(), a.browser().current())
        a.trans = None
    shot("delete", delete)

    def copying(a):
        j = Job("COPYING", "photos.zip", lambda job: None, None)
        j.files = 12
        a.stack.append(j)
    shot("job", copying)

    shot("info", lambda a: (into(a, "Downloads"), sel(a, "photos.zip"),
                            a.push(Info(a.browser().current().path)), setattr(a, "trans", None)))

    def trashed(a):
        fsops.to_trash(os.path.join(home, "Downloads", "photos.zip"))
        a.changed()
        a.toast("IN THE TRASH: photos.zip", (120, 220, 90), __import__("filer.icons").icons.TRASH)
    shot("deleted-banner", trashed, dt=1.2)

    def trash(a):
        a.push(Actions(a.root, None))
        a.go_to(os.path.join(fsops.trash_dir(), "files"))
        a.trans = None
        sel(a, "photos.zip")
        a.push(Actions(a.browser(), a.browser().current()))
        a.trans = None
    shot("trash-menu", trash)

    def paste(a):
        into(a, "Documents")
        sel(a, "todo.txt")
        a.set_clip(a.browser().current(), move=False)
        a.overlay.until = 0
        a.pop_all()
        a.trans = None
        a.push(Actions(a.root, a.root.current()))
        a.trans = None
    shot("paste-menu", paste)

    def wipe(a):
        into(a, "Documents")
        a.trans = ("push", [], T0 + 0.9)
    shot("wipe", wipe, dt=1.0)

    shot("help", lambda a: a.key("help"))
    shot("help-rename", lambda a: (rename(a), a.key("help"), setattr(a, "trans", None)))
    shot("help-image", lambda a: (into(a, "Pictures", "Holiday 2026", "sunset.jpg"), a.key("help"),
                                  setattr(a, "trans", None)))

    anim.freeze(None)
    print("wrote %d previews to %s (sample files in %s)" % (n[0], outdir, base))


def main():
    p = argparse.ArgumentParser(prog="filer")
    p.add_argument("--root", default=os.path.expanduser("~"))
    p.add_argument("--preview", metavar="DIR")
    a = p.parse_args()
    if a.preview:
        preview(a.preview)
        return 0
    from flipkit.run import Settings, logged, run

    from .app import Files

    def go():
        app = Files(a.root, Settings("filer"))
        try:
            run(app, app.wake_event)
        finally:
            os.sync()            # copies and moves reach the SD card before the launcher returns
        return 0
    return logged(go, "filer")


if __name__ == "__main__":
    sys.exit(main())
