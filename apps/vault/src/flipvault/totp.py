"""TOTP codes (RFC 6238 / RFC 4226), base32 secrets, otpauth:// URIs and the
password generator. Standard library only."""

import base64
import hashlib
import hmac
import secrets
import string
import struct
import time
import urllib.parse

ALGOS = {"SHA1": hashlib.sha1, "SHA256": hashlib.sha256, "SHA512": hashlib.sha512}


class BadSecret(ValueError):
    pass


def clean_b32(s):
    """A typed base32 secret: spaces, dashes and case don't matter, padding optional."""
    s = "".join(ch for ch in s if ch not in " -\t\n").upper().rstrip("=")
    if not s:
        raise BadSecret("EMPTY SECRET")
    bad = set(s) - set("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567")
    if bad:
        raise BadSecret("NOT BASE32 (A-Z, 2-7)")
    try:
        key = base64.b32decode(s + "=" * (-len(s) % 8))
    except Exception:
        raise BadSecret("NOT BASE32")
    if len(key) < 10:
        raise BadSecret("SECRET TOO SHORT")
    return s


def hotp(key, counter, digits=6, algo="SHA1"):
    mac = hmac.new(key, struct.pack(">Q", counter), ALGOS[algo]).digest()
    off = mac[-1] & 0x0F
    n = struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF
    return str(n % 10 ** digits).zfill(digits)


def code(entry, now=None):
    """(code, seconds left) for a TOTP entry dict: secret, digits, algo, period."""
    now = time.time() if now is None else now
    period = int(entry.get("period") or 30)
    s = entry["secret"]
    key = base64.b32decode(s + "=" * (-len(s) % 8))
    c = hotp(key, int(now // period), int(entry.get("digits") or 6), entry.get("algo") or "SHA1")
    return c, period - (now % period)


def grouped(c):
    """123456 -> '123 456', 12345678 -> '1234 5678'."""
    h = len(c) // 2
    return c[:h] + " " + c[h:]


# ---- otpauth:// ------------------------------------------------------------------

def parse_uri(uri):
    """An otpauth://totp/... URI -> entry dict. Raises BadSecret."""
    u = urllib.parse.urlparse(uri.strip())
    if u.scheme != "otpauth":
        raise BadSecret("NOT AN OTPAUTH LINK")
    if u.netloc.lower() != "totp":
        raise BadSecret("ONLY TOTP IS SUPPORTED")
    q = {k.lower(): v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
    label = urllib.parse.unquote(u.path.lstrip("/"))
    issuer = q.get("issuer", "")
    account = label
    if ":" in label:
        li, account = label.split(":", 1)
        issuer = issuer or li
    account = account.strip()
    algo = (q.get("algorithm") or "SHA1").upper()
    if algo not in ALGOS:
        raise BadSecret("UNKNOWN ALGORITHM")
    digits = int(q.get("digits") or 6)
    if digits not in (6, 7, 8):
        raise BadSecret("BAD DIGITS")
    period = int(q.get("period") or 30)
    if not 1 <= period <= 300:
        raise BadSecret("BAD PERIOD")
    return {"kind": "totp", "name": (issuer or account or "CODE").strip(), "account": account,
            "issuer": issuer, "secret": clean_b32(q.get("secret", "")), "digits": digits,
            "algo": algo, "period": period}


def make_uri(e):
    label = urllib.parse.quote(((e.get("issuer") or e["name"]) + ":" + (e.get("account") or "")).rstrip(":"))
    q = {"secret": e["secret"], "issuer": e.get("issuer") or e["name"]}
    if (e.get("algo") or "SHA1") != "SHA1":
        q["algorithm"] = e["algo"]
    if int(e.get("digits") or 6) != 6:
        q["digits"] = str(e["digits"])
    if int(e.get("period") or 30) != 30:
        q["period"] = str(e["period"])
    return "otpauth://totp/%s?%s" % (label, urllib.parse.urlencode(q, quote_via=urllib.parse.quote))


def find_uris(text):
    """Every otpauth:// URI in a text file (one per line, or anywhere in a line)."""
    out = []
    for word in text.split():
        if word.lower().startswith("otpauth://"):
            out.append(word)
    return out


# ---- passwords -----------------------------------------------------------------------

SYMBOLS = "!#%+-=?@_."          # typeable on any US/UK layout, shell- and form-friendly


def generate(length=20, symbols=True):
    """A random password with at least one lower, upper, digit (and symbol)."""
    pools = [string.ascii_lowercase, string.ascii_uppercase, string.digits]
    if symbols:
        pools.append(SYMBOLS)
    alphabet = "".join(pools)
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if all(any(ch in p for ch in pw) for p in pools):
            return pw
