#!/usr/bin/env python3
"""Automatic UI checks for every flipkit app: text that doesn't fit, and
screens that changed when they shouldn't have.

  python3 uicheck/uicheck.py               check every app
  python3 uicheck/uicheck.py tunes files   only these
  python3 uicheck/uicheck.py --approve     accept today's screens as the goldens
  python3 uicheck/uicheck.py --no-golden   layout checks only

Each app's own --preview renders every screen it has; this runs those in a
child process with flipkit.lint on, so every piece of text is checked:

  off-screen  past the edge of the safe area
  overflow    too big for its soft key, banner, dialog, list row, help key...
  overlap     two pieces of text on top of each other
  under-bar   a screen's text hidden under the soft-key bar
  truncated   shortened with "~" to fit (a warning, not a failure)

The kit's widgets are also fuzzed with nasty text (very long, unbroken,
empty, lowercase, digits) to catch the screens that only break with real data.

Goldens: each screen is compared with the approved PNG in golden/<app>/.
A changed screen fails, with old | new | diff images in report/<app>/, until
you look at it and run --approve. Problems also get an annotated copy there,
with a red box round each faulty piece of text.

Exit status 0 = all good, 1 = problems. deploy.sh runs it first.

Setup (once): python3 -m venv uicheck/.venv && uicheck/.venv/bin/pip install pillow numpy pyte libzim
(Terminal needs pyte, Wiki needs libzim; without the venv those two fail.)
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))   # the workspace: tools/uicheck/..
FIX = os.path.join(HERE, "fixtures")
GOLDEN = os.path.join(HERE, "golden")
REPORT = os.path.join(HERE, "report")
VENV_PY = os.path.join(HERE, ".venv", "bin", "python")   # has pyte + libzim for Terminal, Wiki
THEMES = ("orange", "inverted", "glass")   # every screen is checked in each (flipkit.theme)
FROZEN_TIME = 1906800000.0         # a fixed day years away from any real file time (June 2030)


def _pv(module, fn="preview", *extra):
    def run(out):
        import importlib
        getattr(importlib.import_module(module), fn)(out, *extra)
    return run


# name -> (folder with the app's package, how to render its previews)
APPS = {
    "kit":      ("flipkit", _pv("flipkit.__main__")),
    "fuzz":     ("flipkit", None),                       # fuzz() below
    "a1panel":  ("apps/a1panel/src", _pv("a1panel.__main__")),
    "calc":     ("apps/calculator/src", _pv("calculator.__main__")),
    "aistudio": ("apps/aistudio/src", _pv("aistudio.__main__")),
    "files":    ("apps/files/src", _pv("filer.__main__")),
    "launcher": ("system/launcher/src", _pv("fliplaunch.__main__", "preview",
                                     os.path.join(FIX, "applaunch-root"))),
    "tunes":    ("apps/musicplayer/src", _pv("musicplayer.__main__")),
    "recorder": ("apps/recorder/src", _pv("fliprec.__main__")),
    "monitor":  ("apps/sysmon/src", _pv("sysmon.__main__")),
    "timer":    ("apps/timer/src", _pv("fliptimer.__main__")),
    "reader":   ("apps/rsvp/src", _pv("fliprsvp.preview")),
    "terminal": ("apps/terminal/src", _pv("flipterm.preview", "previews")),
    "wiki":     ("apps/wiki/src", _pv("flipwiki.preview", "preview",
                                 os.path.join(FIX, "wikipedia_en_knots_maxi_2026-10.zim"))),
    "qr":       ("apps/qr/src", _pv("flipqr.preview")),
    "network":  ("apps/nettools/src", _pv("flipnet.__main__")),
    "vault":    ("apps/vault/src", _pv("flipvault.preview")),
    "irremote": ("apps/irremote/src", _pv("flipir.preview")),
    "steno":    ("apps/steno/src", _pv("flipsteno.preview")),
}
# What the deploy script of each project folder checks.
FOLDER_APPS = {"flipkit": ["kit", "fuzz"], "a1panel": ["a1panel"], "calculator": ["calc"],
               "aistudio": ["aistudio"], "files": ["files"], "launcher": ["launcher"],
               "musicplayer": ["tunes"], "recorder": ["recorder"], "sysmon": ["monitor"], "timer": ["timer"],
               "terminal": ["terminal"], "wiki": ["wiki"], "rsvp": ["reader"],
               "qr": ["qr"], "nettools": ["network"], "irremote": ["irremote"],
               "vault": ["vault"], "steno": ["steno"]}


# ---- fuzzing the kit's widgets --------------------------------------------------

NASTY = [
    "",
    "OK",
    "W" * 40,                                           # widest glyph, no spaces
    "SUPERCALIFRAGILISTICEXPIALIDOCIOUS-AND-THEN-SOME",
    "THE QUICK BROWN FOX JUMPS OVER THE LAZY DOG AGAIN AND AGAIN",
    "8888888888888888888888888888",
    "Lowercase gjpqy with descenders and Mixed Case words",
    "ERROR: THE PRINTER STOPPED RESPONDING WHILE HEATING THE NOZZLE TO 220 C",
]


def fuzz(out):
    from flipkit import anim, icons
    from flipkit.run import save_png
    from flipkit.ui import App, Confirm, HelpScreen, ListScreen

    T0 = 1000.0

    class Blank(App):
        def __init__(self, keys=None):
            super().__init__()
            self._keys = keys

        def draw_home(self, c, st):
            pass

        def home_softkeys(self, st):
            return self._keys or [None] * 5

    def shot(name, setup, keys=None):
        anim.freeze(T0)
        app = Blank(keys)
        app.overlay.until = 0
        setup(app)
        save_png(app, os.path.join(out, name + ".png"), at=T0 + 1.0)

    for i, s in enumerate(NASTY):
        n = "%02d" % i
        shot("toast-" + n, lambda a: a.toast(s))
        shot("toast-icon-" + n, lambda a: a.toast(s, icon=icons.CHECK))
        shot("toast-detail-" + n, lambda a: a.toast("SAVED: " + s, icon=icons.WARN))
        shot("toast-title-" + n, lambda a: a.toast(s + ": " + s))
        shot("confirm-" + n, lambda a: a.push(Confirm(s, s, None)))
        shot("softkeys-" + n, lambda a: None,
             keys=[(s, None, "ok"), (s, icons.BACK, "back"), (s[:3], icons.ARROW_UP, "up"),
                   ("", icons.ARROW_DOWN, "down"), (s[:6], None, "ok")])
        shot("help-" + n, lambda a: a.push(HelpScreen(s, [(s, s), ("FN+H", s), (s[:4], "X")])))

        class L(ListScreen):
            def items(self, app, st):
                return [(icons.INFO, s, s[:12], None), (None, s, "", None), (icons.GEAR, "SHORT", s, None)]

        class K(L):
            KEEP_CASE = True
        shot("list-" + n, lambda a: a.push(L()))
        shot("list-case-" + n, lambda a: a.push(K()))
    print("wrote fuzz previews to", out)


# ---- the child process: one app's previews with lint on --------------------------

def worker(app, out):
    folder, run = APPS[app]
    sys.path.insert(0, os.path.join(ROOT, folder))
    os.makedirs(out, exist_ok=True)
    os.environ.setdefault("FLIPWIKI_FONTS", os.path.join(FIX, "fonts"))
    os.environ.setdefault("AISTUDIO_FONTS", os.path.join(FIX, "fonts"))
    os.environ.setdefault("FLIPRSVP_FONTS", os.path.join(FIX, "fonts"))
    os.environ.setdefault("FLIPTERM_FONT", os.path.join(FIX, "fonts", "DejaVuSansMono.ttf"))
    real_time = time.time
    start = real_time()

    def pin(t):
        """Now, or a moment from this run (a sample file's mtime): the frozen clock."""
        if t is None:
            return FROZEN_TIME
        return FROZEN_TIME + (t - start) if abs(t - start) < 86400 else t
    time.time = lambda: FROZEN_TIME                       # clocks on screens stay put
    time.localtime = (lambda lt: lambda t=None: lt(pin(t)))(time.localtime)
    time.gmtime = (lambda gt: lambda t=None: gt(pin(t)))(time.gmtime)
    time.strftime = (lambda sf, lt: lambda f, t=None: sf(f, lt(FROZEN_TIME) if t is None else t))(
        time.strftime, time.localtime)

    from PIL import Image

    from flipkit import lint, ui
    lint.enable()

    seen = {"canvas": None, "n": 0, "saved": 0}
    shots = []
    render = ui.App.render

    def tracked(self, *a, **kw):
        c = render(self, *a, **kw)
        seen["canvas"], seen["n"] = c, seen["n"] + 1
        return c
    ui.App.render = tracked

    save = Image.Image.save

    def saving(self, fp, *a, **kw):
        save(self, fp, *a, **kw)
        if isinstance(fp, str) and fp.endswith(".png") and seen["n"] > seen["saved"] \
                and os.path.dirname(os.path.abspath(fp)) == os.path.abspath(out):
            seen["saved"] = seen["n"]
            shots.append({"name": os.path.basename(fp)[:-4],
                          "issues": lint.check(seen["canvas"])})
    Image.Image.save = saving

    t0 = real_time()
    try:
        (run or fuzz)(out)
        err = None
    except Exception as e:                                # report it, keep the shots made so far
        import traceback
        err = "".join(traceback.format_exception_only(type(e), e)).strip()
        traceback.print_exc()
    with open(os.path.join(out, "_lint.json"), "w") as f:
        json.dump({"shots": shots, "error": err, "seconds": real_time() - t0}, f)


# ---- the parent: run them all, compare, report ------------------------------------

def annotate(png, issues, dst):
    """The screen with a red box round each faulty piece of text."""
    from PIL import Image, ImageDraw
    from flipkit.gfx import PANEL_W, W, PANEL_H, H
    img = Image.open(png).convert("RGB")
    f = img.width / PANEL_W
    ox, oy = (PANEL_W - W) // 2 * f, (PANEL_H - H) // 2 * f
    d = ImageDraw.Draw(img)
    for i in issues:
        x0, y0, x1, y1 = i["box"]
        color = (255, 255, 0) if i["kind"] == "truncated" else (255, 0, 64)
        d.rectangle((ox + x0 * f - 1, oy + y0 * f - 1, ox + x1 * f, oy + y1 * f), outline=color)
    img = img.resize((img.width * 2, img.height * 2), Image.NEAREST)
    img.save(dst)


def compare(new, old, dst):
    """None if the same, else writes old | new | diff to dst and returns the changed px."""
    from PIL import Image, ImageChops
    a, b = Image.open(old).convert("RGB"), Image.open(new).convert("RGB")
    if a.size == b.size:
        diff = ImageChops.difference(a, b)
        box = diff.getbbox()
        if box is None:
            return None
        changed = sum(1 for p in diff.convert("L").getdata() if p)
    else:
        diff, changed = Image.new("RGB", b.size, (255, 0, 64)), b.width * b.height
    w, h = max(a.width, b.width), max(a.height, b.height)
    sheet = Image.new("RGB", (w * 3 + 8, h), (40, 40, 40))
    sheet.paste(a, (0, 0))
    sheet.paste(b, (w + 4, 0))
    mask = diff.convert("L").point(lambda p: 255 if p else 0)
    red = Image.new("RGB", diff.size, (255, 0, 64))
    dark = b.point(lambda p: p // 4)
    dark.paste(red, (0, 0), mask)
    sheet.paste(dark, (2 * w + 8, 0))
    sheet.save(dst)
    return changed


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("apps", nargs="*", help="app names, or project folders (default: all)")
    p.add_argument("--approve", action="store_true", help="accept the current screens as goldens")
    p.add_argument("--no-golden", action="store_true", help="skip the screenshot comparison")
    p.add_argument("--warnings", action="store_true", help="also list truncated text")
    p.add_argument("--theme", action="append", choices=THEMES,
                   help="only this theme (default: all of them)")
    p.add_argument("--worker", nargs=2, metavar=("APP", "OUT"), help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    if a.worker:
        return worker(*a.worker)

    names = []
    for n in a.apps or APPS:
        n = n.rstrip("/")
        names += FOLDER_APPS.get(os.path.basename(n), [n])
    bad = [n for n in names if n not in APPS]
    if bad:
        p.error("unknown app %s (have: %s)" % (", ".join(bad), ", ".join(APPS)))

    sys.path.insert(0, os.path.join(ROOT, "flipkit"))
    work = os.path.join(REPORT, "_shots")
    failed = False
    total = {"shots": 0, "errors": 0, "changed": 0, "warnings": 0}
    runs = [(n, t) for n in names for t in (a.theme or THEMES)]
    for name, th in runs:
        app = name
        name = app if th == "orange" else "%s@%s" % (app, th)
        out = os.path.join(work, name)
        shutil.rmtree(out, ignore_errors=True)
        rep = os.path.join(REPORT, name)
        shutil.rmtree(rep, ignore_errors=True)
        py = VENV_PY if os.path.exists(VENV_PY) else sys.executable
        env = dict(os.environ, FLIPKIT_THEME=th)
        r = subprocess.run([py, os.path.abspath(__file__), "--worker", app, out],
                           capture_output=True, text=True, cwd=ROOT, env=env)
        try:
            with open(os.path.join(out, "_lint.json")) as f:
                res = json.load(f)
        except OSError:
            res = {"shots": [], "error": "crashed:\n" + r.stderr[-1500:]}
        lines = []
        if res["error"]:
            lines.append("  PREVIEW FAILED: %s" % res["error"].splitlines()[-1])
            failed = True
        n_err = n_warn = n_changed = 0
        gdir = os.path.join(GOLDEN, name)
        for s in res["shots"]:
            png = os.path.join(out, s["name"] + ".png")
            errs = [i for i in s["issues"] if i["kind"] != "truncated"]
            warns = [i for i in s["issues"] if i["kind"] == "truncated"]
            n_err += len(errs)
            n_warn += len(warns)
            for i in errs + (warns if a.warnings else []):
                lines.append("  %-22s %-10s %-24s %r: %s" % (
                    s["name"][:22], i["kind"], i["where"][:24], i["text"][:40], i["msg"]))
            if errs or (warns and a.warnings):
                os.makedirs(rep, exist_ok=True)
                annotate(png, errs + warns, os.path.join(rep, s["name"] + "-layout.png"))
            gold = os.path.join(gdir, s["name"] + ".png")
            if a.approve:
                os.makedirs(gdir, exist_ok=True)
                shutil.copyfile(png, gold)
            elif not a.no_golden:
                if not os.path.exists(gold):
                    lines.append("  %-22s new screen, no golden yet (run --approve)" % s["name"][:22])
                    n_changed += 1
                    continue
                os.makedirs(rep, exist_ok=True)
                px = compare(png, gold, os.path.join(rep, s["name"] + "-changed.png"))
                if px:
                    n_changed += 1
                    lines.append("  %-22s changed     %d px differ from the golden" % (s["name"][:22], px))
        if a.approve and os.path.isdir(gdir):           # drop goldens of screens that are gone
            keep = {s["name"] + ".png" for s in res["shots"]}
            for f in os.listdir(gdir):
                if f not in keep:
                    os.remove(os.path.join(gdir, f))
        if os.path.isdir(rep) and not os.listdir(rep):
            os.rmdir(rep)
        ok = not (n_err or n_changed or res["error"])
        failed |= not ok
        print("%s %-18s %3d screens  %s%s%s" % (
            "ok  " if ok else "FAIL", name, len(res["shots"]),
            "%d layout problem%s" % (n_err, "" if n_err == 1 else "s") if n_err else "layout ok",
            ", %d changed" % n_changed if n_changed else "",
            ", %d truncated" % n_warn if n_warn else ""))
        for ln in lines:
            print(ln)
        total["shots"] += len(res["shots"])
        total["errors"] += n_err
        total["changed"] += n_changed
        total["warnings"] += n_warn
    print("\n%d screens, %d layout problems, %d changed, %d truncated (warnings)%s" % (
        total["shots"], total["errors"], total["changed"], total["warnings"],
        "" if a.approve else ("" if not failed else "\nimages: " + REPORT)))
    if a.approve:
        print("goldens approved in", GOLDEN)
        return 0 if total["errors"] == 0 else 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
