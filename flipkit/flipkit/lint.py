"""Layout checks for flipkit screens: text that doesn't fit where it's drawn.

Off by default and free on the device. Turn it on before any Canvas is made
(lint.enable()); then every Canvas notes each piece of text it draws, the box
it was meant to stay inside (Canvas.region) and what was painted over it.
check(canvas) turns that into a list of problems:

  off-screen   text past the edge of the safe area
  overflow     text wider or taller than its box (soft key, banner, dialog,
               list row...), or closer than the box's padding to its edge
  overlap      two visible pieces of text on top of each other
  under-bar    a screen's text hidden under the soft-key bar
  truncated    (warning) text shortened with "~" to fit

The kit's widgets declare their boxes; an app's own drawing gets the
off-screen, overlap and under-bar checks without doing anything. The uicheck
tool (tools/uicheck) runs every app's previews this way.
"""

from . import gfx

ERRORS = ("off-screen", "overflow", "overlap", "under-bar")


def enable(on=True):
    gfx.TRACE = bool(on)


def _issue(kind, m, msg):
    return {"kind": kind, "text": m["s"], "box": list(m["box"]),
            "where": " > ".join(m["regions"]) or "screen", "msg": msg}


def check(canvas):
    if canvas.marks is None:
        return []
    out = []
    shown = []
    for m in canvas.marks:
        x0, y0, x1, y1 = m["box"]
        under = m["under"]
        if under is not None:
            if under[6]:
                out.append(_issue("under-bar", m, "hidden under the %s" % under[4]))
            continue
        shown.append(m)
        if x0 < 0 or y0 < 0 or x1 > gfx.W or y1 > gfx.H:
            past = max(-x0, -y0, x1 - gfx.W, y1 - gfx.H)
            out.append(_issue("off-screen", m, "%d px past the screen edge" % past))
        r = m["region"]
        if r is not None:
            rx, ry, rw, rh, name, pad, _ = r
            over = max(rx + pad - x0, ry + pad - y0, x1 - (rx + rw - pad), y1 - (ry + rh - pad))
            if over > 0:
                wide = (x1 - x0) - (rw - 2 * pad)
                what = ("%d px too wide for the %s" % (wide, name) if wide > 0 else
                        "%d px outside the %s's padding" % (over, name))
                out.append(_issue("overflow", m, what))
        if m["s"].endswith("~"):
            out.append(_issue("truncated", m, "shortened to fit"))
    for i, a in enumerate(shown):
        ax0, ay0, ax1, ay1 = a["box"]
        for b in shown[i + 1:]:
            if a["box"] == b["box"] and a["s"] == b["s"]:
                continue                  # drawn twice on purpose (outline, bold)
            bx0, by0, bx1, by1 = b["box"]
            if ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1:
                out.append(_issue("overlap", b, "overlaps %r" % a["s"]))
    return out


def errors(issues):
    return [i for i in issues if i["kind"] in ERRORS]
