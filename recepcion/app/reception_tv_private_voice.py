"""Authenticated, encrypted LAN-only surname delivery to an explicitly paired TV.

No clinical text is returned by the public display state. Fail closed when the
crypto provider or pairing key is absent; the existing local Windows audio is
the fallback. No plaintext surname or key appears in request URLs or logs.
"""
import base64
import hashlib
import hmac
import re
import secrets
import time

def crypto_available():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM is not None
    except (ImportError, OSError):
        return False

def _key(secret, label):
    return hmac.new(bytes.fromhex(secret), label.encode("ascii"), hashlib.sha256).digest()

def context(data):
    installation = data.get("installation_id")
    boot = data.get("boot")
    call = data.get("call")
    nonce = data.get("nonce")
    event = data.get("event")
    turn = data.get("turn")
    if not all(isinstance(x, str) for x in (installation, boot, call, nonce)):
        return None
    if not re.fullmatch(r"[0-9a-f]{32}", installation) or not re.fullmatch(r"[0-9a-f]{32}", boot) or not re.fullmatch(r"[0-9a-f]{32}", nonce):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,180}", call) or type(event) is not int or event < 1 or type(turn) is not int or not 1 <= turn <= 999:
        return None
    return f"voice-v1|{installation}|{boot}|{call}|{event}|{turn}|{nonce}".encode("ascii")

def authenticate(secret, data):
    aad = context(data)
    if not aad or not isinstance(secret, str) or not re.fullmatch(r"[0-9a-f]{32}", secret):
        return None
    mac = data.get("mac")
    if not isinstance(mac, str) or not re.fullmatch(r"[0-9a-f]{64}", mac):
        return None
    expected = hmac.new(_key(secret, "request-v1"), aad, hashlib.sha256).hexdigest()
    return aad if hmac.compare_digest(mac, expected) else None

def encrypt(secret, aad, surnames):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    iv = secrets.token_bytes(12)
    result = AESGCM(_key(secret, "response-v1")).encrypt(iv, surnames.encode("utf-8"), aad)
    return {"ok": True, "iv": base64.b64encode(iv).decode("ascii"), "cipher": base64.b64encode(result).decode("ascii")}

def private_voice(service, data):
    from reception_tv_speech import surnames_for_queue
    if not crypto_available():
        return None
    with service.lock:
        secret = service.config.get("native_voice_key", "")
        aad = authenticate(secret, data)
        live = service.live
        if not aad or data["installation_id"] != service.config["tv_installation_id"] or data["boot"] != service.tv_boot_id:
            return None
        if service._display_mode() != "live" or not service.config.get("voice_announce_surnames") or not service.config.get("native_voice_live"):
            return None
        if live.get("mode") != "calling" or live.get("sound") is not True or live.get("sound_test") or data["event"] != live.get("event_id") or data["event"] != live.get("doctor_call_event_seq") or data["call"] != live.get("doctor_call_event_id") or data["turn"] != live.get("turn"):
            return None
        if not 0 <= time.time() - float(live.get("calling_started_epoch") or 0) <= 20:
            return None
        held = getattr(service, "_doctor_held_queue_id", "")
        if held and getattr(service, "_doctor_hold_until", 0) > time.time() and getattr(service, "_doctor_held_turn", None) == data["turn"]:
            queue_id = held
        else:
            queue_id = live.get("called_queue_id") or live.get("current_queue_id") or ""
        if not queue_id:
            return None
    surnames = surnames_for_queue(queue_id)
    # Recheck current event and pairing after database access; never deliver stale names.
    with service.lock:
        if service.config.get("native_voice_key") != secret or not service.config.get("voice_announce_surnames") or not service.config.get("native_voice_live") or service._display_mode() != "live" or service.live.get("event_id") != data["event"] or service.live.get("doctor_call_event_id") != data["call"] or service.live.get("mode") != "calling":
            return None
    return encrypt(secret, aad, surnames)
