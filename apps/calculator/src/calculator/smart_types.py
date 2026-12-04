"""An answer from the SymPy side, without importing SymPy (the app uses this)."""

from fractions import Fraction


class Answer:
    """What to show: a title saying how the question was read, then rows of
    (text, approximation or None). value is the number ANS takes, if any."""

    def __init__(self, title, rows, value=None):
        self.title = title
        self.rows = rows
        self.value = value

    def to_json(self):
        return {"title": self.title, "rows": self.rows,
                "value": None if self.value is None else "%d/%d" % (self.value.numerator, self.value.denominator)}

    def summary(self):
        return "; ".join(r[0] for r in self.rows[:2]) + ("; …" if len(self.rows) > 2 else "")


def answer_from_json(d):
    v = d.get("value")
    return Answer(d["title"], [tuple(r) for r in d["rows"]], Fraction(v) if v else None)
