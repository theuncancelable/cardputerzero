"""Vault tests: RFC 6238 vectors, the encrypted file, the wrong-PIN limiter,
otpauth links, the password generator and the USB keyboard map.
All data here is fake."""

import base64
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from flipvault import hid, totp  # noqa: E402
from flipvault.store import Corrupt, HEADER, HEAD2, Limiter, Vault, WrongPin  # noqa: E402

SEEDS = {"SHA1": b"12345678901234567890",
         "SHA256": b"12345678901234567890123456789012",
         "SHA512": b"1234567890123456789012345678901234567890123456789012345678901234"}
# RFC 6238 appendix B: time -> (SHA1, SHA256, SHA512), 8 digits
VECTORS = {
    59: ("94287082", "46119246", "90693936"),
    1111111109: ("07081804", "68084774", "25091201"),
    1111111111: ("14050471", "67062674", "99943326"),
    1234567890: ("89005924", "91819424", "93441116"),
    2000000000: ("69279037", "90698825", "38618901"),
    20000000000: ("65353130", "77737706", "47863826"),
}


def entry(algo, digits=8):
    return {"secret": base64.b32encode(SEEDS[algo]).decode().rstrip("="), "digits": digits,
            "algo": algo, "period": 30}


class TOTPTest(unittest.TestCase):
    def test_rfc6238(self):
        for t, want in VECTORS.items():
            for algo, w in zip(("SHA1", "SHA256", "SHA512"), want):
                self.assertEqual(totp.code(entry(algo), t)[0], w, (t, algo))

    def test_rfc4226_hotp(self):
        want = ["755224", "287082", "359152", "969429", "338314",
                "254676", "287922", "162583", "399871", "520489"]
        for i, w in enumerate(want):
            self.assertEqual(totp.hotp(SEEDS["SHA1"], i), w)

    def test_six_digits_and_seconds_left(self):
        c, left = totp.code(entry("SHA1", 6), 59)
        self.assertEqual(c, "287082")
        self.assertAlmostEqual(left, 1.0)

    def test_clean_b32(self):
        self.assertEqual(totp.clean_b32("jbsw y3dp-ehpk 3pxp"), "JBSWY3DPEHPK3PXP")
        for bad in ("", "JBSW1", "ABC", "!!!!"):
            with self.assertRaises(totp.BadSecret):
                totp.clean_b32(bad)

    def test_uri_round_trip(self):
        uri = ("otpauth://totp/Example%20Co:demo%40example.com?secret=JBSWY3DPEHPK3PXP"
               "&issuer=Example%20Co&algorithm=SHA256&digits=8&period=60")
        e = totp.parse_uri(uri)
        self.assertEqual((e["name"], e["account"], e["algo"], e["digits"], e["period"]),
                         ("Example Co", "demo@example.com", "SHA256", 8, 60))
        e2 = totp.parse_uri(totp.make_uri(e))
        for k in ("name", "account", "secret", "algo", "digits", "period"):
            self.assertEqual(e[k], e2[k])
        with self.assertRaises(totp.BadSecret):
            totp.parse_uri("otpauth://hotp/x?secret=JBSWY3DPEHPK3PXP&counter=1")
        with self.assertRaises(totp.BadSecret):
            totp.parse_uri("https://example.com")

    def test_find_uris(self):
        text = "codes:\notpauth://totp/A?secret=JBSWY3DPEHPK3PXP\n\n otpauth://totp/B?secret=GEZDGNBV \n"
        self.assertEqual(len(totp.find_uris(text)), 2)

    def test_generate(self):
        seen = set()
        for _ in range(200):
            pw = totp.generate(20)
            self.assertEqual(len(pw), 20)
            self.assertTrue(any(c.isdigit() for c in pw) and any(c.islower() for c in pw)
                            and any(c.isupper() for c in pw) and any(c in totp.SYMBOLS for c in pw))
            self.assertFalse(hid.untypeable(pw))
            seen.add(pw)
        self.assertEqual(len(seen), 200)


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "v", "vault.bin")

    def test_round_trip(self):
        v = Vault(self.path)
        v.create("fake-pin-123")
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        v.add({"kind": "pass", "name": "Test", "user": "u", "password": "fake-password", "notes": ""})
        v.add({"kind": "totp", "name": "T", "secret": "JBSWY3DPEHPK3PXP", "digits": 6})
        blob = open(self.path, "rb").read()
        self.assertNotIn(b"fake-password", blob)
        self.assertNotIn(b"JBSWY3DP", blob)
        v.lock()
        self.assertFalse(v.unlocked)
        self.assertEqual(v.entries, [])
        v2 = Vault(self.path)
        v2.unlock("fake-pin-123")
        self.assertEqual([e["name"] for e in v2.entries], ["Test", "T"])
        with self.assertRaises(WrongPin):
            Vault(self.path).unlock("fake-pin-124")

    def test_ciphertext_changes_each_save(self):
        v = Vault(self.path)
        v.create("fake-pin-123")
        a = open(self.path, "rb").read()
        v.save()
        b = open(self.path, "rb").read()
        self.assertEqual(len(a), len(b))
        self.assertNotEqual(a[-40:], b[-40:])           # new nonce: new ciphertext

    def test_security_keys(self):
        v = Vault(self.path)
        v.create("fake-pin-123")
        v.add({"kind": "pass", "name": "X", "password": "fake"})
        salt = v.fido_salt()
        self.assertEqual(len(salt), 32)
        out1, out2 = b"\x11" * 32, b"\x22" * 32          # stand-ins for two keys' hmac-secret outputs
        v.add_key(b"cred-one", out1, "KEY 1")
        v.add_key(b"cred-two", out2, "KEY 2")
        v.lock()
        self.assertEqual([n for _, n in Vault(self.path).keys()], ["KEY 1", "KEY 2"])
        self.assertEqual(Vault(self.path).fido_salt(), salt)
        for cred, out in ((b"cred-one", out1), (b"cred-two", out2)):
            w = Vault(self.path)
            w.unlock_key(cred, out)
            self.assertEqual(w.entries[0]["name"], "X")
        with self.assertRaises(WrongPin):
            Vault(self.path).unlock_key(b"cred-one", out2)       # wrong secret
        with self.assertRaises(WrongPin):
            Vault(self.path).unlock_key(b"cred-zzz", out1)       # unknown key
        # the PIN still works; changing it keeps the keys working
        w = Vault(self.path)
        w.unlock("fake-pin-123")
        w.change_pin("fake-pin-456")
        Vault(self.path).unlock_key(b"cred-one", out1)
        Vault(self.path).unlock("fake-pin-456")
        with self.assertRaises(WrongPin):
            Vault(self.path).unlock("fake-pin-123")
        w.remove_key(b"cred-one")
        with self.assertRaises(WrongPin):
            Vault(self.path).unlock_key(b"cred-one", out1)
        Vault(self.path).unlock_key(b"cred-two", out2)
        blob = open(self.path, "rb").read()
        self.assertNotIn(b"fake", blob)

    def test_slots_are_authenticated(self):
        v = Vault(self.path)
        v.create("fake-pin-123")
        v.add_key(b"cred-one", b"\x11" * 32, "KEY 1")
        blob = open(self.path, "rb").read()
        bad = blob.replace(b"KEY 1", b"KEY 9")
        self.assertNotEqual(bad, blob)
        open(self.path, "wb").write(bad)
        with self.assertRaises(Corrupt):                     # renamed slot: the body won't open
            Vault(self.path).unlock("fake-pin-123")

    def test_upgrades_version_1_file(self):
        old = Vault(self.path)
        params = (15, 8, 1, b"s" * 16)
        from flipvault.store import _aead, _derive, write_private
        aead = _aead(_derive("fake-pin-123", params[3], *params[:3]))
        write_private(self.path, old._seal({"v": 1, "entries": [{"name": "Old"}]}, aead, params))
        self.assertEqual(open(self.path, "rb").read()[4], 1)
        v = Vault(self.path)
        v.unlock("fake-pin-123")
        self.assertEqual(open(self.path, "rb").read()[4], 2)
        self.assertEqual(v.entries[0]["name"], "Old")
        Vault(self.path).unlock("fake-pin-123")

    def test_tamper_detected(self):
        v = Vault(self.path)
        v.create("fake-pin-123")
        for pos in (5, HEAD2.size + 3, -20, -1):      # length, slots, body, tag
            blob = bytearray(open(self.path, "rb").read())
            blob[pos] ^= 1
            open(self.path, "wb").write(bytes(blob))
            with self.assertRaises((WrongPin, Corrupt)):
                Vault(self.path).unlock("fake-pin-123")
            blob[pos] ^= 1
            open(self.path, "wb").write(bytes(blob))

    def test_change_pin_and_backup(self):
        v = Vault(self.path)
        v.create("fake-pin-123")
        v.add({"kind": "pass", "name": "X", "password": "fake"})
        v.change_pin("fake-pin-999")
        with self.assertRaises(WrongPin):
            Vault(self.path).unlock("fake-pin-123")
        Vault(self.path).unlock("fake-pin-999")
        bak = os.path.join(self.dir, "b.fvlt")
        v.export(bak, "fake backup passphrase")
        self.assertEqual(os.stat(bak).st_mode & 0o777, 0o600)
        with self.assertRaises(WrongPin):
            Vault.open_blob(open(bak, "rb").read(), "fake-pin-999")   # not the PIN
        body, _, params = Vault.open_blob(open(bak, "rb").read(), "fake backup passphrase")
        self.assertEqual(params[0], 16)
        self.assertEqual(body["entries"][0]["name"], "X")
        v.data["entries"].clear()
        v.restore(bak, "fake backup passphrase")
        self.assertEqual(len(v.entries), 1)

    def test_no_temp_files_left(self):
        v = Vault(self.path)
        v.create("fake-pin-123")
        for _ in range(3):
            v.save()
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["vault.bin"])


class LimiterTest(unittest.TestCase):
    def test_backoff(self):
        t = [1000.0]
        lim = Limiter(os.path.join(tempfile.mkdtemp(), "a.json"), clock=lambda: t[0])
        self.assertEqual([lim.failed() for _ in range(2)], [0, 0])
        self.assertEqual(lim.wait(), 0)
        self.assertEqual(lim.failed(), 30)
        self.assertEqual(lim.wait(), 30)
        t[0] += 31
        self.assertEqual(lim.wait(), 0)
        self.assertEqual(lim.failed(), 60)
        # survives a restart (a new Limiter on the same file)
        lim2 = Limiter(lim.path, clock=lambda: t[0])
        self.assertEqual(lim2.wait(), 60)
        for _ in range(20):
            d = lim2.failed()
        self.assertEqual(d, 3600)
        lim2.ok()
        self.assertEqual((lim2.wait(), lim2.fails()), (0, 0))


class HidTest(unittest.TestCase):
    def test_reports(self):
        r = list(hid.reports("aA1!\t\n"))
        self.assertEqual(len(r), 12)
        self.assertEqual(r[0], bytes([0, 0, 4, 0, 0, 0, 0, 0]))
        self.assertEqual(r[1], bytes(8))
        self.assertEqual(r[2], bytes([2, 0, 4, 0, 0, 0, 0, 0]))
        self.assertEqual(r[4][2], 30)
        self.assertEqual(r[6][:3], bytes([2, 0, 30]))
        self.assertEqual(r[8][2], 43)
        self.assertEqual(r[10][2], 40)

    def test_all_printable_ascii(self):
        import string
        printable = "".join(c for c in string.printable if c not in "\r\x0b\x0c")
        self.assertEqual(hid.untypeable(printable), [])
        self.assertEqual(hid.untypeable("café"), ["é"])


if __name__ == "__main__":
    unittest.main()
