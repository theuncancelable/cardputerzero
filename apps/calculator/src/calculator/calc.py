"""The calculator's evaluator: a small recursive-descent parser over exact
fractions. Nothing here calls eval().

Numbers are fractions.Fraction, so 0.1 + 0.2 is exactly 0.3 and 1/3*3 is
exactly 1. Square roots, powers with fractional exponents, logarithms and
trig can't stay exact in general; they are worked out with decimal.Decimal
(40 significant digits) or floats and the result is marked approximate.

Grammar (lowest precedence first):

    expr    := term (("+" | "-") term)*          a + b%  means  a + a*b/100
    term    := unary (("*" | "/" | <nothing>) unary)*   2(3), 2pi, 3sqrt4
    unary   := ("-" | "+") unary | power          -2^2 = -4
    power   := postfix ("^" unary)?               right-associative: 2^3^2 = 2^9
    postfix := primary ("!" | "%")*
    primary := number | "(" expr ")"? | name | func postfix

A missing ")" at the end is closed for you. Functions bind to what follows
them tightly: sqrt4^2 = (sqrt 4)^2, sin30+1 = sin(30) + 1. Trig works in degrees.
"""

import decimal
import math
from fractions import Fraction

D = decimal.Context(prec=40, traps=[decimal.DivisionByZero, decimal.InvalidOperation, decimal.Overflow])

MAX_DIGITS = 4000          # bigger results are refused (they'd hang the CM0 and can't be shown)
MAX_FACTORIAL = 1000


class CalcError(Exception):
    """A user-facing error. str() is a short banner text such as "DIVIDE BY ZERO"."""


# ---- tokens ----------------------------------------------------------------

OPS = {"+": "+", "-": "-", "−": "-", "*": "*", "×": "*", "·": "*", "/": "/", "÷": "/",
       "^": "^", "!": "!", "%": "%", "(": "(", ")": ")"}

FUNCS = ("sqrt", "abs", "ln", "log", "sin", "cos", "tan", "asin", "acos", "atan")
CONSTS = ("pi", "e", "ans")
NAMES = sorted(FUNCS + CONSTS, key=len, reverse=True)      # longest match first


def tokenize(s):
    """[(kind, value)] with kinds num, op, func, const."""
    out, i = [], 0
    while i < len(s):
        ch = s[i]
        if ch.isspace():
            i += 1
        elif ch.isdigit() or ch == ".":
            j = i
            while j < len(s) and (s[j].isdigit() or s[j] == "."):
                j += 1
            text = s[i:j]
            if text.count(".") > 1 or text == ".":
                raise CalcError("SYNTAX ERROR: BAD NUMBER " + text)
            out.append(("num", Fraction(text)))
            i = j
        elif ch in OPS:
            out.append(("op", OPS[ch]))
            i += 1
        elif ch == "√":
            out.append(("func", "sqrt"))
            i += 1
        elif ch == "π":
            out.append(("const", "pi"))
            i += 1
        elif ch.isalpha():
            j = i
            while j < len(s) and s[j].isalpha():
                j += 1
            word = s[i:j].lower()
            if word == "x":                 # 3x4: a lone x between numbers is times
                out.append(("op", "*"))
                i = j
                continue
            k = 0
            while k < len(word):            # "2pie" is pi*e; "sinpi" is sin(pi)
                name = next((n for n in NAMES if word.startswith(n, k)), None)
                if name is None:
                    raise CalcError("UNKNOWN NAME: " + word[k:])
                out.append(("func" if name in FUNCS else "const", name))
                k += len(name)
            i = j
        else:
            raise CalcError("SYNTAX ERROR: CAN'T USE " + ch)
    return out


# ---- the parser ------------------------------------------------------------

def _check(q):
    if max(abs(q.numerator).bit_length(), q.denominator.bit_length()) > MAX_DIGITS * 3.33:
        raise CalcError("TOO BIG")
    return q


def _dec(q):
    return D.divide(decimal.Decimal(q.numerator), decimal.Decimal(q.denominator))


def _exact_root(q, n):
    """The exact n-th root of q >= 0 if it's rational, else None."""
    def iroot(a):
        if a < 2:
            return a
        r = int(round(a ** (1.0 / n))) if a.bit_length() < 1000 else _newton_root(a, n)
        for c in (r - 1, r, r + 1):
            if c >= 0 and c ** n == a:
                return c
        return None
    a, b = iroot(q.numerator), iroot(q.denominator)
    return Fraction(a, b) if a is not None and b is not None else None


def _newton_root(a, n):
    x = 1 << (a.bit_length() // n + 1)
    while True:
        y = ((n - 1) * x + a // x ** (n - 1)) // n
        if y >= x:
            return x
        x = y


class Parser:
    def __init__(self, tokens, ans):
        self.t = tokens
        self.i = 0
        self.ans = ans
        self.exact = True

    # helpers
    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def at_op(self, *ops):
        kind, v = self.peek()
        return kind == "op" and v in ops

    def approx(self, q):
        self.exact = False
        return _check(q)

    # grammar
    def parse(self):
        if not self.t:
            return None
        v = self.expr()
        if self.at_op(")"):
            raise CalcError("SYNTAX ERROR: TOO MANY )")
        if self.i < len(self.t):
            raise CalcError("SYNTAX ERROR")
        return v

    def expr(self):
        v, _ = self.term()
        while self.at_op("+", "-"):
            op = self.take()[1]
            rhs, percent = self.term()
            if percent:                   # 200 + 10% = 220
                rhs = v * rhs
            v = _check(v + rhs if op == "+" else v - rhs)
        return v

    def term(self):
        """Returns (value, ended in a bare percent) for the a+b% rule."""
        v, percent = self.unary()
        while True:
            kind, val = self.peek()
            if kind == "op" and val in "*/":
                self.take()
                rhs, _ = self.unary()
                if val == "*":
                    v = _check(v * rhs)
                else:
                    if rhs == 0:
                        raise CalcError("DIVIDE BY ZERO")
                    v = _check(v / rhs)
                percent = False
            elif kind in ("num", "func", "const") or (kind == "op" and val == "("):
                rhs, _ = self.unary()     # implicit multiplication: 2(3), 2pi
                v = _check(v * rhs)
                percent = False
            else:
                return v, percent

    def unary(self):
        if self.at_op("-"):
            self.take()
            v, p = self.unary()
            return -v, p
        if self.at_op("+"):
            self.take()
            return self.unary()
        return self.power()

    def power(self):
        base, percent = self.postfix()
        if self.at_op("^"):
            self.take()
            exp, _ = self.unary()
            return self.pow(base, exp), False
        return base, percent

    def postfix(self, v=None):
        v = self.primary() if v is None else v
        percent = False
        while self.at_op("!", "%"):
            if self.take()[1] == "!":
                v = self.factorial(v)
                percent = False
            else:
                v = v / 100
                percent = True
        return v, percent

    def primary(self):
        kind, val = self.take()
        if kind == "num":
            return val
        if kind == "const":
            if val == "ans":
                return self.ans
            return self.approx(PI if val == "pi" else E)
        if kind == "func":
            neg = False
            while self.at_op("-", "+"):        # sqrt-4, abs-3
                neg ^= self.take()[1] == "-"
            arg, _ = self.postfix()
            arg = -arg if neg else arg
            return self.call(val, arg)
        if kind == "op" and val == "(":
            if self.at_op(")"):
                raise CalcError("SYNTAX ERROR: EMPTY ( )")
            v = self.expr()
            if self.at_op(")"):
                self.take()
            elif self.i < len(self.t):
                raise CalcError("SYNTAX ERROR")
            # else: closed for you at the end
            return v
        if kind is None:
            raise CalcError("SYNTAX ERROR: NUMBER MISSING")
        raise CalcError("SYNTAX ERROR: " + ({"*": "×", "/": "÷"}.get(val, val) or "") + " MISPLACED")

    # operations
    def factorial(self, v):
        if v.denominator != 1 or v < 0:
            raise CalcError("FACTORIAL: WHOLE NUMBERS ONLY")
        if v > MAX_FACTORIAL:
            raise CalcError("TOO BIG")
        return Fraction(math.factorial(int(v)))

    def pow(self, a, b):
        if b.denominator == 1:
            n = int(b)
            if a == 0 and n < 0:
                raise CalcError("DIVIDE BY ZERO")
            if a not in (0, 1, -1):
                size = max(abs(a.numerator).bit_length(), a.denominator.bit_length())
                if size * abs(n) > MAX_DIGITS * 3.33:
                    raise CalcError("TOO BIG")
            return a ** n
        # fractional exponent p/q
        p, q = b.numerator, b.denominator
        if a == 0:
            if b < 0:
                raise CalcError("DIVIDE BY ZERO")
            return Fraction(0)
        sign = 1
        if a < 0:
            if q % 2 == 0:
                raise CalcError("NOT A REAL NUMBER")
            sign = -1 if p % 2 else 1         # odd root of a negative: (-8)^(1/3) = -2
            a = -a
        root = _exact_root(a, q) if q <= 64 else None
        if root is not None and abs(p) <= 10000:
            return sign * self.pow(root, Fraction(p))
        try:
            r = D.exp(D.multiply(_dec(b), D.ln(_dec(a))))
        except decimal.Overflow:
            raise CalcError("TOO BIG")
        return sign * self.approx(Fraction(r))

    def call(self, name, x):
        if name == "abs":
            return abs(x)
        if name == "sqrt":
            if x < 0:
                raise CalcError("NOT A REAL NUMBER")
            r = _exact_root(x, 2)
            return r if r is not None else self.approx(Fraction(D.sqrt(_dec(x))))
        if name in ("ln", "log"):
            if x <= 0:
                raise CalcError("NOT A REAL NUMBER" if x < 0 else "LOG OF ZERO")
            if name == "log":
                k = _exact_log10(x)
                if k is not None:
                    return Fraction(k)
            if x == 1:
                return Fraction(0)
            d = _dec(x)
            return self.approx(Fraction(D.ln(d) if name == "ln" else D.log10(d)))
        if name in ("sin", "cos", "tan"):
            return self.trig(name, x)
        # asin, acos, atan: answers in degrees
        if name in ("asin", "acos") and abs(x) > 1:
            raise CalcError("OUT OF RANGE: -1 TO 1")
        exact = INVERSE_EXACT.get((name, x))
        if exact is not None:
            return Fraction(exact)
        f = {"asin": math.asin, "acos": math.acos, "atan": math.atan}[name]
        return self.approx(_tidy(math.degrees(f(float(x)))))

    def trig(self, name, x):
        """Degrees. Multiples of 30 and 45 degrees come out exact where they can."""
        deg = x % 360
        if deg.denominator == 1 and int(deg) in TRIG_EXACT[name]:
            v = TRIG_EXACT[name][int(deg)]
            if v is None:
                raise CalcError("UNDEFINED: TAN " + _plain(x))
            return Fraction(v)
        r = math.radians(float(deg))
        return self.approx(_tidy({"sin": math.sin, "cos": math.cos, "tan": math.tan}[name](r)))


PI = Fraction(decimal.Decimal("3.141592653589793238462643383279502884197"))
E = Fraction(decimal.Decimal("2.718281828459045235360287471352662497757"))

TRIG_EXACT = {
    "sin": {0: 0, 30: Fraction(1, 2), 90: 1, 150: Fraction(1, 2), 180: 0, 210: Fraction(-1, 2),
            270: -1, 330: Fraction(-1, 2)},
    "cos": {0: 1, 60: Fraction(1, 2), 90: 0, 120: Fraction(-1, 2), 180: -1, 240: Fraction(-1, 2),
            270: 0, 300: Fraction(1, 2)},
    "tan": {0: 0, 45: 1, 90: None, 135: -1, 180: 0, 225: 1, 270: None, 315: -1},
}
INVERSE_EXACT = {
    ("asin", 0): 0, ("asin", 1): 90, ("asin", -1): -90, ("asin", Fraction(1, 2)): 30,
    ("asin", Fraction(-1, 2)): -30,
    ("acos", 1): 0, ("acos", 0): 90, ("acos", -1): 180, ("acos", Fraction(1, 2)): 60,
    ("acos", Fraction(-1, 2)): 120,
    ("atan", 0): 0, ("atan", 1): 45, ("atan", -1): -45,
}


def _tidy(f):
    """A float from math.* as a fraction, rounded to 13 decimal places so that
    float noise (sin 360.5 - ..., asin 0.5 = 30.000000000000004) doesn't show."""
    return Fraction(decimal.Decimal(repr(round(f, 13))))


def _exact_log10(x):
    if x.denominator == 1:
        n, k = x.numerator, 0
        while n % 10 == 0:
            n //= 10
            k += 1
        return k if n == 1 else None
    if x.numerator == 1:
        k = _exact_log10(Fraction(x.denominator))
        return -k if k is not None else None
    return None


def evaluate(expr, ans=Fraction(0)):
    """(value, exact) for an expression string, or (None, True) if it's empty.
    Raises CalcError with a banner-ready message."""
    p = Parser(tokenize(expr), ans)
    try:
        v = p.parse()
    except (decimal.InvalidOperation, decimal.DivisionByZero):
        raise CalcError("MATH ERROR")
    except (OverflowError, MemoryError, decimal.Overflow):
        raise CalcError("TOO BIG")
    except RecursionError:
        raise CalcError("TOO MANY BRACKETS")
    return v, p.exact


def missing_parens(expr):
    """How many ")" the evaluator will close for you."""
    depth = 0
    for ch in expr:
        if ch == "(":
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
    return depth


# ---- showing a result ------------------------------------------------------

def _plain(q):
    return format_number(q, 30)[0]


def format_number(q, max_chars):
    """Text for q in at most max_chars characters, and whether it's exact.

    Integers and terminating decimals are shown in full when they fit;
    otherwise the value is rounded to as many digits as fit, switching to
    scientific notation (1.2345E+20) for very big or very small numbers.
    """
    max_chars = max(max_chars, 7)
    if q == 0:
        return "0", True
    neg = q < 0
    a = -q if neg else q
    room = max_chars - neg
    sign = "-" if neg else ""

    # Exact decimal expansion, if the denominator is only 2s and 5s.
    den, twos, fives = a.denominator, 0, 0
    while den % 2 == 0:
        den //= 2
        twos += 1
    while den % 5 == 0:
        den //= 5
        fives += 1
    if den == 1:
        places = max(twos, fives)
        digits = str(a.numerator * 10 ** places // a.denominator)
        if places == 0:
            text = digits
        else:
            digits = digits.rjust(places + 1, "0")
            text = digits[:-places] + "." + digits[-places:]
        if len(text) <= room:
            return sign + text, True

    # Rounded, fixed point if the magnitude allows it.
    with decimal.localcontext() as ctx:
        ctx.prec = max_chars + 5
        d = decimal.Decimal(a.numerator) / decimal.Decimal(a.denominator)
        exp10 = d.adjusted()                     # floor(log10(a))
        if -4 <= exp10 < room:
            int_digits = max(exp10 + 1, 1)
            places = room - int_digits - 1       # room left after the point
            if places >= 1 or int_digits <= room:
                places = max(places, 0)
                r = d.quantize(decimal.Decimal(1).scaleb(-places), rounding=decimal.ROUND_HALF_EVEN)
                text = format(r, "f")
                if "." in text:
                    text = text.rstrip("0").rstrip(".")
                if len(text) <= room and text not in ("0", ""):
                    return sign + text, False
        # Scientific: m.mmmE+xx
        e_text = "E%+d" % exp10
        mant_digits = max(1, room - len(e_text) - 1)      # digits incl. the one before the point
        m = d.scaleb(-exp10).quantize(decimal.Decimal(1).scaleb(-(mant_digits - 1)),
                                      rounding=decimal.ROUND_HALF_EVEN)
        if m >= 10:                                       # 9.99 rounded up to 10.0
            exp10 += 1
            e_text = "E%+d" % exp10
            m = (m / 10).quantize(decimal.Decimal(1).scaleb(-(mant_digits - 1)))
        mt = format(m, "f")
        if "." in mt:
            mt = mt.rstrip("0").rstrip(".")
        return sign + mt + e_text, False


def to_store(q):
    """A fraction as text for the history file (exact)."""
    return "%d/%d" % (q.numerator, q.denominator)


def from_store(s):
    return Fraction(s)
