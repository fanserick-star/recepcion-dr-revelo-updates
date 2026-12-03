package ec.drrevelo.tv;

import android.content.Context;
import android.util.Base64;
import org.json.JSONObject;
import java.net.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import javax.crypto.Mac;
import javax.crypto.Cipher;
import javax.crypto.spec.SecretKeySpec;
import javax.crypto.spec.GCMParameterSpec;

/** Secure local pairing secret is entered once, never transmitted. */
final class PrivateVoice {
    static void pair(Context c,String key){
        if(!key.matches("[0-9a-f]{32}"))throw new IllegalArgumentException();
        String id=LanDiscovery.paired(c);
        if(!id.matches("[0-9a-f]{32}"))throw new IllegalArgumentException();
        c.getSharedPreferences("private-voice",Context.MODE_PRIVATE).edit().putString(id,key).apply();
    }
    static boolean paired(Context c){return c.getSharedPreferences("private-voice",Context.MODE_PRIVATE).getString(LanDiscovery.paired(c),"").matches("[0-9a-f]{32}");}
    private static byte[] unhex(String s){byte[] out=new byte[s.length()/2];for(int i=0;i<out.length;i++)out[i]=(byte)Integer.parseInt(s.substring(i*2,i*2+2),16);return out;}
    private static String hex(byte[] b){StringBuilder s=new StringBuilder();for(byte v:b)s.append(String.format(java.util.Locale.US,"%02x",v&255));return s.toString();}
    private static byte[] mac(byte[] key,byte[] text)throws Exception{Mac m=Mac.getInstance("HmacSHA256");m.init(new SecretKeySpec(key,"HmacSHA256"));return m.doFinal(text);}
    private static byte[] key(byte[] secret,String label)throws Exception{return mac(secret,label.getBytes(StandardCharsets.US_ASCII));}
    // Null means missing pairing or authentication failure; empty means authorized
    // call without resolved surnames. Never send a surname to an online engine.
    static String fetch(Context c,String origin,String boot,String call,long event,int turn){
        HttpURLConnection connection=null;
        try{
            String id=LanDiscovery.paired(c);
            String stored=c.getSharedPreferences("private-voice",Context.MODE_PRIVATE).getString(id,"");
            if(!stored.matches("[0-9a-f]{32}")||!id.matches("[0-9a-f]{32}")||!boot.matches("[0-9a-f]{32}")||!call.matches("[A-Za-z0-9_.:-]{1,180}")||event<1||turn<1||turn>999)return null;
            byte[] secret=unhex(stored),random=new byte[16];new SecureRandom().nextBytes(random);String nonce=hex(random);
            byte[] aad=("voice-v1|"+id+"|"+boot+"|"+call+"|"+event+"|"+turn+"|"+nonce).getBytes(StandardCharsets.US_ASCII);
            JSONObject j=new JSONObject();j.put("installation_id",id);j.put("boot",boot);j.put("call",call);j.put("event",event);j.put("turn",turn);j.put("nonce",nonce);j.put("mac",hex(mac(key(secret,"request-v1"),aad)));
            byte[] body=j.toString().getBytes(StandardCharsets.UTF_8);
            if(!origin.equals(MainActivity.localOrigin(origin)))return null;
            connection=(HttpURLConnection)new URL(origin+"/api/tv/private-voice").openConnection();
            connection.setInstanceFollowRedirects(false);connection.setConnectTimeout(900);connection.setReadTimeout(1300);connection.setRequestMethod("POST");connection.setDoOutput(true);connection.setRequestProperty("Content-Type","application/json");connection.setFixedLengthStreamingMode(body.length);
            try(OutputStream out=connection.getOutputStream()){out.write(body);}
            if(connection.getResponseCode()!=200)return null;
            ByteArrayOutputStream out=new ByteArrayOutputStream();
            try(InputStream in=connection.getInputStream()){byte[] buf=new byte[512];int n;while((n=in.read(buf))!=-1){if(out.size()+n>4096)return null;out.write(buf,0,n);}}
            JSONObject reply=new JSONObject(out.toString("UTF-8"));if(!reply.optBoolean("ok"))return null;
            byte[] iv=Base64.decode(reply.getString("iv"),Base64.DEFAULT),cipher=Base64.decode(reply.getString("cipher"),Base64.DEFAULT);
            if(iv.length!=12||cipher.length>512)return null;
            Cipher aes=Cipher.getInstance("AES/GCM/NoPadding");aes.init(Cipher.DECRYPT_MODE,new SecretKeySpec(key(secret,"response-v1"),"AES"),new GCMParameterSpec(128,iv));aes.updateAAD(aad);
            String names=new String(aes.doFinal(cipher),StandardCharsets.UTF_8);
            if(names.isEmpty())return "";
            return names.matches("[A-Za-zÁÉÍÓÚÜÑáéíóúüñ'’-]{2,45} [A-Za-zÁÉÍÓÚÜÑáéíóúüñ'’-]{2,45}")?names:null;
        }catch(Exception ignored){return null;}finally{if(connection!=null)connection.disconnect();}
    }
}
