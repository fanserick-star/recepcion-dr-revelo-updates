package ec.drrevelo.tv;

import android.content.*;
import android.media.AudioManager;
import android.media.AudioAttributes;
import android.util.Log;

/** Opt-in experiment: temporarily separate calls from the media stream.
 * Never change the system volume outside an active call. Restore on completion,
 * timeout, service destruction, or next start if the process was interrupted.
 */
final class CallAudioRoute {
    static final String PREF="tv-audio-route";
    static final int NORMAL=0, TEST_ONLY=1, ALL_CALLS=2;
    private static final int MUSIC=AudioManager.STREAM_MUSIC, ALARM=AudioManager.STREAM_ALARM;
    private final SharedPreferences prefs;
    private final AudioManager manager;
    private boolean active;
    CallAudioRoute(Context c){
        prefs=c.getSharedPreferences(PREF,Context.MODE_PRIVATE);
        manager=(AudioManager)c.getSystemService(Context.AUDIO_SERVICE);
    }
    static int mode(Context c){return c.getSharedPreferences(PREF,Context.MODE_PRIVATE).getInt("mode",NORMAL);}
    static void mode(Context c,int m){c.getSharedPreferences(PREF,Context.MODE_PRIVATE).edit().putInt("mode",m).apply();}
    static void recover(Context c){new CallAudioRoute(c).restore();}
    boolean independent(){return active;}
    int stream(){return active?ALARM:MUSIC;}
    AudioAttributes attrs(){return new AudioAttributes.Builder()
        .setUsage(active?AudioAttributes.USAGE_ALARM:AudioAttributes.USAGE_MEDIA)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build();}
    boolean begin(){
        restore();
        if(manager==null||manager.isVolumeFixed()||prefs.getBoolean("pending",false))return false;
        try{
            int music=manager.getStreamVolume(MUSIC),alarm=manager.getStreamVolume(ALARM);
            int max=manager.getStreamMaxVolume(ALARM);
            int min=android.os.Build.VERSION.SDK_INT>=28?manager.getStreamMinVolume(MUSIC):0;
            int lower=Math.max(min,Math.round(music*.2f));
            if(lower>=music&&music>min)lower=music-1;
            int louder=Math.max(alarm,Math.round(max*.65f));
            if(max<1||music<=min||lower>=music)return false;
            // Write originals synchronously before changing anything.
            if(!prefs.edit().putBoolean("pending",true).putInt("musicBefore",music)
                .putInt("alarmBefore",alarm).putInt("musicTarget",lower)
                .putInt("alarmTarget",louder).commit())return false;
            manager.setStreamVolume(MUSIC,lower,0);
            // If media and alarm are aliased or the platform refused, roll back.
            if(manager.getStreamVolume(MUSIC)!=lower||manager.getStreamVolume(ALARM)!=alarm){
                restore();return false;
            }
            manager.setStreamVolume(ALARM,louder,0);
            if(manager.getStreamVolume(MUSIC)!=lower||manager.getStreamVolume(ALARM)!=louder){
                restore();return false;
            }
            active=true;
            return true;
        }catch(Exception e){Log.w("ReveloTV","Independent audio unavailable",e);restore();return false;}
    }
    void restore(){
        active=false;
        if(manager==null||!prefs.getBoolean("pending",false))return;
        try{
            int oldM=prefs.getInt("musicBefore",0),oldA=prefs.getInt("alarmBefore",0);
            int targetM=prefs.getInt("musicTarget",oldM),targetA=prefs.getInt("alarmTarget",oldA);
            int currentM=manager.getStreamVolume(MUSIC),currentA=manager.getStreamVolume(ALARM);
            // Restore only levels still set by this experiment, respecting manual changes.
            if(currentA==targetA&&currentA!=oldA)manager.setStreamVolume(ALARM,oldA,0);
            if(manager.getStreamVolume(MUSIC)==targetM&&targetM!=oldM)manager.setStreamVolume(MUSIC,oldM,0);
            prefs.edit().remove("pending").commit();
        }catch(Exception e){Log.w("ReveloTV","Audio restoration pending",e);}
    }
}
