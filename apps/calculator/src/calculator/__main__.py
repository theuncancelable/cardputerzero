"""Calculator for the CardputerZero.

  calculator              run on the device
  calculator --preview D  render the screens to PNGs in D (works on a Mac too)
"""

import argparse
import os
import sys


def run():
    from flipkit.run import Settings, logged, run as run_app

    from .keys import KEYMAP, REPEATABLE
    from .ui import Calculator

    def main():
        run_app(Calculator(Settings("calculator")), keymap=KEYMAP, repeatable=REPEATABLE)
        return 0

    return logged(main, "calculator")


def preview(outdir):
    from flipkit import anim
    from flipkit.run import save_png
    from flipkit.ui import Confirm

    from .brain import Brain
    from .ui import Calculator, History

    os.makedirs(outdir, exist_ok=True)
    T0 = 1000.0
    past = ["1250*1.2", "(3+4)*6", "2^10", "1/3*3"]

    def shot(name, keys=(), setup=None, banner=False):
        anim.freeze(T0)
        app = Calculator(brain=Brain(inline=True))
        for expr in past:
            app._set(expr)
            app.equals()
        app.clear()
        app.overlay.until = 0
        for k in keys:
            app.key(k)
        if setup:
            setup(app)
        if not banner:
            app.overlay.until = 0
        save_png(app, os.path.join(outdir, name + ".png"), at=T0 + 1.0)
        return app

    def typed(s):
        return ["ch:" + ch for ch in s]

    shot("1-start")
    shot("3-typing", typed("12*(3+4"))
    shot("4-result", typed("0.1+0.2") + ["ok"])
    shot("5-approx", typed("√2") + ["ok"])
    shot("6-repeating", typed("2/3") + ["ok"])
    shot("7-big", typed("2^64") + ["ok"])
    shot("8-error", typed("5/(2-2)") + ["ok"], banner=True)
    shot("9-percent", typed("200+15%") + ["ok"])
    shot("10-long", typed("sin30+cos60+tan45+log1000+ln(e)+√16-") + ["left"] * 3)
    shot("11-history", ["tab"])
    shot("12-clear-history", ["tab"], setup=lambda a: a.key("s4"))
    shot("13-ans", typed("12") + ["ok"] + typed("*3"))
    shot("14-help", ["help"])
    from .tools import BaseScreen, TipScreen, UnitScreen
    shot("22-tools", ["s4"])
    shot("23-units", setup=lambda a: a.push(UnitScreen(amount="26.2")))
    shot("24-units-temp", setup=lambda a: a.push(UnitScreen(kind=2, amount="98.6")))
    shot("25-units-bad", setup=lambda a: a.push(UnitScreen(amount="5+")))
    shot("26-bases", setup=lambda a: a.push(BaseScreen(48879)))
    shot("27-bases-hex", setup=lambda a: (a.push(BaseScreen(48879)), a.key("down")))
    shot("28-tip", setup=lambda a: a.push(TipScreen("86.40", "18", "3")))
    shot("29-tip-empty", setup=lambda a: a.push(TipScreen()))
    shot("30-units-help", setup=lambda a: (a.push(UnitScreen()), a.key("help")))
    try:
        import sympy  # noqa: F401
    except ImportError:
        print("no SymPy here: skipping the algebra previews")
    else:
        def ask(q):
            return typed(q) + ["ok"]

        def settle(a):
            a.update(None)                 # collect the inline answer

        shot("15-solve", ask("solve x^2+3x=4"), setup=settle)
        shot("16-derivative", ask("derivative of x^2 sin x"), setup=settle)
        shot("17-integral", ask("integrate x^2 from 0 to 3"), setup=settle)
        shot("18-units", ask("5 miles in km"), setup=settle)
        shot("19-answer-in-well", ask("solve x^2=2"), setup=lambda a: (settle(a), a.pop()))
        shot("20-typing-question", typed("factor x^2-9"))
        shot("21-not-understood", ask("tell me a joke"), setup=settle, banner=True)
    print("wrote previews to", outdir)


def main():
    p = argparse.ArgumentParser(prog="calculator")
    p.add_argument("--preview", metavar="DIR")
    a = p.parse_args()
    if a.preview:
        preview(a.preview)
        return 0
    return run()


if __name__ == "__main__":
    sys.exit(main())
