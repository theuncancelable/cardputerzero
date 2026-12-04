"""Keys for the calculator.

Typing comes from flipkit's typing mode (the home and answer screens set
wants_text): letters, digits (4-8 included), space and the Sym layer arrive as
"ch:<c>", Backspace "del", Fn+Delete "fdel", Tab "tab", Enter "ok", and the soft
keys move to Fn+4..8. The kit reads the Sym layer's private key codes from the
device's keymap file, so Sym+8 types "*".

The history list is a normal (navigation) screen: there only Tab needs adding.
"""

from flipkit.keys import e

KEYMAP = {} if e is None else {e.KEY_TAB: "tab"}
REPEATABLE = ()
