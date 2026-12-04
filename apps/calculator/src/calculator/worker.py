"""The SymPy worker: one JSON question per line on stdin, one JSON answer per
line on stdout. Run by brain.Brain as `python3 -m calculator.worker`, so a
slow or stuck question can be killed without taking the app with it."""

import json
import logging
import os
import sys
import traceback
from fractions import Fraction


def main():
    log_dir = os.path.expanduser("~/.cache/calculator")
    os.makedirs(log_dir, exist_ok=True)
    logging.basicConfig(filename=os.path.join(log_dir, "worker.log"), level=logging.INFO,
                        format="%(asctime)s %(message)s")
    from .calc import CalcError
    from .smart import answer            # the slow import (SymPy), done once

    sys.stdout.write(json.dumps({"ready": True}) + "\n")
    sys.stdout.flush()
    for line in sys.stdin:
        try:
            q = json.loads(line)
        except ValueError:
            continue
        try:
            a = answer(q["q"], Fraction(q.get("ans", "0")))
            out = {"id": q.get("id"), "ok": a.to_json()}
        except CalcError as err:
            out = {"id": q.get("id"), "err": str(err)}
        except Exception:
            logging.error("question %r failed:\n%s", q.get("q"), traceback.format_exc())
            out = {"id": q.get("id"), "err": "CAN'T DO THAT ONE"}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
