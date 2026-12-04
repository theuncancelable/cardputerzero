"""Screens for the Cardputer's LCD, drawn on the W x H safe-area canvas (2x on the device).

Same look as A1 Panel: orange on black pixel art, raised keys that sink in
when selected, a soft-key bar over the five number keys 4-8, and messages
that drop down over the top line for a moment. No permanent header.

Video lists show one title per row (five rows) and the selected video's
details in a strip just above the soft keys; a title too long for its row
scrolls sideways after a moment. Everything else on the screen stays still,
so the panel only gets the few rows that changed (see gfx.FramebufferDisplay).
"""

import math

from . import anim, icons
from .anim import Tween, ease_out, now, since
from .gfx import (BLACK, DIM, DROP, GREEN, H, HI, KEY, ORANGE, RED, SH, W, WHITE, fit, lerp, text_width)
from .yt import Video, fmt_age, fmt_count, fmt_time

MID = (210, 96, 16)
BAR_H = 10            # soft-key bar: 9px keys + 1px shadow
SLOT = 28             # distance between the physical keys 4-8, in canvas px
SOFT_W = 26
AH = H - BAR_H        # height above the bar

PRESS = 0.09          # key sinking / springing back
FLASH = 0.15          # key lighting up when activated
TRAY = 0.12           # message tray sliding


def wrap(s, max_w, max_lines=2):
    """Split s into at most max_lines lines that fit max_w px; '~' marks a cut."""
    words = str(s).upper().split()
    lines, cur, used = [], "", 0
    for i, w in enumerate(words):
        t = (cur + " " + w).strip()
        if text_width(t) <= max_w:
            cur, used = t, i + 1
            continue
        if cur:
            lines.append(cur)
            if len(lines) == max_lines:
                break
        cur, used = w, i + 1
    else:
        if cur:
            lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
    if used < len(words) or (lines and len(" ".join(lines)) < len(" ".join(words))):
        lines[-1] = fit(lines[-1] + " " + " ".join(words[used:]), max_w)
    return [fit(x, max_w) for x in lines]


# ---- shared pieces -------------------------------------------------------------

class Overlay:
    """A one-line tray that slides down over the top line for a moment, then back up."""

    HEIGHT = 9

    def __init__(self):
        self.text, self.color, self.icon = "", ORANGE, None
        self.until = 0.0
        self.t_in = -1e9

    def show(self, text, seconds=2.5, color=ORANGE, icon=None):
        if not self.visible:
            self.t_in = now()
        self.text, self.color, self.icon = text, color, icon
        self.until = now() + seconds

    @property
    def visible(self):
        return now() < self.until + TRAY

    @property
    def moving(self):
        t = now()
        return t - self.t_in < TRAY or self.until <= t < self.until + TRAY

    def draw(self, c):
        h = self.HEIGHT + 1
        shown = ease_out(since(self.t_in) / TRAY)
        if now() > self.until:
            shown *= 1 - ease_out((now() - self.until) / TRAY)
        dy = -int(round(h * (1 - shown)))
        c.fill(0, dy, W, self.HEIGHT, KEY)
        c.hline(0, dy + self.HEIGHT - 1, W, self.color)
        c.hline(0, dy + self.HEIGHT, W, DROP)
        c.label(3, dy + 1, self.icon, fit(self.text, W - 6 - (10 if self.icon else 0)), self.color)
        return max(0, dy + h)


def draw_softkeys(c, items, hit):
    """The thin bar of five raised mini-keys, each above its physical key (4-8)."""
    y = H - BAR_H
    c.fill(0, y, W, BAR_H, BLACK)
    for i, item in enumerate(items[:5]):
        if not item:
            continue
        label, icon, _ = item
        cx = W // 2 + (i - 2) * SLOT
        x = cx - SOFT_W // 2
        down = hit[0] == i and since(hit[1]) < FLASH
        o = c.key(x, y, SOFT_W, BAR_H - 1, down, d=1)
        fg = BLACK if down else ORANGE
        if icon and label:
            c.label(cx + o, y + 1 + o, icon, label, fg, gap=2, align="center")
        elif icon:
            c.bitmap(cx - len(icon[0]) // 2 + o, y + (BAR_H - 1 - len(icon)) // 2 + o, icon, fg)
        else:
            c.text(cx + o, y + 1 + o, fit(label, SOFT_W - 2), fg, align="center")


def draw_hint(c, text):
    """Instead of soft keys (screens where 4-8 type digits): one dim line of hints."""
    y = H - BAR_H
    c.fill(0, y, W, BAR_H, BLACK)
    c.dots(0, y, W, DROP)
    c.text(W // 2, y + 2, fit(text, W), DIM, align="center")


def draw_spinner(c, cx, cy, r=6):
    """Eight dots around a circle, the bright one going round with a fading tail."""
    head = int(now() * 10) % 8
    for i in range(8):
        a = i * math.pi / 4 - math.pi / 2
        x, y = cx + int(round(r * math.cos(a))), cy + int(round(r * math.sin(a)))
        age = (head - i) % 8
        color = lerp(ORANGE, DIM, min(1.0, age / 4)) if age < 5 else DROP
        c.fill(x - 1, y - 1, 2, 2, color)


def draw_message(c, title, lines=(), kind="info", top=None, height=AH):
    """A centred message: spinner (kind 'busy'), warning (kind 'error') or plain."""
    lines = list(lines)
    block = 14 + 6 + 7 + (8 + len(lines) * 10 - 3 if lines else 0)
    top = (height - block) // 2 if top is None else top
    if kind == "busy":
        draw_spinner(c, W // 2, top + 7)
        color = ORANGE
    elif kind == "error":
        c.bitmap(W // 2 - 7, top, icons.WARN, RED, scale=2)
        color = RED
    else:
        c.bitmap(W // 2 - 7, top, icons.TV, DIM, scale=2)
        color = ORANGE
    c.text(W // 2, top + 20, fit(title, W), color, align="center")
    for i, line in enumerate(lines):
        c.text(W // 2, top + 35 + i * 10, fit(line, W), MID, align="center")


def text_scrolled(c, x, y, w, s, color, offset):
    """Text clipped to w px, shifted left by offset px (for titles that scroll)."""
    from PIL import Image
    from . import font
    from .gfx import _glyph_mask
    s = str(s).upper()
    tw = text_width(s)
    m = Image.new("1", (tw + 1, font.HEIGHT), 0)
    xx = 0
    for ch in s:
        g = _glyph_mask(ch, 1)
        m.paste(g, (xx, 0))
        xx += g.width + font.SPACING
    c.d.bitmap((x, y), m.crop((offset, 0, offset + w, font.HEIGHT)), fill=color)


# ---- menus of keys -------------------------------------------------------------

class ListScreen:
    """Full-screen list of keys (A1 Panel's menu). The selected one is pressed in.
    Items: (icon, label, value, on_select)."""

    KEY_H = 13
    DEPTH = 2
    ROW = KEY_H + DEPTH + 1

    def __init__(self):
        self.sel = 0
        self.top = 0
        self.levels = {}
        self.flash_t0 = -1e9

    def items(self, app):
        return []

    def softkeys(self, app):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("OK", None, "ok"),
                ("", icons.ARROW_DOWN, "down"), None]

    def busy(self):
        if since(self.flash_t0) < FLASH or any(t.busy for t in self.levels.values()):
            return anim.FAST
        return None

    def key(self, app, k):
        items = self.items(app)
        if not items:
            if k == "back":
                app.pop()
            return
        if k == "up":
            self.sel = (self.sel - 1) % len(items)
        elif k == "down":
            self.sel = (self.sel + 1) % len(items)
        elif k == "ok":
            self.flash_t0 = now()
            items[self.sel][3](app)
        elif k == "back":
            app.pop()

    def _level(self, i):
        t = self.levels.get(i)
        if t is None:
            t = self.levels[i] = Tween(1.0 if i == self.sel else 0.0, PRESS)
        t.set(1.0 if i == self.sel else 0.0)
        return t.get()

    def draw(self, app, c):
        items = self.items(app)
        if not items:
            return
        self.sel = min(self.sel, len(items) - 1)
        rows = (AH + 1) // self.ROW
        scroll = len(items) > rows
        key_w = (W - 6 if scroll else W) - self.DEPTH
        if self.sel < self.top:
            self.top = self.sel
        elif self.sel >= self.top + rows:
            self.top = self.sel - rows + 1
        flash = 1 - since(self.flash_t0) / FLASH if since(self.flash_t0) < FLASH else 0.0
        for i in range(self.top, min(len(items), self.top + rows)):
            icon, label, value, _ = items[i]
            y = (i - self.top) * self.ROW
            p = self._level(i)
            o = c.key_anim(0, y, key_w, self.KEY_H, p, d=self.DEPTH, flash=flash if i == self.sel else 0.0)
            fg = BLACK if p >= 0.5 else ORANGE
            ty = y + (self.KEY_H - 7) // 2 + o
            if icon:
                c.bitmap(5 + o, y + (self.KEY_H - len(icon)) // 2 + o, icon, fg)
            vw = text_width(value) + 8 if value else 0
            c.text(17 + o, ty, fit(label, key_w - 22 - vw), fg)
            if value:
                c.text(key_w - 5 + o, ty, value, BLACK if p >= 0.5 else MID, align="right")
        if scroll:
            draw_scrollbar(c, self.top, rows, len(items), AH)


def draw_scrollbar(c, top, rows, total, height):
    c.sunken(W - 4, 0, 4, height)
    th = max(6, (height - 2) * rows // total)
    ty = 1 + int((height - 2 - th) * top / max(1, total - rows))
    c.raised(W - 3, ty, 2, th - 1, ORANGE)


class Home(ListScreen):
    def items(self, app):
        out = []
        if app.current:
            label = "PAUSED" if app.paused else "LOADING" if app.loading else "NOW PLAYING"
            out.append((icons.PAUSE if app.paused else icons.PLAY, label, "", lambda a: a.show_now_playing()))
        out += [
            (icons.SEARCH, "SEARCH", "", lambda a: a.push(SearchScreen())),
            (icons.BELL, "SUBSCRIPTIONS", str(len(app.store.subs)) if app.store.subs else "",
             lambda a: a.open_feed()),
            (icons.LIST, "QUEUE", str(len(app.queue)) if app.queue else "", lambda a: a.push(QueueScreen())),
            (icons.CLOCK, "HISTORY", "", lambda a: a.push(HistoryScreen())),
        ]
        out += [(icon, label, value(app) if value else "", go) for icon, label, value, go in app.home_entries]
        out.append((icons.GEAR, "SETTINGS", "", lambda a: a.push(SettingsScreen())))
        return out

    def softkeys(self, app):
        keys = super().softkeys(app)
        if app.current:
            keys[4] = ("", icons.TV, "now")
        return keys

    def key(self, app, k):
        if k == "back":
            if app.current:
                app.push(QuitMenu())
            else:
                app.quit = True
            return
        if k == "now":
            app.show_now_playing()
            return
        super().key(app, k)


class QuitMenu(ListScreen):
    def items(self, app):
        return [(icons.PLAY, "KEEP WATCHING", "", lambda a: a.pop()),
                (icons.STOP, "STOP AND QUIT", "", lambda a: setattr(a, "quit", True))]


class SettingsScreen(ListScreen):
    def items(self, app):
        s = app.store.settings

        def toggle(key, choices):
            def go(a):
                cur = a.store.settings.get(key)
                nxt = choices[(choices.index(cur) + 1) % len(choices)] if cur in choices else choices[0]
                a.change_setting(key, nxt)
            return go

        return [
            (icons.TV, "QUALITY", "%dP" % s["quality"], toggle("quality", [720, 1080])),
            (icons.SKIP, "SPONSORBLOCK", "ON" if s["sponsorblock"] else "OFF", toggle("sponsorblock", [True, False])),
            (icons.SOUND, "AUDIO", "TV" if s["audio"] == "tv" else "CARDPUTER", toggle("audio", ["tv", "device"])),
            (icons.GLOBE, "TV REMOTE (CEC)", "ON" if s["cec"] else "OFF", toggle("cec", [True, False])),
            (icons.BELL, "CHANNELS", str(len(app.store.subs)), lambda a: a.push(ChannelsScreen())),
            (icons.GEAR, "JS ENGINE", s["js"].upper(), toggle("js", ["deno", "quickjs"])),
            (icons.INFO, "UPDATE YT-DLP", app.yt.version or "...", lambda a: a.update_ytdlp()),
        ]


class ChannelsScreen(ListScreen):
    def items(self, app):
        return [(None, s["name"] or s["id"], "", (lambda sub: lambda a: a.push(
            ChannelVideos(sub["id"], sub["name"])))(s)) for s in app.store.subs]

    def softkeys(self, app):
        keys = super().softkeys(app)
        if app.store.subs:
            keys[4] = ("DEL", None, "del")
        return keys

    def key(self, app, k):
        if k == "del" and app.store.subs:
            sub = app.store.subs[min(self.sel, len(app.store.subs) - 1)]
            app.store.unsubscribe(sub["id"])
            app.feed_cache = None
            app.toast("UNSUBSCRIBED " + sub["name"], icon=icons.CHECK)
            return
        super().key(app, k)

    def draw(self, app, c):
        if not app.store.subs:
            draw_message(c, "NO CHANNELS YET", ["SUBSCRIBE FROM A VIDEO:", "MORE > SUBSCRIBE"])
            return
        super().draw(app, c)


class VideoMenu(ListScreen):
    """What to do with one video (the MORE key on any list)."""

    def __init__(self, video, in_queue=None):
        super().__init__()
        self.video = video
        self.in_queue = in_queue      # index in the queue, if it came from there

    def items(self, app):
        v = self.video
        out = [(icons.PLAY, "PLAY NOW", "", lambda a: (a.pop(), a.play_now(v))),
               (icons.NEXT, "PLAY NEXT", "", lambda a: (a.pop(), a.enqueue(v, front=True))),
               (icons.PLUS, "ADD TO QUEUE", "", lambda a: (a.pop(), a.enqueue(v)))]
        if v.channel_id:
            if app.store.subscribed(v.channel_id):
                out.append((icons.BELL, "UNSUBSCRIBE", "", lambda a: (a.pop(), a.unsubscribe(v))))
            else:
                out.append((icons.BELL, "SUBSCRIBE", "", lambda a: (a.pop(), a.subscribe(v))))
            out.append((icons.LIST, "MORE FROM CHANNEL", "",
                        lambda a: (a.pop(), a.push(ChannelVideos(v.channel_id, v.channel)))))
        return out

    def draw(self, app, c):
        super().draw(app, c)


# ---- lists of videos -------------------------------------------------------------

class VideoList:
    """Five titles, the selected one as a pressed-in orange key, its details below."""

    ROW = 12
    KEY_H = 11
    DETAIL_Y = 61
    MARQUEE_WAIT = 1.2
    MARQUEE_SPEED = 24        # px per second

    empty = ("NOTHING HERE", [])

    def __init__(self):
        self.sel = 0
        self.top = 0
        self.sel_t = now()
        self.loading = None       # message while loading, or None
        self.error = None         # (title, [lines]) after a failure
        self.items = []

    def videos(self, app):
        return self.items

    def softkeys(self, app):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("", icons.ARROW_DOWN, "down"),
                ("+Q", None, "queue"), ("", icons.DOTS, "more")]

    def detail(self, app, v, i):
        """(left, right) text for the strip under the list."""
        right = " ".join(x for x in ("LIVE" if v.live else fmt_time(v.duration) if v.duration else "",
                                     fmt_age(v.published) if v.published else
                                     (fmt_count(v.views) + " VIEWS" if v.views else "")) if x)
        return v.channel, right

    def selected(self, app):
        vids = self.videos(app)
        return vids[min(self.sel, len(vids) - 1)] if vids else None

    def key(self, app, k):
        vids = self.videos(app)
        if k == "back":
            app.pop()
            return
        if not vids:
            if k == "ok" and self.error:
                self.retry(app)
            return
        if k in ("up", "down"):
            self.sel = (self.sel + (-1 if k == "up" else 1)) % len(vids)
            self.sel_t = now()
        elif k == "left":
            self.sel, self.sel_t = max(0, self.sel - 5), now()
        elif k == "right":
            self.sel, self.sel_t = min(len(vids) - 1, self.sel + 5), now()
        elif k == "ok":
            app.play_now(self.selected(app))
        elif k == "queue":
            app.enqueue(self.selected(app))
        elif k == "more":
            app.push(VideoMenu(self.selected(app)))

    def retry(self, app):
        pass

    def busy(self):
        if self.loading:
            return 0.1
        return self._marquee_interval

    _marquee_interval = None

    def draw(self, app, c):
        vids = self.videos(app)
        self._marquee_interval = None
        if self.loading and not vids:
            draw_message(c, self.loading[0], self.loading[1], kind="busy")
            return
        if self.error and not vids:
            draw_message(c, self.error[0], self.error[1], kind="error")
            return
        if not vids:
            draw_message(c, self.empty[0], self.empty[1])
            return
        self.sel = min(self.sel, len(vids) - 1)
        rows = (self.DETAIL_Y - 1) // self.ROW
        if self.sel < self.top:
            self.top = self.sel
        elif self.sel >= self.top + rows:
            self.top = self.sel - rows + 1
        scroll = len(vids) > rows
        key_w = W - (6 if scroll else 0) - 1
        playing_id = app.current.id if app.current else None
        for i in range(self.top, min(len(vids), self.top + rows)):
            v = vids[i]
            y = (i - self.top) * self.ROW
            sel = i == self.sel
            icon = icons.PLAY if v.id == playing_id else None
            tx = 3 + (8 if icon else 0)
            avail = key_w - tx - 3
            if sel:
                c.pressed(0, y, key_w, self.KEY_H, ORANGE, d=1)
                fg = BLACK
            else:
                fg = WHITE
            if icon:
                c.bitmap(3 + (1 if sel else 0), y + 2 + (1 if sel else 0), icon, BLACK if sel else ORANGE)
            title = v.title.upper()
            tw = text_width(title)
            if sel and tw > avail:
                # Wait, scroll to the end, wait, jump back.
                over = tw - avail
                run = over / self.MARQUEE_SPEED
                t = (since(self.sel_t) - self.MARQUEE_WAIT) % (run + 2 * self.MARQUEE_WAIT) \
                    if since(self.sel_t) > self.MARQUEE_WAIT else 0
                off = int(min(over, max(0, t) * self.MARQUEE_SPEED))
                text_scrolled(c, tx + 1, y + 3, avail, title, fg, off)
                self._marquee_interval = 1 / 12
            else:
                c.text(tx + (1 if sel else 0), y + 2 + (1 if sel else 0), fit(title, avail), fg)
        if scroll:
            draw_scrollbar(c, self.top, rows, len(vids), self.DETAIL_Y - 1)
        # Details of the selected video.
        v = vids[self.sel]
        left, right = self.detail(app, v, self.sel)
        y = self.DETAIL_Y
        c.dots(0, y, W, DROP)
        rw = text_width(right)
        c.text(W - 1, y + 2, right, ORANGE, align="right")
        c.text(0, y + 2, fit(left, W - rw - 6), MID)


class Results(VideoList):
    def __init__(self, query):
        super().__init__()
        self.query = query
        self.loading = ("SEARCHING", [fit('"%s"' % query, W)])
        self.empty = ("NO RESULTS", ['FOR "%s"' % query])

    def start(self, app):
        self.loading = ("SEARCHING", [fit('"%s"' % self.query, W)])
        self.error = None

        def done(ok, res):
            self.loading = None
            if ok:
                self.items = res
            else:
                self.error = ("SEARCH FAILED", [str(res)[:40], "OK: TRY AGAIN"])
        app.run_bg(lambda: app.yt.search(self.query), done)

    def retry(self, app):
        self.start(app)


class Feed(VideoList):
    empty = ("NO SUBSCRIPTIONS", ["SUBSCRIBE FROM A VIDEO:", "MORE > SUBSCRIBE"])

    def videos(self, app):
        return app.feed_cache[1] if app.feed_cache else []

    def detail(self, app, v, i):
        right = " ".join(x for x in (fmt_time(v.duration) if v.duration else "", fmt_age(v.published)) if x)
        return v.channel, right

    def softkeys(self, app):
        keys = super().softkeys(app)
        return keys

    def retry(self, app):
        app.open_feed(force=True, push=False)


class ChannelVideos(VideoList):
    def __init__(self, channel_id, name):
        super().__init__()
        self.channel_id, self.name = channel_id, name
        self.loading = ("LOADING", [fit(name, W)])
        self.empty = ("NO VIDEOS", [fit(name, W)])
        self.started = False

    def on_enter(self, app):
        if not self.started:
            self.started = True
            self.retry(app)

    def retry(self, app):
        self.loading, self.error = ("LOADING", [fit(self.name, W)]), None

        def done(ok, res):
            self.loading = None
            if ok:
                self.items = res
            else:
                self.error = ("CAN'T LOAD CHANNEL", [str(res)[:40], "OK: TRY AGAIN"])
        app.run_bg(lambda: app.yt.channel_videos(self.channel_id), done)

    def detail(self, app, v, i):
        right = " ".join(x for x in (fmt_time(v.duration) if v.duration else "",
                                     fmt_age(v.published) if v.published else
                                     (fmt_count(v.views) + " VIEWS" if v.views else "")) if x)
        return self.name, right


class HistoryScreen(VideoList):
    empty = ("NO HISTORY YET", ["VIDEOS YOU PLAY SHOW UP HERE"])

    def videos(self, app):
        return [Video.from_json(h) for h in app.store.history]


class QueueScreen(VideoList):
    empty = ("QUEUE IS EMPTY", ["+Q ON ANY VIDEO ADDS IT"])

    def videos(self, app):
        return app.queue

    def softkeys(self, app):
        return [("", icons.BACK, "back"), ("", icons.ARROW_UP, "up"), ("", icons.ARROW_DOWN, "down"),
                ("DEL", None, "del"), ("", icons.PLAY, "ok")]

    def detail(self, app, v, i):
        return v.channel, "%d/%d %s" % (i + 1, len(app.queue), fmt_time(v.duration) if v.duration else "")

    def key(self, app, k):
        if k == "del" and app.queue:
            v = app.queue.pop(min(self.sel, len(app.queue) - 1))
            app.toast("REMOVED " + v.title, icon=icons.CHECK)
            return
        if k == "ok" and app.queue:
            app.play_from_queue(min(self.sel, len(app.queue) - 1))
            return
        if k == "queue":
            return
        super().key(app, k)


# ---- search ---------------------------------------------------------------------------

class SearchScreen:
    """A text field and recent searches. Every key types; 4-8 type digits here,
    so the soft-key bar becomes a line of hints."""

    text_input = True
    FIELD_H = 15
    ROW = 10

    def __init__(self, text=""):
        self.text = text
        self.sel = -1             # -1: the field; 0..: a recent search
        self.t0 = now()

    def softkeys(self, app):
        return None

    def hint(self, app):
        return "ENTER SEARCH   ESC BACK"

    def busy(self):
        return 0.5                # caret blink

    def key(self, app, k):
        recents = app.store.searches
        if k == "back":
            app.pop()
        elif k == "ok":
            q = self.text.strip() if self.sel < 0 else recents[self.sel]
            if q:
                app.search(q)
        elif k == "del":
            self.sel = -1
            self.text = self.text[:-1]
        elif k == "tab":
            self.text, self.sel = "", -1
        elif k == "up":
            self.sel = max(-1, self.sel - 1)
        elif k == "down":
            self.sel = min(len(recents) - 1, self.sel + 1)
        elif k.action == "char":
            if k.char == " " and not self.text:
                return
            self.sel = -1
            if len(self.text) < 60:
                self.text += k.char
        self.t0 = now()

    def draw(self, app, c):
        fh = self.FIELD_H
        c.sunken(0, 0, W, fh, BLACK)
        c.bitmap(4, 4, icons.SEARCH, ORANGE if self.sel < 0 else DIM)
        avail = W - 18
        s = self.text.upper()
        while s and text_width(s) > avail - 6:
            s = s[1:]                         # keep the end in view while typing
        if not self.text:
            c.text(15, 4, "TYPE TO SEARCH", DROP if self.sel >= 0 else DIM)
        else:
            c.text(15, 4, s, WHITE if self.sel < 0 else MID)
        if self.sel < 0 and (since(self.t0) % 1.0) < 0.6:
            c.fill(15 + text_width(s) + (1 if s else 0), 3, 5, 9, ORANGE)
        recents = app.store.searches
        y0 = fh + 3
        rows = (AH - y0) // self.ROW
        if not recents:
            c.text(W // 2, y0 + 16, "NO RECENT SEARCHES", DIM, align="center")
            return
        top = max(0, self.sel - rows + 1)
        for i in range(top, min(len(recents), top + rows)):
            y = y0 + (i - top) * self.ROW
            if i == self.sel:
                c.pressed(0, y, W - 1, self.ROW - 1, ORANGE, d=1)
                c.bitmap(4, y + 2, icons.CLOCK, BLACK)
                c.text(15, y + 2, fit(recents[i], W - 20), BLACK)
            else:
                c.bitmap(3, y + 1, icons.CLOCK, DROP)
                c.text(14, y + 1, fit(recents[i], W - 20), MID)


# ---- now playing -----------------------------------------------------------------------

class NowPlaying:
    """What's on the TV: thumbnail, title, progress, volume. Arrows seek and set
    the volume; the soft keys are the transport."""

    THUMB = (1, 1, 64, 36)        # logical px: x, y, w, h (the photo is 2x that)

    def __init__(self):
        self.stats = False

    def softkeys(self, app):
        play = ("", icons.PLAY if app.paused else icons.PAUSE, "pause")
        return [("", icons.STOP, "stop"), ("-10", None, "rew"), play, ("+10", None, "fwd"),
                ("", icons.NEXT, "next")]

    def busy(self):
        return 1.0                # the clock ticks once a second

    def key(self, app, k):
        if k == "back":
            app.pop()
        elif k in ("ok", "pause"):
            app.toggle_pause()
        elif k in ("left", "rew"):
            app.seek(-10)
        elif k in ("right", "fwd"):
            app.seek(10)
        elif k == "up":
            app.volume(5)
        elif k == "down":
            app.volume(-5)
        elif k == "stop":
            app.stop()
        elif k == "next":
            app.next()
        elif k.action == "char" and k.char == "i":
            self.stats = not self.stats
        elif k.action == "char" and k.char == "q":
            app.push(QueueScreen())

    def draw(self, app, c):
        v = app.current
        if not v:
            draw_message(c, "NOTHING PLAYING", ["SEARCH OR PICK FROM", "SUBSCRIPTIONS"])
            return
        x, y, w, h = self.THUMB
        c.box(x - 1, y - 1, w + 2, h + 2, DIM)
        if app.thumb is not None and app.thumb[0] == v.id:
            c.photo = (app.thumb[1], (x * 2, y * 2))
        else:
            c.dither(x, y, w, h, DROP)
        # Title and channel to the right of the thumbnail.
        tx = x + w + 5
        lines = wrap(v.title, W - tx, 3)
        for i, line in enumerate(lines):
            c.text(tx, y + i * 9, line, WHITE)
        c.text(tx, y + 28, fit(v.channel, W - tx), MID)

        p = app.player.props if app.player else {}
        pos = p.get("time-pos")
        dur = p.get("duration") or v.duration
        ty = 42
        if app.error:
            c.bitmap(0, ty, icons.WARN, RED)
            for i, line in enumerate(wrap(app.error, W - 10, 2)):
                c.text(10, ty + i * 9, line, RED)
            c.text(0, ty + 19, "OK: TRY AGAIN   NEXT: SKIP", MID)
            return
        if app.loading:
            draw_spinner(c, 6, ty + 9, r=5)
            c.text(16, ty + 2, "GETTING STREAM", ORANGE)
            c.text(16, ty + 12, "%dS" % since(app.loading_t0) if since(app.loading_t0) >= 1 else "", MID)
            self._bottom(app, c, ty + 20)
            return
        # Progress track, with SponsorBlock segments marked.
        c.sunken(0, ty, W, 7)
        inner = W - 2
        if dur and pos is not None:
            done = int(inner * min(1.0, pos / dur))
            cache = p.get("demuxer-cache-duration") or 0
            ahead = int(inner * min(1.0, (pos + cache) / dur)) - done
            if done:
                c.fill(1, ty + 1, done, 5, ORANGE)
                c.hline(1, ty + 1, done, HI)
                c.hline(1, ty + 5, done, SH)
            if ahead > 0:
                c.dither(1 + done, ty + 1, ahead, 5, DIM)
            for a, b, _ in app.segments:
                sx, ex = 1 + int(inner * a / dur), 1 + int(inner * b / dur)
                c.hline(sx, ty + 6, max(1, ex - sx), GREEN)
        elif app.current_stream and app.current_stream.live:
            c.fill(1, ty + 1, inner, 5, RED)
        # Times and state.
        ly = ty + 10
        c.text(0, ly, fmt_time(pos), WHITE)
        c.text(W - 1, ly, "LIVE" if (app.current_stream and app.current_stream.live) else fmt_time(dur),
               WHITE, align="right")
        if p.get("paused-for-cache") or (pos is None and not app.paused):
            state, icon, color = "BUFFERING", None, MID
        elif app.paused:
            state, icon, color = "PAUSED", icons.PAUSE, ORANGE
        else:
            state, icon, color = "PLAYING", icons.PLAY, GREEN
        c.label(W // 2, ly, icon, state, color, align="center")
        self._bottom(app, c, ly + 10)

    def _bottom(self, app, c, y):
        p = app.player.props if app.player else {}
        if self.stats:
            s = app.current_stream
            line = "%sP%s DROP %s/%s CACHE %sS" % (
                s.height if s else "?", int(round(s.fps)) if s and s.fps else "",
                p.get("frame-drop-count", "-"), p.get("decoder-frame-drop-count", "-"),
                int(p.get("demuxer-cache-duration") or 0))
            c.text(0, y, fit(line, W), MID)
            return
        vol = int(round(p.get("volume") if p.get("volume") is not None else app.store.settings["volume"]))
        c.label(0, y, icons.SOUND, "%d" % vol, ORANGE, icon_color=MID)
        right = ""
        if app.queue:
            right = "NEXT: " + app.queue[0].title
        elif app.current_stream and app.current_stream.height:
            s = app.current_stream
            right = "%dP%s" % (s.height, int(round(s.fps)) if s.fps and s.fps > 31 else "")
        c.text(W - 1, y, fit(right, W - 36), MID, align="right")


class SetupScreen:
    """First run (or a broken install): fetch yt-dlp and Deno into ~/.local/share/tvbox."""

    def __init__(self, reason):
        self.reason = reason
        self.running = False
        self.lines = []
        self.done = None          # True / False when finished

    def softkeys(self, app):
        if self.running:
            return [None] * 5
        return [("", icons.BACK, "back"), None, ("OK", None, "ok"), None, None]

    def busy(self):
        return 0.1 if self.running else None

    def key(self, app, k):
        if self.running:
            return
        if k == "back":
            app.quit = True
        elif k == "ok":
            if self.done:
                app.restart = True
                app.quit = True
            else:
                app.run_setup(self)

    def draw(self, app, c):
        if self.running:
            draw_message(c, "SETTING UP", [fit(self.lines[-1] if self.lines else "STARTING", W),
                                           "TAKES A FEW MINUTES"], kind="busy")
        elif self.done:
            draw_message(c, "READY", ["OK: START TV BOX"])
        elif self.done is False:
            draw_message(c, "SETUP FAILED", [fit(self.lines[-1] if self.lines else "?", W), "OK: TRY AGAIN"],
                         kind="error")
        else:
            draw_message(c, "FIRST-TIME SETUP", [self.reason, "OK: DOWNLOAD YT-DLP + DENO"])
