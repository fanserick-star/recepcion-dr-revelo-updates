package ec.drrevelo.tv;

import android.app.*;
import android.content.*;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.media.*;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.widget.TextView;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;

public final class OverlayService extends Service {
    private static final String CHANNEL="revelo_calls";
    private final Handler main=new Handler(Looper.getMainLooper());
    private ScheduledExecutorService worker;
    private WindowManager windows;
    private TextView overlay;
    private MediaPlayer player;
    private AudioManager audio;
    private boolean focused;
    private final AudioManager.OnAudioFocusChangeListener focusChange=change->{if(change==AudioManager.AUDIOFOCUS_LOSS)main.post(this::stopAudio);};
    private volatile boolean running;
    private String boot="", token="", source="";
    private long seq=-1;
    private boolean baseline=false;
    private String origin;
    @Override public IBinder onBind(Intent i){return null;}
    @Override public int onStartCommand(Intent i,int flags,int id){
        if(running)return START_NOT_STICKY;
        origin=MainActivity.localOrigin(i==null?"":i.getStringExtra("server")==null?"":i.getStringExtra("server"));
        if(origin.isEmpty()||!Settings.canDrawOverlays(this)){stopSelf();return START_NOT_STICKY;}
        NotificationManager nm=getSystemService(NotificationManager.class);
        if(Build.VERSION.SDK_INT>=26)nm.createNotificationChannel(new NotificationChannel(CHANNEL,"Llamados del consultorio",NotificationManager.IMPORTANCE_LOW));
        PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        Notification.Builder b=Build.VERSION.SDK_INT>=26?new Notification.Builder(this,CHANNEL):new Notification.Builder(this);
        startForeground(22,b.setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle("Dr. Revelo TV · modo televisión").setContentText("Avisos de turno en segundo plano. Abre Dr. Revelo TV para salir.").setContentIntent(open).setOngoing(true).build());
        windows=(WindowManager)getSystemService(WINDOW_SERVICE);audio=(AudioManager)getSystemService(AUDIO_SERVICE);
        running=true;
        worker=Executors.newSingleThreadScheduledExecutor();
        worker.scheduleWithFixedDelay(this::poll,0,900,TimeUnit.MILLISECONDS);
        return START_NOT_STICKY;
    }
    private JSONObject snapshot() throws Exception {
        HttpURLConnection c=(HttpURLConnection)new URL(origin+"/api/display-state?tv=1&t="+System.currentTimeMillis()).openConnection();
        c.setRequestProperty("User-Agent","DrReveloTV/0.2.0");c.setConnectTimeout(1800);c.setReadTimeout(2000);c.setInstanceFollowRedirects(false);c.setUseCaches(false);
        try{
            if(c.getResponseCode()!=200)throw new IOException("LAN");
            try(InputStream in=c.getInputStream();ByteArrayOutputStream buf=new ByteArrayOutputStream()){
                byte[] block=new byte[4096];int n;
                while((n=in.read(block))!=-1){if(buf.size()+n>65536)throw new IOException("Oversize");buf.write(block,0,n);}
                return new JSONObject(new String(buf.toByteArray(),StandardCharsets.UTF_8));
            }
        }finally{c.disconnect();}
    }
    private void poll(){
        if(!running)return;
        try{
            if(!Settings.canDrawOverlays(this)){main.post(this::stopSelf);return;}
            JSONObject s=snapshot();
            String b=s.optString("tv_boot_id"), t=s.optString("doctor_call_event_id"), m=s.optString("display_mode");
            long event=s.optLong("event_id",-1);
            boolean live="live".equals(m), test="test".equals(m), online=s.optBoolean("history_online");
            if(!baseline||!b.equals(boot)||!m.equals(source)||(live&&!online)){
                baseline=test||(live&&online);boot=b;source=m;token=t;seq=event;
                main.post(this::clearCall);return;
            }
            if((!live&&!test)||event<=seq)return;
            seq=event;
            if(live){
                if(t.isEmpty()||t.equals(token)||event!=s.optLong("doctor_call_event_seq",-2))return;
                token=t;
            }
            int turn=s.optInt("turn",0);
            if(!"calling".equals(s.optString("mode"))||turn<1||turn>999)return;
            if(live&&s.optBoolean("sound_test"))return;
            final String bell=s.optBoolean("sound")?origin+"/api/verified-ding.wav?mode="+m+"&event="+event+"&boot="+Uri.encode(b)+(live?"&call="+Uri.encode(t):""):"";
            // Synthetic tests are explicitly labelled and never speak a real patient call.
            final String voice=live&&s.optBoolean("sound")?origin+"/api/turn-voice.wav?turn="+turn+"&event="+event:"";
            main.post(()->showCall(turn,bell,voice,test));
        }catch(Exception e){baseline=false;main.post(this::clearCall);}
    }
    private void showCall(int turn,String bell,String voice,boolean test){
        if(!running||!Settings.canDrawOverlays(this))return;
        clearCall();
        try{
            overlay=new TextView(this);overlay.setText((test?"PRUEBA · NO ACUDIR":"DR. ARMANDO REVELO")+"\nTurno "+String.format(java.util.Locale.US,"%02d",turn)+(test?"\nAviso de prueba":"\nPor favor, pasar a consulta"));
            overlay.setTextSize(24);overlay.setTextColor(Color.rgb(23,59,89));overlay.setPadding(30,22,30,22);
            GradientDrawable bg=new GradientDrawable();bg.setColor(Color.WHITE);bg.setCornerRadius(18);bg.setStroke(2,Color.rgb(23,59,89));overlay.setBackground(bg);
            WindowManager.LayoutParams lp=new WindowManager.LayoutParams(WindowManager.LayoutParams.WRAP_CONTENT,WindowManager.LayoutParams.WRAP_CONTENT,
                Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,PixelFormat.TRANSLUCENT);
            lp.gravity=Gravity.TOP|Gravity.RIGHT;lp.x=24;lp.y=24;windows.addView(overlay,lp);
            main.postDelayed(this::clearCall,12000);
            if(!bell.isEmpty()&&audio!=null)focused=audio.requestAudioFocus(focusChange,AudioManager.STREAM_MUSIC,AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)==AudioManager.AUDIOFOCUS_REQUEST_GRANTED;
            if(focused)play(bell,()->{if(voice.isEmpty())stopAudio();else play(voice,this::stopAudio);});
        }catch(Exception e){android.util.Log.e("ReveloTV","Overlay unavailable",e);clearCall();}
    }
    private void play(String url,Runnable done){
        if(!running||!focused)return;
        releasePlayer();
        try{
            MediaPlayer p=new MediaPlayer();player=p;
            p.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_EVENT).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build());
            p.setDataSource(url);
            p.setOnPreparedListener(x->{if(running&&player==x&&focused)x.start();});
            p.setOnCompletionListener(x->{if(player==x){releasePlayer();done.run();}});
            p.setOnErrorListener((x,a,b)->{if(player==x){releasePlayer();stopAudio();}return true;});
            p.prepareAsync();
        }catch(Exception e){stopAudio();}
    }
    private void releasePlayer(){if(player!=null){try{player.release();}catch(Exception ignored){}player=null;}}
    private void stopAudio(){releasePlayer();if(focused&&audio!=null)audio.abandonAudioFocus(focusChange);focused=false;}
    private void clearCall(){main.removeCallbacksAndMessages(null);stopAudio();if(overlay!=null){try{windows.removeView(overlay);}catch(Exception ignored){}overlay=null;}}
    @Override public void onDestroy(){running=false;if(worker!=null)worker.shutdownNow();clearCall();stopForeground(true);super.onDestroy();}
}
