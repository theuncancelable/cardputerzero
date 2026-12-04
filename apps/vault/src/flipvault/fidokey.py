"""FIDO2 security keys (USB-A port) through python3-fido2.

A key that supports hmac-secret turns a fixed salt into a fixed 32-byte secret,
but only after a touch, and only for a credential it made itself. Vault keeps the
credential id and salt (not secret) and wraps its data key with that secret
(store.Vault.add_key / unlock_key). Used through the WebAuthn PRF extension.

Registering may need the key's own PIN (CTAP 2.0 keys with a PIN set require it
to make a credential); it's passed straight to the key and not kept. Unlocking
needs only a touch.

The CM0 has one USB controller: while the USB-C port is plugged into a computer
(device mode, for ADB / typing) the USB-A ports are off, so keys only show up
with the USB-C port unplugged.
"""

import os
import threading

RP_ID = "flipvault.local"
ORIGIN = "https://flipvault.local"


class KeyError_(Exception):
    pass


class NoKey(KeyError_):
    pass


class Cancelled(KeyError_):
    pass


class PinNeeded(KeyError_):
    pass


class NoHmacSecret(KeyError_):
    pass


def available():
    try:
        import fido2  # noqa: F401
        return True
    except ImportError:
        return False


def find():
    """The first FIDO HID device plugged in, or None."""
    from fido2.hid import CtapHidDevice
    try:
        for d in CtapHidDevice.list_devices():
            return d
    except OSError:
        pass
    return None


def info(dev):
    """{'hmac': bool, 'pin_set': bool, 'pin_to_register': bool, 'retries': int|None}"""
    from fido2.ctap2 import ClientPin, Ctap2
    i = Ctap2(dev).get_info()
    pin_set = bool(i.options.get("clientPin"))
    retries = None
    if pin_set:
        try:
            retries = ClientPin(Ctap2(dev)).get_pin_retries()[0]
        except Exception:
            pass
    return {"hmac": "hmac-secret" in (i.extensions or []), "pin_set": pin_set,
            "pin_to_register": pin_set and not i.options.get("makeCredUvNotRqd"),
            "retries": retries}


def _client(dev, on_touch, pin=None):
    from fido2.client import Fido2Client, UserInteraction

    class Interaction(UserInteraction):
        def prompt_up(self):
            if on_touch:
                on_touch()

        def request_pin(self, permissions, rd_id):
            if not pin:
                raise PinNeeded()
            return pin

        def request_uv(self, permissions, rd_id):
            return True

    return Fido2Client(dev, ORIGIN, verify=lambda rp_id, origin: True,
                       user_interaction=Interaction())


def _errors(fn):
    from fido2.client import ClientError
    from fido2.ctap import CtapError
    try:
        return fn()
    except ClientError as e:
        if e.code == ClientError.ERR.TIMEOUT:
            raise Cancelled()
        cause = getattr(e, "cause", None)
        if isinstance(cause, PinNeeded):
            raise PinNeeded()
        if isinstance(cause, CtapError):
            if cause.code == CtapError.ERR.PIN_INVALID:
                raise KeyError_("WRONG KEY PIN")
            if cause.code in (CtapError.ERR.PIN_BLOCKED, CtapError.ERR.PIN_AUTH_BLOCKED):
                raise KeyError_("KEY PIN BLOCKED")
            if cause.code == CtapError.ERR.NO_CREDENTIALS:
                raise KeyError_("NOT A KEY OF THIS VAULT")
            if cause.code in (CtapError.ERR.KEEPALIVE_CANCEL, CtapError.ERR.USER_ACTION_TIMEOUT):
                raise Cancelled()
        raise KeyError_("KEY SAID NO")
    except (OSError, CtapError):
        raise NoKey()


def _prf_first(response):
    """The PRF output. Attributes, not mapping keys: python-fido2 serialises values
    read as mapping keys (bytes come back as base64url text)."""
    ext = getattr(response, "extension_results", None) or {}
    prf = ext.get("prf")
    res = getattr(prf, "results", None)
    if res is None and isinstance(prf, dict):
        res = prf.get("results")
    out = getattr(res, "first", None)
    if out is None and isinstance(res, dict):
        out = res.get("first")
    if isinstance(out, str):
        from fido2.utils import websafe_decode
        out = websafe_decode(out)
    if not out or len(out) != 32:
        raise NoHmacSecret()
    return bytes(out)


def assert_key(dev, cred_ids, salt, on_touch=None, cancel=None):
    """Touch -> (credential id, 32-byte secret) for one of cred_ids.
    cancel: a threading.Event; set it to give up waiting for the touch."""
    from fido2.webauthn import (PublicKeyCredentialDescriptor, PublicKeyCredentialRequestOptions,
                                PublicKeyCredentialType, UserVerificationRequirement)
    client = _client(dev, on_touch)
    opts = PublicKeyCredentialRequestOptions(
        challenge=os.urandom(32), rp_id=RP_ID,
        allow_credentials=[PublicKeyCredentialDescriptor(type=PublicKeyCredentialType.PUBLIC_KEY, id=c)
                           for c in cred_ids],
        user_verification=UserVerificationRequirement.DISCOURAGED,
        extensions={"prf": {"eval": {"first": salt}}})

    def go():
        r = client.get_assertion(opts, event=cancel)
        resp = r.get_response(0)
        cid = resp.credential_id or (cred_ids[0] if len(cred_ids) == 1 else None)
        if cid is None:
            raise KeyError_("KEY DIDN'T SAY WHICH")
        return bytes(cid), _prf_first(resp)
    return _errors(go)


def register(dev, salt, pin=None, on_touch=None, cancel=None, on_made=None):
    """Make a credential on the key (touch 1), then read its secret (touch 2).
    -> (credential id, 32-byte secret)."""
    from fido2.webauthn import (AuthenticatorSelectionCriteria, PublicKeyCredentialCreationOptions,
                                PublicKeyCredentialParameters, PublicKeyCredentialRpEntity,
                                PublicKeyCredentialType, PublicKeyCredentialUserEntity,
                                ResidentKeyRequirement, UserVerificationRequirement)
    client = _client(dev, on_touch, pin)
    opts = PublicKeyCredentialCreationOptions(
        rp=PublicKeyCredentialRpEntity(id=RP_ID, name="CardputerZero Vault"),
        user=PublicKeyCredentialUserEntity(id=os.urandom(16), name="vault", display_name="Vault"),
        challenge=os.urandom(32),
        pub_key_cred_params=[PublicKeyCredentialParameters(type=PublicKeyCredentialType.PUBLIC_KEY, alg=-7),
                             PublicKeyCredentialParameters(type=PublicKeyCredentialType.PUBLIC_KEY, alg=-8)],
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.DISCOURAGED,
            user_verification=UserVerificationRequirement.DISCOURAGED),
        extensions={"prf": {}})

    def make():
        r = client.make_credential(opts, event=cancel)
        cd = r.attestation_object.auth_data.credential_data
        ext = r.extension_results or {}
        if not (ext.get("prf") or {}).get("enabled", True):
            raise NoHmacSecret()
        return bytes(cd.credential_id)
    cred = _errors(make)
    if on_made:
        on_made()                  # first touch done (some keys never say "touch me")
    return assert_key(dev, [cred], salt, on_touch, cancel)
