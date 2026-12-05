"""The home screen (status line, icon grid, soft keys) and the settings screens."""

import threading
import time

from PIL import Image

from flipkit import icons, sound, theme
from flipkit.anim import Tween, now, since
from flipkit.gfx import (BLACK, DIM, DROP, GREEN, H, HI, MID, ORANGE, RED, SCALE, W, WHITE,
                         fit, text_width)
from flipkit.ui import AH, PRESS, App, Confirm, ListScreen, draw_spinner, marquee

from . import appicons, customicons, sysscreens, system

# ---- layout (canvas px; the canvas is the 154x81 safe area, shown 2x) --------
STATUS_H = 8
COLS, ROWS = 5, 2
PER_PAGE = COLS * ROWS
CELL_W, CELL_H = 30, 26
GRID_X = (W - COLS * CELL_W) // 2
GRID_Y = 10
KEY = 24                    # the key each icon sits on
ICON = appicons.SIZE        # 20
NAME_Y = GRID_Y + ROWS * CELL_H + 1

SLEEP_CHOICES = [(30, "30 S"), (60, "1 MIN"), (120, "2 MIN"), (300, "5 MIN"), (600, "10 MIN"), (0, "NEVER")]
# Auto power-off after this many minutes left alone (fliplaunch.autooff reads it).
AUTO_OFF_CHOICES = [(15, "15 MIN"), (30, "30 MIN"), (60, "1 HOUR"), (120, "2 HOURS"), (240, "4 HOURS"), (0, "NEVER")]
STYLE_NAMES = {"theme": "THEME", "color": "COLOUR"}

LOCK = [".###.", "#...#", "#...#", "#####", "##.##", "##.##", "#####"]
POWER = ["..#..", "#.#.#", "#.#.#", "#...#", "#...#", ".###."]
GRID = ["##.##", "##.##", ".....", "##.##", "##.##"]
def _own(rgba, th):
    """An app's own icon as (image, mask). On the inverted theme's orange it sits
    on a black tile, as most icons are drawn for a dark ground."""
    if th == "inverted":
        tile = Image.new("RGB", rgba.size, BLACK)
        tile.paste(rgba, (0, 0), rgba)
        return tile, None if rgba.width > ICON else _SOLID
    return rgba.convert("RGB"), rgba.getchannel("A")


_SOLID = Image.new("L", (ICON, ICON), 255)


_masks = {}


def _opaque(img):
    """Mask of an icon's non-black pixels (its black ground lets the key show)."""
    m = _masks.get(id(img))
    if m is None or m[0] is not img:
        if len(_masks) > 200:
            _masks.clear()
        r, g, b = img.split()
        from PIL import ImageChops
        m = (img, ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v > 8 else 0))
        _masks[id(img)] = m
    return m[1]


CONTRAST = [".###.", "#.###", "#.###", "#.###", ".###."]     # half-filled circle: the theme

MEDIA = ("volup", "voldown", "mute", "brup", "brdown")

OWN_GROUP = "MY APPS"       # the default group: the user's own apps (apps.own_execs)
GROUP_MAX = 14              # letters in a group name


def sleep_label(sec):
    return dict(SLEEP_CHOICES).get(sec, "%d S" % sec)


# ---- status line --------------------------------------------------------------

def draw_wifi(c, x, y, connected, bars):
    """Four bars rising left to right, 7 px wide; lit up to the signal level."""
    for i in range(4):
        h = 2 + i * 5 // 3 + (1 if i == 3 else 0)       # 2, 3, 5, 7
        col = ORANGE if connected and i < bars else DROP
        c.fill(x + i * 2, y + 7 - h, 1, h, col)
    if not connected:
        c.text(x + 9, y, "X", DIM)
        return 14
    return 7


def draw_battery(c, x_right, y, pct, status):
    """Battery icon with its fill, and the percentage to its left. -> width used."""
    if pct is None:
        return 0
    col = GREEN if status in ("CHARGING", "FULL") else RED if pct <= 15 else ORANGE
    bx = x_right - 9
    c.bitmap(bx, y + 1, icons.BATTERY, col)
    fill = max(1, int(round(6 * pct / 100.0)))
    c.fill(bx + 1, y + 2, fill, 4, col)
    label = ("+" if status == "CHARGING" else "") + "%d%%" % pct
    c.text(bx - 2, y, label, col, align="right")
    return 11 + text_width(label)


def draw_status(c, st, pages=0, page=0, title=None):
    c.text(1, 0, time.strftime("%H:%M"), ORANGE)
    used = draw_battery(c, W - 1, 0, *st["battery"])
    ww = 7 if st["wifi"][0] else 14
    draw_wifi(c, W - 1 - used - 4 - ww, 0, *st["wifi"])
    if title:                                           # the group's name; pages under it
        c.text(W // 2, 0, fit(title, 64), WHITE, align="center")
        c.hline(0, STATUS_H, W, DROP)
        if pages > 1:
            w = pages * 5 - 2
            for i in range(pages):
                c.fill(W // 2 - w // 2 + i * 5, STATUS_H, 3, 1, ORANGE if i == page else MID)
        return
    if pages > 1:                                       # where you are in the app list
        w = pages * 5 - 2
        x = W // 2 - w // 2
        for i in range(pages):
            c.fill(x + i * 5, 2, 3, 3, ORANGE if i == page else DROP)
    c.hline(0, STATUS_H, W, DROP)


# ---- home ---------------------------------------------------------------------

class Launcher(App):
    @property
    def TITLE(self):
        """Heading of the Fn+H help: the screen it was opened from."""
        top = self.stack[-1] if self.stack else None
        return getattr(top, "TITLE", None) or ("ARRANGE HOME" if self.arranging else "HOME SCREEN")

    HELP = (("ARROWS", "PICK AN APP"),
            ("OK", "OPEN IT"),
            ("UP / DOWN", "OTHER GROUPS"),
            ("A LETTER", "JUMP TO AN APP"),
            ("4", "SETTINGS"),
            ("5 / 7", "PREVIOUS / NEXT"),
            ("6", "OPEN"),
            ("8", "WI-FI"),
            ("- / =", "VOLUME"),
            ("HOLD ESC", "CLOSE AN APP"))
    ARRANGE_HELP = (("ARROWS", "PICK AN APP"),
                    ("OK / 6", "PICK UP / DROP"),
                    ("ARROWS", "MOVE PICKED APP"),
                    ("8 / H", "HIDE OR SHOW IT"),
                    ("UP / DOWN", "INTO NEXT GROUP"),
                    ("G", "GROUPS MENU"),
                    ("4 / ESC", "DONE"))
    KEEP_BANNER = MEDIA + ("plus", "minus")

    def __init__(self, source, icon_cache, settings, preview=False):
        super().__init__()
        self.source = source              # () -> list of apps.Entry
        self.stamp_fn = None              # () -> value that changes when the list changes
        self.icons = icon_cache
        self.settings.update({"sleep": 120, "icons": "theme", "brightness": 60})
        self.settings.update(settings)
        icons_ = self.settings["icons"]
        self.settings["icons"] = appicons.OLD_STYLES.get(icons_, icons_)
        self.preview = preview
        self.arranging = False            # Arrange mode: hidden apps shown faded, icons can move
        self.picked = False               # Arrange mode: the selected icon is lifted and moves
        self.folder = None                # the group (shelf) on screen; None: the ungrouped apps
        self.own_fn = lambda: frozenset() # () -> Exec lines of the user's own apps
        self.all_apps = source()
        self.apps = self.layout(self.all_apps)
        self.sel = 0
        self.levels = {}
        self._mq = (None, 0.0)
        self._mq_on = False
        self.hires = []
        self.request = None               # ("launch", entry) / ("stock",) / ("uninstall",) for the main loop
        self._posted = []
        self._lock = threading.Lock()
        self._stamp = None
        self._status_at = -1e9
        self.wifi = (False, 0)
        self.info = {"volume": (None, False), "ssid": None, "ip": None}
        last = settings.get("last")
        for i, a in enumerate(self.apps):
            if a.exec == last:
                self.sel = i
        self.overlay.band = lambda: (GRID_Y, NAME_Y + 8)

    # ---- data -----------------------------------------------------------------

    def post(self, fn):
        """Run fn(app) on the UI thread at the next frame (from worker threads)."""
        with self._lock:
            self._posted.append(fn)

    def refresh_info(self, wifi=True):
        """Volume, SSID and address, read in the background (subprocesses)."""
        def read():
            r = {"volume": system.volume(), "ip": system.ip_address()}
            if wifi:
                r["ssid"] = system.active_ssid()
            return r
        system.background(read, done=lambda r: self.post(lambda a: a.info.update(r)
                                                         if isinstance(r, dict) else None))

    # ---- layout: the user's order and hidden apps --------------------------------
    # Saved by Exec line (what the stock launcher keys apps on too). Apps not in
    # the saved order yet (newly installed) go after the arranged ones, A-Z.

    # Groups: settings "groups" = [[name, [exec, ...]], ...] (member order is the
    # order inside the group). The user's own apps not placed anywhere join
    # "own_group" (MY APPS) by themselves; "loose" lists own apps taken out of it.

    def groups(self):
        return [[n, list(m)] for n, m in self.settings.get("groups", [[OWN_GROUP, []]])]

    def own_group(self):
        g = self.settings.get("own_group", OWN_GROUP)
        return g if any(n == g for n, _ in self.groups()) else None

    def group_of(self, ex, groups=None):
        for name, members in groups or self.groups():
            if ex in members:
                return name
        if ex in self.own_fn() and ex not in self.settings.get("loose", []):
            return self.own_group()
        return None

    def shelves(self):
        """[(group name or None, [apps])] in screen order: each group is a shelf of
        two rows, scrolled sideways; the apps in no group come last."""
        hidden = set(self.settings.get("hidden", []))
        shown = [a for a in self.all_apps if self.arranging or a.exec not in hidden]
        groups = self.groups()
        where = {a.exec: self.group_of(a.exec, groups) for a in shown}
        out = []
        for name, members in groups + [[None, self.settings.get("order", [])]]:
            order = {ex: i for i, ex in enumerate(members)}
            inside = [a for a in shown if where[a.exec] == name]
            if inside:
                inside.sort(key=lambda a: (0, order[a.exec]) if a.exec in order
                            else (1, a.name.casefold()))
                out.append((name, inside))
        return out

    def layout(self, apps=None):
        shelves = self.shelves()
        for name, items in shelves:
            if name == self.folder:
                return items
        if shelves:
            self.folder = shelves[0][0]
            return shelves[0][1]
        return []

    def relayout(self, select=None):
        cur = select or (self.apps[self.sel].exec if self.apps else None)
        for name, items in self.shelves():
            if any(a.exec == cur for a in items):
                self.folder = name
        self.apps = self.layout()
        self.sel = 0
        for i, a in enumerate(self.apps):
            if a.exec == cur:
                self.sel = i
        self.levels = {}

    def save_layout(self):
        """The order on this shelf as now arranged (hidden apps too)."""
        if self.folder is None:
            self.set_setting("order", [a.exec for a in self.apps])
            return
        groups = self.groups()
        here = {a.exec for a in self.apps}
        for g in groups:
            if g[0] == self.folder:
                g[1] = [a.exec for a in self.apps] + [ex for ex in g[1] if ex not in here]
        self.set_setting("groups", groups)

    def go_shelf(self, d, row):
        """Up/down past the edge: the shelf above or below, same column, that row."""
        shelves = self.shelves()
        names = [n for n, _ in shelves]
        if len(names) < 2:
            return False
        col = self.sel % COLS
        self.folder = names[(names.index(self.folder) + d) % len(names)]
        self.apps = self.layout()
        self.sel = min(len(self.apps) - 1, row * COLS + col)
        self.levels = {}
        return True

    def move_to_group(self, entry, target):
        """Put an app in group `target` (made if new), or on the top level (None)."""
        ex = entry.exec
        groups = [[n, [m for m in ms if m != ex]] for n, ms in self.groups()]
        loose = [m for m in self.settings.get("loose", []) if m != ex]
        if target is None:
            if ex in self.own_fn():
                loose.append(ex)
        else:
            if not any(n == target for n, _ in groups):
                groups.append([target, []])
            for g in groups:
                if g[0] == target:
                    g[1].append(ex)
        own = self.settings.get("own_group", OWN_GROUP)
        groups = [g for g in groups if g[1] or g[0] == own]
        self.set_setting("groups", groups)
        self.set_setting("loose", loose)
        self.relayout(select=ex)
        self.toast(("IN " + target if target else "OUT OF THE GROUP") + ": " + entry.name.upper(),
                   GREEN, icons.CHECK)

    def rename_group(self, old, new):
        new = new.strip().upper()[:GROUP_MAX]
        if not new or new == old:
            return
        if any(n == new for n, _ in self.groups()):
            self.toast("THERE'S ALREADY A " + new, RED, icons.WARN)
            return
        self.set_setting("groups", [[new if n == old else n, m] for n, m in self.groups()])
        if self.settings.get("own_group", OWN_GROUP) == old:
            self.set_setting("own_group", new)
        if self.folder == old:
            self.folder = new
        self.relayout()

    def ungroup(self, name):
        """Delete a group; its apps go back to the top level."""
        members = [a.exec for a in self.all_apps if self.group_of(a.exec) == name]
        self.set_setting("groups", [[n, m] for n, m in self.groups() if n != name])
        own = set(self.own_fn())
        self.set_setting("loose", list(self.settings.get("loose", []))
                         + [ex for ex in members if ex in own])
        if self.settings.get("own_group", OWN_GROUP) == name:
            self.set_setting("own_group", "")
        self.relayout()
        self.toast("UNGROUPED: " + name, GREEN, icons.CHECK)

    def is_hidden(self, entry):
        return entry.exec in self.settings.get("hidden", [])

    def toggle_hidden(self, entry):
        hidden = [ex for ex in self.settings.get("hidden", []) if ex != entry.exec]
        if not self.is_hidden(entry):
            hidden.append(entry.exec)
        self.set_setting("hidden", hidden)

    def start_arranging(self):
        self.pop_all()
        self.arranging, self.picked = True, False
        self.relayout()
        self.toast("ARRANGE: FN+H FOR HELP")

    def stop_arranging(self):
        self.arranging = self.picked = False
        self.relayout()
        n = len(self.settings.get("hidden", []))
        self.toast("SAVED" + (": %d HIDDEN" % n if n else ""), GREEN, icons.CHECK)

    def reset_layout(self):
        self.set_setting("order", [])
        self.set_setting("hidden", [])
        self.set_setting("groups", [[OWN_GROUP, []]])
        self.set_setting("loose", [])
        self.set_setting("own_group", OWN_GROUP)
        self.folder = None
        self.relayout()
        self.toast("LAYOUT RESET", GREEN, icons.CHECK)

    def rescan(self, force=False):
        stamp = self.stamp_fn() if self.stamp_fn else None
        if not force and stamp == self._stamp:
            return
        self._stamp = stamp
        self.all_apps = self.source()
        self.relayout()

    def state(self):
        if now() - self._status_at > 5 and not self.preview:
            self._status_at = now()
            self.wifi = system.wifi_link()
        return {"battery": self.device.battery.read(), "wifi": self.wifi}

    def update(self, st):
        with self._lock:
            posted, self._posted = self._posted, []
        for fn in posted:
            fn(self)
        if not self.preview and int(now()) % 2 == 0:
            self.rescan()

    # ---- drawing ----------------------------------------------------------------

    def _level(self, i):
        t = self.levels.get(i)
        if t is None:
            t = self.levels[i] = Tween(1.0 if i == self.sel else 0.0, PRESS)
        t.set(1.0 if i == self.sel else 0.0)
        return t.get()

    def draw_home(self, c, st):
        n = len(self.apps)
        pages = (n + PER_PAGE - 1) // PER_PAGE
        page = self.sel // PER_PAGE if n else 0
        draw_status(c, st, pages, page, self.shelf_title())
        self.hires = []
        self._mq_on = False
        self.sel = max(0, min(self.sel, n - 1))
        if not n:
            c.text(W // 2, 30, "NO APPS", ORANGE, scale=2, align="center")
            c.text(W // 2, 50, "ALL HIDDEN: SETTINGS > ARRANGE" if self.all_apps
                   else "INSTALL SOME FROM THE STORE", MID, align="center")
            return
        style = self.settings.get("icons", "theme")
        for slot in range(PER_PAGE):
            i = page * PER_PAGE + slot
            if i >= n:
                break
            x = GRID_X + (slot % COLS) * CELL_W + (CELL_W - KEY - 2) // 2
            y = GRID_Y + (slot // COLS) * CELL_H
            p = self._level(i)
            o = c.key_anim(x, y, KEY, KEY, p, d=2)
            ix, iy = x + (KEY - ICON) // 2 + o, y + (KEY - ICON) // 2 + o
            entry = self.apps[i]
            hidden = self.arranging and self.is_hidden(entry)
            img, mask = self.icon_for(entry, style, lit=p >= 0.5)
            if img is not None:
                c.img.paste(img, (ix, iy), mask)
                if mask is not None and not hidden:
                    c.keep_colors(ix, iy, mask)              # already in this theme's colours
                if mask is not None and customicons.ART.get(entry.exec) is None:
                    hi = self.photo_icon(entry)            # someone else's icon: crisp, full res
                    if hi is not None:
                        self.hires.append((hi[0], (ix * SCALE, iy * SCALE), hi[1]))
            else:
                c.fill(ix, iy, ICON, ICON, BLACK)
                c.text(ix + ICON // 2, iy + 3, entry.name[:1], ORANGE, scale=2, align="center")
            if hidden:
                c.dither(ix, iy, ICON, ICON, BLACK)          # faded: hidden on the home screen
                self.hires = [h for h in self.hires if h[1] != (ix * SCALE, iy * SCALE)]
            if self.arranging and self.picked and i == self.sel:
                # Lifted: a lit frame around the key.
                c.box(x - 2, y - 1, KEY + 5, KEY + 3, HI)
                c.box(x - 1, y, KEY + 3, KEY + 1, ORANGE)
        entry = self.apps[self.sel]
        name = entry.name.upper()
        if self.arranging:
            name = ("MOVING " if self.picked else "HIDDEN " if self.is_hidden(entry)
                    else "") + name
        if text_width(name) > W - 4:
            if self._mq[0] != self.sel:
                self._mq = (self.sel, now())
            marquee(c, 2, NAME_Y, W - 4, name, WHITE, since(self._mq[1]))
            self._mq_on = True
        else:
            c.text(W // 2, NAME_Y, name, WHITE, align="center")

    def icon_for(self, entry, style, lit=False):
        """(image, mask) for an app's key, 20x20. The mask's pixels are final:
        the theme doesn't recolour them.

        The user's own apps: their hand-drawn glyph, in the theme's colours
        ("theme") or the app's own colour ("color"). Every other app: its real
        icon, untouched (and drawn again at full resolution, see photo_icon)."""
        art = customicons.get(entry.exec, style, theme.name(), lit)
        if art is not None:
            return art
        own = self.icons.get(entry.icon, "small")
        if own is not None:
            return _own(own, theme.name())
        return None, None

    def photo_icon(self, entry):
        """Another app's real icon at the panel's full resolution, over the pixel art."""
        own = self.icons.get(entry.icon, "full")
        return _own(own, theme.name()) if own is not None else None

    def shelf_title(self):
        """The group's name over its shelf (nothing while there's only one shelf)."""
        if len(self.shelves()) < 2:
            return None
        return self.folder or "OTHER APPS"

    def home_softkeys(self, st):
        if self.arranging:
            entry = self.apps[self.sel] if self.apps else None
            if entry:
                last = ("SHOW" if self.is_hidden(entry) else "HIDE", None, lambda a: a.arrange_hide())
            else:
                last = None
            return [("DONE", None, lambda a: a.stop_arranging()),
                    ("", icons.ARROW_LEFT, "left"),
                    ("DROP" if self.picked else "MOVE", None, "ok"),
                    ("", icons.ARROW_RIGHT, "right"),
                    last]
        return [("", icons.GEAR, lambda a: a.push(SettingsMenu())),
                ("", icons.ARROW_LEFT, "left"),
                ("OPEN", None, "ok"),
                ("", icons.ARROW_RIGHT, "right"),
                ("", icons.GLOBE, lambda a: a.push(WifiScreen()))]

    def busy(self):
        return any(t.busy for t in self.levels.values())

    def ambient(self, st, screen):
        return screen is None and self._mq_on

    def hires_layer(self):
        """Hi-res icons, only while the home screen is still and nothing covers it."""
        if self.stack or self.trans or self.overlay.visible:
            return None
        return self.hires

    # ---- keys -------------------------------------------------------------------

    def key(self, k):
        if k in MEDIA:
            self.media(k)
            return
        super().key(k)

    def media(self, k):
        if k in ("brup", "brdown"):
            self.set_brightness(self.settings["brightness"] + (10 if k == "brup" else -10))
            return
        def change():
            vol, muted = system.volume()
            if k == "mute":
                return system.toggle_mute()
            if vol is None:
                return vol, muted
            return system.set_volume(vol + (5 if k in ("volup", "plus") else -5))
        system.background(change, done=lambda r: self.post(lambda a: a.show_volume(r)))

    def show_volume(self, r):
        if not isinstance(r, tuple) or r[0] is None:
            self.toast("NO SOUND DEVICE", RED, icons.WARN)
            return
        self.info["volume"] = r
        self.toast("MUTED" if r[1] else "VOLUME %d%%" % r[0], ORANGE, icons.SOUND)

    def set_brightness(self, pct):
        pct = max(5, min(100, pct))
        self.set_setting("brightness", pct)
        self.device.backlight.set_percent(pct)
        self.toast("BRIGHTNESS %d%%" % pct, ORANGE, icons.BULB)

    def arrange_hide(self):
        entry = self.apps[self.sel]
        self.toggle_hidden(entry)
        self.toast(("HIDDEN: " if self.is_hidden(entry) else "SHOWN: ") + entry.name)

    def arrange_key(self, k):
        n = len(self.apps)
        step = {"left": -1, "right": 1, "up": -COLS, "down": COLS}.get(k)
        if k == "back":
            if self.picked:
                self.picked = False
            else:
                self.stop_arranging()
        elif k == "ok":
            self.picked = not self.picked
            if not self.picked:
                self.save_layout()
        elif k in ("up", "down") and self.picked and self.at_edge(k):
            self.carry(1 if k == "down" else -1)
        elif step and self.picked:
            new = max(0, min(n - 1, self.sel + step))
            if new != self.sel:
                self.apps.insert(new, self.apps.pop(self.sel))
                self.sel = new
                self.levels = {}
                self.save_layout()
        elif k in ("up", "down"):
            self.vmove(1 if k == "down" else -1)
        elif step:
            self.sel = (self.sel + step) % n
        elif k == "other" and k.term in ("h", "H"):
            self.arrange_hide()
        elif k == "other" and k.term in ("g", "G"):
            self.picked = False
            self.push(GroupMenu(self.apps[self.sel]))

    def home_key(self, k):
        n = len(self.apps)
        if self.arranging and n:
            self.arrange_key(k)
            return
        if self.arranging and k == "back":
            self.stop_arranging()
            return
        if k in ("plus", "minus"):
            self.media("volup" if k == "plus" else "voldown")
        elif not n:
            pass
        elif k == "left":
            self.sel = (self.sel - 1) % n
        elif k == "right":
            self.sel = (self.sel + 1) % n
        elif k in ("up", "down"):
            self.vmove(1 if k == "down" else -1)
        elif k == "ok":
            self.open(self.apps[self.sel])
        elif k == "back":
            pass                                      # ESC never closes the home screen
        elif k == "other" and k.term and len(k.term) == 1 and k.term.isalnum():
            self.jump(k.term)
        else:
            self.overlay.show("FN+H FOR HELP", 2)

    def at_edge(self, k):
        """Is up/down from here off this shelf's two rows?"""
        row = (self.sel % PER_PAGE) // COLS
        start = self.sel - self.sel % PER_PAGE
        return row == 0 if k == "up" else (row == 1 or start + COLS >= len(self.apps))

    def vmove(self, d):
        """Down from the bottom row (up from the top) goes to the next (previous)
        group's shelf; with one shelf it wraps as before."""
        n = len(self.apps)
        k = "down" if d > 0 else "up"
        if not self.at_edge(k):
            self.sel = min(n - 1, self.sel + d * COLS)
        elif not self.go_shelf(d, 0 if d > 0 else 1):
            self.sel = (self.sel + d * COLS) % n

    def carry(self, d):
        """Arrange: a picked app pushed past its shelf's edge joins the next group."""
        names = [nm for nm, _ in self.shelves()]
        i = names.index(self.folder) + d
        if not 0 <= i < len(names):
            if d > 0 and self.folder is not None and None not in names:
                self.move_to_group(self.apps[self.sel], None)    # out to a new OTHER APPS
            return
        self.move_to_group(self.apps[self.sel], names[i])

    def help_rows(self, screen=None):
        """Fn+H: this screen's keys. Unlike an app, ESC never leaves the home screen."""
        if screen is None:
            rows = list(self.ARRANGE_HELP if self.arranging else self.HELP)
        else:
            rows = list(getattr(screen, "HELP", ())) + [("ESC", "BACK")]
        return rows + [("FN+H", "THIS HELP")]

    def jump(self, ch):
        """Next app whose name starts with ch, after the selected one, on any shelf."""
        flat = [a for _, items in self.shelves() for a in items]
        cur = self.apps[self.sel].exec if self.apps else None
        at = next((i for i, a in enumerate(flat) if a.exec == cur), -1)
        for step in range(1, len(flat) + 1):
            a = flat[(at + step) % len(flat)]
            if a.name[:1].lower() == ch.lower():
                self.relayout(select=a.exec)
                return

    def ask(self, what):
        """Something only the main loop can do: "stock", "uninstall", "reboot", "poweroff"."""
        self.request = (what,)

    def open(self, entry):
        if entry.terminal:
            self.toast("TERMINAL APP: USE THE STOCK LAUNCHER", ORANGE, icons.INFO)
            return
        self.toast("OPENING: " + entry.name)
        self.request = ("launch", entry)


# ---- groups ---------------------------------------------------------------------

class GroupMenu(ListScreen):
    """G in Arrange mode: which group the app is in, a new group, and renaming
    or ungrouping the group it's in."""

    HELP = (("UP / DOWN", "PICK"),
            ("OK", "CHOOSE"))

    def __init__(self, entry):
        super().__init__()
        self.entry = entry
        self.TITLE = entry.name.upper()

    def items(self, app, st):
        e = self.entry
        here = app.group_of(e.exec)
        rows = []
        for name, _ in app.groups():
            rows.append((GRID, name, "HERE" if name == here else "",
                         lambda a, n=name: (a.pop(), a.move_to_group(e, n))))
        rows.append((icons.ARROW_UP, "NEW GROUP", "", lambda a: a.push(sysscreens.TextEntry(
            "NEW GROUP", "NAME THE GROUP FOR", e.name, lambda b, t: self.new_group(b, t)))))
        rows.append((icons.HOME, "NO GROUP", "HERE" if here is None else "",
                     lambda a: (a.pop(), a.move_to_group(e, None))))
        if here is not None:
            n = sum(1 for x in app.all_apps if app.group_of(x.exec) == here)
            rows.append((icons.SLIDERS, "RENAME " + here, "", lambda a: a.push(sysscreens.TextEntry(
                "RENAME GROUP", "NEW NAME FOR", here,
                lambda b, t: (b.pop(), b.rename_group(here, t)), text=here))))
            rows.append((icons.WARN, "UNGROUP " + here, "%d APPS" % n, lambda a: a.push(
                sysscreens.Ask("UNGROUP " + fit(here, 70) + "?", "ITS APPS JOIN THE REST",
                               lambda b: (b.pop(), b.ungroup(here))))))
        return rows

    def new_group(self, app, text):
        name = text.strip().upper()[:GROUP_MAX]
        app.pop()
        if any(n == name for n, _ in app.groups()):
            app.toast("THERE'S ALREADY A " + name, RED, icons.WARN)
            return
        app.move_to_group(self.entry, name)


# ---- settings -------------------------------------------------------------------

class SettingsMenu(ListScreen):
    TITLE = "SETTINGS"
    HELP = (("UP / DOWN", "PICK A SETTING"),
            ("OK", "CHANGE / OPEN"),
            ("< / >", "LESS / MORE"),
            ("8 (+)", "MORE, ON A VALUE"))

    def __init__(self):
        super().__init__()
        self.adjust = {}

    def on_enter(self, app):
        app.refresh_info()

    def items(self, app, st):
        s = app.settings
        vol, muted = app.info["volume"]
        pct = app.device.battery.read()[0] if app.device and app.device.battery else None
        rows = [
            (icons.GLOBE, "WI-FI", app.info["ssid"] or ("OFF" if not app.wifi[0] else ""),
             lambda a: a.push(WifiScreen()), None),
            (icons.BULB, "BRIGHTNESS", "%d%%" % s["brightness"],
             lambda a: a.set_brightness(s["brightness"] + 20 if s["brightness"] < 100 else 20),
             lambda a, d: a.set_brightness(s["brightness"] + 10 * d)),
            (icons.SOUND, "VOLUME", "MUTED" if muted else ("%d%%" % vol if vol is not None else "--"),
             lambda a: a.media("mute"),
             lambda a, d: a.media("volup" if d > 0 else "voldown")),
            (icons.BELL, "UI SOUNDS", "%d%%" % sound.volume() if sound.volume() else "OFF",
             lambda a: self.cycle_ui_sound(20), lambda a, d: self.cycle_ui_sound(10 * d)),
            (icons.MOON, "SCREEN SLEEP", sleep_label(s["sleep"]), lambda a: self.cycle_sleep(a, 1),
             lambda a, d: self.cycle_sleep(a, d)),
            (POWER, "AUTO OFF", dict(AUTO_OFF_CHOICES).get(s.get("auto_off", 60), "%d MIN" % s.get("auto_off", 60)),
             lambda a: self.cycle_auto_off(a, 1), lambda a, d: self.cycle_auto_off(a, d)),
            (GRID, "ICONS", STYLE_NAMES.get(s["icons"], "?"), lambda a: self.cycle_icons(a, 1),
             lambda a, d: self.cycle_icons(a, d)),
            (CONTRAST, "THEME", theme.LABELS.get(theme.name(), "?"), lambda a: self.cycle_theme(1),
             lambda a, d: self.cycle_theme(d)),
            (icons.SLIDERS, "ARRANGE HOME",
             "%d HIDDEN" % len(s.get("hidden", [])) if s.get("hidden") else "",
             lambda a: a.start_arranging(), None),
            (icons.ARROW_UP, "RESET LAYOUT", "", lambda a: a.push(Confirm(
                "RESET THE LAYOUT?", "A-Z, MY APPS GROUP", lambda b: b.reset_layout())), None),
            (icons.SOUND, "BLUETOOTH", "", lambda a: a.push(sysscreens.BluetoothScreen()), None),
            (icons.CLOCK, "CLOCK", time.strftime("%H:%M"), lambda a: a.push(sysscreens.ClockScreen()), None),
            (icons.BATTERY, "BATTERY", "%d%%" % pct if pct is not None else "",
             lambda a: a.push(sysscreens.battery_screen(a)), None),
            (icons.ARROW_DOWN, "SYSTEM UPDATE", "", lambda a: a.push(sysscreens.UpdateScreen()), None),
            (icons.SLIDERS, "ADB DEBUG", "", lambda a: a.push(sysscreens.AdbScreen()), None),
            (icons.INFO, "SYSTEM INFO", app.info["ip"] or "", lambda a: a.push(sysscreens.sysinfo_screen()), None),
            (icons.INFO, "ABOUT", "FLIPLAUNCH", lambda a: a.toast(
                "FLIPLAUNCH: %d APPS  IP %s" % (len(a.apps), a.info["ip"] or "NONE")), None),
            (icons.HOME, "STOCK LAUNCHER", "", lambda a: a.push(Confirm(
                "OPEN STOCK LAUNCHER?", "UNTIL NEXT RESTART", lambda b: b.ask("stock"))), None),
            (icons.WARN, "UNINSTALL", "", lambda a: a.push(Confirm(
                "BACK TO STOCK FOR GOOD?", "REMOVES THIS LAUNCHER", lambda b: b.ask("uninstall"))), None),
            (POWER, "RESTART", "", lambda a: a.push(Confirm(
                "RESTART THE DEVICE?", "APPS WILL CLOSE", lambda b: b.ask("reboot"))), None),
            (POWER, "POWER OFF", "", lambda a: a.push(Confirm(
                "POWER OFF?", "PRESS POWER TO START", lambda b: b.ask("poweroff"))), None),
        ]
        self.adjust = {i: r[4] for i, r in enumerate(rows) if r[4]}
        return [r[:4] for r in rows]

    def softkeys(self, app, st):
        keys = super().softkeys(app, st)
        if self.sel in self.adjust:
            keys[4] = ("+", None, lambda a: self.adjust[self.sel](a, 1))
        return keys

    def key(self, app, k):
        if k in ("left", "right", "plus", "minus") and self.sel in self.adjust:
            self.adjust[self.sel](app, 1 if k in ("right", "plus") else -1)
        else:
            super().key(app, k)

    def cycle_sleep(self, app, d):
        vals = [v for v, _ in SLEEP_CHOICES]
        cur = app.settings["sleep"]
        i = vals.index(cur) if cur in vals else 2
        app.set_setting("sleep", vals[(i + d) % len(vals)])

    def cycle_auto_off(self, app, d):
        vals = [v for v, _ in AUTO_OFF_CHOICES]
        cur = app.settings.get("auto_off", 60)
        i = vals.index(cur) if cur in vals else 2
        app.set_setting("auto_off", vals[(i + d) % len(vals)])

    def cycle_ui_sound(self, d):
        """UI sound volume, separate from the system volume; every app follows.
        OK steps 0-20-...-100 and round; < > step by 10."""
        v = sound.volume()
        if d == 20:
            v = 0 if v >= 100 else (v // 20 + 1) * 20
        else:
            v = max(0, min(100, v + d))
        sound.set_volume(v)
        sound.play("ok", v)                            # hear the new level

    def cycle_theme(self, d):
        """Every app follows within a second (flipkit.theme)."""
        names = theme.CHOICES
        cur = theme.name()
        i = names.index(cur) if cur in names else 0
        theme.set_theme(names[(i + d) % len(names)])

    def cycle_icons(self, app, d):
        styles = appicons.STYLES
        cur = app.settings["icons"]
        i = styles.index(cur) if cur in styles else 0
        app.set_setting("icons", styles[(i + d) % len(styles)])


class WifiScreen(ListScreen):
    """Networks in range; OK joins one (known ones need no password)."""

    TITLE = "WI-FI"
    HELP = (("UP / DOWN", "PICK A NETWORK"),
            ("OK", "JOIN IT"),
            ("OK", "ON TOP ROW: RADIO"),
            ("8", "SCAN AGAIN"))

    def __init__(self):
        super().__init__()
        self.nets = []
        self.known = {}
        self.radio = True
        self.scanning = False
        self.joining = None

    def on_enter(self, app):
        self.scan(app, rescan=False)

    def scan(self, app, rescan=True):
        if self.scanning:
            return
        self.scanning = True

        def go():
            radio = system.wifi_radio()
            nets = system.wifi_scan(rescan=rescan) if radio else []
            return radio, nets, system.known_wifi()

        def done(r):
            def apply(a):
                self.scanning = False
                if isinstance(r, tuple):
                    self.radio = r[0] is not False
                    self.nets, self.known = r[1], r[2]
                    if not rescan and self.radio:
                        self.scan(a, rescan=True)        # quick list first, then a fresh scan
            app.post(apply)
        system.background(go, done=done)

    def busy(self):
        return super().busy() or self.scanning or bool(self.joining)

    def items(self, app, st):
        rows = [(icons.GLOBE, "WI-FI", "ON" if self.radio else "OFF", self.toggle_radio)]
        if self.joining:
            rows.append((None, "JOINING " + self.joining, "...", None))
        for ssid, sig, sec, inuse in self.nets:
            icon = icons.CHECK if inuse else LOCK if sec and ssid not in self.known else None
            value = ("ENT " if sec == "eap" else "") + "%d%%" % sig
            rows.append((icon, ssid, value, lambda a, n=(ssid, sec, inuse): self.join(a, *n)))
        if self.radio and not self.nets:
            rows.append((None, "SEARCHING..." if self.scanning else "NO NETWORKS", "", None))
        return rows

    def draw(self, app, c, st):
        super().draw(app, c, st)
        if self.scanning:
            draw_spinner(c, W - 12, AH() - 10, r=4)

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("OK", None, "ok"),
                ("", icons.ARROW_DOWN, "down"), ("SCAN", None, lambda a: self.scan(a))]

    def toggle_radio(self, app):
        if self.radio:
            app.push(Confirm("TURN WI-FI OFF?", "SSH AND ZERODESK STOP",
                             lambda a: system.background(system.set_wifi_radio, False)))
        else:
            system.background(system.set_wifi_radio, True,
                              done=lambda r: app.post(lambda a: self.scan(a)))
            self.radio = True
            app.toast("WI-FI ON")

    def join(self, app, ssid, secured, inuse):
        if inuse:
            app.toast("CONNECTED: " + ssid, GREEN, icons.CHECK)
        elif ssid in self.known or not secured:
            self.connect(app, ssid, None, self.known.get(ssid))
        elif secured == "eap":
            app.push(EnterpriseScreen(ssid, self))
        else:
            app.push(PasswordScreen(ssid, lambda a, pw: self.connect(a, ssid, pw, None)))

    def connect(self, app, ssid, password, profile, enterprise=None):
        self.joining = ssid

        def done(r):
            def show(a):
                self.joining = None
                ok = isinstance(r, tuple) and r[0] == 0
                if ok:
                    a.alert("JOINED: " + ssid, GREEN, icons.CHECK)
                    a.refresh_info()
                else:
                    msg = r[1].splitlines()[-1] if isinstance(r, tuple) and r[1] else "FAILED"
                    a.alert("COULDN'T JOIN: " + msg[:60], RED, icons.WARN)
                self.scan(a, rescan=False)
            app.post(show)
        if enterprise:
            system.background(lambda: system.wifi_connect_enterprise(ssid, **enterprise), done=done)
        else:
            system.background(system.wifi_connect, ssid, password, profile, done=done)


EAP_METHODS = ("peap", "ttls")
PHASE2 = ("mschapv2", "pap", "gtc")


class EnterpriseScreen(ListScreen):
    """Joining a work / uni network (802.1X): username, password, how to sign in."""

    TITLE = "WORK WI-FI"
    HELP = (("UP / DOWN", "PICK A FIELD"),
            ("OK", "TYPE / CHANGE IT"),
            ("< / >", "CHANGE A CHOICE"),
            ("8", "JOIN"))

    def __init__(self, ssid, wifi):
        super().__init__()
        self.ssid, self.wifi = ssid, wifi
        self.identity, self.password = "", ""
        self.eap, self.phase2, self.check_cert = "peap", "mschapv2", False

    def cycle(self, field, options, d):
        cur = getattr(self, field)
        setattr(self, field, options[(options.index(cur) + d) % len(options)])

    def items(self, app, st):
        def edit(field, label, secret, min_len):
            def go(a):
                a.push(PasswordScreen(self.ssid, lambda b, t: setattr(self, field, t),
                                      label=label, min_len=min_len, hidden=secret,
                                      text=getattr(self, field), action="OK"))
            return go
        self.choices = {2: ("eap", EAP_METHODS), 3: ("phase2", PHASE2)}
        return [
            (None, "USERNAME", fit(self.identity, 60) if self.identity else "--",
             edit("identity", "USERNAME FOR", False, 1)),
            (LOCK, "PASSWORD", "*" * min(8, len(self.password)) if self.password else "--",
             edit("password", "PASSWORD FOR", True, 1)),
            (None, "METHOD", self.eap.upper(), lambda a: self.cycle("eap", EAP_METHODS, 1)),
            (None, "INNER", self.phase2.upper(), lambda a: self.cycle("phase2", PHASE2, 1)),
            (None, "CHECK CERT", "ON" if self.check_cert else "OFF",
             lambda a: setattr(self, "check_cert", not self.check_cert)),
            (icons.CHECK, "JOIN " + self.ssid, "", self.join),
        ]

    def key(self, app, k):
        ch = getattr(self, "choices", {}).get(self.sel)
        if k in ("left", "right") and ch:
            self.cycle(ch[0], ch[1], 1 if k == "right" else -1)
        elif k in ("left", "right") and self.sel == 4:
            self.check_cert = not self.check_cert
        else:
            super().key(app, k)

    def softkeys(self, app, st):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("OK", None, "ok"),
                ("", icons.ARROW_DOWN, "down"), ("JOIN", None, self.join)]

    def join(self, app):
        if not self.identity or not self.password:
            app.toast("USERNAME AND PASSWORD FIRST")
            return
        app.pop()
        self.wifi.connect(app, self.ssid, None, None, enterprise=dict(
            identity=self.identity, password=self.password, eap=self.eap,
            phase2=self.phase2, check_cert=self.check_cert))


class PasswordScreen:
    """Typing a Wi-Fi password: every key types (the number keys too)."""

    modal = False
    raw_keys = True
    TITLE = "WI-FI PASSWORD"
    HELP = (("TYPE", "THE PASSWORD"),
            ("ENTER", "DONE"),
            ("DEL", "DELETE A LETTER"),
            ("TAB", "HIDE / SHOW IT"))

    def __init__(self, ssid, on_done, label="PASSWORD FOR", min_len=8, hidden=False,
                 text="", action="JOIN"):
        self.ssid, self.on_done, self.text = ssid, on_done, text
        self.label, self.min_len, self.hidden, self.action = label, min_len, hidden, action

    def busy(self):
        return False

    def bar_text(self, app, st):
        return "FN+H FOR HELP"

    def key(self, app, k):
        t = getattr(k, "term", None)
        if t == "\x1b":
            app.pop()
        elif t == "\x7f":
            self.text = self.text[:-1]
        elif t == "\r":
            if len(self.text) >= self.min_len:
                app.pop()
                self.on_done(app, self.text)
            else:
                app.toast("AT LEAST %d CHARACTERS" % self.min_len)
        elif t == "\t":
            self.hidden = not self.hidden
        elif t and len(t) == 1 and t.isprintable() and len(self.text) < 63:
            self.text += t

    def draw(self, app, c, st):
        c.text(W // 2, 6, self.label, MID, align="center")
        c.text(W // 2, 16, fit(self.ssid, W - 8), WHITE, align="center")
        c.sunken(4, 30, W - 8, 15)
        shown = ("*" * len(self.text)) if self.hidden else self.text
        # Monospaced enough: show the end of the text that fits, plus a cursor.
        s = shown
        while s and text_width(s.upper()) > W - 20:
            s = s[1:]
        # The pixel font is uppercase only; lower-case letters get a dot underneath.
        x = 8
        for ch in s:
            c.text(x, 34, ch.upper(), ORANGE)
            cw = text_width(ch.upper())
            if ch.islower():
                c.hline(x, 42, cw, DIM)
            x += cw + 1
        c.fill(x, 34, 4, 7, HI)
        c.text(W // 2, 52, "%d CHARACTERS" % len(self.text), DIM, align="center")
        c.text(W // 2, 61, "LOWERCASE IS UNDERLINED", DROP, align="center")
