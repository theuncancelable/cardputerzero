"""Mac/device previews of every screen: python3 -m fliprsvp --preview DIR."""

import os
import tempfile
import zipfile

T0 = 1000.0


def make_epub(path, chapters):
    """A small valid epub: chapters = [(title, [paragraph, ...])]."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                   '</rootfiles></container>')
        items = "".join('<item id="c%d" href="text/ch%d.xhtml" media-type="application/xhtml+xml"/>'
                        % (i, i) for i in range(len(chapters)))
        spine = "".join('<itemref idref="c%d"/>' % i for i in range(len(chapters)))
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>The Lighthouse Keeper'
                   '</dc:title><dc:creator>A. Writer</dc:creator></metadata>'
                   '<manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
                   + items + '</manifest><spine toc="ncx">' + spine + '</spine></package>')
        nav = "".join('<navPoint id="n%d"><navLabel><text>%s</text></navLabel>'
                      '<content src="text/ch%d.xhtml#top"/></navPoint>' % (i, t, i)
                      for i, (t, _) in enumerate(chapters))
        z.writestr("OEBPS/toc.ncx", '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/">'
                   '<navMap>' + nav + '</navMap></ncx>')
        for i, (t, paras) in enumerate(chapters):
            body = "<h2>%s</h2>" % t + "".join("<p>%s</p>" % p for p in paras)
            z.writestr("OEBPS/text/ch%d.xhtml" % i,
                       '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml">'
                       '<head><title>x</title><style>p{}</style></head><body>' + body + '</body></html>')


STORY = [
    ("I. The Light", ["The keeper climbed the hundred and twelve steps every evening, counting them under "
                      "his breath, and lit the lamp before the sun touched the sea.",
                      "Nobody had told him to count. He simply liked to know where he was."]),
    ("II. The Storm", ["On the third night of the storm the radio went quiet, and the keeper understood "
                       "that the light was now the only voice the island had.",
                       "Incomprehensibilities, his grandmother used to say, are just stories nobody has "
                       "finished telling yet."]),
    ("III. Morning", ["By morning the sea had forgotten everything."]),
]


def fixture_home(home):
    books = os.path.join(home, "Books")
    os.makedirs(books, exist_ok=True)
    make_epub(os.path.join(books, "lighthouse.epub"), STORY)
    with open(os.path.join(books, "a-short-note.txt"), "w") as f:
        f.write("Title: A Short Note\n\nJust a few words to read quickly.\n")
    return books


def preview(out):
    from flipkit import anim
    from flipkit.run import save_png

    from .app import Chapters, Reader, Reading
    from .store import Library, State

    os.makedirs(out, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="fliprsvp-")
    os.environ["XDG_CACHE_HOME"] = os.path.join(tmp, "cache")
    books = fixture_home(tmp)
    epub = os.path.join(books, "lighthouse.epub")

    n = [0]

    def make():
        anim.freeze(T0)
        n[0] += 1
        state = State(os.path.join(tmp, "state-%d.json" % n[0]))
        app = Reader(state, Library(state, home=tmp), clock=lambda: T0)
        app.overlay.until = 0
        return app, state

    def shot(name, app):
        app.overlay.until = 0 if not getattr(app, "_keep_banner", False) else app.overlay.until
        save_png(app, os.path.join(out, name + ".png"), at=T0 + 1.0)

    def reading(app, path=epub, pos=None, play=False, wpm=None):
        from .books import load
        r = Reading(path, load(path), app.store, app.clock)
        if pos is not None:
            r.player.seek(pos)
        if wpm:
            r.player.wpm = wpm
        if play:
            r.player.play(T0)
        app.stack.append(r)
        return r

    app, state = make()
    shot("1-library", app)

    app, state = make()
    state.update(epub, pos=40, total=80, title="The Lighthouse Keeper", wpm=350)
    app.library.refresh()
    shot("2-library-progress", app)

    app, _ = make()
    reading(app, pos=3, play=True)
    shot("3-playing", app)

    app, _ = make()
    r = reading(app, play=True)
    r.player.seek(next(i for i, w in enumerate(r.book.words) if w.startswith("Incompre")))
    shot("4-long-word", app)

    app, _ = make()
    r = reading(app, pos=0, play=True, wpm=600)
    r.player.seek(next(i for i, w in enumerate(r.book.words) if w == "only"))
    r.wpm_t = T0 + 0.5
    shot("5-speed-changed", app)

    app, _ = make()
    r = reading(app)
    r.player.seek(next(i for i, w in enumerate(r.book.words) if w == "voice"))
    shot("6-paused-context", app)

    app, _ = make()
    r = reading(app)
    app.stack.append(Chapters(r))
    shot("7-chapters", app)

    app, _ = make()
    r = reading(app)
    app.key("help")
    app.trans = None
    shot("8-help", app)

    app, _ = make()
    app.key("help")
    app.trans = None
    shot("9-library-help", app)

    from .store import SAMPLE_DIR
    app, _ = make()
    r = reading(app, path=os.path.join(SAMPLE_DIR, "welcome.md"))
    r.player.seek(next(i for i, w in enumerate(r.book.words) if w == "Liberty,"))
    shot("10-sample-paused", app)

    app, _ = make()
    from .app import Loading
    ld = Loading(epub, "The Lighthouse Keeper")
    ld.done.wait(5)
    ld.done.clear()                       # stays on the spinner for the picture
    app.stack.append(ld)
    shot("11-opening", app)
    print("wrote previews to", out)
