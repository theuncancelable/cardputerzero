"""QR codes as module matrices and as crisp black-and-white pictures.

Codes come from the built-in encoder (encoder.py: byte mode, level M,
versions 1-15), identical module for module to python3-qrcode's. Other apps
can import this module on its own (it needs only Pillow):

    from flipqr import qr
    m = qr.matrix("https://example.com")           # rows of bools, no quiet zone
    img = qr.picture(m, 140)                       # PIL "RGB", 140 x 140, quiet zone included
"""

from PIL import Image

from . import encoder

EC = "M"
MAX_VERSION = encoder.MAX_VERSION   # 77 modules: 2 px each still fits the full-screen view
MIN_QUIET = 2                 # modules of white kept around the code, at least
QUIET = 4                     # ...and as many as fit, up to the standard 4

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)


class TooLong(ValueError):
    pass


def encode(text):
    """-> (version, matrix): the smallest code for text (UTF-8, byte mode) at level M."""
    if not text:
        raise ValueError("nothing to encode")
    try:
        return encoder.encode(text)
    except ValueError as e:
        raise TooLong(str(e)) from None


def matrix(text):
    return encode(text)[1]


def layout(n, avail):
    """Module size and quiet zone (in modules) for an n-module code in a square of
    avail px: the largest whole-pixel module that keeps MIN_QUIET modules of
    white around it. -> (module_px, quiet_modules); module_px 0 if it can't fit."""
    px = avail // (n + 2 * MIN_QUIET)
    if px < 1:
        return 0, 0
    quiet = min(QUIET, (avail // px - n) // 2)
    return px, quiet


def picture(m, avail, square=True):
    """The code drawn at the largest whole-pixel module size inside avail x avail
    px, centred on white (the quiet zone). Pure black and white, RGB.
    square=False: just the code and its quiet zone, not the whole avail square."""
    n = len(m)
    px, quiet = layout(n, avail)
    if not px:
        raise TooLong("needs %d px" % (n + 2 * MIN_QUIET))
    code = Image.new("1", (n, n), 1)
    code.putdata([0 if v else 1 for row in m for v in row])
    code = code.resize((n * px, n * px), Image.NEAREST)
    side = avail if square else (n + 2 * quiet) * px
    img = Image.new("RGB", (side, side), WHITE)
    off = (side - n * px) // 2
    img.paste(code.convert("RGB"), (off, off))
    return img


def fits(m, avail):
    """True if the code gets modules of at least 2 px in avail (1 px won't scan)."""
    return layout(len(m), avail)[0] >= 2


# ---- Wi-Fi join codes ------------------------------------------------------------

def _esc(s):
    for ch in "\\;,:\"":
        s = s.replace(ch, "\\" + ch)
    return s


def wifi(ssid, password=None, security="WPA", hidden=False):
    """The text of a Wi-Fi join code (as phones' cameras read it)."""
    if not password:
        security, password = "nopass", ""
    s = "WIFI:T:%s;S:%s;" % (security, _esc(ssid))
    if password:
        s += "P:%s;" % _esc(password)
    if hidden:
        s += "H:true;"
    return s + ";"
