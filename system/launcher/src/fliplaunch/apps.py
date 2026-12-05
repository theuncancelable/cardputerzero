"""The app list: the same .desktop entries M5's stock launcher (APPLaunch) reads.

Parsing and icon lookup follow APPLaunch's own rules (desktop_entry.cpp,
desktop_app_loader.cpp, cp0_lvgl_filesystem.cpp in github.com/CardputerZero/launcher):

- only the [Desktop Entry] group; Name and Exec are required;
- Hidden=true / NoDisplay=true or a Type other than Application hide it;
- a second entry with the same Exec is skipped;
- Icon: an absolute path is used as is, "share/images/x.png" is relative to
  /usr/share/APPLaunch, and a bare "x.png" means share/images/x.png;
- the App Store and Calculator are built into the stock launcher, not .desktop
  files, so they're added here when their programs are installed.
"""

import os

ROOT = "/usr/share/APPLaunch"
STOCK = ROOT + "/bin/M5CardputerZero-APPLaunch"

# Built into the stock launcher's own list (builtin_app_registry.cpp).
BUILTINS = [
    ("App Store", "bin/M5CardputerZero-AppStore", "share/images/appstore.png"),
    ("M5 Calc", "bin/M5CardputerZero-Calculator", "share/images/calculator.png"),
]

MAX_NAME, MAX_ICON, MAX_EXEC = 256, 1024, 4096


class Entry:
    def __init__(self, name, exec_line, icon_path, terminal=False, sysplause=True, source=""):
        self.name = name
        self.exec = exec_line
        self.icon = icon_path          # absolute path, or None
        self.terminal = terminal
        self.sysplause = sysplause     # only matters for Terminal=true apps: wait for a key after exit
        self.source = source           # the .desktop file (or "builtin")

    def __repr__(self):
        return "Entry(%r, %r)" % (self.name, self.exec)


def _bool(v):
    return v in ("true", "True", "1")


def parse_desktop(text):
    """dict of the fields APPLaunch uses, or None if it wouldn't show the entry."""
    fields, group, hidden, app_type = {}, False, False, True
    for line in text.splitlines():
        line = line.rstrip("\r")
        if not line or line[0] in "#;":
            continue
        if line[0] == "[":
            group = line == "[Desktop Entry]"
            continue
        if not group or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip(" \t")
        if key in ("Name", "Icon", "Exec"):
            fields[key] = value
        elif key == "Terminal":
            fields["Terminal"] = _bool(value)
        elif key == "Sysplause":
            fields["Sysplause"] = _bool(value)
        elif key in ("Hidden", "NoDisplay"):
            hidden = hidden or _bool(value)
        elif key == "Type":
            app_type = value == "Application"
    name, ex, icon = fields.get("Name", ""), fields.get("Exec", ""), fields.get("Icon", "")
    if (hidden or not app_type or not name or not ex or len(name) > MAX_NAME
            or len(icon) > MAX_ICON or len(ex) > MAX_EXEC or "\0" in ex
            or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in name + icon)):
        return None
    return fields


def resolve_icon(icon, root=ROOT):
    if not icon:
        return None
    if icon.startswith(ROOT + "/"):          # absolute under the real root: keep it under ours
        icon = icon[len(ROOT) + 1:]
    elif icon.startswith("/"):
        return icon
    if ".." in icon.split("/"):
        return None
    if not icon.startswith("share/images/"):
        icon = "share/images/" + icon
    return os.path.join(root, icon)


def stamp(root=ROOT):
    """Changes whenever a .desktop file is added, removed or replaced."""
    try:
        return os.stat(os.path.join(root, "applications")).st_mtime_ns
    except OSError:
        return None


def scan(root=ROOT, exclude=(), check_bin=True):
    apps, seen = [], set(exclude) | {STOCK}
    d = os.path.join(root, "applications")
    try:
        names = sorted(os.listdir(d))
    except OSError:
        names = []
    for fn in names:
        if not fn.endswith(".desktop") or len(fn) <= 8:
            continue
        try:
            with open(os.path.join(d, fn), encoding="utf-8", errors="replace") as f:
                fields = parse_desktop(f.read(65536))
        except OSError:
            continue
        if not fields or fields["Exec"] in seen:
            continue
        seen.add(fields["Exec"])
        apps.append(Entry(fields["Name"], fields["Exec"], resolve_icon(fields.get("Icon", ""), root),
                          fields.get("Terminal", False), fields.get("Sysplause", True), fn))
    for name, rel, icon in BUILTINS:
        ex = os.path.join(ROOT, rel)
        if ex not in seen and (not check_bin or os.path.exists(os.path.join(root, rel))):
            seen.add(ex)
            apps.append(Entry(name, ex, os.path.join(root, icon), source="builtin"))
    apps.sort(key=lambda a: a.name.casefold())
    return apps


# ---- the user's own apps --------------------------------------------------------
# The apps built in this workspace are told apart from M5's and other store apps
# by their package Maintainer: the store releases carry the user's GitHub name,
# older builds still carry the AppBuilder's default.

OWN_MAINTAINERS = ("theuncancelable", "CardputerZero-Examples")
DPKG = "/var/lib/dpkg"
_own = (None, frozenset())


def own_execs(root=ROOT, dpkg=DPKG):
    """Exec lines of the installed apps whose package has one of OWN_MAINTAINERS.
    Re-read only when dpkg's status file changes."""
    global _own
    status = os.path.join(dpkg, "status")
    try:
        mtime = os.stat(status).st_mtime_ns
    except OSError:
        return frozenset()
    if _own[0] == mtime:
        return _own[1]
    pkgs, pkg = set(), None
    try:
        with open(status, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("Package: "):
                    pkg = line[9:].strip()
                elif line.startswith("Maintainer: ") and pkg and \
                        line[12:].strip().startswith(OWN_MAINTAINERS):
                    pkgs.add(pkg)
    except OSError:
        return frozenset()
    execs, apps_dir = set(), ROOT + "/applications/"
    for p in pkgs:
        for name in (p + ".list", p + ":arm64.list", p + ":armhf.list", p + ":all.list"):
            try:
                with open(os.path.join(dpkg, "info", name), encoding="utf-8",
                          errors="replace") as f:
                    files = [l.strip() for l in f]
            except OSError:
                continue
            for fn in files:
                if fn.startswith(apps_dir) and fn.endswith(".desktop"):
                    try:
                        with open(os.path.join(root, "applications", os.path.basename(fn)),
                                  encoding="utf-8", errors="replace") as d:
                            fields = parse_desktop(d.read(65536))
                    except OSError:
                        continue
                    if fields:
                        execs.add(fields["Exec"])
            break
    _own = (mtime, frozenset(execs))
    return _own[1]
