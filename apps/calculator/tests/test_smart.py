"""Tests for plain-English questions. Need SymPy (the device has it):
python3 -m unittest discover -s tests"""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

try:
    import sympy  # noqa: F401
    HAVE_SYMPY = True
except ImportError:
    HAVE_SYMPY = False

if HAVE_SYMPY:
    from calculator.calc import CalcError
    from calculator.smart import NotUnderstood, answer


def rows(q, ans=0):
    return [r[0] for r in answer(q, Fraction(ans)).rows]


def first(q, ans=0):
    return rows(q, ans)[0]


@unittest.skipUnless(HAVE_SYMPY, "SymPy not installed (run these on the device)")
class Algebra(unittest.TestCase):
    def test_solve(self):
        self.assertEqual(rows("solve x^2 + 3x = 4"), ["x = -4", "x = 1"])
        self.assertEqual(rows("x^2 = 9"), ["x = -3", "x = 3"])
        self.assertEqual(rows("solve 2y - 6 = 0"), ["y = 3"])
        self.assertEqual(answer("solve 2x = 5").value, Fraction(5, 2))
        self.assertEqual(rows("solve x^2 = 2"), ["x = -√2", "x = √2"])
        self.assertEqual(answer("solve x^2 = 2").rows[1][1], "≈ 1.4142135624")
        self.assertEqual(rows("solve x^2 + 1 = 0"), ["x = -i", "x = i"])
        self.assertEqual(rows("solve x + y = 3, x - y = 1"), ["x = 2", "y = 1"])
        self.assertEqual(rows("solve a x + b = 0 for x"), ["x = -b/a"])
        self.assertEqual(rows("solve x = x + 1"), ["NO SOLUTION"])

    def test_derivative(self):
        self.assertEqual(first("derivative of x^3"), "3x^2")
        self.assertEqual(first("what is the derivative of sin x"), "cos(x)")
        self.assertEqual(first("d/dx x^2 sin x"), "x·(x·cos(x) + 2sin(x))")
        self.assertEqual(first("second derivative of x^4"), "12x^2")
        self.assertEqual(first("derivative of x^3 at x = 2"), "f'(2) = 12")
        self.assertEqual(first("differentiate t^2 + 3t with respect to t"), "2t + 3")

    def test_integral(self):
        self.assertEqual(first("integrate x^2"), "x^3/3 + C")
        self.assertEqual(first("integrate x^2 from 0 to 3"), "9")
        self.assertEqual(first("integral of sin x from 0 to pi"), "2")
        self.assertEqual(first("integrate 1/x dx"), "ln(x) + C")
        self.assertTrue(first("integrate e^(-x^2) from 0 to 1").startswith("√π·erf(1)/2"))

    def test_limit_and_series(self):
        self.assertEqual(first("limit sin x / x as x -> 0"), "1")
        self.assertEqual(first("limit of (1 + 1/n)^n as n to infinity"), "e")
        self.assertEqual(first("series of e^x"), "x^5/120 + x^4/24 + x^3/6 + x^2/2 + x + 1 + …")

    def test_transforms(self):
        self.assertEqual(first("factor x^2 - 9"), "(x - 3)·(x + 3)")
        self.assertEqual(first("expand (x+1)^3"), "x^3 + 3x^2 + 3x + 1")
        self.assertEqual(first("simplify (sin x)^2 + (cos x)^2"), "1")
        self.assertEqual(first("factor 360"), "2^3 × 3^2 × 5")
        self.assertEqual(first("prime factors of 84"), "2^2 × 3 × 7")
        self.assertEqual(rows("x^2 - 1"), ["x^2 - 1", "FACTORED: (x - 1)·(x + 1)"])

    def test_bad(self):
        with self.assertRaises(CalcError):
            answer("tell me a joke")
        with self.assertRaises(CalcError):
            answer("solve 1/0 = x")
        with self.assertRaises(CalcError):
            answer("__import__('os')")
        with self.assertRaises(CalcError):
            answer("what is the weather")


@unittest.skipUnless(HAVE_SYMPY, "SymPy not installed (run these on the device)")
class Numbers(unittest.TestCase):
    def test_words(self):
        self.assertEqual(first("what is 5 plus 3 times 2"), "11")
        self.assertEqual(first("square root of 144"), "12")
        self.assertEqual(first("2 to the power of 10"), "1024")
        self.assertEqual(first("7 squared"), "49")

    def test_primes(self):
        self.assertEqual(rows("is 97 prime"), ["YES"])
        self.assertEqual(rows("is 91 prime?"), ["NO", "= 7 × 13"])
        self.assertEqual(first("10th prime"), "29")
        self.assertEqual(first("next prime after 100"), "101")

    def test_gcd_stats(self):
        self.assertEqual(first("gcd of 12 and 18"), "6")
        self.assertEqual(first("lcm of 4, 6, 10"), "60")
        self.assertEqual(first("mean of 3, 5, 7, 9"), "6")
        self.assertEqual(first("median of 5 1 3 2"), "2.5")
        self.assertEqual(first("sum of 1, 2, 3.5"), "6.5")
        self.assertEqual(first("standard deviation of 2, 4, 4, 4, 5, 5, 7, 9"), "4√14/7")

    def test_percent(self):
        self.assertEqual(first("15% of 80"), "12")
        self.assertEqual(rows("20% off 45"), ["36", "SAVES 9"])
        self.assertEqual(first("30 is what percent of 120"), "25%")
        self.assertEqual(first("percent change from 80 to 100"), "+25%")

    def test_units(self):
        self.assertEqual(first("5 miles in km"), "8.04672 km")
        self.assertEqual(first("100 f to c"), "≈37.777777778 °C")
        self.assertEqual(first("0 c in f"), "32 °F")
        self.assertEqual(first("2 cups in ml"), "473.176473 ml")
        self.assertEqual(first("1 gb in mb"), "1000 mb")
        self.assertEqual(first("60 mph in km/h"), "96.56064 km/h")
        with self.assertRaises(CalcError):
            answer("5 kg in km")

    def test_bases(self):
        self.assertEqual(first("255 in binary"), "11111111")
        self.assertEqual(first("255 in hex"), "FF")
        self.assertEqual(first("2026 in roman numerals"), "MMXXVI")

    def test_ans(self):
        self.assertEqual(first("ans squared", 7), "49")


if __name__ == "__main__":
    unittest.main()
