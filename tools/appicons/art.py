"""One set of app icons for every CardputerZero app, in one style.

Rules (so every icon matches):
- Drawn at the size the launcher shows them: a 16x16 glyph centred in a 20x20
  tile (2 px margin), black ground.
- Two inks only: 'o' orange for the shape, 'w' white for at most one detail.
  '.' is empty (black), including holes cut into a shape.
- Light from the top left: the build bevels every orange shape (lit top/left
  edge, shaded bottom/right edge) and casts a 1 px drop shadow down-right, the
  same as the kit's raised keys. Never draw edges or shadows by hand.
- Solid silhouettes, no strokes thinner than 2 px except handles and pointers.
"""

GLYPHS = {}

GLYPHS["a1panel"] = [          # 3D printer: hotend on its rail, over a white part on the bed
    "oooooooooooooooo",
    "oooooooooooooooo",
    "................",
    "....oooooooo....",
    "....oooooooo....",
    "....oooooooo....",
    ".....oooooo.....",
    "......oooo......",
    ".......oo.......",
    "................",
    ".....wwwwww.....",
    ".....wwwwww.....",
    ".....wwwwww.....",
    "oooooooooooooooo",
    "oooooooooooooooo",
    "................",
]

GLYPHS["musicplayer"] = [      # two beamed eighth notes
    "......oooooooooo",
    "......oooooooooo",
    "......oooooooooo",
    "......oo......oo",
    "......oo......oo",
    "......oo......oo",
    "......oo......oo",
    "......oo......oo",
    "......oo......oo",
    "......oo..oooooo",
    "......oo.ooooooo",
    "..oooooo.ooooooo",
    ".ooooooo..ooooo.",
    ".ooooooo........",
    "..ooooo.........",
    "................",
]

GLYPHS["sysmon"] = [           # gauge with a white needle
    "................",
    ".....oooooo.....",
    "...oooooooooo...",
    "..oooo....oooo..",
    ".ooo........ooo.",
    ".oo..w.......oo.",
    "oo....w.......oo",
    "oo.....w......oo",
    "oo......ww....oo",
    "oo......ww....oo",
    "oo............oo",
    "................",
    "oooooooooooooooo",
    "oooooooooooooooo",
    "................",
    "................",
]

GLYPHS["filer"] = [            # folder with a white sheet
    "................",
    "ooooo...........",
    "oooooo..........",
    "oooooooooooooo..",
    "oo.wwwwwwwwww...",
    "oo.wwwwwwwwww...",
    "oo.wwwwwwwwww...",
    "oooooooooooooooo",
    "oooooooooooooooo",
    "oooooooooooooooo",
    "oooooooooooooooo",
    "oooooooooooooooo",
    "oooooooooooooooo",
    "oooooooooooooooo",
    "oooooooooooooooo",
    "................",
]

GLYPHS["flipcalc"] = [         # calculator: white display, 3x4 keys
    "..oooooooooooo..",
    "..oowwwwwwwwoo..",
    "..oowwwwwwwwoo..",
    "..oooooooooooo..",
    "..oo..o..o..oo..",
    "..oo..o..o..oo..",
    "..oooooooooooo..",
    "..oo..o..o..oo..",
    "..oo..o..o..oo..",
    "..oooooooooooo..",
    "..oo..o..o..oo..",
    "..oo..o..o..oo..",
    "..oooooooooooo..",
    "..oo..o..o..oo..",
    "..oo..o..o..oo..",
    "..oooooooooooo..",
]

GLYPHS["fliptimer"] = [         # stopwatch: solid body, crown, pusher; white hands only
    "......oooo......",
    ".......oo....oo.",
    ".......oo...oo..",
    ".....oooooo.....",
    "...oooooooooo...",
    "..oooooooooooo..",
    ".ooooooowoooooo.",
    ".ooooooowoooooo.",
    ".ooooooowoooooo.",
    ".ooooooowwwwooo.",
    ".oooooooooooooo.",
    ".oooooooooooooo.",
    "..oooooooooooo..",
    "...oooooooooo...",
    ".....oooooo.....",
    "................",
]


GLYPHS["flipnet"] = [           # Wi-Fi fan: three orange arcs, white source dot
    "................",
    "....oooooooo....",
    "..oooooooooooo..",
    ".ooo........ooo.",
    "oo............oo",
    "o....oooooo....o",
    "...oooooooooo...",
    "..ooo......ooo..",
    ".oo..........oo.",
    "......oooo......",
    ".....oooooo.....",
    "....ooo..ooo....",
    "................",
    ".......ww.......",
    "......wwww......",
    ".......ww.......",
]

GLYPHS["flipterm"] = [          # shell prompt: orange chevron, white cursor
    "................",
    "................",
    ".ooo............",
    "..ooo...........",
    "...ooo..........",
    "....ooo.........",
    ".....ooo........",
    ".....ooo........",
    "....ooo.........",
    "...ooo..........",
    "..ooo...........",
    ".ooo............",
    ".........wwwwww.",
    ".........wwwwww.",
    "................",
    "................",
]

GLYPHS["flipwiki"] = [          # magnifier over a white W: search the wiki
    "................",
    "...oooooo.......",
    "..oo....oo......",
    ".oo......oo.....",
    ".o.w.w.w..o.....",
    ".o.w.w.w..o.....",
    ".o.w.w.w..o.....",
    ".o..w.w...o.....",
    ".oo......oo.....",
    "..oo....oo......",
    "...oooooooo.....",
    "..........ooo...",
    "...........ooo..",
    "............ooo.",
    ".............oo.",
    "................",
]

GLYPHS["flipqr"] = [            # QR code: three finder rings and data, one white module
    "oooooo....oooooo",
    "oooooo....oooooo",
    "oo..oo.oo.oo..oo",
    "oo..oo.oo.oo..oo",
    "oooooo....oooooo",
    "oooooo....oooooo",
    "................",
    "oo..oo..oo..oo..",
    "oo..oo..oo..oo..",
    "................",
    "oooooo..oo..oo..",
    "oooooo..oo..oo..",
    "oo..oo......wwoo",
    "oo..oo......wwoo",
    "oooooo..oo..oooo",
    "oooooo..oo..oooo",
]

GLYPHS["flipvault"] = [         # padlock: thick shackle over a solid body, white keyhole
    "................",
    ".....oooooo.....",
    "....oooooooo....",
    "...ooo....ooo...",
    "...oo......oo...",
    "...oo......oo...",
    "...oo......oo...",
    ".oooooooooooooo.",
    ".oooooooooooooo.",
    ".oooooowwoooooo.",
    ".oooooowwoooooo.",
    ".ooooooowoooooo.",
    ".ooooooowoooooo.",
    ".oooooooooooooo.",
    ".oooooooooooooo.",
    "................",
]

GLYPHS["flipir"] = [            # remote with a white LED sending two orange waves up
    "...oooooooooo...",
    "..oooooooooooo..",
    ".ooo........ooo.",
    ".oo..........oo.",
    ".....oooooo.....",
    "....oooooooo....",
    "....oo....oo....",
    "................",
    ".....oooooo.....",
    ".....owwwwo.....",
    ".....oooooo.....",
    ".....o.oo.o.....",
    ".....oooooo.....",
    ".....o.oo.o.....",
    ".....oooooo.....",
    ".....oooooo.....",
]


# ---- other apps on the device (M5's and third-party) ------------------------

GLYPHS["aistudio"] = [          # chat bubble with a white AI sparkle
    "................",
    ".oooooooooooooo.",
    "oooooooooooooooo",
    "ooooooowoooooooo",
    "ooooooowoooooooo",
    "oooooowwwooooooo",
    "oooowwwwwwwooooo",
    "oooooowwwooooooo",
    "ooooooowoooooooo",
    "ooooooowoooooooo",
    ".oooooooooooooo.",
    "...ooo..........",
    "...oo...........",
    "...o............",
    "................",
    "................",
]

GLYPHS["fliprec"] = [           # microphone with a white grille
    "......oooo......",
    ".....oowwoo.....",
    ".....oooooo.....",
    ".....oowwoo.....",
    ".....oooooo.....",
    ".....oowwoo.....",
    "..o..oooooo..o..",
    "..o..oooooo..o..",
    "..oo.oooooo.oo..",
    "...oo......oo...",
    "....oooooooo....",
    ".......oo.......",
    ".......oo.......",
    ".....oooooo.....",
    "................",
    "................",
]


# The "colour" icon style: each app in its own colour, so they're easy to tell
# apart (the shape still bevelled, details white). Kept true in every theme.
GLYPHS["fliprsvp"] = [           # RSVP reticle: two bars with notches round a word, white ORP mark
    "................",
    "oooooooooooooooo",
    "oooooooooooooooo",
    ".....oo.........",
    "................",
    "..oooooooooooo..",
    ".ooooowwooooooo.",
    ".ooooowwooooooo.",
    ".ooooowwooooooo.",
    "..oooooooooooo..",
    "................",
    ".....oo.........",
    "oooooooooooooooo",
    "oooooooooooooooo",
    "................",
    "................",
]

GLYPHS["flipsteno"] = [          # steno keyboard: number bar, two key rows, thumb keys; one lit key
    "................",
    "oooooooooooooooo",
    "oooooooooooooooo",
    "................",
    "ooo.ooo..www.ooo",
    "ooo.ooo..www.ooo",
    "ooo.ooo..www.ooo",
    "................",
    "ooo.ooo..ooo.ooo",
    "ooo.ooo..ooo.ooo",
    "ooo.ooo..ooo.ooo",
    "................",
    "...oooo..oooo...",
    "...oooo..oooo...",
    "...oooo..oooo...",
    "................",
]

HUES = {
    "a1panel": (0, 190, 80),         # Bambu green
    "musicplayer": (255, 72, 150),   # pink
    "sysmon": (0, 205, 225),         # cyan
    "filer": (255, 196, 20),         # amber folder
    "flipcalc": (255, 128, 30),      # orange
    "flipterm": (80, 225, 100),      # terminal green
    "flipwiki": (200, 205, 220),     # paper silver
    "aistudio": (125, 110, 255),     # indigo
    "fliprec": (255, 80, 60),        # record red
    "fliptimer": (170, 225, 30),     # stopwatch lime
    "flipnet": (70, 80, 255),        # radio blue
    "fliprsvp": (60, 215, 200),      # ink teal
    "flipsteno": (165, 120, 220),    # keycap lavender
    "flipqr": (230, 70, 230),        # code magenta
    "flipir": (215, 30, 70),         # infrared crimson
    "flipvault": (215, 165, 55),     # brass lock
}
