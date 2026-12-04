"""Running an app on the device: the frame loop, settings, and a crash log."""

import json
import logging
import os
import signal
import sys
import threading
import time
import traceback


class Settings:
    """Small JSON settings file in ~/.config/<app>/config.json."""

    def __init__(self, app_name):
        self.dir = os.path.expanduser("~/.config/" + app_name)
        self.path = os.path.join(self.dir, "config.json")

    def load(self):
        try:
            with open(self.path) as f:
                return json.load(f)
        except (FileNotFoundError, ValueError):
            return {}

    def save(self, key, value):
        cfg = self.load()
        cfg[key] = value
        os.makedirs(self.dir, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp, self.path)


def run(app, wake=None, keymap=None, repeatable=(), keys=None):
    """Show app on the screen until it quits (or SIGTERM).

    wake: a threading.Event another thread sets when there's new data to draw.
    keymap: extra {evdev key code: action} for this app.
    keys: a ready key reader to use instead (anything with read(timeout) and close()).
    The kit's reader types while app.wants_text() is true (a TextEntry is open).
    """
    from .device import Device
    from .gfx import FramebufferDisplay
    from .keys import Keys

    wake = wake or threading.Event()
    display = FramebufferDisplay()
    if keys is None:
        keys = Keys(keymap, repeatable, text_mode=getattr(app, "wants_text", None))
    device = Device()
    app.device = device
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    next_frame = 0.0
    try:
        while not stop.is_set() and not app.quit:
            # Sleep until the next frame is due, waking early for keys.
            wait = max(0.0, next_frame - time.monotonic())
            pressed = keys.read(min(wait, 0.25))
            for k in pressed:
                app.press(k)
            # Draw on input, on new data, or when the app's frame interval is up:
            # 30 fps while something moves, 8 fps for live animations, else 1 fps.
            if pressed or wake.is_set() or time.monotonic() >= next_frame:
                wake.clear()
                frame = app.render()
                level = app.backlight_level()
                device.backlight.set(level)
                if level > 0:
                    display.show(frame)
                else:                         # black once, then nothing while off
                    display.off()
                next_frame = time.monotonic() + app.frame_interval
    finally:
        device.backlight.restore()
        app.shutdown()
        display.close()
        keys.close()


def logged(main, app_name):
    """Run main() with logging to ~/.cache/<app>/<app>.log (launchers discard output)."""
    log_dir = os.path.expanduser("~/.cache/" + app_name)
    os.makedirs(log_dir, exist_ok=True)
    logging.basicConfig(filename=os.path.join(log_dir, app_name + ".log"), level=logging.INFO,
                        format="%(asctime)s %(message)s")
    logging.info("start argv=%s fb=%s home=%s", sys.argv[1:],
                 os.environ.get("APPLAUNCH_LINUX_FBDEV_DEVICE"), os.environ.get("HOME"))
    try:
        rc = main()
        logging.info("exit rc=%s", rc)
        return rc
    except BaseException:
        logging.error("crash:\n%s", traceback.format_exc())
        raise


def save_png(app, path, at=None):
    """Render app as the device shows it to a PNG (previews; works on a Mac)."""
    from . import anim
    from .gfx import panel_image

    if at is not None:
        anim.freeze(at)
    panel_image(app.render()).save(path)
