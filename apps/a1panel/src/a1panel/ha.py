"""Home Assistant connection: live states over the WebSocket API, actions over REST.

It tries each configured URL in order (the direct LAN address first, then the
public one). While connected to a later URL it checks the earlier ones every
minute and moves back to the faster route when one answers.
"""

import json
import socket
import threading
import time
import urllib.parse
import urllib.request

import websocket


def _ws_url(url):
    u = urllib.parse.urlsplit(url)
    scheme = "wss" if u.scheme == "https" else "ws"
    return "%s://%s%s/api/websocket" % (scheme, u.netloc, u.path.rstrip("/"))


def _reachable(url, timeout):
    u = urllib.parse.urlsplit(url)
    port = u.port or (443 if u.scheme == "https" else 80)
    try:
        with socket.create_connection((u.hostname, port), timeout=timeout):
            return True
    except OSError:
        return False


class HomeAssistant:
    def __init__(self, urls, token, on_change):
        self.urls = [u.rstrip("/") for u in urls]
        self.token = token
        self.on_change = on_change
        self.states = {}
        self.registry = []
        self.ready = False          # first full state snapshot received
        self.url = None             # URL currently in use
        self.route = None           # "lan" for the first URL, "web" for later ones
        self.error = "CONNECTING"
        self._ws = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    # ---- connection -------------------------------------------------------

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop.set()
        ws = self._ws
        if ws:
            try:
                ws.close()
            except Exception:
                pass

    def _pick_url(self):
        for i, url in enumerate(self.urls):
            # The LAN address gets a short timeout so away-from-home starts fast.
            if _reachable(url, 1.5 if i == 0 and len(self.urls) > 1 else 6):
                return i, url
        return None, None

    def _run(self):
        backoff = 2
        while not self._stop.is_set():
            i, url = self._pick_url()
            if url is None:
                self._set_error("NO CONNECTION")
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 30)
                continue
            try:
                self._session(i, url)
                backoff = 2
            except _AuthError:
                self._set_error("TOKEN REJECTED")
                self._stop.wait(60)
            except Exception as e:  # network drop, timeout, HA restart
                self._set_error("RECONNECTING")
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 30)
            finally:
                self._ws = None

    def _set_error(self, msg):
        self.error = msg
        self.on_change(None)

    def _session(self, index, url):
        ws = websocket.create_connection(_ws_url(url), timeout=10)
        self._ws = ws
        try:
            json.loads(ws.recv())  # auth_required
            ws.send(json.dumps({"type": "auth", "access_token": self.token}))
            if json.loads(ws.recv()).get("type") != "auth_ok":
                raise _AuthError()
            ws.send(json.dumps({"id": 1, "type": "get_states"}))
            ws.send(json.dumps({"id": 2, "type": "config/entity_registry/list"}))
            ws.send(json.dumps({"id": 3, "type": "subscribe_events", "event_type": "state_changed"}))
            self.url, self.route = url, ("lan" if index == 0 and len(self.urls) > 1 else "web")
            self.error = None
            got_states = got_registry = False
            next_probe = time.monotonic() + 60
            ws.settimeout(20)
            while not self._stop.is_set():
                try:
                    msg = json.loads(ws.recv())
                except websocket.WebSocketTimeoutException:
                    ws.send(json.dumps({"id": int(time.time()), "type": "ping"}))
                    msg = None
                if msg:
                    mid, mtype = msg.get("id"), msg.get("type")
                    if mtype == "result" and mid == 1 and msg.get("success"):
                        with self._lock:
                            self.states = {s["entity_id"]: s for s in msg["result"]}
                        got_states = True
                    elif mtype == "result" and mid == 2:
                        self.registry = msg.get("result") or [] if msg.get("success") else []
                        got_registry = True
                    elif mtype == "event":
                        data = msg["event"].get("data") or {}
                        eid, new = data.get("entity_id"), data.get("new_state")
                        if eid:
                            with self._lock:
                                if new is None:
                                    self.states.pop(eid, None)
                                else:
                                    self.states[eid] = new
                            if self.ready:
                                self.on_change(eid)
                    if got_states and got_registry and not self.ready:
                        self.ready = True
                        self.on_change(None)
                # On the slower route, move back to the LAN when it's reachable again.
                if index > 0 and time.monotonic() > next_probe:
                    next_probe = time.monotonic() + 60
                    if _reachable(self.urls[0], 1.5):
                        return
        finally:
            try:
                ws.close()
            except Exception:
                pass

    def snapshot(self):
        with self._lock:
            return dict(self.states)

    def fetch(self, path, timeout=10):
        """GET a path on the current Home Assistant URL (e.g. a camera snapshot)."""
        if not self.url:
            raise OSError("not connected")
        req = urllib.request.Request(self.url + path, headers={"Authorization": "Bearer " + self.token})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    # ---- actions ------------------------------------------------------------

    def call_service(self, domain, service, data, done=None):
        """Call a service in the background; done(ok, message) runs when finished."""
        def go():
            ok, msg = False, "NOT CONNECTED"
            if self.url:
                req = urllib.request.Request(
                    "%s/api/services/%s/%s" % (self.url, domain, service),
                    data=json.dumps(data).encode(), method="POST",
                    headers={"Authorization": "Bearer " + self.token,
                             "Content-Type": "application/json"})
                try:
                    with urllib.request.urlopen(req, timeout=10):
                        ok, msg = True, "OK"
                except Exception as e:
                    msg = "FAILED: %s" % getattr(e, "code", type(e).__name__)
            if done:
                done(ok, msg)
        threading.Thread(target=go, daemon=True).start()


class _AuthError(Exception):
    pass
