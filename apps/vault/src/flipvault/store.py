"""The encrypted vault file, and the wrong-PIN limiter.

Vault file (version 2):

  "FVLT"  version(1)=2  slots length(4)  slots (JSON)  nonce(12)
  AES-256-GCM ciphertext of the JSON body (entries), with its 16-byte tag;
  everything before it is the AEAD's associated data, so slots can't be changed
  without the file failing to open.

A random 32-byte data key encrypts the body. The slots hold that key wrapped
(AES-GCM) once per way in:
  pin   scrypt(PIN) wraps it. Always present: the way back in if a key is lost.
  keys  one per FIDO2 security key: the key's hmac-secret output (from a touch,
        with the vault's fido_salt) through HKDF wraps it.
Changing the PIN re-wraps the data key; the security keys keep working.

Backups (and version-1 vault files) use the simpler version-1 layout:

  "FVLT"  version(1)=1  kdf(1)=1 scrypt  log2 N(1)  r(1)  p(1)  salt(16)  nonce(12)  ciphertext

with the key straight from a passphrase. A version-1 vault file opened with its
PIN is rewritten as version 2.

Every save uses a new random nonce and replaces the file atomically (temp file
in the same folder, mode 600, fsync, rename). The PIN and key outputs are never
kept; the data key lives only while unlocked and is dropped on lock.
Nothing here logs or prints anything secret.
"""

import base64
import json
import os
import secrets
import struct
import time

MAGIC = b"FVLT"
VERSION = 1                      # backups
VERSION2 = 2                     # the vault file
KDF_SCRYPT = 1
LOG2N, R, P = 15, 8, 1           # 32 MB, ~0.5 s on the CM0
HEADER = struct.Struct(">4sBBBBB16s12s")
HEAD2 = struct.Struct(">4sBI")
DIR = os.path.expanduser("~/.local/share/flipvault")
MIN_PIN = 6
BACKUP_LOG2N = 16              # 64 MB for backups
MIN_BACKUP = 10
MAX_SLOTS = 64 * 1024


class WrongPin(Exception):
    pass


class Corrupt(Exception):
    pass


def _derive(pin, salt, log2n, r, p):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=salt, length=32, n=1 << log2n, r=r, p=p).derive(pin.encode("utf-8"))


def _aead(key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(key)


def _fido_kek(output):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=b"flipvault security key").derive(output)


def _b64(b):
    return base64.b64encode(b).decode("ascii")


def _unb64(s):
    return base64.b64decode(s.encode("ascii"))


def _wrap(kek, dek, label):
    nonce = secrets.token_bytes(12)
    return _b64(nonce + _aead(kek).encrypt(nonce, dek, label))


def _unwrap(kek, blob, label):
    from cryptography.exceptions import InvalidTag
    raw = _unb64(blob)
    try:
        return _aead(kek).decrypt(raw[:12], raw[12:], label)
    except InvalidTag:
        raise WrongPin()


def write_private(path, blob):
    """Write blob to path atomically, readable by the owner only."""
    d = os.path.dirname(path) or "."
    os.makedirs(d, mode=0o700, exist_ok=True)
    tmp = os.path.join(d, ".%s.%s.tmp" % (os.path.basename(path), secrets.token_hex(4)))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        dfd = os.open(d, os.O_RDONLY)
        os.fsync(dfd)
        os.close(dfd)
    except OSError:
        pass


def empty_body():
    return {"v": 1, "entries": []}


def _version(blob):
    if len(blob) < 5 or blob[:4] != MAGIC:
        raise Corrupt("not a vault file")
    return blob[4]


def _parse2(blob):
    """(slots, header bytes, nonce, ciphertext) of a version-2 file."""
    if len(blob) < HEAD2.size:
        raise Corrupt("too short")
    magic, ver, n = HEAD2.unpack_from(blob)
    if magic != MAGIC or ver != VERSION2 or n > MAX_SLOTS:
        raise Corrupt("not a version-2 vault")
    end = HEAD2.size + n
    if len(blob) < end + 12 + 16:
        raise Corrupt("too short")
    try:
        slots = json.loads(blob[HEAD2.size:end].decode("utf-8"))
    except ValueError:
        raise Corrupt("bad slots")
    nonce = blob[end:end + 12]
    return slots, blob[:end + 12], nonce, blob[end + 12:]


class Vault:
    def __init__(self, path=None):
        self.path = path or os.path.join(DIR, "vault.bin")
        self.aead = None             # set while unlocked
        self._dek = None             # the data key, while unlocked
        self.slots = None            # how the data key is wrapped
        self.data = None             # the decrypted body while unlocked

    # ---- state

    def exists(self):
        return os.path.exists(self.path)

    @property
    def unlocked(self):
        return self.aead is not None

    def lock(self):
        self.aead = None
        self._dek = None
        if self.data is not None:
            for e in self.data.get("entries", []):
                e.clear()
            self.data.clear()
        self.data = None

    def _read(self):
        with open(self.path, "rb") as f:
            return f.read()

    def read_slots(self):
        """The slots of the file on disk (nothing secret): which keys can open it."""
        try:
            blob = self._read()
            if _version(blob) != VERSION2:
                return {"keys": []}
            return _parse2(blob)[0]
        except (OSError, Corrupt):
            return {"keys": []}

    def keys(self):
        """[(credential id bytes, name)] of the security keys that open the vault."""
        slots = (self.slots if self.unlocked else self.read_slots()) or {}
        return [(_unb64(k["id"]), k.get("name", "KEY")) for k in slots.get("keys", [])]

    def fido_salt(self):
        slots = (self.slots if self.unlocked else self.read_slots()) or {}
        s = slots.get("fido_salt")
        return _unb64(s) if s else None

    # ---- version 1 (backups, old vault files)

    def _seal(self, body, aead, params):
        log2n, r, p, salt = params
        nonce = secrets.token_bytes(12)
        header = HEADER.pack(MAGIC, VERSION, KDF_SCRYPT, log2n, r, p, salt, nonce)
        plain = json.dumps(body, separators=(",", ":")).encode("utf-8")
        return header + aead.encrypt(nonce, plain, header)

    @staticmethod
    def read_header(blob):
        if len(blob) < HEADER.size + 16:
            raise Corrupt("too short")
        magic, ver, kdf, log2n, r, p, salt, nonce = HEADER.unpack_from(blob)
        if magic != MAGIC or ver != VERSION or kdf != KDF_SCRYPT:
            raise Corrupt("not a vault file")
        if not (10 <= log2n <= 20 and 1 <= r <= 16 and 1 <= p <= 4):
            raise Corrupt("bad kdf parameters")
        return (log2n, r, p, salt), nonce

    @classmethod
    def open_blob(cls, blob, pin):
        """(body, aead, params) from a version-1 file's bytes (a backup). Raises WrongPin."""
        from cryptography.exceptions import InvalidTag
        params, nonce = cls.read_header(blob)
        aead = _aead(_derive(pin, params[3], *params[:3]))
        try:
            plain = aead.decrypt(nonce, blob[HEADER.size:], blob[:HEADER.size])
        except InvalidTag:
            raise WrongPin()
        try:
            body = json.loads(plain.decode("utf-8"))
        except ValueError:
            raise Corrupt("bad body")
        return body, aead, params

    # ---- version 2 (the vault file)

    @staticmethod
    def _pin_slot(pin, dek):
        salt = secrets.token_bytes(16)
        kek = _derive(pin, salt, LOG2N, R, P)
        return {"log2n": LOG2N, "r": R, "p": P, "salt": _b64(salt),
                "wrapped": _wrap(kek, dek, b"pin")}

    def _open(self, dek, slots, blob):
        from cryptography.exceptions import InvalidTag
        _, header, nonce, ct = _parse2(blob)
        aead = _aead(dek)
        try:
            plain = aead.decrypt(nonce, ct, header)
        except InvalidTag:
            raise Corrupt("file changed or damaged")
        try:
            body = json.loads(plain.decode("utf-8"))
        except ValueError:
            raise Corrupt("bad body")
        self.data, self.aead, self._dek, self.slots = body, aead, dek, slots

    @staticmethod
    def _pin_unwrap(slots, pin):
        s = slots.get("pin")
        if not s:
            raise Corrupt("no PIN slot")
        if not (10 <= int(s["log2n"]) <= 20 and 1 <= int(s["r"]) <= 16 and 1 <= int(s["p"]) <= 4):
            raise Corrupt("bad kdf parameters")
        kek = _derive(pin, _unb64(s["salt"]), int(s["log2n"]), int(s["r"]), int(s["p"]))
        return _unwrap(kek, s["wrapped"], b"pin")

    def create(self, pin, body=None):
        self._dek = secrets.token_bytes(32)
        self.aead = _aead(self._dek)
        self.slots = {"pin": self._pin_slot(pin, self._dek),
                      "fido_salt": _b64(secrets.token_bytes(32)), "keys": []}
        self.data = body if body is not None else empty_body()
        self.save()

    def unlock(self, pin):
        blob = self._read()
        if _version(blob) == VERSION:            # an old file: open it, then upgrade it
            body, _, _ = self.open_blob(blob, pin)
            self.create(pin, body)
            return
        slots = _parse2(blob)[0]
        self._open(self._pin_unwrap(slots, pin), slots, blob)

    def verify_pin(self, pin):
        """Raises WrongPin unless pin opens the file on disk."""
        blob = self._read()
        if _version(blob) == VERSION:
            self.open_blob(blob, pin)
        else:
            self._pin_unwrap(_parse2(blob)[0], pin)

    def unlock_key(self, cred_id, output):
        """Open with a security key's hmac-secret output for credential cred_id."""
        blob = self._read()
        slots = _parse2(blob)[0]
        for k in slots.get("keys", []):
            if _unb64(k["id"]) == cred_id:
                dek = _unwrap(_fido_kek(output), k["wrapped"], b"key" + cred_id)
                self._open(dek, slots, blob)
                return
        raise WrongPin()

    def save(self):
        assert self.unlocked
        slots = json.dumps(self.slots, separators=(",", ":")).encode("utf-8")
        nonce = secrets.token_bytes(12)
        header = HEAD2.pack(MAGIC, VERSION2, len(slots)) + slots + nonce
        plain = json.dumps(self.data, separators=(",", ":")).encode("utf-8")
        write_private(self.path, header + self.aead.encrypt(nonce, plain, header))

    def change_pin(self, pin):
        assert self.unlocked
        self.slots["pin"] = self._pin_slot(pin, self._dek)
        self.save()

    def add_key(self, cred_id, output, name):
        assert self.unlocked
        self.slots["keys"] = [k for k in self.slots.get("keys", []) if _unb64(k["id"]) != cred_id]
        self.slots["keys"].append({"id": _b64(cred_id), "name": name, "added": int(time.time()),
                                   "wrapped": _wrap(_fido_kek(output), self._dek, b"key" + cred_id)})
        self.save()

    def remove_key(self, cred_id):
        assert self.unlocked
        self.slots["keys"] = [k for k in self.slots.get("keys", []) if _unb64(k["id"]) != cred_id]
        self.save()

    def export(self, path, passphrase):
        """An encrypted copy for backup, under its own (long) passphrase and salt,
        with a heavier scrypt: the file leaves the device, so a short PIN won't do."""
        assert self.unlocked
        params = (BACKUP_LOG2N, R, P, secrets.token_bytes(16))
        aead = _aead(_derive(passphrase, params[3], *params[:3]))
        write_private(path, self._seal(self.data, aead, params))

    def restore(self, path, passphrase):
        """Replace the open vault's entries with a backup's (keeps this vault's PIN and keys)."""
        assert self.unlocked
        with open(path, "rb") as f:
            body, _, _ = self.open_blob(f.read(), passphrase)
        self.data = body
        self.save()

    # ---- entries

    @property
    def entries(self):
        return self.data["entries"] if self.data else []

    def add(self, entry):
        entry = dict(entry)
        entry["id"] = secrets.token_hex(6)
        entry["added"] = int(time.time())
        self.data["entries"].append(entry)
        self.save()
        return entry

    def update(self, entry, **changes):
        entry.update(changes)
        self.save()

    def remove(self, entry):
        self.data["entries"] = [e for e in self.data["entries"] if e.get("id") != entry.get("id")]
        self.save()


# ---- wrong PINs ----------------------------------------------------------------------

FREE_TRIES = 3          # then 30 s, 60 s, 2 min ... up to an hour between tries


class Limiter:
    """Counts wrong PINs in a small file (no secrets), so quitting doesn't reset it."""

    def __init__(self, path=None, clock=time.time):
        self.path = path or os.path.join(DIR, "attempts.json")
        self.clock = clock

    def _load(self):
        try:
            with open(self.path) as f:
                d = json.load(f)
            return int(d.get("fails", 0)), float(d.get("until", 0))
        except (OSError, ValueError):
            return 0, 0.0

    def _save(self, fails, until):
        write_private(self.path, json.dumps({"fails": fails, "until": until}).encode())

    def wait(self):
        """Seconds until the next try is allowed (0: now)."""
        fails, until = self._load()
        left = until - self.clock()
        if left > 3600 + 60:         # the clock went backwards a lot: cap it
            left = 3600
        return max(0, int(left + 0.999))

    def fails(self):
        return self._load()[0]

    def failed(self):
        fails, _ = self._load()
        fails += 1
        delay = 0 if fails < FREE_TRIES else min(3600, 30 * 2 ** (fails - FREE_TRIES))
        self._save(fails, self.clock() + delay)
        return delay

    def ok(self):
        if self._load() != (0, 0.0):
            self._save(0, 0.0)
