"""Where codes come from: saved items, the current Wi-Fi network, device info.

The Wi-Fi password is only ever put into the join-code text; it is never
logged, shown or saved. Errors about it say what failed, never the value.
"""

import getpass
import json
import os
import socket
import subprocess
import time

from . import qr

DATA = os.path.expanduser("~/.local/share/flipqr")


# ---- saved items -------------------------------------------------------------------

class Saved:
    """Codes the user kept: ~/.local/share/flipqr/saved.json, newest first."""

    def __init__(self, folder=DATA):
        self.path = os.path.join(folder, "saved.json")

    def load(self):
        try:
            with open(self.path) as f:
                items = json.load(f)
            return [i for i in items if isinstance(i, dict) and i.get("text")]
        except (OSError, ValueError):
            return []

    def _write(self, items):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(items, f, indent=1, ensure_ascii=False)
        os.replace(tmp, self.path)

    def add(self, text, title=None):
        items = [i for i in self.load() if i["text"] != text]
        items.insert(0, {"text": text, "title": title or "", "t": int(time.time())})
        self._write(items)

    def remove(self, text):
        self._write([i for i in self.load() if i["text"] != text])

    def has(self, text):
        return any(i["text"] == text for i in self.load())


# ---- Wi-Fi -------------------------------------------------------------------------

def _nmcli(*args, sudo=False):
    cmd = (["sudo", "-n"] if sudo else []) + ["nmcli"] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
    if r.returncode:
        raise OSError("nmcli failed (%d)" % r.returncode)     # no output: it may hold the secret
    return r.stdout


def _split(line):
    """One `nmcli -t` line into fields (':' separates, '\\:' is a literal colon)."""
    out, cur, esc = [], "", False
    for ch in line:
        if esc:
            cur, esc = cur + ch, False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return out + [cur]


class Wifi:
    """The Wi-Fi connection in use. Fields: name, ssid, security, hidden.
    The password is read only by join_code()."""

    def __init__(self, name, ssid, security, hidden):
        self.name, self.ssid, self.security, self.hidden = name, ssid, security, hidden

    def join_code(self):
        """The WIFI: text, password included (asks NetworkManager for it, with
        sudo -n if the user can't read it directly)."""
        if self.security == "EAP":
            raise OSError("enterprise Wi-Fi has no join code")
        pw = ""
        if self.security != "nopass":
            for sudo in (False, True):
                try:
                    pw = _nmcli("-s", "-g", "802-11-wireless-security.psk"
                                if self.security == "WPA" else "802-11-wireless-security.wep-key0",
                                "connection", "show", self.name, sudo=sudo).rstrip("\n")
                except (OSError, subprocess.SubprocessError):
                    pw = ""
                if pw:
                    break
            if not pw:
                raise OSError("can't read the Wi-Fi password")
        return qr.wifi(self.ssid, pw, self.security, self.hidden)


def current_wifi():
    """The active Wi-Fi connection, or None (no Wi-Fi, or no NetworkManager)."""
    try:
        out = _nmcli("-t", "-f", "NAME,TYPE", "connection", "show", "--active")
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        f = _split(line)
        if len(f) >= 2 and f[1] == "802-11-wireless":
            name = f[0]
            try:
                ssid, hidden, mgmt = (_nmcli("-g", "802-11-wireless.ssid,802-11-wireless.hidden,"
                                             "802-11-wireless-security.key-mgmt",
                                             "connection", "show", name).splitlines() + ["", "", ""])[:3]
            except (OSError, subprocess.SubprocessError):
                return None
            mgmt = mgmt.strip()
            security = ("WPA" if mgmt in ("wpa-psk", "sae", "wpa-psk-sha256")
                        else "EAP" if mgmt.startswith("wpa-eap")    # enterprise: no join code
                        else "WEP" if mgmt == "none" else "nopass")
            return Wifi(name, ssid.replace("\\:", ":") or name, security, hidden.strip() == "yes")
    return None


# ---- device info ---------------------------------------------------------------------

def ip_address():
    """The address others on the network reach this device at (no traffic is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def device_items(ip=None, user=None, host=None):
    """(label, text) codes about this device."""
    ip = ip or ip_address()
    user = user or getpass.getuser()
    host = host or socket.gethostname()
    if not ip:
        return [("HOSTNAME", host)]
    items = [("SSH", "ssh %s@%s" % (user, ip)),
             ("IP ADDRESS", ip),
             ("ZERODESK", "https://%s:8443" % ip),
             ("HOSTNAME", host)]
    return items
