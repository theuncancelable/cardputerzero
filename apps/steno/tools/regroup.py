"""Regroup Typey Type's Fundamentals lessons by Lapwing's outlines.

Typey Type sorts its Fundamentals by what the Plover-theory outline needs:
one stroke or several, a brief, a prefix or suffix stroke. With Lapwing hints
some words land in the wrong lesson (Di writes "days" in one stroke, Lapwing
in two; Lapwing has a brief for "itself"). So:

  - a word in a one-syllable, one-stroke lesson that takes Lapwing two or
    more strokes moves to "One-syllable words with multiple strokes";
  - a word in that lesson that Lapwing writes in one stroke moves to a
    one-stroke lesson, by its chord: multi-key left consonants, multi-key
    right consonants, or else "more consonants";
  - a multi-syllable word Lapwing writes in one stroke moves to "Multi-syllable
    words with briefs" (from the prefixes, suffixes and multiple strokes lessons);
  - a word in the briefs or compound clusters lessons that takes Lapwing two or
    more strokes moves to "Multi-syllable words with multiple strokes".

The multi-syllable inversion lesson (sorting it both ways would empty it), the
doubled-consonant-letters lesson (its theme is spelling), numbers,
punctuation, Roman numerals and fingerspelling, and every drill, collection and
story keep their words; only their hints are Lapwing's. Words without a Lapwing
outline stay where they are. A moved word goes to the end of its new lesson,
in the order it came, and isn't added twice.
"""

F = "fundamentals/"
ONE_STROKE = [F + n for n in (
    "introduction", "one-syllable-words-with-simple-keys",
    "one-syllable-words-with-more-consonants", "one-syllable-words-with-f-as-v-or-s",
    "one-syllable-words-with-unstressed-vowels", "one-syllable-words-with-inversion",
    "one-syllable-words-with-short-i-vowel", "one-syllable-words-with-short-vowels",
    "one-syllable-words-with-long-vowels", "one-syllable-words-with-diphthongs",
    "one-syllable-words-with-vowel-disambiguators",
    "one-syllable-words-with-left-hand-consonants-with-multiple-keys",
    "one-syllable-words-with-right-hand-consonants-with-multiple-keys",
    "one-syllable-words-with-digraphs", "one-syllable-words-with-compound-clusters")]
ONE_MULTI = F + "one-syllable-words-with-multiple-strokes"
LEFT_MULTI = F + "one-syllable-words-with-left-hand-consonants-with-multiple-keys"
RIGHT_MULTI = F + "one-syllable-words-with-right-hand-consonants-with-multiple-keys"
MORE = F + "one-syllable-words-with-more-consonants"
BRIEFS = F + "multi-syllable-words-with-briefs"
MULTI = F + "multi-syllable-words-with-multiple-strokes"
TO_BRIEFS = [F + n for n in ("multi-syllable-words-with-prefixes",
                             "multi-syllable-words-with-suffixes",
                             "multi-syllable-words-with-multiple-strokes")]
TO_MULTI = [F + n for n in ("multi-syllable-words-with-briefs",
                            "multi-syllable-words-with-compound-clusters")]

VOWELS = "AOEU*-"
RIGHT_CHORDS = ("PB", "PL", "BG", "GS", "FRP", "FRB", "LG", "RB", "PBLG", "BGS", "FP", "FRPB")


def strokes(outline):
    return outline.count("/") + 1 if outline else 0


def chord_lesson(outline):
    """Which one-stroke lesson a one-stroke Lapwing outline belongs in."""
    s = outline.lstrip("#")
    i = next((n for n, ch in enumerate(s) if ch in VOWELS), len(s))
    left, right = s[:i], s[i:].lstrip("AOEU*-")
    if len(left.replace("S", "", 1)) >= 2:
        return LEFT_MULTI
    if len(right.rstrip("SDZ")) >= 3 or any(ch in right for ch in RIGHT_CHORDS):
        return RIGHT_MULTI
    return MORE


def regroup(lessons):
    """lessons: {id: [(word, outline)]}, changed in place. Returns [(word, from, to)]."""
    moves = []

    def move(src, test, dest):
        if src not in lessons:
            return
        keep, out = [], []
        for w, o in lessons[src]:
            to = dest(o) if callable(dest) else dest
            if o and test(o) and to in lessons and to != src:
                out.append((w, o, to))
            else:
                keep.append((w, o))
        if not keep:
            return                                # never empty a lesson
        lessons[src] = keep
        for w, o, to in out:
            if all(w != x for x, _ in lessons[to]):
                lessons[to].append((w, o))
                moves.append((w, src, to))

    # One-syllable words, one stroke in Di's lessons, more in Lapwing.
    for lid in ONE_STROKE:
        move(lid, lambda o: strokes(o) > 1, ONE_MULTI)
    # ...and one stroke in Lapwing where Di needs several.
    move(ONE_MULTI, lambda o: strokes(o) == 1, chord_lesson)
    # Multi-syllable: briefs in Lapwing, and not briefs in Lapwing.
    for lid in TO_MULTI:
        move(lid, lambda o: strokes(o) > 1, MULTI)
    for lid in TO_BRIEFS:
        move(lid, lambda o: strokes(o) == 1, BRIEFS)
    return moves
