"""Built-in universal remotes: every button sends the same key in each brand's code,
one after another, like Flipper's universal remote. Codes are the brands' published
TV codes (Samsung 0xE0E0..., LG 0x20DF..., Sony SIRC device 1, Philips RC5 system 0,
Toshiba 0x02FD...)."""

from .irfile import Remote
from .irproto import Signal

#            name        Samsung32 07  LG NEC 04  Sony SIRC 01  Philips RC5 00  Toshiba NEC 40
TV = [("Power",    0x02, 0x08, 0x15, 0x0C, 0x12),
      ("Vol_up",   0x07, 0x02, 0x12, 0x10, 0x1A),
      ("Vol_dn",   0x0B, 0x03, 0x13, 0x11, 0x1E),
      ("Mute",     0x0F, 0x09, 0x14, 0x0D, 0x10),
      ("Ch_next",  0x12, 0x00, 0x10, 0x20, 0x1B),
      ("Ch_prev",  0x10, 0x01, 0x11, 0x21, 0x1F)]

BRANDS = ("SAMSUNG", "LG", "SONY", "PHILIPS", "TOSHIBA")


def tv():
    sigs = []
    for name, sam, lg, sony, phil, tosh in TV:
        sigs += [Signal(name, "Samsung32", 0x07, sam), Signal(name, "NEC", 0x04, lg),
                 Signal(name, "SIRC", 0x01, sony), Signal(name, "RC5", 0x00, phil),
                 Signal(name, "NEC", 0x40, tosh)]
    return Remote("UNIVERSAL TV", sigs, builtin=True)


def remotes():
    return [tv()]
