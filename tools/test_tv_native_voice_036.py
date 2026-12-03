"""Check native voice selection, privacy, fallback, and control boundaries."""
from pathlib import Path
root=Path(__file__).resolve().parents[1]
java=root/"tv-android/src/ec/drrevelo/tv"
lab=(java/"NativeVoiceLab.java").read_text()
overlay=(java/"OverlayService.java").read_text()
service=(root/"recepcion/app/reception_tv_service.py").read_text()
http=(root/"recepcion/app/reception_tv_http.py").read_text()
assert '!v.isNetworkConnectionRequired()' in lab
assert 'KEY_FEATURE_NOT_INSTALLED' in lab
assert '"es".equals(v.getLocale().getLanguage())' in lab
assert 'turn<1||turn>999' in lab
assert 'String message=test?"Prueba de sonido.' in lab
assert 'PrivateVoice.fetch(this,origin,b,t,event,turn)' in overlay
assert 'if(names==null){chosen="";names="";}' in overlay
assert 'nativeLab.speak(selectedNative' in overlay and 'windows.run()' in overlay
assert 'nativeLab.stop()' in overlay
assert 'native_voice_test' in service and 'native_voice_live' in service
assert 'data.get("installation_id") != self.config["tv_installation_id"]' in service
assert 'if path == "/api/tv/native-voice-lab":' in http
assert 'return self._send_json(200, service.set_native_voice(self._json_body()))' in http
print("TV_NATIVE_VOICE_LOCAL_PRIVACY_AND_FALLBACK_OK")
