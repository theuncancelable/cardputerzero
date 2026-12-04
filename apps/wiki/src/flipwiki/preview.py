"""Render every screen to PNGs (works on a Mac): flipwiki --preview DIR --zim FILE.

Uses its own history file inside DIR, so nothing of yours is touched."""

import os
import shutil

T0 = 1000.0


def preview(outdir, zim):
    from flipkit import anim
    from flipkit.run import save_png

    from .app import LinksScreen, MarksScreen, MoreScreen, TocScreen, WikiApp
    from .store import Store

    os.makedirs(outdir, exist_ok=True)
    work = os.path.join(outdir, "_work")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(os.path.join(work, "empty"))

    def make(dirs, store=None):
        anim.freeze(T0)
        app = WikiApp(store or Store(os.path.join(work, "history.json")), dirs=dirs, sync=True)
        app.overlay.until = 0
        app.live = True                  # the search shots show matches as you type
        return app

    def shot(app, name, settle=True):
        if settle:
            app.trans = None
            app.overlay.until = 0
        anim.freeze(T0 + 1)
        save_png(app, os.path.join(outdir, name + ".png"), at=T0 + 1.5)
        print("wrote", name)

    def typed(app, text):
        for ch in text:
            app.key("ch:" + ch)
        app.render()

    shot(make([os.path.join(work, "empty")]), "01-no-zim")
    if not zim:
        return 0
    dirs = [os.path.dirname(os.path.abspath(zim))]

    store = Store(os.path.join(work, "history.json"))
    app = make(dirs, store)
    shot(app, "02-home")
    for path in ("Reef_knot", "Clove_hitch", "Figure-eight_knot", "Bowline"):
        b = app.book.entry(path)
        if b:
            store.visit(app.book.name, b.path, b.title)
    app = make(dirs, store)
    shot(app, "03-home-recent")
    typed(app, "bowl")
    shot(app, "04-search-typing")
    app.key("down")
    app.key("down")
    shot(app, "05-search-select")
    app = make(dirs, store)
    typed(app, "sailing ropes")
    shot(app, "06-search-fulltext")
    app = make(dirs, store)
    typed(app, "what is a clove hitch?")
    shot(app, "07-search-question")
    app.key("ok")
    shot(app, "08-quick-answer")
    app = make(dirs, store)
    typed(app, "origin of the reef knot?")
    app.key("ok")
    shot(app, "09-quick-answer-infobox")

    app = make(dirs, store)
    app.open_article("Bowline")
    shot(app, "10-article")
    r = app.reader
    r.jump_block([h[2] for h in r.art.headings() if h[1] == "History"][0])
    shot(app, "11-article-section")
    r.scroll_to(r.y + 44, glide=True)                      # mid-glide: a smooth scroll frame
    anim.freeze(T0 + 1 + 0.05)
    r.t_last = T0 + 1
    save_png(app, os.path.join(outdir, "12-article-scrolling.png"))
    print("wrote 12-article-scrolling")
    r.scroll_to(r.target, glide=False)
    app.push(TocScreen(r))
    shot(app, "13-sections")
    app.pop()
    items, start = r.art.links_from(r.y)
    app.push(LinksScreen(r, items, start))
    shot(app, "14-links")
    app.pop()
    app.trans = None
    anim.freeze(T0 + 1)
    r.mark(app)
    app.render()
    save_png(app, os.path.join(outdir, "15-bookmarked.png"), at=T0 + 1.5)
    app.overlay.until = 0
    app.key("plus")
    app.key("plus")
    shot(app, "16-text-14px")
    app.key("minus")
    app.key("minus")
    app.key("help")
    shot(app, "17-article-help")
    app.pop()
    r.follow(app, "Knot", "Capsizing")
    shot(app, "18-followed-link")
    app.push(MoreScreen(in_article=True))
    shot(app, "19-more")
    app.pop_all()
    app.push(MarksScreen())
    shot(app, "20-bookmarks")
    app = make(dirs, store)
    app.key("help")
    shot(app, "21-home-help")
    app = make(dirs, store)
    app.open_article("Knot")
    r = app.reader
    r.jump_block([h[2] for h in r.art.headings() if h[1] == "Knot categories"][0])
    shot(app, "22-article-lists")
    app = make(dirs, store)
    app.live = False
    typed(app, "bowline")
    shot(app, "23-search-on-demand")
    shutil.rmtree(work, ignore_errors=True)
    return 0
