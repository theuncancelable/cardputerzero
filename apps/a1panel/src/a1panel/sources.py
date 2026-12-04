"""Where the app's printer data comes from: Home Assistant, or sample data."""

import io
import threading
import time

from . import icons
from .printer import PrinterState, camera_entity, demo_state, discover, read_state

CAMERA_POLL = 1.0          # seconds between snapshots (the A1's camera makes ~0.5 fps)
CAMERA_WAIT = 25.0         # how long to wait for the first frame before giving up


class CameraFeed:
    """Polls camera snapshots in the background while the live view is open.

    If the printer's camera switch is off, it's switched on when the feed
    starts and back off when it stops, so the camera isn't left running. While
    the camera entity is still appearing (it only exists while the switch is
    on) the feed just keeps waiting.
    """

    def __init__(self, source):
        self.source = source
        self.frame = None          # latest PIL image
        self.frame_at = 0.0
        self.status = "STARTING CAMERA"
        self._stop = threading.Event()
        self._restore = False
        self._last = None

    def start(self):
        src = self.source
        if src.state().camera_on is False and src.mapping.get("camera_switch"):
            self._restore = True
            src.ha.call_service("switch", "turn_on", {"entity_id": src.mapping["camera_switch"]})
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop.set()
        if self._restore:
            self._restore = False
            src = self.source
            src.ha.call_service("switch", "turn_off", {"entity_id": src.mapping["camera_switch"]})

    def _run(self):
        from PIL import Image

        started = time.monotonic()
        eid = camera_entity(self.source.mapping)
        while not self._stop.is_set():
            try:
                data = self.source.ha.fetch("/api/camera_proxy/%s?width=320&height=240" % eid, timeout=8)
                if data != self._last:
                    img = Image.open(io.BytesIO(data))
                    img.load()
                    self._last, self.frame, self.frame_at = data, img.convert("RGB"), time.monotonic()
                    self.status = "LIVE"
                    self.source.on_change()
            except Exception:
                # Not there yet (the entity appears a moment after the switch goes on).
                if self.frame is None:
                    waited = time.monotonic() - started
                    self.status = "STARTING CAMERA" if waited < CAMERA_WAIT else "CAMERA NOT RESPONDING"
                    self.source.on_change()
            self._stop.wait(CAMERA_POLL)


def plate_picture(data):
    """The slicer's picture of the plate (PNG, transparent background), cropped
    to the model and squared up on black, so it fills the well it's shown in."""
    from PIL import Image

    img = Image.open(io.BytesIO(data))
    img.load()
    img = img.convert("RGBA")
    box = img.getchannel("A").point(lambda a: 255 if a > 16 else 0).getbbox() or (0, 0, img.width, img.height)
    img = img.crop(box)
    side = int(max(img.width, img.height) * 1.08) + 1
    out = Image.new("RGB", (side, side), (0, 0, 0))
    out.paste(img, ((side - img.width) // 2, (side - img.height) // 2), img)
    return out


class LiveSource:
    def __init__(self, ha, pinned=None, on_change=None):
        self.ha = ha
        self.cover_img = None      # picture of the plate being printed (PIL), or None
        self._cover_at = None
        self.pinned = pinned or {}
        self.mapping, self.trays = {}, []
        self._tracked = set()
        self._state = PrinterState()
        self._lock = threading.Lock()
        self.on_change = on_change or (lambda: None)

    def changed(self, entity_id):
        """Called from the Home Assistant thread."""
        if not self.mapping and self.ha.ready:
            self.mapping, self.trays = discover(self.ha.snapshot(), self.ha.registry)
            self.mapping.update(self.pinned)
            self._tracked = set(v for k, v in self.mapping.items() if not k.startswith("_")) | set(self.trays)
        if entity_id is None or entity_id in self._tracked:
            st = read_state(self.ha.snapshot(), self.mapping, self.trays)
            with self._lock:
                self._state = st
            if st.cover_at != self._cover_at:
                self._cover_at = st.cover_at
                if st.cover_at:
                    threading.Thread(target=self._fetch_cover, daemon=True).start()
                else:
                    self.cover_img = None
            self.on_change()

    def _fetch_cover(self):
        import logging
        try:
            data = self.ha.fetch("/api/image_proxy/" + self.mapping["cover"], timeout=15)
            self.cover_img = plate_picture(data)
            self.on_change()
        except Exception as e:
            logging.getLogger("a1panel").info("plate picture: %s", e)

    def cover(self):
        return self.cover_img

    def state(self):
        with self._lock:
            return self._state

    def problem(self):
        if self.ha.error:
            detail = {
                "TOKEN REJECTED": "CHECK ~/.CONFIG/A1PANEL/TOKEN",
                "NO CONNECTION": "CAN'T REACH HOME ASSISTANT\nRETRYING...",
            }.get(self.ha.error, "PLEASE WAIT")
            return (self.ha.error, detail)
        if not self.ha.ready:
            return ("CONNECTING", "LOADING PRINTER...")
        if "status" not in self.mapping:
            return ("NO PRINTER FOUND", "IS THE BAMBU LAB\nINTEGRATION SET UP?")
        return None

    def route_text(self):
        return {"lan": "LAN", "web": "WEB"}.get(self.ha.route, "")

    def route_icon(self):
        return icons.HOME if self.ha.route == "lan" else icons.GLOBE

    def url_text(self):
        return self.ha.url or "NOT CONNECTED"

    def camera(self):
        return CameraFeed(self)

    def can(self, name):
        """Whether an action is available on this printer at all."""
        need = {"temps": ("nozzle_set", "bed_set"), "fan": ("fan",), "camera": ("camera_switch",),
                "sound": ("sound",), "move": ("_device",), "extrude": ("_device",),
                "unload": ("_device",), "load": ("_device",),
                "skip": ("_device", "objects")}.get(name, ())
        return all(self.mapping.get(r) for r in need)

    def action(self, name, done, option=None, **kw):
        m, call = self.mapping, self.ha.call_service
        simple = {
            "pause": ("button", "press", m.get("pause")),
            "resume": ("button", "press", m.get("resume")),
            "stop": ("button", "press", m.get("stop")),
            "light_toggle": ("light", "toggle", m.get("light")),
            "sound_toggle": ("switch", "toggle", m.get("sound")),
            "speed": ("select", "select_option", m.get("speed")),
        }
        if name in simple:
            domain, service, eid = simple[name]
            if not eid:
                done(False, "NOT AVAILABLE")
                return
            data = {"entity_id": eid}
            if option is not None:
                data["option"] = option
            call(domain, service, data, done)
        elif name == "temps":
            # One or both targets; report once, after the last call.
            sets = [(m.get(role), kw[key]) for role, key in (("nozzle_set", "nozzle"), ("bed_set", "bed"))
                    if kw.get(key) is not None and m.get(role)]
            if not sets:
                done(False, "NOT AVAILABLE")
                return
            results = []

            def one(ok, msg):
                results.append((ok, msg))
                if len(results) == len(sets):
                    bad = [r for r in results if not r[0]]
                    done(not bad, bad[0][1] if bad else "OK")
            for eid, value in sets:
                call("number", "set_value", {"entity_id": eid, "value": value}, one)
        elif name == "fan":
            pct = int(kw["percent"])
            if pct <= 0:
                call("fan", "turn_off", {"entity_id": m.get("fan")}, done)
            else:
                call("fan", "set_percentage", {"entity_id": m.get("fan"), "percentage": pct}, done)
        elif name == "move":
            data = {"device_id": m.get("_device"), "axis": kw["axis"]}
            if kw["axis"] != "Home":
                data["distance"] = kw["distance"]
            call("bambu_lab", "move_axis", data, done)
        elif name == "extrude":
            call("bambu_lab", "extrude_retract", {"device_id": m.get("_device"), "type": kw["kind"]}, done)
        elif name == "unload":
            call("bambu_lab", "unload_filament", {"device_id": m.get("_device")}, done)
        elif name == "load":
            data = {"entity_id": kw["tray"], "temperature": kw["temperature"]}
            call("bambu_lab", "load_filament", data, done)
        elif name == "skip":
            data = {"device_id": m.get("_device"), "objects": ",".join(str(i) for i in kw["ids"])}
            call("bambu_lab", "skip_objects", data, done)
        else:
            done(False, "UNKNOWN ACTION")

    def tray_entity(self):
        """The entity of the spool in use (for load_filament)."""
        return self.trays[-1] if self.trays else None


class DemoCamera:
    """A drawn stand-in for the camera, for previews and --demo."""

    def __init__(self, source):
        self.source = source
        self.status = "LIVE"
        self.frame = None
        self.frame_at = 0.0

    def start(self):
        self.frame = demo_camera_frame()
        self.frame_at = time.monotonic()

    def stop(self):
        pass


def demo_camera_frame():
    """A simple scene: back wall, the bed in perspective, a part on it."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (384, 270), (58, 52, 48))
    d = ImageDraw.Draw(img)
    for y in range(120):
        d.line((0, y, 384, y), fill=(70 + y // 6, 64 + y // 6, 58 + y // 6))
    d.rectangle((0, 120, 384, 270), fill=(84, 78, 70))
    d.polygon([(70, 270), (110, 140), (300, 140), (340, 270)], fill=(40, 40, 44))
    d.polygon([(76, 266), (114, 146), (296, 146), (334, 266)], fill=(66, 66, 72))
    d.ellipse((165, 175, 245, 215), fill=(200, 92, 20))
    d.rectangle((180, 150, 230, 195), fill=(230, 110, 30))
    d.rectangle((182, 150, 228, 158), fill=(250, 150, 70))
    d.rectangle((150, 20, 260, 60), fill=(30, 30, 30))
    d.polygon([(195, 60), (215, 60), (205, 80)], fill=(180, 180, 180))
    return img


def demo_cover():
    """A stand-in for the slicer's plate picture: a few parts on a plate, drawn
    the way Bambu Studio renders them (flat-shaded, seen from above at an angle)."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.polygon([(128, 60), (250, 130), (128, 200), (6, 130)], fill=(52, 52, 58, 255))
    d.polygon([(128, 66), (240, 130), (128, 194), (16, 130)], fill=(70, 72, 80, 255))

    def block(cx, cy, s, h, top, left, right):
        d.polygon([(cx, cy - s // 2 - h), (cx + s, cy - h), (cx, cy + s // 2 - h), (cx - s, cy - h)], fill=top)
        d.polygon([(cx - s, cy - h), (cx, cy + s // 2 - h), (cx, cy + s // 2), (cx - s, cy)], fill=left)
        d.polygon([(cx + s, cy - h), (cx, cy + s // 2 - h), (cx, cy + s // 2), (cx + s, cy)], fill=right)

    orange = ((255, 160, 70, 255), (220, 110, 30, 255), (170, 80, 20, 255))
    block(100, 132, 30, 44, *orange)
    block(160, 120, 18, 26, *orange)
    block(150, 160, 14, 10, (240, 240, 240, 255), (200, 200, 200, 255), (160, 160, 160, 255))
    import io as _io
    buf = _io.BytesIO()
    img.save(buf, "PNG")
    return plate_picture(buf.getvalue())


class DemoSource:
    """Sample printer for previews and --demo; actions change the fake state."""

    mapping = {}

    def __init__(self, state=None, frozen=False):
        self._state = state or demo_state(0)
        self.frozen = frozen

    def state(self):
        # Only a running demo print moves forward; pausing freezes it.
        if not self.frozen and self._state.status == "PRINTING":
            live = demo_state()
            for k in ("light", "speed", "nozzle_target", "bed_target", "fan_pct", "sound", "skipped"):
                setattr(live, k, getattr(self._state, k))
            self._state = live
        return self._state

    def problem(self):
        return None

    def route_text(self):
        return "DEMO"

    def route_icon(self):
        return icons.HOME

    def url_text(self):
        return "DEMO MODE - NO HOME ASSISTANT"

    def camera(self):
        return DemoCamera(self)

    def cover(self):
        if self._state.cover_at and not hasattr(self, "_cover"):
            self._cover = demo_cover()
        return getattr(self, "_cover", None) if self._state.cover_at else None

    def can(self, name):
        return True

    def tray_entity(self):
        return "sensor.demo_external_spool"

    def action(self, name, done, option=None, **kw):
        s = self._state
        if name == "pause":
            s.status = "PAUSED"
        elif name == "resume":
            s.status = "PRINTING"
        elif name == "stop":
            s.status = "IDLE"
        elif name == "light_toggle":
            s.light = not s.light
        elif name == "sound_toggle":
            s.sound = not s.sound
        elif name == "speed":
            s.speed = option
        elif name == "temps":
            s.nozzle_target = kw.get("nozzle", s.nozzle_target) if kw.get("nozzle") is not None else s.nozzle_target
            s.bed_target = kw.get("bed", s.bed_target) if kw.get("bed") is not None else s.bed_target
        elif name == "fan":
            s.fan_pct = kw["percent"]
        elif name == "skip":
            s.skipped = set(s.skipped) | {str(i) for i in kw["ids"]}
        threading.Timer(0.4, done, (True, "OK")).start()
