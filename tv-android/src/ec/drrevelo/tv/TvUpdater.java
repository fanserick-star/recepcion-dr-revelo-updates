package ec.drrevelo.tv;
import android.app.AlertDialog;
import android.content.*;
import android.content.pm.*;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.widget.Toast;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.concurrent.*;

final class TvUpdater {
    private final MainActivity activity;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ExecutorService work=Executors.newSingleThreadExecutor();
    private boolean active=false,busy=false,closed=false;
    private int offered=-1;
    private final Runnable tick=new Runnable(){public void run(){if(active){check(false);main.postDelayed(this,60000);}}};
    TvUpdater(MainActivity a){activity=a;}
    void resume(){if(closed)return;active=true;main.removeCallbacks(tick);main.postDelayed(tick,4000);}
    void pause(){active=false;main.removeCallbacks(tick);}
    void close(){closed=true;pause();work.shutdownNow();}
    private void note(String msg,boolean manual){if(manual&&active)Toast.makeText(activity,msg,Toast.LENGTH_LONG).show();}
    private static HttpURLConnection connection(String url)throws Exception{
        HttpURLConnection c=(HttpURLConnection)new URL(url).openConnection();
        c.setInstanceFollowRedirects(false);c.setUseCaches(false);c.setConnectTimeout(2500);c.setReadTimeout(5000);return c;
    }
    private static JSONObject json(String url)throws Exception{
        HttpURLConnection c=connection(url);
        try{if(c.getResponseCode()!=200)throw new IOException("HTTP");
            try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[4096];int n;while((n=in.read(buf))!=-1){if(out.size()+n>65536)throw new IOException("size");out.write(buf,0,n);}
                return new JSONObject(out.toString("UTF-8"));
            }
        }finally{c.disconnect();}
    }
    private static boolean idle(String base)throws Exception{
        JSONObject s=json(base+"/api/display-state");
        return "live".equals(s.optString("display_mode"))&&s.optBoolean("history_online")&&"idle".equals(s.optString("mode"))&&s.optInt("waiting_count",-1)==0;
    }
    private boolean sameSignature(File f,int version)throws Exception{
        PackageManager pm=activity.getPackageManager();
        PackageInfo old=pm.getPackageInfo(activity.getPackageName(),PackageManager.GET_SIGNATURES);
        PackageInfo next=pm.getPackageArchiveInfo(f.getAbsolutePath(),PackageManager.GET_SIGNATURES);
        return next!=null&&activity.getPackageName().equals(next.packageName)&&next.versionCode==version&&version>old.versionCode&&old.signatures!=null&&old.signatures.length==1&&Arrays.equals(old.signatures,next.signatures);
    }
    private static String hex(byte[] bytes){StringBuilder b=new StringBuilder();for(byte x:bytes)b.append(String.format(java.util.Locale.US,"%02x",x&255));return b.toString();}
    void check(boolean manual){
        if(!active||closed||busy)return;
        final String base=activity.server();if(base.isEmpty())return;
        busy=true;
        work.execute(()->{
            String message="No se pudo consultar la actualización";int found=-1;File ready=null;
            File dir=new File(activity.getCacheDir(),"tv-updates");dir.mkdirs();
            File tmp=new File(dir,"pending.apk");
            try{
                JSONObject m=json(base+"/TV-APK/manifest");
                int v=m.optInt("version_code",0);String sha=m.optString("sha256","");
                int installed=activity.getPackageManager().getPackageInfo(activity.getPackageName(),0).versionCode;
                long size=m.optLong("bytes",0);
                if(v<=installed){message="Dr. Revelo TV está actualizado";}
                else if(!m.optBoolean("available")||!sha.matches("[0-9a-f]{64}")||size<1||size>20000000L){message="Paquete no disponible";}
                else if(!manual&&!idle(base)){message="Actualización disponible; se realizará con la sala libre";}
                else {
                    HttpURLConnection c=connection(base+"/TV-APK/download");
                    MessageDigest digest=MessageDigest.getInstance("SHA-256");long total=0;
                    try{if(c.getResponseCode()!=200)throw new IOException("HTTP");
                        try(InputStream in=c.getInputStream();FileOutputStream out=new FileOutputStream(tmp)){
                            byte[] buf=new byte[8192];int n;while((n=in.read(buf))!=-1){total+=n;if(total>size)throw new IOException("size");digest.update(buf,0,n);out.write(buf,0,n);}
                        }
                    }finally{c.disconnect();}
                    if(total!=size||!sha.equals(hex(digest.digest()))||!sameSignature(tmp,v)){tmp.delete();message="Actualización rechazada: firma o integridad no válida";}
                    else if(!manual&&!idle(base)){tmp.delete();message="Sala ocupada; actualización aplazada";}
                    else{File f=new File(dir,"verified.apk");if(f.exists()&&!f.delete())throw new IOException("cache");if(!tmp.renameTo(f))throw new IOException("cache");ready=f;found=v;}
                }
            }catch(Exception e){tmp.delete();android.util.Log.w("ReveloTV","Update check failed",e);}
            final String msg=message;final int version=found;final File apk=ready;
            main.post(()->{busy=false;if(!active||closed||!base.equals(activity.server()))return;
                if(apk==null){note(msg,manual);return;}
                if(!manual&&offered==version)return;offered=version;
                new AlertDialog.Builder(activity).setTitle("Actualización lista")
                .setMessage(manual?"APK verificada. Puedes forzar la instalación aunque la sala esté ocupada. Durante la instalación no se mostrarán ni oirán los llamados. Coordina primero con el doctor.":"La nueva APK está verificada. Instálala únicamente cuando la sala esté libre.")
                .setPositiveButton(manual?"Forzar instalación":"Instalar",(d,w)->install(base,apk,version,manual))
                .setNegativeButton("Más tarde",null).show();
            });
        });
    }
    private void install(String base,File apk,int version,boolean force){
        if(!active||closed||busy||!base.equals(activity.server()))return;
        busy=true;
        work.execute(()->{boolean ok=false;try{ok=(force||idle(base))&&sameSignature(apk,version);}catch(Exception ignored){}
            final boolean safe=ok;main.post(()->{busy=false;if(!active||closed)return;
                if(!safe||!base.equals(activity.server())){note("Actualización aplazada: sala ocupada o paquete inválido",true);return;}
                try{
                    if(Build.VERSION.SDK_INT>=26&&!activity.getPackageManager().canRequestPackageInstalls()){
                        activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,Uri.parse("package:"+activity.getPackageName())));
                        note("Autoriza esta app y vuelve a Buscar actualización",true);return;
                    }
                    Intent i=new Intent(Intent.ACTION_VIEW);i.setDataAndType(Uri.parse("content://"+activity.getPackageName()+".updates/verified.apk"),"application/vnd.android.package-archive");
                    i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);activity.startActivity(i);
                }catch(Exception e){note("Google TV no ofrece el instalador; usa Downloader",true);}
            });
        });
    }
}
