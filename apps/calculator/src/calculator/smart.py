"""Plain-English questions and algebra, answered with SymPy.

  answer("solve x^2 + 3x = 4")          -> x = -4, x = 1
  answer("derivative of x^2 sin x")     -> x^2·cos(x) + 2x·sin(x)
  answer("integrate x^2 from 0 to 3")   -> 9
  answer("5 miles in km")               -> 8.04672 km
  answer("is 97 prime")                 -> YES

The question is matched against a list of phrasings (see INTENTS), and the
maths in it is parsed by a small recursive-descent parser that builds SymPy
objects directly: no eval(), and no sympy.parse_expr (which uses eval).

Plain sums never get here: the calculator tries its own exact evaluator
first (calc.py), so trig in plain sums is in degrees while algebra here is in
radians, as in any computer algebra system.

This module imports SymPy (2 s and ~50 MB on the CM0), so the app runs it in
a worker process (worker.py) and only loads it when a question needs it.
"""

import decimal
import re
from fractions import Fraction

import sympy as sp

from .calc import CalcError, evaluate, format_number
from .smart_types import Answer


class NotUnderstood(CalcError):
    pass


# ---- reading maths ---------------------------------------------------------

FUNCS = {
    "sqrt": sp.sqrt, "cbrt": sp.cbrt, "abs": sp.Abs, "ln": sp.log, "exp": sp.exp,
    "log": lambda a: sp.log(a, 10),
    "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "sec": sp.sec, "csc": sp.csc, "cot": sp.cot,
    "asin": sp.asin, "acos": sp.acos, "atan": sp.atan,
    "arcsin": sp.asin, "arccos": sp.acos, "arctan": sp.atan,
    "sinh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh,
    "floor": sp.floor, "ceil": sp.ceiling,
}
CONSTS = {"pi": sp.pi, "e": sp.E, "inf": sp.oo, "infinity": sp.oo, "oo": sp.oo, "ans": None}
NAMES = sorted(list(FUNCS) + list(CONSTS), key=len, reverse=True)
OPS = {"+": "+", "-": "-", "−": "-", "*": "*", "×": "*", "·": "*", "/": "/", "÷": "/",
       "^": "^", "!": "!", "%": "%", "(": "(", ")": ")"}


def tokenize(s):
    out, i = [], 0
    while i < len(s):
        ch = s[i]
        if ch.isspace():
            i += 1
        elif ch.isdigit() or ch == ".":
            j = i
            while j < len(s) and (s[j].isdigit() or s[j] == "."):
                j += 1
            try:
                out.append(("num", Fraction(s[i:j])))
            except ValueError:
                raise CalcError("SYNTAX ERROR: BAD NUMBER " + s[i:j])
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
            word, k, run = s[i:j].lower(), 0, 0
            while k < len(word):                      # "xsinx" = x·sin(x), "xy" = x·y
                name = next((n for n in NAMES if word.startswith(n, k)), None)
                if name in FUNCS:
                    out.append(("func", name))
                elif name is not None:
                    out.append(("const", name))
                else:
                    name = word[k]
                    out.append(("var", name))
                    run += 1
                    if run >= 3:                      # a word, not a product of letters
                        raise NotUnderstood("DIDN'T UNDERSTAND \"%s\"" % word.upper())
                if name in FUNCS or name in CONSTS:
                    run = 0
                k += len(name)
            i = j
        else:
            raise CalcError("SYNTAX ERROR: CAN'T USE " + ch)
    return out


class Parser:
    """Same grammar as calc.Parser, building SymPy expressions. A function
    without brackets takes the run of numbers and letters after it:
    sin 2x = sin(2x), sin x cos x = sin(x)·cos(x), sin x^2 = sin(x^2)."""

    def __init__(self, tokens, ans):
        self.t, self.i, self.ans = tokens, 0, ans

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def at_op(self, *ops):
        kind, v = self.peek()
        return kind == "op" and v in ops

    def parse(self):
        if not self.t:
            raise NotUnderstood("NOTHING TO WORK OUT")
        v = self.expr()
        if self.i < len(self.t):
            raise CalcError("SYNTAX ERROR")
        return v

    def expr(self):
        v = self.term()
        while self.at_op("+", "-"):
            op = self.take()[1]
            rhs = self.term()
            v = v + rhs if op == "+" else v - rhs
        return v

    def term(self):
        v = self.unary()
        while True:
            kind, val = self.peek()
            if kind == "op" and val in "*/":
                self.take()
                rhs = self.unary()
                if val == "/" and rhs == 0:
                    raise CalcError("DIVIDE BY ZERO")
                v = v * rhs if val == "*" else v / rhs
            elif kind in ("num", "func", "const", "var") or (kind == "op" and val == "("):
                v = v * self.unary()
            else:
                return v

    def unary(self):
        if self.at_op("-"):
            self.take()
            return -self.unary()
        if self.at_op("+"):
            self.take()
            return self.unary()
        return self.power()

    def power(self):
        base = self.postfix()
        if self.at_op("^"):
            self.take()
            return base ** self.unary()
        return base

    def postfix(self):
        v = self.primary()
        while self.at_op("!", "%"):
            v = sp.factorial(v) if self.take()[1] == "!" else v / 100
        return v

    def primary(self):
        kind, val = self.take()
        if kind == "num":
            return sp.Rational(val.numerator, val.denominator)
        if kind == "var":
            return sp.Symbol(val)
        if kind == "const":
            return self.ans if val == "ans" else CONSTS[val]
        if kind == "func":
            if self.at_op("("):
                return FUNCS[val](self.primary())
            neg = False
            while self.at_op("-", "+"):
                neg ^= self.take()[1] == "-"
            arg = self.power()
            while self.peek()[0] in ("num", "var", "const") or self.at_op("("):
                arg = arg * self.power()          # sin 2x: the run of factors
            return FUNCS[val](-arg if neg else arg)
        if kind == "op" and val == "(":
            v = self.expr()
            if self.at_op(")"):
                self.take()
            elif self.i < len(self.t):
                raise CalcError("SYNTAX ERROR")
            return v
        if kind is None:
            raise CalcError("SYNTAX ERROR: SOMETHING MISSING")
        raise CalcError("SYNTAX ERROR: %s MISPLACED" % val)


def math(s, ans=Fraction(0)):
    """A SymPy expression (or Eq for "a = b") from text."""
    s = words_to_symbols(s)
    if s.count("=") == 1:
        lhs, rhs = s.split("=")
        return sp.Eq(math(lhs, ans), math(rhs, ans))
    if "=" in s:
        raise CalcError("SYNTAX ERROR: TOO MANY =")
    return Parser(tokenize(s), sp.Rational(ans.numerator, ans.denominator)).parse()


WORDS = [
    (r"\bmultiplied by\b", "*"), (r"\btimes\b", "*"), (r"\bdivided by\b", "/"), (r"\bover\b", "/"),
    (r"\bplus\b", "+"), (r"\bminus\b", "-"), (r"\bto the power of\b", "^"), (r"\bto the\b", "^"),
    (r"\bsquared\b", "^2"), (r"\bcubed\b", "^3"), (r"\bsquare root of\b", "sqrt "),
    (r"\bcube root of\b", "cbrt "), (r"\bpercent\b", "%"), (r"\bfactorial\b", "!"),
    (r"\bequals\b", "="), (r"\bis equal to\b", "="), (r"\bnatural log of\b", "ln "),
    (r"\blog of\b", "log "), (r"\babsolute value of\b", "abs "), (r"\bhalf of\b", "1/2*"),
    (r"\bdouble\b", "2*"), (r"\btriple\b", "3*"),
]


def words_to_symbols(s):
    for pat, rep in WORDS:
        s = re.sub(pat, rep, s)
    return s


# ---- showing results ---------------------------------------------------------

def pretty(e):
    """SymPy expression -> short text in the calculator's font."""
    s = sp.sstr(e)
    s = re.sub(r"\bsqrt\(", "√(", s)
    s = re.sub(r"√\((\w+)\)", r"√\1", s)
    s = re.sub(r"\bpi\b", "π", s)
    s = re.sub(r"\bE\b", "e", s)
    s = re.sub(r"\bI\b", "i", s)
    s = re.sub(r"\boo\b", "∞", s)
    s = re.sub(r"\blog\(", "ln(", s)
    s = s.replace("**", "^")
    s = re.sub(r"(\d)\*(?=[a-zA-Zπ√(])", r"\1", s)       # 3*x -> 3x
    s = s.replace("*", "·")
    return s


def approx(e, digits=12):
    """'1.41421356237' for a number that isn't a plain fraction, else None."""
    try:
        if not e.is_number or e.is_Rational or e.has(sp.oo, -sp.oo, sp.zoo, sp.nan):
            return None
        v = sp.N(e, digits + 3)
        re_, im_ = v.as_real_imag()
        if abs(im_) < sp.Float(10) ** (-digits):
            return _num(sp.Rational(str(re_)), digits)
        sign = "-" if im_ < 0 else "+"
        return "%s %s %si" % (_num(sp.Rational(str(re_)), 8), sign, _num(sp.Rational(str(abs(im_))), 8))
    except (TypeError, ValueError, AttributeError):
        return None


def _num(r, digits=12):
    return format_number(Fraction(int(r.p), int(r.q)), digits)[0]


def to_fraction(e):
    """The value ANS should take, for a real number result."""
    try:
        if e.is_Rational:
            return Fraction(int(e.p), int(e.q))
        if e.is_number and e.is_real and e.is_finite:
            return Fraction(decimal.Decimal(str(sp.N(e, 30))))
    except (TypeError, ValueError, decimal.InvalidOperation):
        pass
    return None


def row(e, prefix=""):
    a = approx(e)
    return (prefix + pretty(e), ("≈ " + a) if a else None)


def number_answer(title, e):
    return Answer(title, [row(e)], to_fraction(e))


# ---- the questions it understands -----------------------------------------------

def pick_var(e, wanted=None):
    if wanted:
        return sp.Symbol(wanted)
    free = sorted(e.free_symbols, key=lambda s: (s.name != "x", s.name))
    return free[0] if free else sp.Symbol("x")


def do_solve(m, ans):
    text, var = m.group("e"), m.group("v") or m.group("v0")
    parts = [p for p in re.split(r",|\band\b|;", text) if p.strip()]
    eqs = []
    for p in parts:
        e = math(p, ans)
        eqs.append(e if isinstance(e, sp.Equality) else sp.Eq(e, 0))
    free = set().union(*(q.free_symbols for q in eqs))
    if not free:                       # 2+2=4, or x = x + 1 (which SymPy turns into False)
        truth = all(bool(q) for q in eqs)
        if any(t[0] == "var" for t in tokenize(re.sub(r"[=,;]", " ", words_to_symbols(text)))):
            return Answer("SOLVE " + text.upper(), [("ALWAYS TRUE" if truth else "NO SOLUTION", None)])
        return Answer("CHECK " + text.upper(), [("TRUE" if truth else "FALSE", None)])
    if len(eqs) == 1:
        x = pick_var(eqs[0], var)
        sols = sp.solve(eqs[0], x)
        title = "SOLVE %s FOR %s" % (pretty_eq(eqs[0]), x)
        if not sols:
            return Answer(title, [("NO SOLUTION", None)])
        rows = [row(s, "%s = " % x) for s in sols]
        reals = [s for s in sols if s.is_real]
        return Answer(title, rows, to_fraction(reals[0]) if len(reals) == 1 else None)
    syms = sorted(free, key=lambda s: s.name)
    sols = sp.solve(eqs, syms, dict=True)
    title = "SOLVE " + ", ".join(pretty_eq(q) for q in eqs)
    if not sols:
        return Answer(title, [("NO SOLUTION", None)])
    rows = []
    for sol in sols:
        for k in syms:
            if k in sol:
                rows.append(row(sol[k], "%s = " % k))
    return Answer(title, rows)


def pretty_eq(q):
    return "%s = %s" % (pretty(q.lhs), pretty(q.rhs)) if isinstance(q, sp.Equality) else pretty(q)


def do_diff(m, ans):
    e = math(m.group("e"), ans)
    x = pick_var(e, m.group("v") or m.group("v2"))
    n = {"second": 2, "third": 3}.get(m.group("n") or "", 1)
    d = sp.simplify(sp.diff(e, x, n))
    mark = "'" * n
    title = "d%s/d%s%s %s" % ("" if n == 1 else "^%d" % n, x, "" if n == 1 else "^%d" % n, pretty(e))
    at = m.group("at")
    if at:
        a = math(at, ans)
        v = sp.simplify(d.subs(x, a))
        return Answer(title + " AT %s = %s" % (x, pretty(a)), [row(v, "f%s(%s) = " % (mark, pretty(a)))],
                      to_fraction(v))
    return Answer(title, [(pretty(d), None)])


def do_integrate(m, ans):
    e = math(m.group("e"), ans)
    x = pick_var(e, m.group("v"))
    lo, hi = m.group("a"), m.group("b")
    if lo is not None:
        a, b = math(lo, ans), math(hi, ans)
        r = sp.integrate(e, (x, a, b))
        title = "∫ %s d%s FROM %s TO %s" % (pretty(e), x, pretty(a), pretty(b))
        if r.has(sp.Integral):
            v = sp.N(sp.Integral(e, (x, a, b)), 12)
            return Answer(title, [("≈ " + _num(sp.Rational(str(v))), None)], to_fraction(v))
        return number_answer(title, sp.simplify(r))
    r = sp.integrate(e, x)
    title = "∫ %s d%s" % (pretty(e), x)
    if r.has(sp.Integral):
        raise CalcError("NO FORMULA: TRY A DEFINITE INTEGRAL (FROM A TO B)")
    return Answer(title, [(pretty(sp.simplify(r)) + " + C", None)])


def do_limit(m, ans):
    e = math(m.group("e"), ans)
    x = sp.Symbol(m.group("v")) if m.group("v") else pick_var(e)
    a = math(m.group("a"), ans)
    side = {"left": "-", "right": "+"}.get(m.group("side") or "", "+-")
    try:
        r = sp.limit(e, x, a, dir=side) if a not in (sp.oo, -sp.oo) else sp.limit(e, x, a)
    except ValueError:
        raise CalcError("NO LIMIT: LEFT AND RIGHT DIFFER")
    return number_answer("LIMIT OF %s AS %s → %s" % (pretty(e), x, pretty(a)), r)


def do_series(m, ans):
    e = math(m.group("e"), ans)
    x = pick_var(e, m.group("v"))
    a = math(m.group("a"), ans) if m.group("a") else 0
    s = sp.series(e, x, a, 6).removeO()
    return Answer("SERIES OF %s AT %s = %s" % (pretty(e), x, pretty(sp.sympify(a))), [(pretty(s) + " + …", None)])


def do_transform(m, ans):
    verb = m.group("verb")
    e = math(m.group("e"), ans)
    if verb == "factor" and e.is_Integer:
        if e == 0:
            return Answer("FACTOR 0", [("0", None)])
        f = sp.factorint(e)
        text = " × ".join("%d^%d" % (p, k) if k > 1 else str(p) for p, k in sorted(f.items()))
        return Answer("PRIME FACTORS OF %s" % e, [(text or "1", None)])
    fn = {"factor": sp.factor, "expand": sp.expand, "simplify": sp.simplify,
          "partial fractions": sp.apart, "apart": sp.apart}[verb]
    r = fn(e)
    return Answer("%s %s" % (verb.upper(), pretty(e)), [row(r)], to_fraction(r) if r.is_number else None)


def do_roots(m, ans):
    e = math(m.group("e"), ans)
    q = e if isinstance(e, sp.Equality) else sp.Eq(e, 0)
    x = pick_var(q)
    sols = sp.solve(q, x)
    title = "ROOTS OF %s" % pretty(e)
    if not sols:
        return Answer(title, [("NONE", None)])
    return Answer(title, [row(s, "%s = " % x) for s in sols])


def _int(text, ans):
    v, _ = evaluate(text, ans)
    if v is None or v.denominator != 1:
        raise CalcError("NEEDS A WHOLE NUMBER")
    return int(v)


def do_prime(m, ans):
    n = _int(m.group("n"), ans)
    if sp.isprime(n):
        return Answer("IS %d PRIME?" % n, [("YES", None)])
    if n < 2:
        return Answer("IS %d PRIME?" % n, [("NO", None)])
    f = sp.factorint(n)
    text = " × ".join("%d^%d" % (p, k) if k > 1 else str(p) for p, k in sorted(f.items()))
    return Answer("IS %d PRIME?" % n, [("NO", None), ("= " + text, None)])


def do_nth_prime(m, ans):
    n = int(m.group("n"))
    if not 1 <= n <= 10 ** 6:
        raise CalcError("TOO BIG")
    p = sp.prime(n)
    return Answer("PRIME NUMBER %d" % n, [(str(p), None)], Fraction(int(p)))


def do_next_prime(m, ans):
    n = _int(m.group("n"), ans)
    p = sp.nextprime(n)
    return Answer("NEXT PRIME AFTER %d" % n, [(str(p), None)], Fraction(int(p)))


def numbers(text, ans):
    parts = [p for p in re.split(r",|\band\b|\s+", text.strip()) if p]
    vals = []
    for p in parts:
        v, _ = evaluate(p, ans)
        if v is not None:
            vals.append(v)
    if not vals:
        raise NotUnderstood("NO NUMBERS FOUND")
    return vals


def do_gcd(m, ans):
    vals = numbers(m.group("e"), ans)
    if any(v.denominator != 1 for v in vals):
        raise CalcError("NEEDS WHOLE NUMBERS")
    ints = [int(v) for v in vals]
    fn = m.group("f")
    r = sp.gcd(ints) if fn in ("gcd", "gcf", "hcf", "greatest common divisor") else sp.lcm(ints)
    name = "GCD" if fn in ("gcd", "gcf", "hcf", "greatest common divisor") else "LCM"
    return Answer("%s OF %s" % (name, ", ".join(map(str, ints))), [(str(r), None)], Fraction(int(r)))


def do_stats(m, ans):
    vals = numbers(m.group("e"), ans)
    fn = m.group("f")
    n = len(vals)
    s = sorted(vals)
    mean = sum(vals) / n
    if fn in ("mean", "average", "avg"):
        r, name = mean, "MEAN"
    elif fn == "median":
        r, name = (s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2), "MEDIAN"
    elif fn == "sum" or fn == "total":
        r, name = sum(vals), "SUM"
    elif fn == "product":
        r, name = Fraction(1), "PRODUCT"
        for v in vals:
            r *= v
    elif fn in ("max", "maximum", "largest"):
        r, name = s[-1], "MAX"
    elif fn in ("min", "minimum", "smallest"):
        r, name = s[0], "MIN"
    elif fn == "range":
        r, name = s[-1] - s[0], "RANGE"
    else:                                   # standard deviation / variance (sample)
        if n < 2:
            raise CalcError("NEEDS 2 OR MORE NUMBERS")
        var = sum((v - mean) ** 2 for v in vals) / (n - 1)
        if fn == "variance":
            r, name = var, "VARIANCE"
        else:
            e = sp.sqrt(sp.Rational(var.numerator, var.denominator))
            return number_answer("STANDARD DEVIATION (SAMPLE)", e)
    text, exact = format_number(r, 14)
    return Answer("%s OF %d NUMBERS" % (name, n), [(text if exact else "≈ " + text, None)], r)


def do_percent_of(m, ans):
    p, _ = evaluate(m.group("p"), ans)
    x, _ = evaluate(m.group("x"), ans)
    r = p * x / 100
    return Answer("%s%% OF %s" % (_f(p), _f(x)), [(_f(r), None)], r)


def do_percent_off(m, ans):
    p, _ = evaluate(m.group("p"), ans)
    x, _ = evaluate(m.group("x"), ans)
    r = x * (100 - p) / 100
    return Answer("%s WITH %s%% OFF" % (_f(x), _f(p)), [(_f(r), None), ("SAVES " + _f(x - r), None)], r)


def do_what_percent(m, ans):
    a, _ = evaluate(m.group("a"), ans)
    b, _ = evaluate(m.group("b"), ans)
    if b == 0:
        raise CalcError("DIVIDE BY ZERO")
    r = a * 100 / b
    return Answer("%s AS A PERCENT OF %s" % (_f(a), _f(b)), [(_f(r) + "%", None)], r)


def do_change(m, ans):
    a, _ = evaluate(m.group("a"), ans)
    b, _ = evaluate(m.group("b"), ans)
    if a == 0:
        raise CalcError("DIVIDE BY ZERO")
    r = (b - a) * 100 / a
    return Answer("CHANGE FROM %s TO %s" % (_f(a), _f(b)), [(("+" if r > 0 else "") + _f(r) + "%", None)], r)


def _f(q, n=12):
    text, exact = format_number(q, n)
    return text if exact else "≈" + text


def do_base(m, ans):
    n = _int(m.group("n"), ans)
    base = m.group("base")
    if base == "binary":
        text = bin(n).replace("0b", "")
    elif base in ("hex", "hexadecimal"):
        text = hex(n).replace("0x", "").upper()
    elif base == "octal":
        text = oct(n).replace("0o", "")
    else:                                    # roman
        if not 0 < n < 4000:
            raise CalcError("ROMAN: 1 TO 3999 ONLY")
        text, k = "", n
        for v, sym in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
                       (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
            while k >= v:
                text += sym
                k -= v
    return Answer("%d IN %s" % (n, base.upper()), [(text, None)])


from .units import TEMPS, U, convert, lookup as _unit  # noqa: E402,F401


def do_convert(m, ans):
    src, dst = _unit(m.group("u1")), _unit(m.group("u2"))
    if src is None or dst is None:
        raise NotUnderstood("UNKNOWN UNIT: " + (m.group("u1") if src is None else m.group("u2")).upper())
    v, _ = evaluate(m.group("n"), ans)
    if v is None:
        raise NotUnderstood("NO NUMBER")
    if src[0] != dst[0]:
        raise CalcError("CAN'T CONVERT %s TO %s" % (src[0].upper(), dst[0].upper()))
    r = convert(v, src, dst)
    if src[0] == "temp":
        unit2 = "°" + dst[1] if dst[1] != "K" else "K"
        unit1 = "°" + src[1] if src[1] != "K" else "K"
    else:
        unit1, unit2 = m.group("u1").strip(), m.group("u2").strip()
    return Answer("%s %s IN %s" % (_f(v), unit1.upper(), unit2.upper()), [(_f(r) + " " + unit2, None)], r)


NUM = r"[-+0-9.,/*^()a-z√π%! ]+?"
INTENTS = [
    (r"^(?:solve|solve for (?P<v0>[a-z]) in)\s+(?P<e>.+?)(?:\s+for\s+(?P<v>[a-z]))?$", do_solve),
    (r"^(?:(?P<n>second|third)\s+)?(?:derivative|differentiate|diff|d/d(?P<v2>[a-z]))(?:\s+of)?\s+(?P<e>.+?)"
     r"(?:\s+(?:with respect to|wrt|by)\s+(?P<v>[a-z]))?(?:\s+at\s+(?:[a-z]\s*=\s*)?(?P<at>.+))?$", do_diff),
    (r"^(?:integrate|integral(?:\s+of)?|antiderivative(?:\s+of)?|∫)\s+(?P<e>.+?)(?:\s*d(?P<v>[a-z]))?"
     r"(?:\s+from\s+(?P<a>.+?)\s+to\s+(?P<b>.+?))?$", do_integrate),
    (r"^(?:limit|lim)(?:\s+of)?\s+(?P<e>.+?)\s+as\s+(?P<v>[a-z])\s*(?:->|→|goes to|approaches|tends to|to)\s*"
     r"(?P<a>.+?)(?:\s+from\s+(?:the\s+)?(?P<side>left|right))?$", do_limit),
    (r"^(?:taylor\s+|maclaurin\s+|power\s+)?series(?:\s+of|\s+for)?\s+(?P<e>.+?)"
     r"(?:\s+(?:at|around|about)\s+(?:(?P<v>[a-z])\s*=\s*)?(?P<a>.+))?$", do_series),
    (r"^(?P<verb>factor|factorise|factorize|expand|simplify|partial fractions|apart)(?:\s+of)?\s+(?P<e>.+)$",
     lambda m, ans: do_transform(_fix_verb(m), ans)),
    (r"^(?:roots|zeros|zeroes|solutions)\s+of\s+(?P<e>.+)$", do_roots),
    (r"^is\s+(?P<n>.+?)\s+(?:a\s+)?prime(?:\s+number)?$", do_prime),
    (r"^(?:prime factors|prime factorization|prime factorisation|factors)\s+of\s+(?P<e>.+)$",
     lambda m, ans: do_transform(_Fake(verb="factor", e=m.group("e")), ans)),
    (r"^(?P<n>\d+)(?:st|nd|rd|th)\s+prime(?:\s+number)?$", do_nth_prime),
    (r"^next\s+prime\s+(?:after|from)\s+(?P<n>.+)$", do_next_prime),
    (r"^(?P<f>gcd|gcf|hcf|lcm|greatest common divisor|least common multiple)(?:\s+of)?\s+(?P<e>.+)$", do_gcd),
    (r"^(?P<f>mean|average|avg|median|sum|total|product|max|maximum|largest|min|minimum|smallest|range|"
     r"standard deviation|std|stdev|sd|variance)(?:\s+of)?\s+(?P<e>.+)$", do_stats),
    (r"^(?P<p>%s)\s*%%\s+of\s+(?P<x>.+)$" % NUM, do_percent_of),
    (r"^(?P<p>%s)\s*%%\s+off(?:\s+of)?\s+(?P<x>.+)$" % NUM, do_percent_off),
    (r"^(?P<x>.+?)\s+(?:minus|less|with)\s+(?P<p>%s)\s*%%(?:\s+off)?$" % NUM, do_percent_off),
    (r"^(?P<a>.+?)\s+is\s+what\s+(?:%|percent|percentage)\s+of\s+(?P<b>.+)$", do_what_percent),
    (r"^(?:what\s+)?(?:%|percent|percentage)\s+(?:is\s+)?(?P<a>.+?)\s+of\s+(?P<b>.+)$", do_what_percent),
    (r"^(?:percent(?:age)?\s+)?change\s+from\s+(?P<a>.+?)\s+to\s+(?P<b>.+)$", do_change),
    (r"^(?P<n>.+?)\s+(?:in|to|as)\s+(?P<base>binary|hex|hexadecimal|octal|roman(?: numerals)?)$",
     lambda m, ans: do_base(_Fake(n=m.group("n"), base=m.group("base").split()[0]), ans)),
    (r"^(?P<n>[-+0-9.,/*^() ]+?)\s*(?P<u1>[a-z°][a-z°/0-9 ]*?)\s+(?:in|to|into|as)\s+(?P<u2>[a-z°][a-z°/0-9 ]*)$",
     do_convert),
]


class _Fake:
    def __init__(self, **kw):
        self.kw = kw

    def group(self, k):
        return self.kw.get(k)


def _fix_verb(m):
    verb = m.group("verb")
    verb = {"factorise": "factor", "factorize": "factor"}.get(verb, verb)
    return _Fake(verb=verb, e=m.group("e"))


FILLER = re.compile(r"^(?:please\s+|can you\s+|could you\s+|what(?:'s| is| are)\s+|whats\s+|calculate\s+|compute\s+|"
                    r"evaluate\s+|work out\s+|find\s+|tell me\s+|give me\s+|show\s+|how much is\s+)+")


def normalise(text):
    s = text.strip().lower()
    s = s.replace("×", "*").replace("÷", "/").replace("−", "-").replace("→", "->")
    s = re.sub(r"[?]+$", "", s).strip()
    s = FILLER.sub("", s)
    s = re.sub(r"^the\s+", "", s)
    s = re.sub(r"\s+", " ", s)
    return s


def answer(text, ans=Fraction(0)):
    """An Answer for a question, or CalcError / NotUnderstood."""
    s = normalise(text)
    if not s:
        raise NotUnderstood("NOTHING TO WORK OUT")
    try:
        for pattern, fn in INTENTS:
            m = re.match(pattern, s)
            if m:
                try:
                    return fn(m, ans)
                except NotUnderstood:
                    continue
        return plain(s, ans)
    except (CalcError, NotUnderstood):
        raise
    except ZeroDivisionError:
        raise CalcError("DIVIDE BY ZERO")
    except (NotImplementedError, sp.PolynomialError) as err:
        raise CalcError("CAN'T DO THAT ONE: " + type(err).__name__.upper())
    except RecursionError:
        raise CalcError("TOO DEEP")
    except (TypeError, ValueError, AttributeError) as err:
        raise CalcError("MATH ERROR: " + str(err)[:40].upper())


def plain(s, ans):
    """No keyword: a number in words, an equation to solve, or an
    expression to simplify (with its other forms, like Wolfram Alpha)."""
    w = words_to_symbols(s)
    try:
        v, exact = evaluate(w, ans)
        if v is not None:
            text, ok = format_number(v, 14)
            return Answer(w.upper(), [(text if exact and ok else "≈ " + text, None)], v)
    except CalcError:
        pass
    try:
        e = math(s, ans)
    except CalcError:
        raise NotUnderstood("DIDN'T UNDERSTAND: TRY \"SOLVE X^2=4\"")
    if isinstance(e, sp.Equality):
        return do_solve(_Fake(e=s, v=None), ans)
    if not e.free_symbols:
        return number_answer(pretty(e), sp.simplify(e))
    forms, rows = [], []
    for label, f in (("", sp.simplify), ("FACTORED: ", sp.factor), ("EXPANDED: ", sp.expand)):
        r = f(e)
        if all(r != x for x in forms):
            forms.append(r)
            rows.append((label + pretty(r), None))
    return Answer(pretty(e), rows)
