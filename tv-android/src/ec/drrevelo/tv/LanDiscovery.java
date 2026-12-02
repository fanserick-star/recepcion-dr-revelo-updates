package ec.drrevelo.tv;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.*;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import java.util.*;
import java.util.concurrent.*;

/** Discovers only a previously paired Reception identity on the local IPv4 network.
 * No patient information, internet hosts, redirects or unbounded scans.
 */
final class LanDiscovery {
    static SharedPreferences prefs(Context c){return c.getSharedPreferences("tv-local",Context.MODE_PRIVATE);}
    static String paired(Context c){return prefs(c).getString("installation_id","");}
    static void select(Context c,String base){prefs(c).edit().putString("server",base).remove("installation_id").apply();}
    static void remember(Context c,String base,String id){prefs(c).edit().putString("server",base).putString("installation_id",id).apply();}
    static boolean matches(Context c,JSONObject state){String id=paired(c);return !id.isEmpty()&&id.equals(state.optString("tv_installation_id"));}
    static String identify(String base,int timeout){
        if(MainActivity.localOrigin(base).isEmpty())return "";
        HttpURLConnection conn=null;
        try{
            conn=(HttpURLConnection)new URL(base+"/api/tv/discovery").openConnection();
            conn.setInstanceFollowRedirects(false);conn.setUseCaches(false);
            conn.setConnectTimeout(timeout);conn.setReadTimeout(timeout);
            if(conn.getResponseCode()!=200)return "";
            try(InputStream in=conn.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[512];int n;
                while((n=in.read(buf))!=-1){if(out.size()+n>2048)return "";out.write(buf,0,n);}
                JSONObject j=new JSONObject(out.toString("UTF-8"));String id=j.optString("installation_id");
                return "dr-revelo-tv".equals(j.optString("service"))&&id.matches("[0-9a-f]{32}")?id:"";
            }
        }catch(Exception e){return "";}finally{if(conn!=null)conn.disconnect();}
    }
    static final class Match {
        final String base,id;
        Match(String b,String i){base=b;id=i;}
    }
    static Match find(Context c,String saved,boolean scan){
        String expected=paired(c),id=identify(saved,1200);
        if(!id.isEmpty()&&(expected.isEmpty()||expected.equals(id)))return new Match(saved,id);
        // Initial enrollment is allowed only at the previously selected address.
        if(!scan||expected.isEmpty()||Thread.currentThread().isInterrupted())return null;
        int port=Uri.parse(saved).getPort();
        Set<String> hosts=new LinkedHashSet<>();
        try{
            ConnectivityManager cm=(ConnectivityManager)c.getSystemService(Context.CONNECTIVITY_SERVICE);
            Network net=cm.getActiveNetwork();LinkProperties props=net==null?null:cm.getLinkProperties(net);
            if(props==null)return null;
            for(LinkAddress la:props.getLinkAddresses()){
                if(!(la.getAddress() instanceof Inet4Address))continue;
                String own=la.getAddress().getHostAddress();
                String prefix=own.substring(0,own.lastIndexOf('.')+1);
                if(MainActivity.localOrigin("http://"+own+":"+port).isEmpty())continue;
                // At most the local /24, intersected with the actual subnet.
                byte[] a=la.getAddress().getAddress();int bits=Math.max(24,la.getPrefixLength());
                int mask=bits==32?-1:(-1<<(32-bits));
                int ownInt=((a[0]&255)<<24)|((a[1]&255)<<16)|((a[2]&255)<<8)|(a[3]&255);
                for(int n=1;n<255&&hosts.size()<254;n++){
                    int candidate=(ownInt&0xffffff00)|n;
                    if((candidate&mask)!=(ownInt&mask)||candidate==ownInt)continue;
                    String url="http://"+prefix+n+":"+port;
                    if(!url.equals(saved))hosts.add(url);
                }
            }
        }catch(Exception e){return null;}
        if(hosts.isEmpty())return null;
        ExecutorService pool=Executors.newFixedThreadPool(16);
        CompletionService<Match> results=new ExecutorCompletionService<>(pool);
        try{
            for(String host:hosts)results.submit(()->{String x=identify(host,450);return expected.equals(x)?new Match(host,x):null;});
            long end=android.os.SystemClock.elapsedRealtime()+16000;
            for(int i=0;i<hosts.size();i++){
                long remaining=end-android.os.SystemClock.elapsedRealtime();if(remaining<=0)break;
                Future<Match> f=results.poll(remaining,TimeUnit.MILLISECONDS);
                if(f==null)break;Match m=f.get();if(m!=null)return m;
            }
        }catch(InterruptedException e){Thread.currentThread().interrupt();}catch(Exception ignored){}finally{pool.shutdownNow();}
        return null;
    }
}
