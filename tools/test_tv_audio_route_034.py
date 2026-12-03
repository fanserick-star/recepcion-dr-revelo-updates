"""Verify opt-in, recovery and unchanged normal audio contracts."""
from pathlib import Path
base=Path(__file__).resolve().parents[1]/"tv-android/src/ec/drrevelo/tv"
route=(base/"CallAudioRoute.java").read_text()
overlay=(base/"OverlayService.java").read_text()
main=(base/"MainActivity.java").read_text()
boot=(base/"BootReceiver.java").read_text()
assert "getInt(\"mode\",NORMAL)" in route
assert "manager.isVolumeFixed()" in route
assert "AudioAttributes.USAGE_ALARM:AudioAttributes.USAGE_MEDIA" in route
assert "manager.getStreamVolume(ALARM)!=alarm" in route
assert "manager.getStreamVolume(MUSIC)!=lower" in route
assert 'putBoolean("pending",true)' in route and ".commit()" in route
assert 'if(route!=null)route.restore()' in overlay
assert "test&&routeMode==CallAudioRoute.TEST_ONLY" in overlay
assert "CallAudioRoute.recover(this)" in main and "CallAudioRoute.recover(c)" in boot
assert "main.postDelayed(dismissCall,15000)" in overlay
assert "route.attrs()" in overlay
print("TV_INDEPENDENT_AUDIO_OPT_IN_RECOVERY_OK")
