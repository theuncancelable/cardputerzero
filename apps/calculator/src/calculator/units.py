"""Units for the converter screen and for questions like "5 miles in km".
No SymPy here: the converter screen uses this directly.
"""

from fractions import Fraction

# Units: name -> (kind, size in the kind's base unit). Temperatures are special.
U = {}


def _units(kind, table):
    for names, size in table:
        for n in names.split():
            U[n] = (kind, Fraction(size))


_units("length", [("m meter meters metre metres", 1), ("cm centimeter centimeters", "0.01"),
                  ("mm millimeter millimeters", "0.001"), ("km kilometer kilometers kilometre kilometres", 1000),
                  ("in inch inches", "0.0254"), ("ft foot feet", "0.3048"), ("yd yard yards", "0.9144"),
                  ("mi mile miles", "1609.344"), ("nmi", 1852), ("um micron microns", "0.000001")])
_units("mass", [("kg kilogram kilograms kilo kilos", 1), ("g gram grams", "0.001"), ("mg milligram milligrams", "0.000001"),
                ("lb lbs pound pounds", "0.45359237"), ("oz ounce ounces", "0.028349523125"),
                ("st stone stones", "6.35029318"), ("t tonne tonnes", 1000), ("ton tons", "907.18474")])
_units("volume", [("l liter liters litre litres", 1), ("ml milliliter milliliters millilitre millilitres", "0.001"),
                  ("gal gallon gallons", "3.785411784"), ("qt quart quarts", "0.946352946"),
                  ("pt pint pints", "0.473176473"), ("cup cups", "0.2365882365"),
                  ("floz", "0.0295735295625"), ("tbsp tablespoon tablespoons", "0.01478676478125"),
                  ("tsp teaspoon teaspoons", "0.00492892159375"), ("m3", 1000), ("cc", "0.001")])
_units("time", [("s sec secs second seconds", 1), ("ms millisecond milliseconds", "0.001"),
                ("min mins minute minutes", 60), ("h hr hrs hour hours", 3600), ("day days d", 86400),
                ("week weeks wk", 604800), ("year years yr yrs", 31557600)])
_units("speed", [("m/s mps", 1), ("km/h kph kmh", Fraction(1000, 3600)), ("mph", "0.44704"),
                 ("knot knots kn", Fraction(1852, 3600)), ("ft/s fps", "0.3048")])
_units("data", [("bit bits", 1), ("byte bytes B", 8), ("kb kilobyte kilobytes", 8000), ("mb megabyte megabytes", 8 * 10 ** 6),
                ("gb gigabyte gigabytes", 8 * 10 ** 9), ("tb terabyte terabytes", 8 * 10 ** 12),
                ("kib", 8 * 1024), ("mib", 8 * 1024 ** 2), ("gib", 8 * 1024 ** 3)])
_units("energy", [("j joule joules", 1), ("kj kilojoule kilojoules", 1000), ("cal calorie calories", "4.184"),
                  ("kcal", 4184), ("wh", 3600), ("kwh", 3600000)])
_units("pressure", [("pa pascal pascals", 1), ("kpa", 1000), ("bar", 100000), ("psi", "6894.757293168"),
                    ("atm", 101325), ("mmhg", "133.322387415")])
_units("area", [("m2 sqm", 1), ("km2", 10 ** 6), ("ha hectare hectares", 10000), ("acre acres", "4046.8564224"),
                ("ft2 sqft", "0.09290304")])
TEMPS = {"c": "C", "celsius": "C", "°c": "C", "f": "F", "fahrenheit": "F", "°f": "F", "k": "K", "kelvin": "K"}


def lookup(name):
    n = name.strip().lower().replace(" per ", "/").replace("fl oz", "floz").replace("degrees ", "")
    n = {"sq m": "m2", "square meters": "m2", "square feet": "ft2", "sq ft": "ft2", "square km": "km2",
         "kilometers per hour": "km/h", "miles per hour": "mph", "meters per second": "m/s"}.get(n, n)
    if n in TEMPS:
        return ("temp", TEMPS[n])
    if n in U:
        return U[n]
    if n.endswith("s") and n[:-1] in U:
        return U[n[:-1]]
    return None


def convert(v, src, dst):
    """v (a Fraction) from unit src to unit dst, both from lookup(); same kind."""
    if src[0] == "temp":
        k = {"C": v + Fraction("273.15"), "F": (v - 32) * 5 / 9 + Fraction("273.15"), "K": v}[src[1]]
        return {"C": k - Fraction("273.15"), "F": (k - Fraction("273.15")) * 9 / 5 + 32, "K": k}[dst[1]]
    return v * src[1] / dst[1]


# What the converter screen offers: kind -> [(shown name, lookup name)], most used first.
KINDS = [
    ("LENGTH", ["mm", "cm", "m", "km", "in", "ft", "yd", "mi"]),
    ("MASS", ["mg", "g", "kg", "t", "oz", "lb", "st"]),
    ("TEMP", ["c", "f", "k"]),
    ("VOLUME", ["ml", "l", "tsp", "tbsp", "floz", "cup", "pt", "qt", "gal"]),
    ("SPEED", ["m/s", "km/h", "mph", "knot", "ft/s"]),
    ("DATA", ["bit", "byte", "kb", "mb", "gb", "tb", "kib", "mib", "gib"]),
    ("TIME", ["ms", "s", "min", "h", "day", "week", "year"]),
    ("AREA", ["m2", "km2", "ft2", "acre", "ha"]),
    ("ENERGY", ["j", "kj", "cal", "kcal", "wh", "kwh"]),
    ("PRESSURE", ["pa", "kpa", "bar", "psi", "atm", "mmhg"]),
]
SHOWN = {"c": "°C", "f": "°F", "k": "K", "floz": "FL OZ", "knot": "KNOT"}


def shown(name):
    return SHOWN.get(name, name.upper())
