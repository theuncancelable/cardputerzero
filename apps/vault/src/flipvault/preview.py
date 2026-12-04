"""Every screen with FAKE data, as PNGs (works on a Mac, needs no crypto library):
flipvault --preview DIR. Nothing here touches a real vault file."""

import os
import tempfile


FAKE = [
    {"kind": "totp", "id": "a1", "name": "GitHub", "account": "demo@example.com", "issuer": "GitHub",
     "secret": "JBSWY3DPEHPK3PXP", "digits": 6, "algo": "SHA1", "period": 30},
    {"kind": "totp", "id": "a2", "name": "Example Bank", "account": "demo", "issuer": "",
     "secret": "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", "digits": 8, "algo": "SHA256", "period": 30},
    {"kind": "totp", "id": "a3", "name": "Mastodon", "account": "", "issuer": "",
     "secret": "KRSXG5CTMVRXEZLUKN2XAZLSKNSWG4TFOQ", "digits": 6, "algo": "SHA1", "period": 30},
    {"kind": "pass", "id": "b1", "name": "Home Wi-Fi Router", "user": "admin",
     "password": "Fake-Pass-For-Preview-42!", "notes": "Sticker under the router is out of date."},
    {"kind": "pass", "id": "b2", "name": "example.org forum", "user": "demo_user_with_a_long_name",
     "password": "not.a.real.password.just.a.sample.0", "notes": ""},
]


def preview(outdir):
    from flipkit import anim
    from flipkit.gfx import panel_image

    from . import ui
    from .store import Limiter, Vault

    os.makedirs(outdir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="flipvault-preview-")
    T0 = 1000.0
    WALL = 1906800020.0           # codes 10 s into their period

    class FakeVault(Vault):
        def __init__(self, entries=None, exists=True):
            super().__init__(os.path.join(tmp, "never-written.bin"))
            self._exists = exists
            if entries is not None:
                self.aead = object()
                self.data = {"v": 1, "entries": [dict(e) for e in entries]}

        def exists(self):
            return self._exists

        def read_slots(self):
            return self.slots or {"keys": []}

        def save(self):
            pass

    class FakeLimiter(Limiter):
        def __init__(self, wait=0):
            super().__init__(os.path.join(tmp, "attempts.json"))
            self._wait = wait

        def wait(self):
            return self._wait

    import base64
    KEYS = {"fido_salt": base64.b64encode(b"s" * 32).decode(), "keys": [
        {"id": base64.b64encode(b"fake-credential-1").decode(), "name": "KEY 1", "wrapped": ""},
        {"id": base64.b64encode(b"fake-credential-2").decode(), "name": "KEY 2", "wrapped": ""}]}

    def shot(name, setup=lambda a: None, entries=FAKE, exists=True, wait=0, wall=WALL, at=1.0,
             clock_ok=True, keys=None, key_status="insert"):
        anim.freeze(T0)
        v = FakeVault(entries, exists)
        v.slots = keys
        app = ui.VaultApp(v, FakeLimiter(wait), keyboard=None,
                          clock=lambda: wall, backup_dir=tmp)
        app.key_status = key_status
        app.clock_ok = clock_ok
        app.overlay.until = 0
        app.last_input = 1e18    # never idle: no auto-lock in previews
        setup(app)
        app.trans = None
        anim.freeze(T0 + at)
        panel_image(app.render()).save(os.path.join(outdir, name + ".png"))
        return app

    def push(make):
        return lambda a: a.push(make(a))

    totp_e, bank, masto, router, forum = FAKE

    shot("01-new", entries=None, exists=False)
    shot("02-locked", entries=None)
    shot("03-pin", lambda a: a.start(), entries=None)

    def wrong(a):
        a.start()
        a.stack[-1].error = "WRONG. WAIT 30 S"
    shot("04-pin-wrong", wrong, entries=None)
    shot("05-waiting", entries=None, wait=95)
    shot("06-home", lambda a: None)
    shot("07-home-down", lambda a: [a.key("down") for _ in range(4)])
    shot("08-empty", entries=[])
    shot("09-code", push(lambda a: ui.CodeScreen(a.vault.entries[0])))
    shot("10-code-8", push(lambda a: ui.CodeScreen(a.vault.entries[1])))
    shot("11-code-ending", push(lambda a: ui.CodeScreen(a.vault.entries[0])), wall=WALL + 16)
    shot("12-code-no-clock", push(lambda a: ui.CodeScreen(a.vault.entries[2])), clock_ok=False)
    shot("13-pass", push(lambda a: ui.PassScreen(a.vault.entries[3])))

    def shown(a):
        a.push(ui.PassScreen(a.vault.entries[4]))
        a.key("s2")
    shot("14-pass-shown", shown)
    shot("15-more", push(lambda a: ui.more_menu()))
    shot("16-more-down", lambda a: (a.push(ui.more_menu()), [a.key("down") for _ in range(7)]))
    shot("17-code-menu", push(lambda a: ui.code_menu(a.vault.entries[1])))
    shot("18-pass-menu", push(lambda a: ui.pass_menu(a.vault.entries[3])))

    def qr(a):
        a.push(ui.CodeScreen(a.vault.entries[0]))
        a.key("s2")
    shot("19-qr-ask", qr)

    def add(a):
        ui.add_code(a)
        a.stack[-1].text = "GitHub"
        a.key("ok")
        a.stack[-1].text = "JBSW Y3DP EHPK 3PXP"
        a.stack[-1].cur = len(a.stack[-1].text)
    shot("20-add-secret", add)

    def add_bad(a):
        ui.add_code(a)
        a.stack[-1].text = "Test"
        a.key("ok")
        a.stack[-1].text = "not base32 at all 1890"
        a.key("ok")
    shot("21-add-bad", add_bad)

    def add_pass(a):
        ui.add_password(a)
        a.stack[-1].text = "Library"
        a.key("ok")
        a.stack[-1].text = "card 1234"
        a.key("ok")
    shot("22-pass-choice", add_pass)
    shot("23-import-none", push(lambda a: ui.ImportList([])))
    shot("24-import", push(lambda a: ui.ImportList([("/home/dog/otp-export.txt", 3),
                                                    ("/home/dog/Downloads/codes.txt", 1)])))
    shot("25-backup", lambda a: ui.backup(a))
    shot("26-delete", lambda a: a.ask_delete(a.vault.entries[3]))
    shot("27-help", lambda a: a.key("help"))
    shot("28-help-code", lambda a: (a.push(ui.CodeScreen(a.vault.entries[0])), a.key("help")))
    shot("29-typing", lambda a: a.overlay.show("TYPING CODE...", 8, ui.ORANGE, ui.USB_ICON), at=0.6)
    shot("30-typed-fail", lambda a: a.alert("PLUG INTO A COMPUTER FIRST", ui.RED, ui.icons.WARN),
         at=0.6)
    shot("31-new-pin", lambda a: a.key("ok"), entries=None, exists=False)
    shot("32-key-insert", entries=None, keys=KEYS)
    shot("33-key-touch", entries=None, keys=KEYS, key_status="touch")
    shot("34-key-usbc", entries=None, keys=KEYS, key_status="usbc")
    shot("35-key-error", entries=None, keys=KEYS, key_status="err:NOT A KEY OF THIS VAULT")
    shot("36-key-pin", lambda a: a.key("ok"), entries=None, keys=KEYS)
    shot("37-keys", push(lambda a: ui.KeysScreen()), keys=KEYS)
    shot("38-keys-none", push(lambda a: ui.KeysScreen()), keys={"keys": []})
    shot("39-key-own-pin", lambda a: ui.ask_text(a, "THE KEY'S OWN PIN", "", None, secret=True,
                                                   hint="8 TRIES LEFT ON THE KEY"), keys=KEYS)
    shot("40-enroll", push(lambda a: ui.EnrollScreen()), keys=KEYS)

    def enroll2(a):
        e = ui.EnrollScreen()
        e.touches = 1
        a.push(e)
    shot("41-enroll-2", enroll2, keys=KEYS)

    def enroll_err(a):
        e = ui.EnrollScreen()
        e.error = "WRONG KEY PIN"
        a.push(e)
    shot("42-enroll-error", enroll_err, keys=KEYS)
    shot("43-remove-key", lambda a: ui.ask_remove_key(a, b"fake-credential-1", "KEY 1"), keys=KEYS)
    shot("44-help-key", lambda a: a.key("help"), entries=None, keys=KEYS)
    print("wrote previews to", outdir)
