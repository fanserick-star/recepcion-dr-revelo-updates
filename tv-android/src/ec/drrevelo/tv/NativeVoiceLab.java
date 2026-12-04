package ec.drrevelo.tv;

import android.content.Context;
import android.os.Handler;
import android.media.AudioAttributes;
import android.speech.tts.*;
import android.os.Bundle;
import org.json.*;
import java.util.*;

/** Installed, offline Spanish voices only; optional authenticated local surname. */
final class NativeVoiceLab {
    private final Context context;
    private final Handler main;
    private final Map<String,TextToSpeech> engines=new LinkedHashMap<>();
    private final Map<String,Voice> choices=new LinkedHashMap<>();
    private final Map<String,String> owners=new HashMap<>();
    private final List<String> packages=new ArrayList<>();
    private final JSONArray inventory=new JSONArray();
    private TextToSpeech probe;
    private final JSONArray engineReports=new JSONArray();
    private final Set<TextToSpeech> opening=new HashSet<>();
    private String phase="initializing";
    JSONObject report(){JSONObject j=new JSONObject();try{j.put("phase",phase);j.put("engines",engineReports);j.put("voices",inventory);j.put("apk","0.3.9");}catch(Exception ignored){}return j;}
    private void addPackage(String p){if(p!=null&&!p.isEmpty()&&!packages.contains(p)&&packages.size()<8)packages.add(p);}
    private boolean closed,ready;
    private int generation=0;
    private TextToSpeech speaking;
    private JSONObject metrics=new JSONObject();
    JSONObject metrics(){return metrics;}
    private static final class Meter {
        int format,peak;long n;double squares;
        synchronized void begin(int f){format=f;peak=0;n=0;squares=0;}
        synchronized void add(byte[] b){if(format!=android.media.AudioFormat.ENCODING_PCM_16BIT)return;for(int i=0;i+1<b.length;i+=2){int v=(short)((b[i]&255)|((b[i+1]&255)<<8));peak=Math.max(peak,Math.abs(v));squares+=(double)v*v;n++;}}
        synchronized JSONObject result(){JSONObject j=new JSONObject();try{if(n>0&&peak>0){j.put("rms_dbfs",Math.max(-120,20*Math.log10(Math.sqrt(squares/n)/32768)));j.put("peak_dbfs",20*Math.log10(peak/32768.0));}}catch(Exception ignored){}return j;}
    }
    NativeVoiceLab(Context c,Handler h){context=c;main=h;}
    void start(){
        // Query services independently of TTS initialization. Explicitly include
        // Google and the configured engine even on TV builds with restricted enumeration.
        try{
            String preferred=android.provider.Settings.Secure.getString(context.getContentResolver(),"tts_default_synth");
            addPackage(preferred);
            android.content.Intent intent=new android.content.Intent(TextToSpeech.Engine.INTENT_ACTION_TTS_SERVICE);
            for(android.content.pm.ResolveInfo info:context.getPackageManager().queryIntentServices(intent,0)){
                if(info.serviceInfo!=null)addPackage(info.serviceInfo.packageName);
            }
        }catch(Exception ignored){}
        addPackage("com.google.android.tts");
        phase="connecting";
        next(0);
    }
    static boolean local(Voice v){
        return v!=null&&v.getLocale()!=null&&"es".equals(v.getLocale().getLanguage())
            &&!v.isNetworkConnectionRequired()
            &&(v.getFeatures()==null||!v.getFeatures().contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED));
    }
    private void next(int n){
        if(closed||ready)return;
        if(n>=packages.size()){ready=true;phase="complete";return;}
        String pkg=packages.get(n);
        final TextToSpeech[] holder=new TextToSpeech[1];
        final JSONObject detail=new JSONObject();engineReports.put(detail);
        try{detail.put("engine",pkg);detail.put("status","connecting");}catch(Exception ignored){}
        final boolean[] finished={false};
        Runnable timeout=()->{
            if(closed||finished[0])return;finished[0]=true;
            try{detail.put("status","timeout");}catch(Exception ignored){}
            if(holder[0]!=null){opening.remove(holder[0]);holder[0].shutdown();}next(n+1);
        };
        try{
            holder[0]=new TextToSpeech(context,status->main.post(()->{
                if(closed||finished[0]){if(holder[0]!=null)holder[0].shutdown();return;}finished[0]=true;main.removeCallbacks(timeout);
                TextToSpeech t=holder[0];opening.remove(t);
                try{
                    detail.put("status",status==TextToSpeech.SUCCESS?"connected":"init_error");
                    detail.put("init_code",status);
                    if(status==TextToSpeech.SUCCESS&&t!=null){
                        Set<Voice> voices=new HashSet<>();
                        Set<Voice> all=t.getVoices();
                        if(all!=null)voices.addAll(all);
                        // Some engines expose the current voice only after locale selection.
                        int spanish=t.setLanguage(new Locale("es","US"));
                        if(spanish<0)spanish=t.setLanguage(new Locale("es"));
                        detail.put("spanish_support",spanish);
                        Voice current=t.getVoice();if(current!=null)voices.add(current);
                        Set<Voice> extra=t.getVoices();if(extra!=null)voices.addAll(extra);
                        detail.put("total",voices.size());
                        List<Voice> sorted=new ArrayList<>(voices);
                        sorted.sort(Comparator.comparing((Voice v)->!local(v)).thenComparing(Voice::getName));
                        int es=0,offline=0,network=0,missing=0;
                        for(Voice v:sorted){
                            if(v==null||v.getLocale()==null||!"es".equals(v.getLocale().getLanguage()))continue;
                            es++;
                            boolean usable=local(v);
                            boolean needsNetwork=v.isNetworkConnectionRequired();
                            boolean notInstalled=v.getFeatures()!=null&&v.getFeatures().contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED);
                            if(usable)offline++;
                            if(needsNetwork)network++;
                            if(notInstalled)missing++;
                            if(inventory.length()>=64)continue;
                            String key=pkg+"|"+v.getName();
                            if(key.length()>240||owners.containsKey(key))continue;
                            JSONObject row=new JSONObject();
                            row.put("id",key);row.put("engine",pkg);row.put("voice",v.getName());
                            row.put("locale",v.getLocale().toLanguageTag());row.put("quality",v.getQuality());
                            row.put("usable",usable);row.put("network",needsNetwork);row.put("missing",notInstalled);
                            if(usable)choices.put(key,v);
                            owners.put(key,pkg);inventory.put(row);
                        }
                        detail.put("spanish",es);detail.put("offline",offline);detail.put("network",network);detail.put("missing",missing);
                        engines.put(pkg,t);
                    }else if(t!=null)t.shutdown();
                }catch(Exception e){try{detail.put("status","query_error");detail.put("error",e.getClass().getSimpleName());}catch(Exception ignored){}if(t!=null)t.shutdown();}
                next(n+1);
            }),pkg);
            opening.add(holder[0]);main.postDelayed(timeout,12000);
        }catch(Exception e){timeout.run();}
    }
    boolean ready(){return ready;}
    JSONArray inventory(){return inventory;}
    void stop(){
        generation++;if(speaking!=null){try{speaking.stop();}catch(Exception ignored){}speaking=null;}
    }
    boolean speak(String id,int turn,boolean test,String surnames,float rate,float pitch,int volume,AudioAttributes attrs,Runnable done,Runnable failed){
        if(closed||!ready||turn<1||turn>999||volume<=0)return false;
        Voice voice=choices.get(id);
        TextToSpeech t=engines.get(owners.get(id));
        if(!local(voice)||t==null)return false;
        stop();metrics=new JSONObject();final int token=++generation;final Meter meter=new Meter();
        try{
            if(t.setVoice(voice)!=TextToSpeech.SUCCESS||!local(t.getVoice())||!voice.getName().equals(t.getVoice().getName()))return false;
            t.setAudioAttributes(attrs);
            t.setSpeechRate(Math.max(.6f,Math.min(1.3f,rate)));
            t.setPitch(Math.max(.7f,Math.min(1.3f,pitch)));
            Bundle p=new Bundle();p.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME,Math.min(1f,volume/100f));
            t.setOnUtteranceProgressListener(new UtteranceProgressListener(){
                public void onStart(String id){}
                public void onBeginSynthesis(String id,int sampleRate,int audioFormat,int channelCount){if(test)meter.begin(audioFormat);}
                public void onAudioAvailable(String id,byte[] data){if(test)meter.add(data);}
                public void onDone(String id){main.post(()->{if(token==generation){speaking=null;metrics=meter.result();done.run();}});}
                public void onError(String id){main.post(()->{if(token==generation){speaking=null;failed.run();}});}
            });
            speaking=t;
            String names=!test&&surnames!=null&&surnames.matches("[A-Za-zÁÉÍÓÚÜÑáéíóúüñ’\u0027-]{2,45} [A-Za-zÁÉÍÓÚÜÑáéíóúüñ’\u0027-]{2,45}")?surnames:"";
            String message=test?"Prueba de sonido. Turno número "+turn+". No acudir.":"Turno número "+turn+(names.isEmpty()?"":", "+names)+". Por favor, pasar a consulta.";
            if(t.speak(message,TextToSpeech.QUEUE_FLUSH,p,"revelo-"+token)!=TextToSpeech.SUCCESS){stop();return false;}
            return true;
        }catch(Exception e){stop();return false;}
    }
    void close(){closed=true;stop();if(probe!=null)probe.shutdown();for(TextToSpeech t:opening)t.shutdown();opening.clear();for(TextToSpeech t:engines.values())t.shutdown();engines.clear();}
}
