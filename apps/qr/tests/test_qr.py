"""Codes really scan: encode, draw at the sizes the app uses, decode with OpenCV
(Mac only: skipped where cv2 isn't installed)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from flipqr import qr  # noqa: E402

SAMPLES = [
    "A",
    "hello",
    "https://example.com/",
    "ssh user@cardputer",
    "Grüße, ünïcödé ✓ 漢字",
    "The quick brown fox jumps over the lazy dog. " * 3,
    "x" * 250,
    "https://example.com/" + "a/b?c=d&e=f" * 25,
]


def decode(img):
    import cv2
    import numpy as np
    a = np.asarray(img.convert("L"))
    # A camera sees the panel big; scale up so the detector isn't at its limit.
    a = cv2.resize(a, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
    a = cv2.copyMakeBorder(a, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=255)
    # Two detectors: either reading it is a pass (each has its blind spots).
    for det in (cv2.QRCodeDetector(), cv2.QRCodeDetectorAruco()):
        text = det.detectAndDecode(a)[0]
        if text:
            return text
    return ""


class TestQR(unittest.TestCase):
    def test_same_as_python3_qrcode(self):
        """Module for module, every mask, versions 1-15: the reference was made with
        Debian's python3-qrcode 8.2 on the device (byte mode, level M, fixed mask)."""
        import json
        from flipqr import encoder
        with open(os.path.join(os.path.dirname(__file__), "qrcode_reference.json")) as f:
            ref = json.load(f)
        for s, mask, version, hexbits in ref:
            v, m = encoder.encode(s, mask=mask)
            bits = bin(int(hexbits, 16))[3:]
            with self.subTest(n=len(s), mask=mask):
                self.assertEqual(v, version)
                self.assertEqual("".join("1" if x else "0" for r in m for x in r), bits)

    def test_layout(self):
        self.assertEqual(qr.layout(21, 138), (5, 3))
        self.assertEqual(qr.layout(25, 138), (4, 4))
        px, quiet = qr.layout(57, 138)
        self.assertEqual(px, 2)
        self.assertGreaterEqual(quiet, qr.MIN_QUIET)

    def test_wifi_escaping(self):
        self.assertEqual(qr.wifi('my;net', 'p:a"ss\\'), 'WIFI:T:WPA;S:my\\;net;P:p\\:a\\"ss\\\\;;')
        self.assertEqual(qr.wifi("open"), "WIFI:T:nopass;S:open;;")
        self.assertIn("H:true;", qr.wifi("h", "pw", hidden=True))

    def test_too_long(self):
        with self.assertRaises(qr.TooLong):
            qr.encode("x" * 2000)

    def test_pure_black_and_white(self):
        img = qr.picture(qr.matrix("colours?"), 138)
        self.assertEqual(set(c for _, c in img.getcolors()), {qr.WHITE, qr.BLACK})

    @unittest.skipUnless(__import__("importlib").util.find_spec("cv2"), "no OpenCV")
    def test_decodes(self):
        for s in SAMPLES + [qr.wifi("Home;Net", "sec:ret\"pw")]:
            v, m = qr.encode(s)
            for avail in (138, 162):
                if not qr.fits(m, avail):
                    continue
                with self.subTest(text=s[:20], version=v, avail=avail):
                    self.assertEqual(decode(qr.picture(m, avail)), s)


if __name__ == "__main__":
    unittest.main()
