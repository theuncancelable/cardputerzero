"""AI Studio for the CardputerZero: chat with Claude (Anthropic) or Gemini (Google).

  aistudio                 run on the device
  aistudio --preview DIR   render every screen to PNGs in DIR (works on a Mac;
                             set AISTUDIO_FONTS to a folder with the DejaVu fonts)
"""

import argparse
import json
import logging
import os
import sys
import time


def preview(outdir):
    from flipkit import anim
    from flipkit.run import save_png
    from flipkit.ui import HelpScreen

    from . import api, store
    from . import app as A

    os.makedirs(outdir, exist_ok=True)
    data = os.path.join(outdir, "_data")
    os.makedirs(data, exist_ok=True)
    for f in os.listdir(data):
        os.remove(os.path.join(data, f))
    key = os.path.join(data, "claude_key")
    with open(key, "w") as f:              # a stand-in, so the app thinks a key is set
        f.write("preview-placeholder-not-a-key")
    with open(os.path.join(data, "gemini_key"), "w") as f:
        f.write("preview-placeholder-not-a-key")
    nokeys = os.path.join(outdir, "_nokeys")       # a key folder with no keys in it
    os.makedirs(nokeys, exist_ok=True)
    T0 = 1000.0
    now = time.time()

    long_answer = (
        "Sourdough needs three things: **flour, water and salt**, plus a lively starter.\n\n"
        "## Steps\n"
        "- Mix 500 g flour with 350 g water, rest 1 hour.\n"
        "- Add 100 g starter and 10 g salt.\n"
        "- Fold every 30 min for 2 hours, then shape.\n"
        "- Proof overnight in the fridge, bake at 250 C.\n\n"
        "The `autolyse` rest makes the dough *much* easier to handle.")
    sample = [
        ("What do I need to bake sourdough bread at home?", long_answer, 86400 * 2),
        ("How far is the Moon?", "About 384,400 km on average, roughly 1.3 light-seconds.", 3600 * 5),
        ("Write a haiku about a tiny computer", "Pocket of circuits\nhumming warm against my palm\na small sky of light", 600),
    ]
    for i, (q, a, age) in enumerate(sample):
        ch = store.Chat(data, "claude-haiku-5-5")
        ch.id = "2026113%d-1200%02d" % (i, i)
        ch.add("user", q)
        ch.add("assistant", a)
        ch.save()
        with open(ch.path) as f:           # backdate it (save() stamps the time now)
            d = json.load(f)
        d["updated"] = now - age
        with open(ch.path, "w") as f:
            json.dump(d, f)

    def make(key_dir=data, online=True, model=None):
        anim.freeze(T0)
        a = A.ChatApp(folder=data, key_dir=key_dir, net=False)
        if model:
            a.model = model
            a.key_state = api.key_status(a.key_path)
        a.online = online
        a.address = "192.168.1.50"
        a.overlay.until = 0
        return a

    def shot(name, a, at=0.5):
        a.trans = None
        save_png(a, os.path.join(outdir, name + ".png"), at=T0 + at)

    a = make()
    shot("01-new-chat", a)

    a = make()
    a.input = "What do I need to bake sourdough bread at"
    a.cur = len(a.input)
    shot("02-typing", a)

    a = make()
    chats = store.list_chats(data)
    a.open_chat([c for c in chats if c.title.startswith("What do")][0])
    shot("03-chat-bottom", a)
    a.scroll = 10 ** 6
    shot("04-chat-top", a)

    class FakeReply:
        def cancel(self):
            pass

    a = make()
    a.open_chat([c for c in chats if c.title.startswith("How far")][0])
    a.chat.add("user", "And the Sun?")
    a.reply_msg = a.chat.add("assistant", "")
    a.reply = FakeReply()
    shot("05-waiting", a)
    a.reply_msg["text"] = "About 150 million km, which light covers in about eight"
    shot("06-streaming", a)

    a = make()
    a.chat.add("user", "Tell me a joke about routers")
    a.error = "No connection."
    a.online = False
    shot("07-error", a)

    a = make(online=False)
    a.wiki = "Wiki"
    shot("08-offline", a)

    a = make(key_dir=nokeys)
    shot("09-no-key", a)
    a = make(key_dir=nokeys, model="gemini-3.8-flash")
    shot("09b-no-gemini-key", a)

    a = make()
    a.input = ("This is a much longer message that keeps going so that it wraps over "
               "more than three lines of the input box, to show how it scrolls")
    a.cur = len(a.input)
    a.caps = True
    shot("10-long-input", a)

    a = make()
    a.push(A.ChatList(a))
    shot("11-chats", a)
    lst = a.stack[-1]
    lst.sel = 2
    a.push(A.DeleteChat(lst, lst.chats[1]))
    shot("12-delete", a, at=1.5)           # after it has rolled down

    a = make()
    a.push(A.SettingsScreen())
    shot("13-settings", a)
    a.push(A.KeyInfo())
    shot("14-key-set", a)
    a = make(key_dir=nokeys)
    a.push(A.KeyInfo("gemini"))
    shot("14b-gemini-key-info", a)

    a = make(model="gemini-3.8-flash")
    shot("17-gemini-new-chat", a)

    a = make()
    a.push(HelpScreen(a.TITLE, a.help_rows(None)))
    shot("15-help", a)

    a = make()
    a.toast("API KEY FOUND", A.GREEN, A.kicons.CHECK)
    shot("16-key-found", a, at=1.0)
    print("wrote previews to", outdir)


def main():
    p = argparse.ArgumentParser(prog="aistudio")
    p.add_argument("--preview", metavar="DIR")
    args = p.parse_args()
    if args.preview:
        preview(args.preview)
        return 0

    from evdev import ecodes as e
    from flipkit.run import Settings, logged, run

    from .app import ChatApp

    def go():
        from . import store
        try:
            moved = store.migrate()
            if moved:
                logging.getLogger("aistudio").info("moved %d files from the old app", len(moved))
        except OSError:
            logging.getLogger("aistudio").exception("moving the old app's files failed")
        app = ChatApp(Settings("aistudio"))
        run(app, app.wake_event, {e.KEY_DELETE: "del"})
        return 0

    return logged(go, "aistudio")


if __name__ == "__main__":
    sys.exit(main())
