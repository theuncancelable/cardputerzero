"""Vault for the CardputerZero: TOTP codes and passwords, typed over USB.

  flipvault                 run on the device
  flipvault --preview DIR   render every screen with fake data to PNGs (works on a Mac)
  flipvault --check FILE    ask for a passphrase, report whether a vault or backup
                            file opens and how many entries it holds (nothing else)
"""

import argparse
import ctypes
import logging
import os
import resource
import sys
import threading
import time

APP = "flipvault"


def harden():
    """No core dumps, no ptrace by other processes of ours, and our memory kept
    out of swap (the device swaps to an SD-card file as well as zram)."""
    try:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except (ValueError, OSError):
        pass
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        libc.prctl(4, 0, 0, 0, 0)            # PR_SET_DUMPABLE = 0
    except Exception:
        pass
    MCL_CURRENT, MCL_FUTURE, MCL_ONFAULT = 1, 2, 4
    if libc.mlockall(MCL_CURRENT | MCL_FUTURE | MCL_ONFAULT) != 0:
        logging.info("mlockall failed (errno %d): memory may reach swap", ctypes.get_errno())
        return False
    return True


def run():
    import flipkit.gfx as gfx
    from flipkit.keys import Keys
    from flipkit.run import Settings, run as run_app

    from .hid import Keyboard
    from .store import Limiter, Vault
    from .ui import VaultApp

    # The kit logs every key name: that would put typed PINs in the log file.
    logging.getLogger("flipkit.keys").setLevel(logging.WARNING)
    logging.getLogger("fido2").setLevel(logging.WARNING)
    locked_mem = harden()
    logging.info("memory locked: %s", locked_mem)

    # Keep hold of the display and key reader the kit makes, to hand the screen to
    # the QR app and take it back cleanly (a full frame, no leftover keys).
    held = {}

    class Display(gfx.FramebufferDisplay):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            held["display"] = self
    gfx.FramebufferDisplay = Display

    from . import fidokey
    app = VaultApp(Vault(), Limiter(), Keyboard(),
                   fido=fidokey if fidokey.available() else None)
    settings = Settings(APP)
    app.save_setting = settings.save
    cfg = settings.load()
    app.settings.update({k: cfg[k] for k in ("sleep", "lock_after") if k in cfg})
    keys = Keys(None, (), text_mode=app.wants_text)
    wake = threading.Event()
    app.wake_event = wake

    def external(argv, secret):
        import subprocess
        try:
            subprocess.run(argv, input=secret, text=True, timeout=600,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            app.post("QR APP NOT AVAILABLE")
        finally:
            d = held.get("display")
            if d is not None:
                d.prev = None            # the other app drew: send a whole frame
            t0 = time.monotonic()
            while time.monotonic() - t0 < 0.3:
                keys.read(0.05)          # the keys pressed meanwhile were the QR app's
            app.wake()
            wake.set()
    app.external = external

    def ticker():                        # a frame each second for codes and auto-lock
        while not app.quit:
            time.sleep(1.0)
            wake.set()
    threading.Thread(target=ticker, daemon=True).start()

    app.start()
    try:
        run_app(app, wake, keys=keys)
    finally:
        app.vault.lock()
        if app.keyboard.turned_on:
            try:
                app.keyboard.off()
            except Exception:
                logging.info("keyboard off failed at exit")
    return 0


def check(path):
    import getpass
    from .store import Corrupt, Vault, WrongPin
    with open(path, "rb") as f:
        blob = f.read()
    pw = getpass.getpass("passphrase or PIN: ")
    try:
        if blob[4:5] == b"\x02":
            v = Vault(path)
            v.unlock(pw)
            body = v.data
        else:
            body, _, _ = Vault.open_blob(blob, pw)
    except WrongPin:
        print("wrong passphrase (or the file was changed)")
        return 1
    except Corrupt as e:
        print("not a vault file:", e)
        return 1
    es = body.get("entries", [])
    print("opens fine: %d entries (%d codes, %d passwords)" % (
        len(es), sum(e.get("kind") == "totp" for e in es), sum(e.get("kind") != "totp" for e in es)))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog=APP, description="TOTP codes and passwords.")
    p.add_argument("--preview", metavar="DIR")
    p.add_argument("--check", metavar="FILE")
    a = p.parse_args(argv)
    if a.preview:
        from .preview import preview
        preview(a.preview)
        return 0
    if a.check:
        return check(a.check)
    from flipkit.run import logged
    return logged(run, APP)


if __name__ == "__main__":
    sys.exit(main())
