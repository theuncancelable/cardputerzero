"""Printer state read from Home Assistant's Bambu Lab integration (ha-bambulab).

Entities are found automatically: each "role" (progress, nozzle temperature,
pause button, ...) is matched by the entity's translation key or the end of
its entity id. Any role can be pinned in config.json under "entities".
"""

import time
from dataclasses import dataclass, field

# role -> (allowed domains, candidate keys / entity-id suffixes)
ROLES = {
    "status": (("sensor",), ("print_status",)),
    "stage": (("sensor",), ("current_stage", "stage")),
    "progress": (("sensor",), ("print_progress", "progress")),
    "remaining": (("sensor",), ("remaining_time",)),
    "end_time": (("sensor",), ("end_time",)),
    "layer": (("sensor",), ("current_layer",)),
    "total_layers": (("sensor",), ("total_layer_count", "total_layers")),
    "nozzle": (("sensor",), ("nozzle_temp", "nozzle_temperature")),
    "nozzle_target": (("sensor",), ("target_nozzle_temp", "target_nozzle_temperature",
                                    "nozzle_target_temperature")),
    "bed": (("sensor",), ("bed_temp", "bed_temperature")),
    "bed_target": (("sensor",), ("target_bed_temp", "target_bed_temperature",
                                 "bed_target_temperature")),
    "file": (("sensor",), ("task_name", "subtask_name", "gcode_filename", "gcode_file")),
    "pause": (("button",), ("pause", "pause_printing")),
    "resume": (("button",), ("resume", "resume_printing")),
    "stop": (("button",), ("stop", "stop_printing")),
    "light": (("light",), ("chamber_light",)),
    "speed": (("select",), ("printing_speed", "speed_profile")),
    "online": (("binary_sensor",), ("online",)),
    "error": (("sensor", "binary_sensor"), ("print_error",)),
    "hms": (("binary_sensor", "sensor"), ("hms_errors", "hms")),
    # The print job.
    "cover": (("image",), ("cover_image",)),
    "objects": (("sensor",), ("printable_objects",)),
    "skipped": (("sensor",), ("skipped_objects",)),
    "start_time": (("sensor",), ("start_time",)),
    "speed_profile": (("sensor",), ("speed_profile",)),
    # Things you can set or switch.
    "nozzle_set": (("number",), ("nozzle_target_temperature", "target_nozzle_temperature")),
    "bed_set": (("number",), ("bed_target_temperature", "target_bed_temperature")),
    "fan": (("fan",), ("cooling_fan", "part_fan")),
    "camera_switch": (("switch",), ("camera",)),
    "sound": (("switch",), ("prompt_sound",)),
    # Read-only details for the info page.
    "fan_speed": (("sensor",), ("cooling_fan_speed",)),
    "heatbreak_fan": (("sensor",), ("heatbreak_fan_speed",)),
    "wifi": (("sensor",), ("wi_fi_signal", "wifi_signal")),
    "ip": (("sensor",), ("ip_address",)),
    "nozzle_size": (("sensor",), ("nozzle_size",)),
    "nozzle_type": (("sensor",), ("nozzle_type",)),
    "sd": (("sensor",), ("sd_card_status",)),
    "weight": (("sensor",), ("print_weight",)),
    "length": (("sensor",), ("print_length",)),
    "hours": (("sensor",), ("total_usage",)),
    "firmware": (("binary_sensor",), ("firmware", "firmware_update")),
    "lan_mode": (("binary_sensor",), ("developer_lan_mode", "lan_mode")),
}

# The camera entity only exists while the camera switch is on, so it can't be
# discovered up front: it's derived from the switch (switch.x_camera -> camera.x_camera).
def camera_entity(mapping):
    sw = mapping.get("camera_switch")
    return "camera." + sw.split(".", 1)[1] if sw else None

STATUS_LABELS = {
    "running": "PRINTING", "printing": "PRINTING", "pause": "PAUSED", "paused": "PAUSED",
    "finish": "FINISHED", "finished": "FINISHED", "failed": "FAILED", "idle": "IDLE",
    "prepare": "PREPARING", "init": "STARTING", "slicing": "SLICING",
    "offline": "OFFLINE", "unavailable": "OFFLINE", "unknown": "OFFLINE",
}

ACTIVE = {"PRINTING", "PAUSED", "PREPARING", "STARTING", "SLICING"}


@dataclass
class Tray:
    color: tuple = (0, 0, 0)
    kind: str = ""
    name: str = ""
    active: bool = False
    empty: bool = True
    external: bool = False   # the spool holder on the side, not an AMS slot


@dataclass
class PrinterState:
    status: str = "OFFLINE"
    stage: str = ""
    progress: float = 0.0
    remaining_min: float = None
    end_time: str = ""
    layer: int = None
    total_layers: int = None
    nozzle: float = None
    nozzle_target: float = None
    bed: float = None
    bed_target: float = None
    file: str = ""
    light: bool = None
    speed: str = ""
    speed_options: list = field(default_factory=list)
    trays: list = field(default_factory=list)
    error: str = ""
    nozzle_max: float = 300
    bed_max: float = 110
    fan_pct: float = None          # part cooling fan, 0-100
    camera_on: bool = None
    sound: bool = None
    info: list = field(default_factory=list)   # (label, value) rows for the info page
    errors: list = field(default_factory=list)  # HMS messages: (code, text, severity)
    objects: dict = field(default_factory=dict)  # printable objects on the plate: id -> name
    skipped: set = field(default_factory=set)    # ids of objects skipped so far
    cover_at: str = ""             # when the plate picture last changed ("" = none)
    start_time: str = ""           # ISO time the print started
    weight: float = None           # grams of filament for this print
    length: float = None           # metres of filament for this print
    speed_pct: float = None        # speed modifier, 100 = standard

    @property
    def active(self):
        return self.status in ACTIVE


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _color(hexstr):
    h = (hexstr or "").lstrip("#")
    if len(h) >= 6:
        try:
            return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            pass
    return (0, 0, 0)


def discover(states, registry):
    """Map roles to entity ids. Returns (mapping, tray entity ids)."""
    entries = [e for e in registry if e.get("platform") == "bambu_lab" and not e.get("disabled_by")]
    if entries:
        candidates = [(e["entity_id"], e.get("translation_key") or "") for e in entries]
        # Prefer the printer device: the one that owns a print_status sensor.
        printer_dev = next((e.get("device_id") for e in entries
                            if (e.get("translation_key") == "print_status"
                                or e["entity_id"].endswith("_print_status"))), None)
        if printer_dev:
            printer = [(e["entity_id"], e.get("translation_key") or "") for e in entries
                       if e.get("device_id") == printer_dev]
        else:
            printer = candidates
    else:
        candidates = [(eid, "") for eid in states]
        printer = candidates

    mapping = {"_device": printer_dev} if entries and printer_dev else {}
    for role, (domains, keys) in ROLES.items():
        for key in keys:
            hit = next((eid for eid, tk in printer
                        if eid.split(".")[0] in domains and tk == key), None)
            hit = hit or next((eid for eid, tk in printer
                               if eid.split(".")[0] in domains and eid.endswith("_" + key)), None)
            if hit:
                mapping[role] = hit
                break

    trays = sorted(eid for eid, tk in candidates
                   if eid.startswith("sensor.") and ("tray_" in tk or "_tray_" in eid))
    # The external spool holder (all an A1 has without an AMS) comes after any AMS trays.
    trays += sorted(eid for eid, tk in candidates
                    if eid.startswith("sensor.") and ("external_spool" in tk or "externalspool" in eid))
    return mapping, trays


def read_state(states, mapping, trays):
    def st(role):
        eid = mapping.get(role)
        return states.get(eid) if eid else None

    def val(role):
        s = st(role)
        return s.get("state") if s else None

    p = PrinterState()
    raw = (val("status") or "unavailable").lower()
    online = val("online")
    p.status = "OFFLINE" if online == "off" else STATUS_LABELS.get(raw, raw.upper())
    p.stage = (val("stage") or "").replace("_", " ")
    if p.stage.lower() in ("unknown", "unavailable", "idle", "printing"):
        p.stage = ""
    p.progress = _num(val("progress")) or 0.0

    rem = st("remaining")
    if rem:
        m = _num(rem.get("state"))
        unit = (rem.get("attributes") or {}).get("unit_of_measurement", "min")
        if m is not None:
            p.remaining_min = m * 60 if unit == "h" else m / 60 if unit == "s" else m
        # Right after a print starts, the sensor still holds the idle value of 0
        # for a few seconds until the printer makes its first estimate.
        if p.remaining_min == 0 and p.progress == 0:
            p.remaining_min = None
    p.end_time = val("end_time") or ""
    layer, total = _num(val("layer")), _num(val("total_layers"))
    p.layer = int(layer) if layer is not None else None
    p.total_layers = int(total) if total else None
    p.nozzle, p.nozzle_target = _num(val("nozzle")), _num(val("nozzle_target"))
    p.bed, p.bed_target = _num(val("bed")), _num(val("bed_target"))
    f = val("file") or ""
    p.file = "" if f in ("unknown", "unavailable") else f.rsplit("/", 1)[-1]
    light = val("light")
    p.light = None if light not in ("on", "off") else light == "on"
    sp = st("speed")
    if sp and sp.get("state") not in (None, "unknown", "unavailable"):
        p.speed = sp["state"]
        p.speed_options = list((sp.get("attributes") or {}).get("options") or [])
    p.errors = hms_errors(st("hms"))
    p.error = print_error(st("error"))       # the printer stopped because of it

    for role, attr in (("nozzle_set", "nozzle_max"), ("bed_set", "bed_max")):
        s = st(role)
        mx = _num(((s or {}).get("attributes") or {}).get("max"))
        if mx:
            setattr(p, attr, mx)
    fan = st("fan")
    if fan and fan.get("state") in ("on", "off"):
        pct = _num((fan.get("attributes") or {}).get("percentage"))
        p.fan_pct = 0.0 if fan["state"] == "off" else (pct if pct is not None else 100.0)
    elif _num(val("fan_speed")) is not None:
        p.fan_pct = _num(val("fan_speed"))
    cam = val("camera_switch")
    p.camera_on = None if cam not in ("on", "off") else cam == "on"
    snd = val("sound")
    p.sound = None if snd not in ("on", "off") else snd == "on"
    p.info = info_rows(st, val)

    # The print job: plate picture, objects that can be skipped, filament use.
    cover = val("cover")
    p.cover_at = "" if cover in (None, "unknown", "unavailable") else cover
    objs = ((st("objects") or {}).get("attributes") or {}).get("objects") or {}
    if isinstance(objs, dict):
        p.objects = {str(k): str(v) for k, v in objs.items()}
    skipped = ((st("skipped") or {}).get("attributes") or {}).get("objects") or []
    if isinstance(skipped, (list, tuple)):
        p.skipped = {str(x) for x in skipped}
    start = val("start_time")
    p.start_time = "" if start in (None, "unknown", "unavailable") else start
    p.weight, p.length = _num(val("weight")), _num(val("length"))
    sp_attrs = (st("speed_profile") or {}).get("attributes") or {}
    p.speed_pct = _num(sp_attrs.get("modifier"))

    for eid in trays:
        s = states.get(eid)
        if not s:
            continue
        a = s.get("attributes") or {}
        kind = a.get("type") or ""
        empty = bool(a.get("empty")) or not kind or s.get("state") in ("Empty", "unavailable")
        p.trays.append(Tray(color=_color(a.get("color")), kind=kind,
                            name=a.get("name") or s.get("state") or "",
                            active=bool(a.get("active") or a.get("in_use")), empty=empty,
                            external="external" in eid))
    return p


def print_error(s):
    """The printer's current print error as text, or "".

    ha-bambulab has a binary sensor (on/off) whose attributes hold the code and
    the message; older versions had a sensor whose state was the text."""
    if not s:
        return ""
    state = s.get("state")
    attrs = s.get("attributes") or {}
    if state in (None, "off", "0", "unknown", "unavailable", "none", "No errors"):
        return ""
    if state == "on":
        text = attrs.get("error") or ""
        if text and text != "unknown":
            return text
        return "PRINTER ERROR " + attrs["code"] if attrs.get("code") else "PRINTER ERROR"
    return state if not state.replace(".", "").isdigit() else "PRINTER ERROR " + state


SEVERITY_ORDER = {"fatal": 0, "serious": 1, "common": 2, "info": 3}


def hms_errors(s):
    """HMS messages from the hms_errors sensor's attributes ("1-Error", "1-Code",
    "1-Severity", ...), most severe first."""
    if not s or s.get("state") in ("off", "unavailable", "unknown"):
        return []
    attrs = s.get("attributes") or {}
    out = []
    for key, text in attrs.items():
        if not key.endswith("-Error") or not text:
            continue
        i = key.split("-", 1)[0]
        code = str(attrs.get(i + "-Code") or "").replace("HMS_", "")
        sev = str(attrs.get(i + "-Severity") or "").lower()
        out.append((code, str(text), sev))
    out.sort(key=lambda e: SEVERITY_ORDER.get(e[2], 2))
    return out


def info_rows(st, val):
    """(label, value) pairs for the info page, skipping anything unavailable."""
    def unit(role):
        return ((st(role) or {}).get("attributes") or {}).get("unit_of_measurement", "")

    def show(role, fmt="%s"):
        v = val(role)
        if v in (None, "unknown", "unavailable", ""):
            return None
        n = _num(v)
        return fmt % (round(n, 1) if n is not None and n != int(n) else int(n)) if n is not None else str(v)

    rows = []
    def add(label, value):
        if value is not None:
            rows.append((label, str(value).replace("_", " ").upper()))

    add("WI-FI", show("wifi", "%s DBM"))
    add("IP ADDRESS", show("ip"))
    size, kind = show("nozzle_size", "%s MM"), show("nozzle_type")
    add("NOZZLE", " ".join(x for x in (size, kind) if x) or None)
    add("SD CARD", show("sd"))
    add("PART FAN", show("fan_speed", "%s%%"))
    add("HOTEND FAN", show("heatbreak_fan", "%s%%"))
    if _num(val("weight")) or _num(val("length")):        # skip when there's no last print
        add("LAST PRINT", " ".join(x for x in (show("weight", "%s G"), show("length", "%s M")) if x) or None)
    add("PRINT TIME", show("hours", "%s H") if unit("hours") in ("h", "") else show("hours"))
    fw = val("firmware")
    add("FIRMWARE", None if fw not in ("on", "off") else ("UPDATE READY" if fw == "on" else "UP TO DATE"))
    lan = val("lan_mode")
    add("LAN MODE", None if lan not in ("on", "off") else lan.upper())
    return rows


def demo_state(t=None):
    """Sample data for previews and --demo mode."""
    t = time.time() if t is None else t
    prog = 42 + (t / 20) % 50
    return PrinterState(
        status="PRINTING", stage="", progress=round(prog), remaining_min=83 - prog / 3,
        end_time="", layer=int(57 + prog), total_layers=210, nozzle=219.6,
        nozzle_target=220, bed=59.8, bed_target=60, file="benchy_0.2mm_PLA_A1.gcode.3mf",
        light=True, speed="standard", speed_options=["silent", "standard", "sport", "ludicrous"],
        trays=[Tray((230, 230, 230), "PLA", "Bambu PLA Basic", False, False),
               Tray((250, 110, 20), "PLA", "Bambu PLA Matte", True, False),
               Tray((20, 20, 20), "PETG", "Bambu PETG HF", False, False),
               Tray(empty=True)],
        nozzle_max=320, bed_max=120, fan_pct=60, camera_on=False, sound=True,
        info=[("WI-FI", "-48 DBM"), ("IP ADDRESS", "192.168.1.239"), ("NOZZLE", "0.4 MM HARDENED STEEL"),
              ("SD CARD", "NORMAL"), ("PART FAN", "60%"), ("HOTEND FAN", "100%"),
              ("LAST PRINT", "12.4 G 4.1 M"), ("PRINT TIME", "312 H"), ("FIRMWARE", "UP TO DATE"),
              ("LAN MODE", "ON")],
        objects={"409": "Benchy", "1463": "Benchy", "1520": "Calibration cube", "1601": "Clip"},
        skipped={"1463"}, cover_at="2026-11-28T10:12:00", start_time="2026-11-28T10:12:00+00:00",
        weight=12.4, length=4.1, speed_pct=100,
    )
