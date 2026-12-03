package ec.drrevelo.tv;

import android.content.Context;
import android.os.Handler;
import android.media.AudioAttributes;
import android.speech.tts.*;
import android.os.Bundle;
import org.json.*;
import java.util.*;

/** Installed, offline Spanish voices only. No clinical text enters this class. */
final class NativeVoiceLab {
    private final Context context;
    private final Handler main;
    private final Map<String,TextToSpeech> engines=new LinkedHashMap<>();
    private final Map<String,Voice> choices=new LinkedHashMap<>();
    private final Map<String,String> owners=new HashMap<>();
    private final List<String> packages=new ArrayList<>();
    private final JSONArray inventory=new JSONArray();
    private TextToSpeech probe;
    private boolean closed,ready;
    private int generation=0;
    private TextToSpeech speaking;
    NativeVoiceLab(Context c,Handler h){context=c;main=h;}
    void start(){
        probe=new TextToSpeech(context,status->main.post(()->{
            if(closed)return;
            try{
                if(probe!=null)for(TextToSpeech.EngineInfo e:probe.getEngines()){
                    if(e.name!=null&&!packages.contains(e.name)&&packages.size()<8)packages.add(e.name);
                }
                if(probe!=null){probe.shutdown();probe=null;}
            }catch(Exception ignored){}
            next(0);
        }));
        main.postDelayed(()->{if(!closed&&!ready&&packages.isEmpty()){if(probe!=null){probe.shutdown();probe=null;}ready=true;}},7000);
    }
    private static boolean local(Voice v){
        return v!=null&&v.getLocale()!=null&&"es".equals(v.getLocale().getLanguage())
            &&!v.isNetworkConnectionRequired()
            &&(v.getFeatures()==null||!v.getFeatures().contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED));
    }
    private void next(int n){
        if(closed||ready)return;
        if(n>=packages.size()){ready=true;return;}
        String pkg=packages.get(n);
        final TextToSpeech[] holder=new TextToSpeech[1];
        final boolean[] finished={false};
        Runnable timeout=()->{
            if(closed||finished[0])return;finished[0]=true;
            if(holder[0]!=null)holder[0].shutdown();next(n+1);
        };
        try{
            holder[0]=new TextToSpeech(context,status->main.post(()->{
                if(closed||finished[0])return;finished[0]=true;main.removeCallbacks(timeout);
                TextToSpeech t=holder[0];
                try{
                    // Some Android versions silently substitute the default engine.
                    // getDefaultEngine is not the current engine, so verify voice
                    // availability at selection time and report requested package.
                    if(status==TextToSpeech.SUCCESS&&t!=null){
                        Set<Voice> voices=t.getVoices();
                        if(voices!=null){
                            List<Voice> sorted=new ArrayList<>(voices);
                            sorted.sort(Comparator.comparing(Voice::getName));
                            for(Voice v:sorted){
                                if(!local(v)||choices.size()>=64)continue;
                                String key=pkg+"|"+v.getName();
                                if(key.length()>240||choices.containsKey(key))continue;
                                JSONObject row=new JSONObject();
                                row.put("id",key);row.put("engine",pkg);row.put("voice",v.getName());
                                row.put("locale",v.getLocale().toLanguageTag());row.put("quality",v.getQuality());
                                choices.put(key,v);owners.put(key,pkg);inventory.put(row);
                            }
                        }
                        engines.put(pkg,t);
                    }else if(t!=null)t.shutdown();
                }catch(Exception e){if(t!=null)t.shutdown();}
                next(n+1);
            }),pkg);
            main.postDelayed(timeout,7000);
        }catch(Exception e){timeout.run();}
    }
    boolean ready(){return ready;}
    JSONArray inventory(){return inventory;}
    void stop(){
        generation++;if(speaking!=null){try{speaking.stop();}catch(Exception ignored){}speaking=null;}
    }
    boolean speak(String id,int turn,boolean test,float rate,float pitch,int volume,AudioAttributes attrs,Runnable done,Runnable failed){
        if(closed||!ready||turn<1||turn>999||volume<=0)return false;
        Voice voice=choices.get(id);
        TextToSpeech t=engines.get(owners.get(id));
        if(!local(voice)||t==null)return false;
        stop();final int token=++generation;
        try{
            if(t.setVoice(voice)!=TextToSpeech.SUCCESS||!local(t.getVoice()))return false;
            t.setAudioAttributes(attrs);
            t.setSpeechRate(Math.max(.6f,Math.min(1.3f,rate)));
            t.setPitch(Math.max(.7f,Math.min(1.3f,pitch)));
            Bundle p=new Bundle();p.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME,Math.min(1f,volume/100f));
            t.setOnUtteranceProgressListener(new UtteranceProgressListener(){
                public void onStart(String id){}
                public void onDone(String id){main.post(()->{if(token==generation){speaking=null;done.run();}});}
                public void onError(String id){main.post(()->{if(token==generation){speaking=null;failed.run();}});}
            });
            speaking=t;
            String message=test?"Prueba de sonido. Turno número "+turn+". No acudir.":"Turno número "+turn+". Por favor, pasar a consulta.";
            if(t.speak(message,TextToSpeech.QUEUE_FLUSH,p,"revelo-"+token)!=TextToSpeech.SUCCESS){stop();return false;}
            return true;
        }catch(Exception e){stop();return false;}
    }
    void close(){closed=true;stop();if(probe!=null)probe.shutdown();for(TextToSpeech t:engines.values())t.shutdown();engines.clear();}
}
