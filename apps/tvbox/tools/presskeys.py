"""Type keys into the Cardputer through a virtual keyboard (like ZeroDesk does).

  sudo python3 presskeys.py ESC DOWN DOWN ENTER     key names without KEY_
  sudo python3 presskeys.py --text "lofi girl"
"""
import sys
import time
from evdev import UInput, ecodes as e

keys = []
args = sys.argv[1:]
if args and args[0] == "--text":
    for ch in args[1]:
        keys.append("SPACE" if ch == " " else ch.upper())
else:
    keys = args
ui = UInput({e.EV_KEY: [getattr(e, "KEY_" + k) for k in set(keys)]}, name="tvbox-test-keys")
time.sleep(0.6)                     # let readers notice the new device
for k in keys:
    code = getattr(e, "KEY_" + k)
    ui.write(e.EV_KEY, code, 1); ui.syn(); time.sleep(0.05)
    ui.write(e.EV_KEY, code, 0); ui.syn(); time.sleep(0.25)
time.sleep(0.3)
ui.close()
