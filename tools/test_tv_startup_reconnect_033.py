"""Verify the update and LAN discovery safety contracts; actual boot needs a TV."""
from pathlib import Path
root=Path(__file__).resolve().parents[1]
java=root/"tv-android/src/ec/drrevelo/tv"
up=(java/"TvUpdater.java").read_text()
lan=(java/"LanDiscovery.java").read_text()
boot=(java/"BootReceiver.java").read_text()
main=(java/"MainActivity.java").read_text()
overlay=(java/"OverlayService.java").read_text()
manifest=(root/"tv-android/AndroidManifest.xml").read_text()
service=(root/"recepcion/app/reception_tv_service.py").read_text()
media=(root/"recepcion/app/reception_tv_media.py").read_text()
http=(root/"recepcion/app/reception_tv_http.py").read_text()
assert up.count("!manual&&!idle(base)")==2
assert "(force||idle(base))&&sameSignature(apk,version)" in up
assert 'manual?"Forzar instalación":"Instalar"' in up
assert "sha.equals(hex(digest.digest()))" in up
assert "RECEIVE_BOOT_COMPLETED" in manifest and "ACTION_BOOT_COMPLETED" in boot
assert 'getBoolean("autostart",true)' in boot
assert "Settings.canDrawOverlays(c)" in boot
assert "!scan||expected.isEmpty()" in lan and "expected.equals(x)" in lan
assert "hosts.size()<254" in lan and "setInstanceFollowRedirects(false)" in lan
assert "LanDiscovery.matches(this,state)" in main and "LanDiscovery.matches(this,s)" in overlay
assert "tv_installation_id" in service and "tv_installation_id" in media
assert 'if path == "/api/tv/discovery":' in http
print("TV_STARTUP_RECONNECT_FORCE_UPDATE_CONTRACT_OK")
