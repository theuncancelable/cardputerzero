"""Tests for the extras: unit converter, number bases, tip & split (no device needed)."""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from calculator.tools import BaseScreen, TipScreen, UnitScreen, money  # noqa: E402
from calculator.units import KINDS, convert, lookup  # noqa: E402


class Units(unittest.TestCase):
    def test_every_unit_on_screen_exists(self):
        for kind, units in KINDS:
            self.assertEqual(len({lookup(u)[0] for u in units}), 1, kind)

    def test_conversions(self):
        c = lambda v, a, b: convert(Fraction(v), lookup(a), lookup(b))
        self.assertEqual(c(1, "mi", "km"), Fraction("1.609344"))
        self.assertEqual(c(212, "f", "c"), 100)
        self.assertEqual(c(0, "c", "k"), Fraction("273.15"))
        self.assertEqual(c(1, "gib", "mib"), 1024)
        self.assertEqual(c(1, "kwh", "kj"), 3600)

    def test_screen(self):
        s = UnitScreen(amount="10+16.2")
        self.assertEqual(s.result()[1], Fraction("42.1648128"))
        s.swap()
        self.assertEqual(s.result()[1], Fraction("26.2") / Fraction("1.609344"))
        s.amount = "5+"
        self.assertEqual(s.result(), (None, None))
        s.sel = 0
        s.turn(None, 1)
        self.assertEqual(KINDS[s.kind][0], "MASS")


class Bases(unittest.TestCase):
    def test_shows_all(self):
        s = BaseScreen(48879)
        self.assertEqual([r[1] for r in s.rows(None)], ["48879", "BEEF", "1011 1110 1110 1111", "137357"])

    def test_type_in_hex(self):
        s = BaseScreen(0)
        s.key(None, "down")                  # HEX
        s.type(None, "")
        for ch in "fFz1":                    # z isn't a hex digit
            s.type(None, ch)
        self.assertEqual(s.n, 0xff1)
        s.key(None, "down")                  # BIN shows the same number
        self.assertEqual(s.text, "111111110001")

    def test_negative(self):
        s = BaseScreen(0)
        s.type(None, "")
        for ch in "-10":
            s.type(None, ch)
        self.assertEqual(s._as(16), "-A")


class Tip(unittest.TestCase):
    def test_split(self):
        tip, total, each = TipScreen("86.40", "18", "3").numbers()
        self.assertEqual((money(tip), money(total), money(each)), ("15.55", "101.95", "33.98"))

    def test_bad_input(self):
        self.assertIsNone(TipScreen("", "15", "1").numbers())
        self.assertIsNone(TipScreen("10", "15", "0").numbers())

    def test_money_rounds_half_up(self):
        self.assertEqual(money(Fraction("0.125")), "0.13")


if __name__ == "__main__":
    unittest.main()
