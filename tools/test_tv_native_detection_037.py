"""Regression contracts for observable, privacy-preserving voice discovery."""
from pathlib import Path
root=Path(__file__).resolve().parents[1]
java=root/"tv-android/src/ec/drrevelo/tv"
lab=(java/"NativeVoiceLab.java").read_text()
overlay=(java/"OverlayService.java").read_text()
service=(root/"recepcion/app/reception_tv_service.py").read_text()
html=(root/"recepcion/app/tv_control.html").read_text()
assert 'addPackage("com.google.android.tts")' in lab
assert 'queryIntentServices(intent,0)' in lab
assert 't.setLanguage(new Locale("es","US"))' in lab
assert 't.getVoice()' in lab and 't.getVoices()' in lab
assert 'if(usable)choices.put(key,v)' in lab
assert 'row.put("missing",notInstalled)' in lab
assert 'row.put("network",needsNetwork)' in lab
assert 'detail.put("status","timeout")' in lab
assert 'data=nativeLab.report()' in overlay
assert 'data.put("scan",appliedVoiceScan)' in overlay
assert 'if data.get("action") == "scan":' in service
assert 'if v.get("usable", True)' in service
assert 'opt.disabled=v.usable===false' in html
assert 'x.report?.scan===d.scan' in html
print("TV_NATIVE_DETECTION_DIAGNOSTICS_OK")
