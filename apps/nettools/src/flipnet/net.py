"""The network tools behind the screens. Standard library plus nmcli / ip,
which Debian on the CardputerZero already has.

ICMP uses unprivileged datagram sockets (net.ipv4.ping_group_range allows
every group on the device), so neither Ping nor the LAN sweep needs root.
"""

import ipaddress
import json
import os
import select
import socket
import struct
import subprocess
import threading
import time
import urllib.request

UA = "flipnet/0.1 (CardputerZero)"
SPEED_URL = "https://speed.cloudflare.com/__down?bytes=%d"     # Cloudflare's speed test, no account
SPEED_CAP = 20 * 1000 * 1000                                  # bytes: stated on screen
SPEED_SECONDS = 15
TRACE_URL = "https://www.cloudflare.com/cdn-cgi/trace"         # public IP, on request only

COMMON_PORTS = [21, 22, 23, 25, 53, 80, 110, 139, 143, 443, 445, 554, 631, 993,
                1883, 3306, 3389, 5000, 5900, 8000, 8080, 8123, 8443, 9100]
MAX_PORTS = 128
SERVICES = {1883: "mqtt", 8123: "home-asst", 8443: "https-alt", 9100: "printer", 5000: "upnp",
            8000: "http-alt", 554: "rtsp", 631: "ipp", 5900: "vnc", 3389: "rdp"}


def sh(args, timeout=10):
    """stdout of a command, or None if it failed or isn't there."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def sh_json(args, timeout=5):
    out = sh(args, timeout)
    try:
        return json.loads(out) if out else []
    except ValueError:
        return []


def split_terse(line):
    """One line of nmcli -t: fields split on ':' with '\\:' escaped."""
    out, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


# ---- Wi-Fi ---------------------------------------------------------------------

def band(freq):
    if not freq:
        return ""
    return "2G" if freq < 3000 else "5G" if freq < 5925 else "6G"


def short_security(sec):
    s = (sec or "").upper().split()
    if not s or s == ["--"]:
        return "OPEN"
    if "802.1X" in s:
        return "ENT"
    for k in ("WPA3", "WPA2", "WPA1", "WEP"):
        if k in s:
            return "WPA" if k == "WPA1" else k
    return s[-1][:4]


def signal_bars(pct):
    if pct is None:
        return 0
    return 4 if pct >= 75 else 3 if pct >= 50 else 2 if pct >= 30 else 1 if pct >= 10 else 0


def wifi_scan(rescan=True):
    """Nearby networks, strongest first: ssid, bssid, chan, freq, band, signal (%), security."""
    f = "IN-USE,SSID,BSSID,CHAN,FREQ,SIGNAL,SECURITY"
    out = None
    if rescan:
        out = sh(["nmcli", "-t", "-f", f, "dev", "wifi", "list", "--rescan", "yes"], timeout=25)
    if out is None:
        out = sh(["nmcli", "-t", "-f", f, "dev", "wifi", "list", "--rescan", "no"], timeout=10)
    if out is None:
        return None
    nets = []
    for line in out.splitlines():
        p = split_terse(line)
        if len(p) < 7:
            continue
        use, ssid, bssid, chan, freq, sig, sec = p[:7]
        try:
            fq = int(freq.split()[0])
        except (ValueError, IndexError):
            fq = 0
        nets.append({"in_use": use.strip() == "*", "ssid": ssid, "bssid": bssid.upper(),
                     "chan": int(chan) if chan.isdigit() else 0, "freq": fq, "band": band(fq),
                     "signal": int(sig) if sig.isdigit() else 0, "security": sec.strip() or "--",
                     "sec": short_security(sec)})
    nets.sort(key=lambda n: (not n["in_use"], -n["signal"]))
    return nets


def wifi_device():
    out = sh(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "dev"]) or ""
    for line in out.splitlines():
        p = split_terse(line)
        if len(p) >= 3 and p[1] == "wifi":
            return p[0]
    return None


def rssi(dev):
    """dBm from /proc/net/wireless, or None."""
    try:
        with open("/proc/net/wireless") as f:
            for line in f:
                if line.strip().startswith(dev + ":"):
                    return int(float(line.split()[3]))
    except (OSError, ValueError, IndexError):
        pass
    return None


def link_info():
    """The current Wi-Fi connection: ssid, ip, gateway, dns, rssi, signal, bssid, chan..."""
    dev = wifi_device()
    if not dev:
        return {"dev": None}
    out = sh(["nmcli", "-t", "dev", "show", dev]) or ""
    kv = {}
    for line in out.splitlines():
        k, _, v = line.partition(":")
        kv[k] = v.replace("\\:", ":")
    info = {"dev": dev, "ssid": kv.get("GENERAL.CONNECTION") or None,
            "state": kv.get("GENERAL.STATE", ""), "mac": kv.get("GENERAL.HWADDR", "").upper(),
            "ip": kv.get("IP4.ADDRESS[1]") or None, "gateway": kv.get("IP4.GATEWAY") or None,
            "dns": [v for k, v in sorted(kv.items()) if k.startswith("IP4.DNS[")],
            "rssi": rssi(dev)}
    if info["ssid"] == "--":
        info["ssid"] = None
    for n in wifi_scan(rescan=False) or []:
        if n["in_use"]:
            info.update(bssid=n["bssid"], chan=n["chan"], freq=n["freq"], band=n["band"],
                        signal=n["signal"], security=n["security"])
            break
    return info


# ---- addresses -------------------------------------------------------------------

def interfaces():
    """[{name, state, mac, ipv4: [cidr], ipv6: [cidr]}] without lo."""
    out = []
    for i in sh_json(["ip", "-j", "addr", "show"]):
        if i.get("ifname") == "lo":
            continue
        out.append({"name": i.get("ifname"), "state": i.get("operstate", "?"),
                    "mac": (i.get("address") or "").upper(),
                    "ipv4": ["%s/%s" % (a["local"], a["prefixlen"]) for a in i.get("addr_info", [])
                             if a.get("family") == "inet"],
                    "ipv6": ["%s/%s" % (a["local"], a["prefixlen"]) for a in i.get("addr_info", [])
                             if a.get("family") == "inet6"]})
    return out


def default_route():
    for r in sh_json(["ip", "-j", "-4", "route", "show", "default"]):
        return {"gateway": r.get("gateway"), "dev": r.get("dev")}
    return {}


def lan():
    """The network the default route is on: dev, own ip, net (cidr), gateway."""
    r = default_route()
    if not r.get("dev"):
        return None
    for i in interfaces():
        if i["name"] == r["dev"] and i["ipv4"]:
            iface = ipaddress.ip_interface(i["ipv4"][0])
            return {"dev": r["dev"], "ip": str(iface.ip), "net": str(iface.network),
                    "gateway": r.get("gateway"), "mac": i["mac"]}
    return None


def neighbours(dev=None):
    """{ip: mac} from the kernel's ARP table (entries that answered)."""
    args = ["ip", "-j", "-4", "neigh", "show"] + (["dev", dev] if dev else [])
    out = {}
    for n in sh_json(args):
        state = n.get("state") or []
        if n.get("lladdr") and not ({"FAILED", "INCOMPLETE"} & set(state)):
            out[n["dst"]] = n["lladdr"].upper()
    return out


def public_ip():
    """{ip, loc, colo} from Cloudflare's trace page (asked only when the user presses)."""
    req = urllib.request.Request(TRACE_URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=8) as r:
        kv = dict(line.split("=", 1) for line in r.read(4096).decode().splitlines() if "=" in line)
    return {"ip": kv.get("ip"), "loc": kv.get("loc"), "colo": kv.get("colo")}


def resolve(host):
    return socket.getaddrinfo(host, None, socket.AF_INET)[0][4][0]


def reverse_names(ips, deadline=3.0):
    """{ip: hostname} for those that resolve within the deadline (daemon threads)."""
    names = {}

    def one(ip):
        try:
            names[ip] = socket.gethostbyaddr(ip)[0]
        except (OSError, UnicodeError):
            pass
    threads = [threading.Thread(target=one, args=(ip,), daemon=True) for ip in ips]
    for t in threads:
        t.start()
    end = time.monotonic() + deadline
    for t in threads:
        t.join(max(0.0, end - time.monotonic()))
    return dict(names)


# ---- ICMP ----------------------------------------------------------------------------

def _csum(b):
    if len(b) % 2:
        b += b"\0"
    s = sum(struct.unpack("!%dH" % (len(b) // 2), b))
    s = (s >> 16) + (s & 0xFFFF)
    s += s >> 16
    return ~s & 0xFFFF


def echo_packet(seq, size=24):
    payload = b"flipnet!".ljust(size, b".")
    c = _csum(struct.pack("!BBHHH", 8, 0, 0, 0, seq) + payload)
    return struct.pack("!BBHHH", 8, 0, c, 0, seq) + payload


def icmp_socket():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)
    s.setblocking(False)
    return s


def parse_reply(data):
    """(type, seq) of an ICMP message; strips an IP header if the OS left one (macOS)."""
    if len(data) >= 20 and data[0] >> 4 == 4:
        data = data[(data[0] & 15) * 4:]
    if len(data) < 8:
        return None
    t, _, _, _, seq = struct.unpack("!BBHHH", data[:8])
    return t, seq


def _recv(sock):
    try:
        data, addr = sock.recvfrom(2048)
    except (BlockingIOError, InterruptedError):
        return None
    except OSError:          # an error queued for an earlier packet (host unreachable)
        return None
    p = parse_reply(data)
    if p and p[0] == 0:
        return addr[0], p[1]
    return None


class PingSession:
    """Pings one host once a second in a thread: history of rtt ms (None = lost)."""

    KEEP = 150

    def __init__(self, host, on_change=lambda: None, interval=1.0, timeout=1.0):
        self.host, self.on_change = host, on_change
        self.interval, self.timeout = interval, timeout
        self.ip = None
        self.error = None
        self.hist = []
        self.sent = self.recv = 0
        self.min = self.max = None
        self.total = 0.0
        self.paused = False
        self.stop = threading.Event()

    def reset(self):
        self.hist, self.sent, self.recv, self.min, self.max, self.total = [], 0, 0, None, None, 0.0

    @property
    def avg(self):
        return self.total / self.recv if self.recv else None

    @property
    def loss(self):
        return 100.0 * (self.sent - self.recv) / self.sent if self.sent else 0.0

    def record(self, rtt):
        self.sent += 1
        if rtt is not None:
            self.recv += 1
            self.total += rtt
            self.min = rtt if self.min is None else min(self.min, rtt)
            self.max = rtt if self.max is None else max(self.max, rtt)
        self.hist = (self.hist + [rtt])[-self.KEEP:]

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
        return self

    def run(self):
        try:
            self.ip = resolve(self.host)
        except (OSError, UnicodeError):
            self.error = "CAN'T FIND HOST"
            self.on_change()
            return
        try:
            sock = icmp_socket()
        except OSError as e:
            self.error = "NO ICMP: %s" % e.strerror
            self.on_change()
            return
        seq = 0
        try:
            while not self.stop.is_set():
                if self.paused:
                    self.stop.wait(0.2)
                    continue
                seq = (seq + 1) & 0xFFFF
                t0 = time.monotonic()
                rtt = self._one(sock, seq, t0)
                if self.stop.is_set():
                    break
                if not self.paused:
                    self.record(rtt)
                    self.error = None
                    self.on_change()
                self.stop.wait(max(0.0, t0 + self.interval - time.monotonic()))
        finally:
            sock.close()

    def _one(self, sock, seq, t0):
        while _recv(sock):           # drop late replies
            pass
        try:
            sock.sendto(echo_packet(seq), (self.ip, 0))
        except OSError as e:
            self.error = (e.strerror or "SEND FAILED").upper()
            return None
        end = t0 + self.timeout
        while not self.stop.is_set():
            left = end - time.monotonic()
            if left <= 0:
                return None
            r, _, _ = select.select([sock], [], [], left)
            if not r:
                return None
            got = _recv(sock)
            if got and got[0] == self.ip and got[1] == seq:
                return (time.monotonic() - t0) * 1000.0
        return None


def sweep_hosts(net, own_ip):
    """The addresses a sweep covers: the subnet, or the /24 around us if it's bigger."""
    n = ipaddress.ip_network(net, strict=False)
    if n.prefixlen < 24:
        n = ipaddress.ip_network("%s/24" % own_ip, strict=False)
    return str(n), [str(h) for h in n.hosts()]


def ping_sweep(hosts, rounds=2, progress=lambda done, total, alive: None, stop=None, gap=0.004):
    """{ip: rtt ms} of the hosts that answered an echo. About 250 packets a second."""
    sock = icmp_socket()
    alive, sent = {}, {}
    total = len(hosts) * rounds
    done = 0
    try:
        for r in range(rounds):
            for i, h in enumerate(hosts):
                if stop is not None and stop.is_set():
                    return alive
                done += 1
                if h in alive:
                    continue
                seq = r * 1024 + i
                try:
                    sock.sendto(echo_packet(seq), (h, 0))
                    sent[seq] = (h, time.monotonic())
                except OSError:
                    pass
                _drain(sock, sent, alive)
                time.sleep(gap)
                if i % 16 == 0:
                    progress(done, total, len(alive))
            end = time.monotonic() + 1.2
            while time.monotonic() < end:
                r_, _, _ = select.select([sock], [], [], max(0.0, end - time.monotonic()))
                if r_:
                    _drain(sock, sent, alive)
            progress(done, total, len(alive))
    finally:
        sock.close()
    return alive


def _drain(sock, sent, alive):
    while True:
        got = _recv(sock)
        if not got:
            return
        ip, seq = got
        s = sent.get(seq)
        if s and s[0] == ip and ip not in alive:
            alive[ip] = (time.monotonic() - s[1]) * 1000.0


def home_status(home_lans, net, gw_mac):
    """'home' (a known LAN with its router), 'pin' (known subnet, router not pinned
    yet: trust it this first time) or 'other'."""
    for e in home_lans or []:
        if e.get("net") == net:
            if not e.get("gw_mac"):
                return "pin"
            if gw_mac and e["gw_mac"].upper() == gw_mac.upper():
                return "home"
    return "other"


def gateway_mac(gw, dev=None):
    """The router's MAC: from the ARP table, after one ping if it isn't there yet."""
    if not gw:
        return None
    mac = neighbours(dev).get(gw)
    if mac:
        return mac
    s = PingSession(gw, timeout=0.8)
    try:
        s.ip = gw
        sock = icmp_socket()
        s._one(sock, 1, time.monotonic())
        sock.close()
    except OSError:
        pass
    return neighbours(dev).get(gw)


def lan_devices(info, do_sweep=True, progress=lambda *a: None, stop=None):
    """IP, MAC and hostname of everything on the LAN: ARP table, plus a ping sweep."""
    alive = {}
    net, hosts = sweep_hosts(info["net"], info["ip"])
    if do_sweep:
        alive = ping_sweep(hosts, progress=progress, stop=stop)
        time.sleep(0.3)                          # late ARP answers
    neigh = neighbours(info["dev"])
    netobj = ipaddress.ip_network(info["net"], strict=False)
    ips = set(alive) | {ip for ip in neigh if ipaddress.ip_address(ip) in netobj}
    ips.add(info["ip"])
    names = reverse_names(sorted(ips))
    devs = []
    for ip in ips:
        d = {"ip": ip, "mac": neigh.get(ip, ""), "name": names.get(ip, ""),
             "rtt": alive.get(ip), "tag": ""}
        if ip == info["ip"]:
            d.update(mac=info.get("mac", ""), name=socket.gethostname(), tag="ME")
        elif ip == info.get("gateway"):
            d["tag"] = "GW"
        devs.append(d)
    devs.sort(key=lambda d: ipaddress.ip_address(d["ip"]))
    return {"net": net, "swept": do_sweep, "devices": devs}


# ---- ports ------------------------------------------------------------------------------

def parse_ports(spec):
    """'22,80,8000-8010' or 'common' -> sorted ports. ValueError with a short reason."""
    s = (spec or "").strip().lower()
    if not s or s == "common":
        return list(COMMON_PORTS)
    ports = set()
    for part in s.replace(" ", ",").split(","):
        if not part:
            continue
        a, dash, b = part.partition("-")
        if not a.isdigit() or (dash and not b.isdigit()):
            raise ValueError("NOT A PORT: %s" % part)
        lo, hi = int(a), int(b) if dash else int(a)
        if not (1 <= lo <= hi <= 65535):
            raise ValueError("PORTS ARE 1-65535")
        ports.update(range(lo, hi + 1))
        if len(ports) > MAX_PORTS:
            raise ValueError("AT MOST %d PORTS" % MAX_PORTS)
    if not ports:
        raise ValueError("NO PORTS")
    return sorted(ports)


def service(port):
    if port in SERVICES:
        return SERVICES[port]
    try:
        return socket.getservbyport(port, "tcp")
    except OSError:
        return ""


def check_port(ip, port, timeout=1.5):
    """('open' | 'closed' | 'silent' | 'error', ms)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    t0 = time.monotonic()
    try:
        s.connect((ip, port))
        return "open", (time.monotonic() - t0) * 1000.0
    except ConnectionRefusedError:
        return "closed", (time.monotonic() - t0) * 1000.0
    except socket.timeout:
        return "silent", None
    except OSError:
        return "error", None
    finally:
        s.close()


def check_ports(ip, ports, on_result, stop=None, workers=16):
    queue = list(ports)
    lock = threading.Lock()

    def worker():
        while not (stop is not None and stop.is_set()):
            with lock:
                if not queue:
                    return
                p = queue.pop(0)
            on_result(p, *check_port(ip, p))
    ts = [threading.Thread(target=worker, daemon=True) for _ in range(min(workers, len(ports)))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()


# ---- speed --------------------------------------------------------------------------------

def speed_test(on_sample, stop=None, cap=SPEED_CAP, max_s=SPEED_SECONDS):
    """Download up to cap bytes from Cloudflare; on_sample(mbps, bytes, seconds) every 0.25 s.
    Returns {mbps, peak, bytes, seconds, ttfb_ms}."""
    req = urllib.request.Request(SPEED_URL % cap, headers={"User-Agent": UA})
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=10) as r:
        ttfb = (time.monotonic() - t0) * 1000.0
        start = last = time.monotonic()
        total = last_total = 0
        peak = 0.0
        while total < cap and time.monotonic() - start < max_s:
            if stop is not None and stop.is_set():
                break
            b = r.read1(65536)
            if not b:
                break
            total += len(b)
            now = time.monotonic()
            if now - last >= 0.25:
                mbps = (total - last_total) * 8 / (now - last) / 1e6
                peak = max(peak, mbps)
                on_sample(mbps, total, now - start)
                last, last_total = now, total
        secs = max(1e-6, time.monotonic() - start)
    return {"mbps": total * 8 / secs / 1e6, "peak": peak, "bytes": total, "seconds": secs,
            "ttfb_ms": ttfb}


def hostname():
    return socket.gethostname()


def is_device():
    return os.path.exists("/sys/class/graphics/fb0")
