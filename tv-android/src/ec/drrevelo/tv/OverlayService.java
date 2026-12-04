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
    private TextView overlay, badge;
    private volatile boolean badgeVisible;
    private android.speech.tts.TextToSpeech tts;
    private boolean ttsReady;
    private NativeVoiceLab nativeLab;
    private long nextVoiceInventory=0;
    private String lastVoiceScan="";
    private String appliedVoiceScan="";
    private String selectedNative="";
    private String nativeSurnames="";
    private float nativeRate=.9f,nativePitch=1f;
    private boolean nativeTest;
    private long callGeneration;
    private String voiceResult="";
    private AudioFocusRequest focusRequest;
    private final Runnable dismissCall=()->clearCall();
    private MediaPlayer player;
    private int fallbackVoicePercent=150;
    private AudioManager audio;
    private CallAudioRoute route;
    private boolean diagnosticTest;
    private boolean diagnosticIndependent;
    private boolean focused;
    private final AudioManager.OnAudioFocusChangeListener focusChange=change->{if(change==AudioManager.AUDIOFOCUS_LOSS||change==AudioManager.AUDIOFOCUS_LOSS_TRANSIENT)main.post(this::stopAudio);};
    private volatile boolean running;
    private String boot="", token="", source="";
    private long seq=-1;
    private boolean baseline=false;
    private String origin;
    private long nextDiscovery=0;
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
        windows=(WindowManager)getSystemService(WINDOW_SERVICE);audio=(AudioManager)getSystemService(AUDIO_SERVICE);route=new CallAudioRoute(this);route.restore();
        tts=new android.speech.tts.TextToSpeech(this,status->{if(status==android.speech.tts.TextToSpeech.SUCCESS&&tts!=null){try{
            java.util.Set<android.speech.tts.Voice> choices=tts.getVoices();
            if(choices!=null){
                android.speech.tts.Voice chosen=null;
                for(android.speech.tts.Voice v:choices){
                    if(!NativeVoiceLab.local(v))continue;
                    if(chosen==null||"es-us-x-sfb-local".equals(v.getName()))chosen=v;
                    if("es-us-x-sfb-local".equals(v.getName()))break;
                }
                if(chosen!=null)ttsReady=tts.setVoice(chosen)==android.speech.tts.TextToSpeech.SUCCESS&&NativeVoiceLab.local(tts.getVoice());
            }
        }catch(Exception ignored){ttsReady=false;}}});
        running=true;
        nativeLab=new NativeVoiceLab(this,main);nativeLab.start();
        worker=Executors.newSingleThreadScheduledExecutor();
        worker.scheduleWithFixedDelay(this::poll,0,900,TimeUnit.MILLISECONDS);
        return START_NOT_STICKY;
    }
    private void poll(){
        if(!running)return;
        try{
            if(!Settings.canDrawOverlays(this)){main.post(this::stopSelf);return;}
            JSONObject s=TvCommands.snapshot(this,origin,badgeVisible?"television":"");
            if(!LanDiscovery.matches(this,s))throw new IOException("Different Reception identity");
            long now=android.os.SystemClock.elapsedRealtime();
            JSONObject voiceScan=s.optJSONObject("native_voice");
            String scan=voiceScan==null?"":voiceScan.optString("scan");
            boolean rescan=!scan.isEmpty()&&!scan.equals(lastVoiceScan);
            if(rescan)lastVoiceScan=scan;
            if(rescan||now>=nextVoiceInventory){
                nextVoiceInventory=now+5000;
                main.post(()->{if(running&&nativeLab!=null){
                    if(!scan.isEmpty()&&!scan.equals(appliedVoiceScan)&&!focused){
                        nativeLab.close();nativeLab=new NativeVoiceLab(this,main);nativeLab.start();appliedVoiceScan=scan;
                    }
                    try{JSONObject data=nativeLab.report();data.put("scan",appliedVoiceScan);postVoiceLab("/api/tv/native-voice-inventory",data);}catch(Exception ignored){}
                }});
            }
            String command=TvCommands.consume(this,s);
            if("advertising".equals(command)){
                main.post(()->{
                    if(!running)return;
                    try{startActivity(new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TOP));}
                    catch(Exception e){android.util.Log.w("ReveloTV","Remote opening blocked",e);}
                });return;
            }
            int current=s.optInt("turn",0), next=s.optInt("next_waiting_turn",0);
            String mode=s.optString("mode");
            String badgeText="live".equals(s.optString("display_mode"))&&!s.optBoolean("history_online")?"Sin conexión a Historia":("test".equals(s.optString("display_mode"))?"PRUEBA · ":"")+
                (current>0&&!"idle".equals(mode)?"Turno "+String.format(java.util.Locale.US,"%02d",current):
                next>0?"Próximo "+String.format(java.util.Locale.US,"%02d",next):"Turno —");
            main.post(()->showBadge(badgeText));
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
            final String voice=s.optBoolean("sound")?origin+(test?"/api/tv/test-voice.wav":"/api/turn-voice.wav")+"?turn="+turn+"&event="+event:"";
            JSONObject audioConfig=s.optJSONObject("call_audio");
            int voicePercent=audioConfig==null?150:Math.max(0,Math.min(200,audioConfig.optInt("voice",150)));
            JSONObject config=s.optJSONObject("native_voice");
            String chosen=config==null?"":test?config.optString("test_id"):config.optBoolean("live")?config.optString("id"):"";
            String names="";
            if(live&&config!=null&&config.optBoolean("surnames")&&!chosen.isEmpty()&&s.optBoolean("sound")){
                names=PrivateVoice.fetch(this,origin,b,t,event,turn);
                if(names==null){chosen="";names="";} // unpaired/authentication failure: preserve Windows surname announcement
            }
            final String selected=chosen,privateNames=names;
            float rate=config==null?.9f:(float)config.optDouble("rate",.9);
            float pitch=config==null?1f:(float)config.optDouble("pitch",1);
            main.post(()->{fallbackVoicePercent=voicePercent;showCall(turn,bell,voice,test,selected,privateNames,rate,pitch);});
        }catch(Exception e){baseline=false;main.post(()->{clearCall();showBadge("Sin conexión");});
            long now=android.os.SystemClock.elapsedRealtime();if(running&&now>=nextDiscovery){nextDiscovery=now+30000;LanDiscovery.Match m=LanDiscovery.find(this,origin,true);if(m!=null&&running){origin=m.base;LanDiscovery.remember(this,m.base,m.id);}}
        }
    }
    private void showBadge(String value){
        if(!running||!Settings.canDrawOverlays(this))return;
        try{
            if(badge==null){
                badge=new TextView(this);badge.setTextSize(22);badge.setTextColor(Color.WHITE);badge.setPadding(28,14,28,16);badge.setGravity(Gravity.CENTER);badge.setMinWidth(170);badge.setElevation(10);
                GradientDrawable bg=new GradientDrawable();bg.setColor(Color.rgb(12,36,66));bg.setCornerRadius(20);bg.setStroke(3,Color.WHITE);badge.setBackground(bg);
                WindowManager.LayoutParams lp=new WindowManager.LayoutParams(WindowManager.LayoutParams.WRAP_CONTENT,WindowManager.LayoutParams.WRAP_CONTENT,
                    Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,PixelFormat.TRANSLUCENT);
                lp.gravity=Gravity.BOTTOM|Gravity.RIGHT;lp.x=24;lp.y=24;windows.addView(badge,lp);
            }
            boolean test=value.startsWith("PRUEBA · ");
            String raw=test?value.substring("PRUEBA · ".length()):value;
            String label=raw.startsWith("Próximo ")?"PRÓXIMO TURNO":raw.startsWith("Turno ")?"TURNO ACTUAL":"ESTADO";
            String number=raw.startsWith("Próximo ")?raw.substring(8):raw.startsWith("Turno ")?raw.substring(6):raw;
            if(test)label="PRUEBA · "+label;
            String combined=label+"\n"+number;
            android.text.SpannableString styled=new android.text.SpannableString(combined);
            styled.setSpan(new android.text.style.RelativeSizeSpan(0.72f),0,label.length(),33);
            styled.setSpan(new android.text.style.StyleSpan(android.graphics.Typeface.BOLD),0,label.length(),33);
            styled.setSpan(new android.text.style.RelativeSizeSpan(number.length()<=3?2.05f:0.90f),label.length()+1,combined.length(),33);
            styled.setSpan(new android.text.style.StyleSpan(android.graphics.Typeface.BOLD),label.length()+1,combined.length(),33);
            GradientDrawable bg=(GradientDrawable)badge.getBackground();
            bg.setColor(test?Color.rgb(112,57,0):Color.rgb(12,36,66));
            bg.setStroke(3,test?Color.rgb(255,215,100):Color.WHITE);
            if(!combined.equals(badge.getText().toString()))badge.setText(styled);
            badgeVisible=true;
        }catch(Exception e){clearBadge();}
    }
    private void clearBadge(){badgeVisible=false;if(badge!=null){try{windows.removeView(badge);}catch(Exception ignored){}badge=null;}}
    private boolean requestFocus(){
        int gain=diagnosticTest&&!route.independent()?AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK:AudioManager.AUDIOFOCUS_GAIN_TRANSIENT;
        if(audio==null)return false;
        if(Build.VERSION.SDK_INT>=26){
            focusRequest=new AudioFocusRequest.Builder(gain)
                .setAudioAttributes(route.attrs())
                .setOnAudioFocusChangeListener(focusChange,main).build();
            int result=audio.requestAudioFocus(focusRequest);route.focus(result);if(gain==AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)route.duck(result);return result==AudioManager.AUDIOFOCUS_REQUEST_GRANTED;
        }
        int result=audio.requestAudioFocus(focusChange,route.stream(),gain);route.focus(result);if(gain==AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)route.duck(result);return result==AudioManager.AUDIOFOCUS_REQUEST_GRANTED;
    }
    private Bundle fullVolume(){Bundle p=new Bundle();p.putFloat(android.speech.tts.TextToSpeech.Engine.KEY_PARAM_VOLUME,Math.min(1f,fallbackVoicePercent/100f));return p;}
    private void speakFallback(int turn,boolean test){
        if(!focused||!ttsReady||tts==null||!NativeVoiceLab.local(tts.getVoice())||fallbackVoicePercent==0){stopAudio();return;}
        tts.setAudioAttributes(route.attrs());
        tts.setOnUtteranceProgressListener(new android.speech.tts.UtteranceProgressListener(){
            public void onStart(String id){}
            public void onDone(String id){main.post(()->stopAudio());}
            public void onError(String id){main.post(()->stopAudio());}
        });
        int result=tts.speak(test?"Prueba de sonido. Turno "+turn+". No acudir.":"Turno "+turn+". Por favor, pasar a consulta.",android.speech.tts.TextToSpeech.QUEUE_FLUSH,fullVolume(),"revelo");
        if(result!=android.speech.tts.TextToSpeech.SUCCESS)stopAudio();
    }
    private void showCall(int turn,String bell,String voice,boolean test,String chosen,String names,float rate,float pitch){
        if(!running||!Settings.canDrawOverlays(this))return;
        clearCall();
        selectedNative=chosen;nativeSurnames=names;nativeRate=rate;nativePitch=pitch;nativeTest=test;voiceResult="";
        try{
            overlay=new TextView(this);overlay.setText((test?"PRUEBA · NO ACUDIR":"DR. ARMANDO REVELO")+"\nTurno "+String.format(java.util.Locale.US,"%02d",turn)+(test?"\nAviso de prueba":"\nPor favor, pasar a consulta"));
            overlay.setTextSize(24);overlay.setTextColor(Color.rgb(23,59,89));overlay.setPadding(30,22,30,22);
            GradientDrawable bg=new GradientDrawable();bg.setColor(Color.WHITE);bg.setCornerRadius(18);bg.setStroke(2,Color.rgb(23,59,89));overlay.setBackground(bg);
            WindowManager.LayoutParams lp=new WindowManager.LayoutParams(WindowManager.LayoutParams.WRAP_CONTENT,WindowManager.LayoutParams.WRAP_CONTENT,
                Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,PixelFormat.TRANSLUCENT);
            lp.gravity=Gravity.TOP|Gravity.RIGHT;lp.x=24;lp.y=24;windows.addView(overlay,lp);
            main.postDelayed(dismissCall,15000);
            if(!bell.isEmpty()){
                diagnosticTest=test;diagnosticIndependent=false;route.startDiagnostic();
                int routeMode=CallAudioRoute.mode(this);
                boolean experimental=routeMode==CallAudioRoute.ALL_CALLS||(test&&routeMode==CallAudioRoute.TEST_ONLY);
                boolean separate=experimental&&route.begin();
                if(test&&experimental)overlay.append(separate?"\nAudio independiente activo":"\nAudio independiente no disponible · normal");
                focused=requestFocus();
                if(!focused&&separate){route.restore();focused=requestFocus();}
                if(!focused)route.restore();
                diagnosticIndependent=route.independent();
                if(diagnosticTest&&!focused)finishDiagnostic();
            }
            if(focused){
                Runnable announce=()->{
                    announce(turn,voice,test);
                };
                play(bell,announce,announce);
            }else if(!bell.isEmpty())android.util.Log.w("ReveloTV","Audio focus not granted");
        }catch(Exception e){android.util.Log.e("ReveloTV","Overlay unavailable",e);clearCall();}
    }
    private void announce(int turn,String voice,boolean test){
        if(!focused||voice.isEmpty()||fallbackVoicePercent==0){voiceResult="muted";stopAudio();return;}
        final long generation=callGeneration;
        Runnable windows=()->{
            if(generation!=callGeneration||!focused)return;
            voiceResult=selectedNative.isEmpty()?"windows":"fallback";
            play(voice,this::stopAudio,()->{voiceResult="fallback";speakFallback(turn,test);});
        };
        if(!selectedNative.isEmpty()&&nativeLab!=null){
            if(nativeLab.speak(selectedNative,turn,test,nativeSurnames,nativeRate,nativePitch,fallbackVoicePercent,route.attrs(),()->{voiceResult="native";stopAudio();},windows)){
                if(test&&overlay!=null)overlay.append("\nVoz nativa seleccionada");
                return;
            }
        }
        windows.run();
    }
    private void postVoiceLab(String path,JSONObject data){
        try{
            data.put("installation_id",LanDiscovery.paired(this));
            final byte[] bytes=data.toString().getBytes(StandardCharsets.UTF_8);
            final String base=origin;
            if(worker!=null&&!worker.isShutdown())worker.execute(()->{
                HttpURLConnection c=null;
                try{c=(HttpURLConnection)new URL(base+path).openConnection();
                    c.setInstanceFollowRedirects(false);c.setConnectTimeout(1500);c.setReadTimeout(1500);
                    c.setRequestMethod("POST");c.setDoOutput(true);c.setRequestProperty("Content-Type","application/json");
                    c.setFixedLengthStreamingMode(bytes.length);try(OutputStream out=c.getOutputStream()){out.write(bytes);}
                    c.getResponseCode();
                }catch(Exception ignored){}finally{if(c!=null)c.disconnect();}
            });
        }catch(Exception ignored){}
    }
    private void play(String url,Runnable done,Runnable failed){
        if(!running||!focused)return;
        releasePlayer();
        try{
            MediaPlayer p=new MediaPlayer();player=p;
            p.setAudioAttributes(route.attrs());
            p.setDataSource(url);
            p.setOnPreparedListener(x->{if(running&&player==x&&focused){
                x.setVolume(1f,1f);
                // WAV gain and peak limiting are now applied on Reception.
                try{x.start();if(diagnosticTest&&Build.VERSION.SDK_INT>=28){AudioDeviceInfo device=x.getRoutedDevice();if(device!=null)route.output(device.getType());}}catch(Exception e){releasePlayer();failed.run();}
            }});
            p.setOnCompletionListener(x->{if(player==x){releasePlayer();done.run();}});
            p.setOnErrorListener((x,a,b)->{if(player==x){releasePlayer();failed.run();}return true;});
            p.prepareAsync();
        }catch(Exception e){releasePlayer();failed.run();}
    }
    private void releasePlayer(){if(player!=null){try{player.release();}catch(Exception ignored){}player=null;}}
    private void stopAudio(){nativeSurnames="";callGeneration++;if(nativeLab!=null)nativeLab.stop();if(nativeTest&&!voiceResult.isEmpty()){try{JSONObject r=new JSONObject();r.put("status",voiceResult);if("native".equals(voiceResult)&&nativeLab!=null){JSONObject m=nativeLab.metrics();if(m.has("rms_dbfs"))r.put("rms_dbfs",m.getDouble("rms_dbfs"));if(m.has("peak_dbfs"))r.put("peak_dbfs",m.getDouble("peak_dbfs"));}postVoiceLab("/api/tv/native-voice-result",r);}catch(Exception ignored){}nativeTest=false;voiceResult="";}releasePlayer();if(tts!=null)tts.stop();if(focused&&audio!=null){if(Build.VERSION.SDK_INT>=26&&focusRequest!=null)audio.abandonAudioFocusRequest(focusRequest);else audio.abandonAudioFocus(focusChange);}focused=false;if(route!=null)route.restore();finishDiagnostic();}
    private void finishDiagnostic(){
        if(!diagnosticTest||route==null)return;
        diagnosticTest=false;route.restored();
        try{
            JSONObject j=new JSONObject(route.diagnostic().toString());j.put("independent",diagnosticIndependent);
            j.put("installation_id",LanDiscovery.paired(this));
            final byte[] bytes=j.toString().getBytes(StandardCharsets.UTF_8);
            final String base=origin;
            if(worker!=null&&!worker.isShutdown())worker.execute(()->{
                HttpURLConnection c=null;
                try{c=(HttpURLConnection)new URL(base+"/api/tv/audio-diagnostic").openConnection();
                    c.setInstanceFollowRedirects(false);c.setConnectTimeout(1500);c.setReadTimeout(1500);
                    c.setRequestMethod("POST");c.setDoOutput(true);c.setRequestProperty("Content-Type","application/json");
                    c.setFixedLengthStreamingMode(bytes.length);try(OutputStream out=c.getOutputStream()){out.write(bytes);}
                    c.getResponseCode();
                }catch(Exception ignored){}finally{if(c!=null)c.disconnect();}
            });
        }catch(Exception ignored){}
    }
    private void clearCall(){main.removeCallbacks(dismissCall);stopAudio();if(overlay!=null){try{windows.removeView(overlay);}catch(Exception ignored){}overlay=null;}}
    @Override public void onDestroy(){running=false;if(worker!=null)worker.shutdownNow();clearCall();clearBadge();if(tts!=null){tts.shutdown();tts=null;}if(nativeLab!=null){nativeLab.close();nativeLab=null;}stopForeground(true);super.onDestroy();}
}
