package ec.drrevelo.tv;
import android.content.*;
import org.json.JSONObject;
import java.net.*;
import java.io.*;

final class TvCommands {
    static JSONObject snapshot(String origin)throws Exception {
        HttpURLConnection c=(HttpURLConnection)new URL(origin+"/api/display-state?tv=1&t="+System.currentTimeMillis()).openConnection();
        c.setRequestProperty("User-Agent","DrReveloTV/0.3.4");c.setConnectTimeout(1800);c.setReadTimeout(2000);c.setInstanceFollowRedirects(false);c.setUseCaches(false);
        try{if(c.getResponseCode()!=200)throw new IOException("LAN");
            try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[4096];int n;while((n=in.read(buf))!=-1){if(out.size()+n>65536)throw new IOException("size");out.write(buf,0,n);}return new JSONObject(out.toString("UTF-8"));
            }
        }finally{c.disconnect();}
    }
    static synchronized String consume(Context c,JSONObject s){
        JSONObject cmd=s.optJSONObject("tv_presentation_command");
        if(cmd==null)return "";
        String id=cmd.optString("id"),mode=cmd.optString("mode");
        if(!id.matches("[0-9a-f]{32}")||!("television".equals(mode)||"advertising".equals(mode)))return "";
        android.content.SharedPreferences p=c.getSharedPreferences("tv-commands",Context.MODE_PRIVATE);
        if(id.equals(p.getString("last","")))return "";
        p.edit().putString("last",id).apply();return mode;
    }
}
