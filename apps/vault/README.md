# Vault (flipvault)

TOTP 2FA codes and a small password manager for the CardputerZero, that types
into a computer over the USB-C cable. Flipkit pixel style, soft keys on 4-8,
keys in Fn+H.

## Using it

- **First run:** OK, then a PIN or passphrase (6+ characters), twice.
- **Security key (FIDO2, USB-A):** MORE > SECURITY KEYS > ADD A KEY (the key's own
  PIN if it has one, then two touches). From then on the lock screen says TOUCH THE
  KEY: plug it in, touch, unlocked. The vault PIN (PIN soft key) still works and is
  the way in if the key is lost; add a second key as a spare. The USB-A ports are off
  while USB-C is in a computer (one USB controller), so unlock first, then plug in
  USB-C to type. Needs a key with hmac-secret (tested: Hypersecu HyperFIDO 2ccf:0854).
- **Unlock with the PIN:** the PIN box opens at launch when no key is set up. 3 wrong tries are free, then 30 s,
  1 min, 2 min ... up to 1 h between tries (kept in `attempts.json`, so
  quitting doesn't reset it).
- **Home:** codes (live) then passwords. LOCK / MORE on the soft keys.
- **A code:** big digits, countdown ring, next code in the last 7 s. OK or TYPE
  types it over USB (a code with < 3 s left waits for the next one). QR shows
  the `otpauth://` link as a QR code after a YES. MORE: name, account, digits
  6/8, SHA1/256/512, period 30/60, delete.
- **A password:** masked until SHOW (hides again after 20 s). TYPE types it;
  MORE has TYPE USER, TYPE USER+PASS (user, Tab, password, Enter), edit, new
  random password, notes, delete.
- **MORE (home):** add code (name + base32 secret), add password (generate 20
  chars or type one), IMPORT FILE, BACKUP, AUTO-LOCK, CHANGE PIN, USB TYPING
  TEST (types `flipvault test 123`), CLOCK (NTP status).

### Importing otpauth:// links

Copy a `.txt` file with one or more `otpauth://totp/...` links into the home
folder (`~`, `~/Downloads` or `~/import`), then MORE > IMPORT FILE. Vault
offers to delete the file afterwards (overwritten with zeros, then removed).

### Backups

MORE > BACKUP asks for a **separate, long backup passphrase** (10+ characters;
the file leaves the device, so the short unlock PIN isn't used for it) and
writes `~/flipvault-backup-YYYYMMDD-HHMM.fvlt`. Copy it off with `scp`.
To check a backup opens (prints only the entry count):

```
PYTHONPATH=/usr/share/APPLaunch/apps/flipvault python3 -m flipvault --check FILE
cd src && python3 -m flipvault --check FILE      # on the Mac (needs python3 cryptography)
```

`Vault.restore(path, passphrase)` loads a backup into an open vault (no UI yet).

## Security

| | |
|---|---|
| File | `~/.local/share/flipvault/vault.bin`, mode 600, written atomically |
| Cipher | AES-256-GCM (python3-cryptography) with a random data key; header (slots) authenticated as AAD, new nonce per save |
| Slots | the data key wrapped by scrypt(PIN) (N=2^15 r=8 p=1, ~0.5 s) and by each security key's hmac-secret output (WebAuthn PRF, fixed vault salt, HKDF); backups: version-1 file, N=2^16 from their own passphrase |
| Key access | `/etc/udev/rules.d/70-flipvault-fido.rules`: FIDO hidraw devices to group plugdev |
| Locking | after AUTO-LOCK idle (default 60 s), when the screen goes off, on LOCK, on exit. Locking drops the key and decrypted entries and closes every screen at once |
| Memory | the launcher wrapper raises RLIMIT_MEMLOCK (sudo prlimit) and the app calls mlockall(ONFAULT); no core dumps; not dumpable |
| Logs | `~/.cache/flipvault/flipvault.log` has start/exit/crash only; the kit's key-name logging is turned off in Vault |

## USB typing

`flipvault-hid` (root helper, run with `sudo -n`) adds a boot-keyboard HID
function to adbd's composite gadget `g1`, next to ADB, so ADB keeps working;
the port re-enumerates once. Without adbd it makes a keyboard-only gadget.
`off` removes it and puts g1 back. adbd closes its FunctionFS endpoint after
every unbind, which unbinds the gadget again, so the helper re-binds until the
binding has held for 1.5 s. The device node is chowned to the app, so the text
is written to `/dev/hidgN` from the app itself (never in argv or a pipe).
Keyboard on: from the first TYPE until the vault locks or the app exits.

```
sudo /usr/share/APPLaunch/apps/flipvault/flipvault-hid status|on|off
```

US layout only: characters a US keyboard can't type are refused before
anything is typed.

## Checks

```
python3 -m unittest discover -s tests   # RFC 6238 + 4226 vectors, crypto round trip, tamper, limiter, HID map
python3 ../../tools/uicheck/uicheck.py vault     # 31 screens x orange / inverted / glass, fake data only
HOST=user@cardputer ./deploy.sh      # uicheck + tests (Mac and device), package, install
```

Previews: `cd src && python3 -m flipvault --preview /tmp/vault` (fake data, no crypto needed).
