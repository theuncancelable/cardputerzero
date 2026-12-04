"""A1 Panel's own keys, on top of flipkit's navigation and soft keys."""

try:
    from evdev import ecodes as e
except ImportError:          # previews on a Mac
    e = None

KEYMAP = {} if e is None else {
    e.KEY_P: "pause", e.KEY_L: "light", e.KEY_A: "ams", e.KEY_M: "menu",
    e.KEY_V: "camera", e.KEY_T: "temps", e.KEY_I: "info", e.KEY_H: "home", e.KEY_O: "plate",
    e.KEY_D: "dismiss",
    e.KEY_1: "1", e.KEY_2: "2", e.KEY_3: "3", e.KEY_0: "0",
}
