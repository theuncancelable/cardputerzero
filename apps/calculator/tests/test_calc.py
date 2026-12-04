"""Tests for the evaluator. Run: python3 -m unittest discover -s tests  (from calculator/)."""

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from calculator.calc import CalcError, evaluate, format_number, missing_parens  # noqa: E402


def ev(s, ans=0):
    return evaluate(s, Fraction(ans))[0]


def shown(s, width=12):
    v, exact = evaluate(s)
    return format_number(v, width)[0]


class Arithmetic(unittest.TestCase):
    def test_basics(self):
        self.assertEqual(ev("1+2*3"), 7)
        self.assertEqual(ev("(1+2)*3"), 9)
        self.assertEqual(ev("10-4-3"), 3)
        self.assertEqual(ev("100/10/5"), 2)
        self.assertEqual(ev("7/2"), Fraction(7, 2))

    def test_exact_decimals(self):
        self.assertEqual(ev("0.1+0.2"), Fraction(3, 10))
        self.assertEqual(ev("1/3*3"), 1)
        self.assertEqual(shown("0.1+0.2"), "0.3")
        self.assertEqual(shown("1.10*3"), "3.3")
        self.assertTrue(evaluate("0.1+0.2")[1])

    def test_symbols_as_typed(self):
        self.assertEqual(ev("6×7"), 42)
        self.assertEqual(ev("84÷2"), 42)
        self.assertEqual(ev("3x4"), 12)
        self.assertEqual(ev("3 x 4"), 12)
        self.assertEqual(ev("50−8"), 42)

    def test_unary_and_power(self):
        self.assertEqual(ev("-2^2"), -4)
        self.assertEqual(ev("(-2)^2"), 4)
        self.assertEqual(ev("2^3^2"), 512)
        self.assertEqual(ev("2^-1"), Fraction(1, 2))
        self.assertEqual(ev("--3"), 3)
        self.assertEqual(ev("+3"), 3)
        self.assertEqual(ev("4^0.5"), 2)
        self.assertEqual(ev("(-8)^(1/3)"), -2)
        self.assertEqual(ev("8^(2/3)"), 4)
        self.assertTrue(evaluate("8^(2/3)")[1])

    def test_implicit_multiplication(self):
        self.assertEqual(ev("2(3+4)"), 14)
        self.assertEqual(ev("(1+1)(2+2)"), 8)
        self.assertEqual(ev("3sqrt16"), 12)

    def test_postfix(self):
        self.assertEqual(ev("5!"), 120)
        self.assertEqual(ev("0!"), 1)
        self.assertEqual(ev("50%"), Fraction(1, 2))
        self.assertEqual(ev("200+10%"), 220)
        self.assertEqual(ev("200-10%"), 180)
        self.assertEqual(ev("200*10%"), 20)

    def test_auto_close(self):
        self.assertEqual(ev("(1+2"), 3)
        self.assertEqual(ev("2*(3+(4"), 14)
        self.assertEqual(missing_parens("2*(3+(4"), 2)
        self.assertEqual(missing_parens("(1)"), 0)

    def test_empty(self):
        self.assertEqual(evaluate(""), (None, True))
        self.assertEqual(evaluate("   "), (None, True))

    def test_ans(self):
        self.assertEqual(ev("ans*2", 21), 42)
        self.assertEqual(ev("ans", Fraction(1, 3)), Fraction(1, 3))


class Functions(unittest.TestCase):
    def test_sqrt(self):
        self.assertEqual(ev("√16"), 4)
        self.assertEqual(ev("sqrt(9/4)"), Fraction(3, 2))
        self.assertTrue(evaluate("√16")[1])
        v, exact = evaluate("√2")
        self.assertFalse(exact)
        self.assertEqual(format_number(v, 12)[0], "1.4142135624")
        self.assertEqual(shown("√2^2"), "2")
        self.assertEqual(ev("√(12345678987654321)"), 111111111)

    def test_logs(self):
        self.assertEqual(ev("log1000"), 3)
        self.assertEqual(ev("log(0.01)"), -2)
        self.assertEqual(ev("ln1"), 0)
        self.assertEqual(shown("ln e"), "1")
        self.assertEqual(shown("ln(2)"), "0.6931471806")

    def test_trig_degrees(self):
        self.assertEqual(ev("sin30"), Fraction(1, 2))
        self.assertEqual(ev("cos60"), Fraction(1, 2))
        self.assertEqual(ev("sin(180)"), 0)
        self.assertEqual(ev("tan45"), 1)
        self.assertEqual(ev("sin(-30)"), Fraction(-1, 2))
        self.assertEqual(ev("cos(720)"), 1)
        self.assertEqual(shown("sin45"), "0.7071067812")
        self.assertEqual(ev("asin0.5"), 30)
        self.assertEqual(shown("atan(2)"), "63.434948823")

    def test_constants(self):
        self.assertEqual(shown("pi"), "3.1415926536")
        self.assertEqual(shown("π"), "3.1415926536")
        self.assertEqual(shown("2pi", 20), "6.283185307179586477")
        self.assertEqual(shown("e"), "2.7182818285")
        self.assertEqual(shown("pie"), shown("pi*e"))

    def test_abs(self):
        self.assertEqual(ev("abs(-3)"), 3)
        self.assertEqual(ev("abs-3"), 3)


class Errors(unittest.TestCase):
    def err(self, s):
        with self.assertRaises(CalcError) as cm:
            evaluate(s)
        return str(cm.exception)

    def test_divide_by_zero(self):
        self.assertEqual(self.err("1/0"), "DIVIDE BY ZERO")
        self.assertEqual(self.err("5/(2-2)"), "DIVIDE BY ZERO")
        self.assertEqual(self.err("0^-1"), "DIVIDE BY ZERO")

    def test_syntax(self):
        self.assertTrue(self.err("2+").startswith("SYNTAX ERROR"))
        self.assertTrue(self.err("*2").startswith("SYNTAX ERROR"))
        self.assertTrue(self.err("1..2").startswith("SYNTAX ERROR"))
        self.assertTrue(self.err("()").startswith("SYNTAX ERROR"))
        self.assertTrue(self.err("1)").startswith("SYNTAX ERROR"))
        self.assertTrue(self.err("2$3").startswith("SYNTAX ERROR"))

    def test_unknown_name(self):
        self.assertEqual(self.err("foo"), "UNKNOWN NAME: foo")

    def test_domain(self):
        self.assertEqual(self.err("√-1"), "NOT A REAL NUMBER")
        self.assertEqual(self.err("(-4)^0.5"), "NOT A REAL NUMBER")
        self.assertEqual(self.err("ln0"), "LOG OF ZERO")
        self.assertEqual(self.err("log(-1)"), "NOT A REAL NUMBER")
        self.assertTrue(self.err("tan90").startswith("UNDEFINED"))
        self.assertTrue(self.err("asin2").startswith("OUT OF RANGE"))
        self.assertTrue(self.err("2.5!").startswith("FACTORIAL"))
        self.assertTrue(self.err("(-1)!").startswith("FACTORIAL"))

    def test_too_big_is_refused_quickly(self):
        self.assertEqual(self.err("9^9^9"), "TOO BIG")
        self.assertEqual(self.err("100000!"), "TOO BIG")
        self.assertEqual(self.err("2^0.5^-9999"), "TOO BIG")
        self.assertEqual(self.err("10^5000"), "TOO BIG")

    def test_deep_nesting(self):
        self.assertTrue(self.err("(" * 5000 + "1").startswith(("TOO MANY", "SYNTAX")))

    def test_no_eval(self):
        # Anything Python-ish is just a syntax error or an unknown name.
        for s in ("__import__('os')", "1;2", "[1]", "a=1", "lambda"):
            with self.assertRaises(CalcError):
                evaluate(s)


class Formatting(unittest.TestCase):
    def f(self, q, w=12):
        return format_number(Fraction(q), w)

    def test_integers(self):
        self.assertEqual(self.f(42), ("42", True))
        self.assertEqual(self.f(-42), ("-42", True))
        self.assertEqual(self.f(0), ("0", True))
        self.assertEqual(self.f(123456789012), ("123456789012", True))

    def test_too_long_goes_scientific(self):
        text, exact = self.f(10 ** 20)
        self.assertEqual(text, "1E+20")
        self.assertFalse(exact)
        self.assertEqual(self.f(2 ** 64)[0], "1.844674E+19")
        self.assertEqual(self.f(Fraction(1, 10 ** 9))[0], "0.000000001")   # exact, fits
        self.assertEqual(self.f(Fraction(1, 10 ** 15))[0], "1E-15")
        self.assertEqual(self.f(Fraction(-1, 7 * 10 ** 7))[0], "-1.428571E-8")

    def test_fractions_round(self):
        self.assertEqual(self.f(Fraction(1, 3)), ("0.3333333333", False))
        self.assertEqual(self.f(Fraction(2, 3)), ("0.6666666667", False))
        self.assertEqual(self.f(Fraction(-1, 3)), ("-0.333333333", False))
        self.assertEqual(self.f(Fraction(1, 8)), ("0.125", True))

    def test_width_is_respected(self):
        for q in (Fraction(1, 3), Fraction(10 ** 30, 7), Fraction(-1, 10 ** 30), Fraction(99999999999999999),
                  Fraction(9999999999999, 10 ** 6), Fraction(1, 81), Fraction(-123456789, 1000)):
            for w in (7, 8, 12, 24):
                text, _ = format_number(q, w)
                self.assertLessEqual(len(text), max(w, 7), (q, w, text))

    def test_rounding_carry(self):
        self.assertEqual(self.f(Fraction(99999999999999999, 10 ** 17), 8)[0], "1")
        self.assertEqual(self.f(Fraction(999999999999999999999), 8)[0], "1E+21")


if __name__ == "__main__":
    unittest.main()
