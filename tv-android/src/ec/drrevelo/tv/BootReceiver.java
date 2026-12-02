package ec.drrevelo.tv;
import android.content.*;
import android.os.Build;
import android.provider.Settings;

public final class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context c,Intent i){
        if(!Intent.ACTION_BOOT_COMPLETED.equals(i.getAction()))return;
        CallAudioRoute.recover(c);
        if(!LanDiscovery.prefs(c).getBoolean("autostart",true))return;
        if(MainActivity.localOrigin(LanDiscovery.prefs(c).getString("server","")).isEmpty())return;
        // Android may block a background launch; never bypass platform controls.
        if(Build.VERSION.SDK_INT>=29&&!Settings.canDrawOverlays(c))return;
        try{c.startActivity(new Intent(c,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TOP));}
        catch(Exception e){android.util.Log.w("ReveloTV","Automatic launch unavailable on this TV",e);}
    }
}
