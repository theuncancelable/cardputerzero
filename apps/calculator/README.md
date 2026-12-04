# Calculator

A calculator for the CardputerZero in the flipkit pixel style, replacing M5's.
Written from scratch; no code from github.com/CardputerZero/Calculator.

- Type sums on the keyboard; the answer previews dim as you type and lights up on enter.
- Exact arithmetic: numbers are fractions, so `0.1+0.2` is `0.3` and `1/3*3` is `1`.
  `=` beside the answer means exact, `≈` means rounded.
- Big answer at scale 3 (scale 2 when more digits are needed), expression above it,
  last two sums below. Errors (divide by zero, syntax, not a real number…) show in a red banner.
- **Ask in words** (offline, SymPy): `solve x^2+3x=4`, `derivative of x^2 sin x`,
  `integrate x^2 from 0 to 3`, `limit sin x/x as x to 0`, `series of e^x`, `factor x^2-9`,
  `expand`, `simplify`, `roots of …`, `5 miles in km`, `100 f to c`, `15% of 80`, `20% off 45`,
  `30 is what percent of 120`, `is 97 prime`, `10th prime`, `gcd of 12 and 18`,
  `mean/median/sum/std of 3, 5, 7`, `255 in binary/hex/roman`, `5 plus 3 times 2`.
  An expression with letters is shown simplified, factored and expanded; an equation is solved.
- **Tools** (fn+8, the gear): a **unit converter** (length, mass, temperature, volume, speed,
  data, time, area, energy, pressure: type an amount, sums allowed; pick kind / from / to with
  fn+F X and fn+Z C; fn+6 swaps), **number bases** (DEC, HEX, BIN, OCT side by side; type in
  whichever row is selected) and **tip & split** (bill, tip %, people; fn+5 6 7 for 15/18/20%;
  rounded to cents half-up). Enter or USE puts the result back into the calculator as ANS.
  Percent questions ("15% of 80", "20% off 45") stay in the main line.
- History (newest first, kept in `~/.config/calculator/config.json` with `ans`).

Package name is **`flipcalc`** (APPLaunch already owns `calculator.png` for M5's built-in
calculator); it shows on the home screen as "Calculator".

## Keys

| Key | Does |
|---|---|
| 0–9, letters, space | type (`x` is a variable, or × between numbers: `3x4`) |
| sym + 8 9 0 R T N 6 5 1 B Y V J | `* ( ) - + / ^ % ! . = , >` |
| enter | work it out (enter again on an answer: show it in full) |
| **fn+H** | help for the screen you're on |
| del | delete before the cursor (after a result: edit that sum) |
| fn+del | clear |
| ESC | clear; on an empty line, ESC twice quits |
| fn+Z / fn+C | move the cursor |
| fn+F / fn+X | step through earlier sums |
| tab | history |
| **fn+4 … fn+8** | soft keys: `( )` (opens or closes), `√`, `ANS`, history, tools |

Since 4–8 type digits here, the soft-key bar is on **fn**+4–8 (the driver sends F4–F8).
In history: fn+F/X move, enter edits that sum again, fn+8 clears all (asks first).

After a result, an operator carries on from it (`+5` becomes `ans+5`); anything else starts afresh.

## How questions are answered

Enter first tries the exact evaluator below (instant). If that can't read the line and it has
words, letters or `=`, the line goes to `smart.py` in a worker process (`worker.py`, started by
`brain.py` as soon as you type a letter, so SymPy's 2 s load is usually done by the time you
press enter). A spinner shows while it works; ESC cancels, and after 25 s it gives up. Either
way the worker is killed and restarted, so a hard integral can't hang the app. Questions are
matched against phrasings in `smart.INTENTS`; the maths in them is parsed by a hand-written
parser that builds SymPy objects (no `eval`, no `sympy.parse_expr`). In algebra, trig is in
radians, as in any computer algebra system; plain sums keep degrees. Answers open on their own
screen (title = how the question was read, then each result with its decimal value).
Measured on the device: worker ready plus first answer in under 4 s, then about 0.1–0.5 s per question,
using about 50 MB of extra RAM.

Wolfram Engine is also in the Raspberry Pi repo (free for personal use), but it's a 2.2 GB
download (5.3 GB installed) for a 352 MB device, and its natural-language input needs Wolfram's
servers, so SymPy was chosen.

## Maths

- Precedence: `-2^2 = -4`, `2^3^2 = 512`, implicit × (`2(3)`, `2pi`, `3√16`).
- `200+10%` is 220 (`a ± b%` is a percentage of a); elsewhere `%` is ÷100.
- Functions bind tightly: `√4^2 = (√4)^2`, `sin30+1 = sin(30)+1`. Missing `)` at the end are closed for you (shown dim).
- Trig is in degrees. Multiples of 30° and 45° are exact (`sin30 = 0.5`, `tan90` is an error).
- Roots, logs and fractional powers are exact when the answer is rational (`8^(2/3) = 4`,
  `log1000 = 3`), else 40-digit decimals. Results over ~4000 digits and `n!` over 1000! are refused.

## Develop

```bash
python3 -m unittest discover -s tests          # evaluator tests; SymPy tests skip without SymPy (run them on the device)
PYTHONPATH=src python3 -m calculator --preview preview   # every screen to PNG
HOST=user@cardputer ./deploy.sh             # test, package on the device, install
```

Layout follows `../a1panel`: `src/flipkit` links to the shared kit (`tar -h` sends the real
files; `packaging/stage.sh` installs them next to the app). `src/calculator/calc.py` is the
evaluator (recursive descent over `fractions.Fraction`, no `eval`), `ui.py` the screens,
`keys.py` the key map, `smart.py` the plain-English layer, `tools.py` the extras, `units.py` the unit table (shared). `tools/make_icon.py` draws `packaging/icon.png`. Logs go to
`~/.cache/calculator/calculator.log`.

## Notes on the keyboard

Input uses flipkit's typing mode: the home and answer screens are text boxes (`wants_text`;
the home screen via `Calculator.wants_text()`, since the kit only asks screens on the stack).
The kit maps the Sym layer's private key codes from the device's keymap file, so Sym+8 types
`*`, digits 4–8 type, and the soft keys are on fn+4–8. Symbol glyphs come from the kit's font.
The history list is a normal navigation screen, where 4–8 are the soft keys.
