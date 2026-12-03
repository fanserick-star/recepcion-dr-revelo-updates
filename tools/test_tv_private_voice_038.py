"""Synthetic-only cryptographic contract test; no real records."""
from pathlib import Path
import base64, hmac, hashlib, sys, time
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"recepcion/app"))
from reception_tv_private_voice import context,authenticate,encrypt,crypto_available,_key
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
key="a1"*16
data={"installation_id":"b2"*16,"boot":"c3"*16,"call":"fictional-call","event":8,"turn":4,"nonce":"d4"*16}
aad=context(data)
assert aad
data["mac"]=hmac.new(_key(key,"request-v1"),aad,hashlib.sha256).hexdigest()
assert authenticate(key,data)==aad
assert authenticate("ff"*16,data) is None
assert authenticate(key,{**data,"turn":5}) is None
assert authenticate(key,{**data,"event":9}) is None
assert crypto_available()
payload=encrypt(key,aad,"Pérez García")
assert "Pérez" not in str(payload)
assert AESGCM(_key(key,"response-v1")).decrypt(base64.b64decode(payload["iv"]),base64.b64decode(payload["cipher"]),aad).decode()=="Pérez García"
try:
    AESGCM(_key(key,"response-v1")).decrypt(base64.b64decode(payload["iv"]),base64.b64decode(payload["cipher"]),aad+b"x")
    raise AssertionError("AAD tamper accepted")
except Exception as e:
    assert type(e).__name__=="InvalidTag"
java=root/"tv-android/src/ec/drrevelo/tv"
assert 'AES/GCM/NoPadding' in (java/"PrivateVoice.java").read_text()
assert 'if(names==null){chosen="";names="";}' in (java/"OverlayService.java").read_text()
assert 'v.localService===true' in (root/"recepcion/app/reception_tv_voice_selector.py").read_text()
assert 'NativeVoiceLab.local(tts.getVoice())' in (java/"OverlayService.java").read_text()
print("PRIVATE_VOICE_CRYPTO_AND_LOCAL_FALLBACK_OK")
