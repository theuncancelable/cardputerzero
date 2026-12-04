"""This app's own pixel icons (the kit's are in flipkit.icons)."""

LIST = [
    "#.###",
    ".....",
    "#.###",
    ".....",
    "#.###",
]

TRASH = [
    ".###.",
    "#####",
    ".....",
    "#.#.#",
    "#.#.#",
    "#.#.#",
    ".###.",
]

WIFI = [               # 11x8 Wi-Fi fan; NO_WIFI_SLASH goes over it for "offline"
    "...#####...",
    ".##.....##.",
    "#..#####..#",
    "..#.....#..",
    "....###....",
    "...#...#...",
    "...........",
    ".....#.....",
]
NO_WIFI_SLASH = ["".join("#" if x == round(y * 10 / 7) else "." for x in range(11))
                 for y in range(8)]

# The launcher icon's 16x16 glyph (o = orange, w = white): a chat bubble with a
# big and a small white sparkle, for an AI chat that talks to two models.
LOGO = [
    "................",
    ".oooooooooooooo.",
    "oooooooooooooooo",
    "oooooowooooowooo",
    "oooooowoooowwwoo",
    "ooooowwwoooowooo",
    "oooowwwwwooooooo",
    "oowwwwwwwwwooooo",
    "oooowwwwwooooooo",
    "ooooowwwoooooooo",
    "oooooowooooooooo",
    "oooooowooooooooo",
    "oooooooooooooooo",
    ".oooooooooooooo.",
    "..ooo...........",
    "..oo............",
]

# The empty chat's picture for Claude models: an eight-ray spark, white heart.
SPARK = [
    "................",
    ".......oo.......",
    "..o....oo....o..",
    "...oo..oo..oo...",
    "....oo.oo.oo....",
    ".....oooooo.....",
    "......owwo......",
    ".oooooowwoooooo.",
    ".oooooowwoooooo.",
    "......owwo......",
    ".....oooooo.....",
    "....oo.oo.oo....",
    "...oo..oo..oo...",
    "..o....oo....o..",
    ".......oo.......",
    "................",
]


def layer(glyph, ch):
    """One colour of a glyph as '#'/'.' rows, for Canvas.bitmap."""
    return ["".join("#" if c == ch else "." for c in row) for row in glyph]


# The empty chat's picture for Gemini models: a four-point star (o/w as SPARK).
STAR = [
    "................",
    ".......oo.......",
    ".......oo.......",
    "......oooo......",
    "......oooo......",
    ".....oowwoo.....",
    "...oooowwoooo...",
    ".oooooowwoooooo.",
    ".oooooowwoooooo.",
    "...oooowwoooo...",
    ".....oowwoo.....",
    "......oooo......",
    "......oooo......",
    ".......oo.......",
    ".......oo.......",
    "................",
]


# 9x9 marks beside each reply in the chat: who answered.
MINI_SPARK = [
    "....#....",
    ".#..#..#.",
    "..#.#.#..",
    "...###...",
    "#########",
    "...###...",
    "..#.#.#..",
    ".#..#..#.",
    "....#....",
]
MINI_STAR = [
    "....#....",
    "....#....",
    "...###...",
    "..#####..",
    "#########",
    "..#####..",
    "...###...",
    "....#....",
    "....#....",
]
