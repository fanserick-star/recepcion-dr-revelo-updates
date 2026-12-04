package ec.drrevelo.tv;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.provider.Settings;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

public final class MainActivity extends Activity {
    private WebView web;
    private volatile boolean displayReady;
    private boolean displayLoadFailed;
    private volatile String origin = "";
    private volatile int connectionGeneration=0;
    private volatile boolean pendingConnection;
    private volatile long nextScan=0;
    private volatile int failures=0;
    private TvUpdater updater;
    private java.util.concurrent.ScheduledExecutorService remote;
    private volatile boolean foreground;
    private volatile String activeOrigin="";
    private static final String PREF = "tv-local";
    // Only numeric private IPv4 addresses are accepted. No remote URL, path,
    // username, password, query, fragment or redirect can become the server.
    static String localOrigin(String input) {
        try {
            String raw = input.trim();
            if (!raw.contains("://")) raw = "http://" + raw;
            Uri u = Uri.parse(raw);
            String host = u.getHost();
            if (!"http".equals(u.getScheme()) || host == null || u.getUserInfo() != null ||
                u.getQuery() != null || u.getFragment() != null ||
                !(u.getPath() == null || u.getPath().isEmpty() || "/".equals(u.getPath()) || "/TV".equals(u.getPath()))) return "";
            String[] parts = host.split("\\.", -1);
            if (parts.length != 4) return "";
            int[] n = new int[4];
            for (int i=0;i<4;i++) {
                if (!parts[i].matches("0|[1-9][0-9]{0,2}")) return "";
                n[i]=Integer.parseInt(parts[i]);
                if(n[i]>255) return "";
            }
            if (!(n[0]==10 || (n[0]==172 && n[1]>=16 && n[1]<=31) || (n[0]==192 && n[1]==168))) return "";
            int p=u.getPort();
            if(p<1 || p>65535 || !u.getEncodedAuthority().equals(host+":"+p)) return "";
            return "http://"+host+":"+p;
        } catch (Exception ex) { return ""; }
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        stopService(new Intent(this,OverlayService.class));
        CallAudioRoute.recover(this);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        origin=localOrigin(getSharedPreferences(PREF,Context.MODE_PRIVATE).getString("server",""));
        updater=new TvUpdater(this);
        if(origin.isEmpty()) setup(); else connectScreen();
    }
    private void quickAddress(){
        String current=origin.isEmpty()?"http://192.168.1.16:8899":origin;
        Uri u=Uri.parse(current);String host=u.getHost();
        String prefix=host.substring(0,host.lastIndexOf('.')+1);
        EditText number=new EditText(this);number.setSingleLine(true);number.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        number.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(3)});
        number.setText(host.substring(host.lastIndexOf('.')+1));number.selectAll();
        AlertDialog d=new AlertDialog.Builder(this).setTitle("Cambiar último número de IP")
            .setMessage(prefix+"___ :"+u.getPort()).setView(number)
            .setPositiveButton("Conectar",null).setNeutralButton("Dirección completa",(a,b)->setup()).setNegativeButton("Cancelar",null).create();
        d.setOnShowListener(v->d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(w->{
            String next=localOrigin("http://"+prefix+number.getText().toString()+":"+u.getPort());
            if(next.isEmpty()){number.setError("Número válido: 0 a 255");return;}
            origin=next;LanDiscovery.select(this,origin);d.dismiss();connectScreen();
        }));d.show();
    }
    private void pairPrivateVoice(){
        EditText code=new EditText(this);code.setSingleLine(true);code.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);code.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(32)});
        AlertDialog d=new AlertDialog.Builder(this).setTitle("Vincular voz privada").setMessage("Genera el código de 32 caracteres desde Recepción → Laboratorio de voces. Escríbelo aquí una sola vez.").setView(code).setNegativeButton("Cancelar",null).setPositiveButton("Vincular",null).create();
        d.setOnShowListener(v->d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(w->{try{PrivateVoice.pair(this,code.getText().toString().trim().toLowerCase(java.util.Locale.US));d.dismiss();Toast.makeText(this,"Clave guardada. Comprueba con un llamado autorizado.",Toast.LENGTH_LONG).show();}catch(Exception e){code.setError("Código de 32 caracteres hexadecimales y TV vinculada");}}));d.show();
    }
    private String installedVersion(){try{return getPackageManager().getPackageInfo(getPackageName(),0).versionName;}catch(Exception e){return "—";}}
    String server(){return pendingConnection||activeOrigin.isEmpty()?"":origin;}
    private void setup() {
        connectionGeneration++;pendingConnection=false;activeOrigin="";destroyWeb();
        LinearLayout box=new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);box.setPadding(64,40,64,40);box.setBackgroundColor(Color.rgb(245,249,253));
        TextView title=new TextView(this);title.setText("Dr. Revelo TV · v"+installedVersion());title.setTextSize(32);title.setTextColor(Color.rgb(23,59,89));box.addView(title);
        TextView help=new TextView(this);help.setText("Introduce la dirección local que aparece en Recepción → TV → Ajustes y pruebas. Incluye el puerto.");help.setTextSize(18);box.addView(help);
        EditText address=new EditText(this);address.setSingleLine(true);address.setHint("http://192.168.1.10:8765/TV");address.setText(origin);box.addView(address);
        Button connect=new Button(this);connect.setText("Conectar pantalla");
        connect.setOnClickListener(v->{String normalized=localOrigin(address.getText().toString());if(normalized.isEmpty()){address.setError("Introduce una IP privada y un puerto válido");return;}origin=normalized;LanDiscovery.select(this,origin);connectScreen();});
        box.addView(connect);Button quick=new Button(this);quick.setText("Cambiar solo el último número de IP");quick.setOnClickListener(v->quickAddress());box.addView(quick);setContentView(box);address.requestFocus();
    }
    private void connectScreen(){
        connectionGeneration++;pendingConnection=true;activeOrigin=origin;nextScan=0;failures=0;destroyWeb();
        LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.VERTICAL);box.setPadding(64,48,64,48);
        box.setBackgroundColor(Color.rgb(245,249,253));
        TextView title=new TextView(this);title.setText("Conectando a Recepción…");title.setTextSize(32);title.setTextColor(Color.rgb(23,59,89));box.addView(title);
        TextView desc=new TextView(this);desc.setText("Buscando la PC vinculada en la red local. Si cambió la IP, se recuperará automáticamente cuando sea posible.");desc.setTextSize(18);box.addView(desc);
        Button manual=new Button(this);manual.setText("Cambiar IP manualmente");manual.setOnClickListener(v->quickAddress());box.addView(manual);
        Button retry=new Button(this);retry.setText("Buscar nuevamente");retry.setOnClickListener(v->{nextScan=0;});box.addView(retry);
        setContentView(box);manual.requestFocus();
    }
    private void audioSettings(){
        int mode=CallAudioRoute.mode(this);
        new AlertDialog.Builder(this).setTitle("Audio sobre Zapping")
            .setSingleChoiceItems(new String[]{"Normal · sin cambiar volumen","Experimental · solo turnos de prueba","Experimental · también llamados reales"},mode,(d,n)->{
                if(n==CallAudioRoute.ALL_CALLS){
                    d.dismiss();new AlertDialog.Builder(this).setTitle("Activar para llamados reales")
                        .setMessage("Actívalo solo después de comprobar un turno ficticio. Durante cada llamado se intentará bajar multimedia y usar el canal de alarmas. Los volúmenes se restauran al terminar.")
                        .setPositiveButton("Activar",(a,b)->CallAudioRoute.mode(this,n)).setNegativeButton("Cancelar",null).show();
                }else{CallAudioRoute.mode(this,n);d.dismiss();}
            }).setNegativeButton("Cerrar",null).show();
    }
    private void bootSettings(){
        boolean enabled=LanDiscovery.prefs(this).getBoolean("autostart",true);
        new AlertDialog.Builder(this).setTitle("Inicio automático al encender")
            .setMessage("Estado: "+(enabled?"Activado":"Desactivado")+". Google TV debe permitir el inicio en segundo plano. Tras suspenderse, normalmente restaura la última aplicación.")
            .setPositiveButton(enabled?"Desactivar":"Activar",(d,w)->LanDiscovery.prefs(this).edit().putBoolean("autostart",!enabled).apply()).setNegativeButton("Cerrar",null).show();
    }
    private void immersive(){getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY|View.SYSTEM_UI_FLAG_FULLSCREEN|View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN|View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_LAYOUT_STABLE);}
    private boolean allowed(Uri uri){return uri!=null && (origin+"/TV").equals(uri.toString());}
    private void screen(){
        pendingConnection=false;failures=0;activeOrigin=origin;destroyWeb();web=new WebView(this);web.setBackgroundColor(Color.WHITE);
        WebSettings s=web.getSettings();s.setUserAgentString(s.getUserAgentString()+" DrReveloTV/"+installedVersion());s.setJavaScriptEnabled(true);s.setDomStorageEnabled(true);s.setMediaPlaybackRequiresUserGesture(false);s.setAllowFileAccess(false);s.setAllowContentAccess(false);s.setJavaScriptCanOpenWindowsAutomatically(false);s.setSupportMultipleWindows(false);s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        web.setWebViewClient(new WebViewClient(){
            @Override public void onPageFinished(WebView view,String url){if(web==view&&url.equals(origin+"/TV")&&!displayLoadFailed)displayReady=true;}
            @Override public void onPageStarted(WebView view,String url,android.graphics.Bitmap icon){if(web==view){displayReady=false;displayLoadFailed=false;}}
            @Override public void onReceivedError(WebView view,WebResourceRequest req,android.webkit.WebResourceError error){if(web==view&&req.isForMainFrame()){displayReady=false;displayLoadFailed=true;}}
            @Override public void onReceivedHttpError(WebView view,WebResourceRequest req,android.webkit.WebResourceResponse error){if(web==view&&req.isForMainFrame()){displayReady=false;displayLoadFailed=true;}}
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest r){return r.isForMainFrame()&&!allowed(r.getUrl());}
            @Override public boolean shouldOverrideUrlLoading(WebView view,String url){return !allowed(Uri.parse(url));}
        });
        setContentView(web);immersive();web.loadUrl(origin+"/TV");
    }
    private void remoteStart(){
        foreground=true;
        if(remote!=null)return;
        remote=java.util.concurrent.Executors.newSingleThreadScheduledExecutor();
        remote.scheduleWithFixedDelay(()->{
            String base=activeOrigin;int generation=connectionGeneration;
            if(!foreground||base.isEmpty())return;
            if(pendingConnection){
                long now=android.os.SystemClock.elapsedRealtime();boolean scan=now>=nextScan;
                if(scan)nextScan=now+30000;
                LanDiscovery.Match match=LanDiscovery.find(this,base,scan);
                if(match!=null)runOnUiThread(()->{
                    if(!foreground||generation!=connectionGeneration||!pendingConnection||!base.equals(origin))return;
                    LanDiscovery.remember(this,match.base,match.id);origin=match.base;screen();
                });
                return;
            }
            try{org.json.JSONObject state=TvCommands.snapshot(this,base,displayReady?"advertising":"");
                if(!LanDiscovery.matches(this,state))throw new java.io.IOException("Different Reception identity");
                failures=0;
                runOnUiThread(()->{if(!foreground||web==null||generation!=connectionGeneration||!base.equals(origin))return;
                    String mode=TvCommands.consume(this,state);
                    if("television".equals(mode)){if(Settings.canDrawOverlays(this))enterTvMode();else startTvMode();}
                });
            }catch(Exception ignored){
                if(++failures>=2)runOnUiThread(()->{if(foreground&&generation==connectionGeneration&&base.equals(origin)&&!pendingConnection)connectScreen();});
            }
        },0,1300,java.util.concurrent.TimeUnit.MILLISECONDS);
    }
    private void remoteStop(){foreground=false;if(remote!=null){remote.shutdownNow();remote=null;}}
    private void enterTvMode(){
        if(!Settings.canDrawOverlays(this))return;
        try{
            Intent service=new Intent(this,OverlayService.class).putExtra("server",origin);
            remoteStop();destroyWeb();
            if(Build.VERSION.SDK_INT>=26)startForegroundService(service);else startService(service);
            boolean launched=false;
            for(String pkg:new String[]{"com.zappingtv.tv","com.eltelon.zapping"}){
                try{
                    Intent target=getPackageManager().getLeanbackLaunchIntentForPackage(pkg);
                    if(target==null)target=getPackageManager().getLaunchIntentForPackage(pkg);
                    if(target!=null){startActivity(target);launched=true;break;}
                }catch(Exception ignored){}
            }
            if(!launched)Toast.makeText(this,"Abre Zapping para ver televisión con turnos",Toast.LENGTH_LONG).show();
            finish();
        }catch(Exception e){stopService(new Intent(this,OverlayService.class));connectScreen();remoteStart();Toast.makeText(this,"Modo televisión no disponible",Toast.LENGTH_LONG).show();}
    }
    private void startTvMode(){
        if(!Settings.canDrawOverlays(this)){
            new AlertDialog.Builder(this).setTitle("Permiso para mostrar turnos").setMessage("Activa el permiso de superposición de Dr. Revelo TV, si Google TV lo permite. Vuelve y elige Televisión de nuevo. Si no existe el permiso, usa publicidad y turnos.").setPositiveButton("Abrir ajustes",(d,w)->{try{startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,Uri.parse("package:"+getPackageName())));}catch(Exception e){Toast.makeText(this,"La TV no ofrece este permiso",Toast.LENGTH_LONG).show();}}).setNegativeButton("Cancelar",null).show();return;
        }
        new AlertDialog.Builder(this).setTitle("Modo TV con ventana").setMessage("Cierra Fully Kiosk antes de continuar. Se intentará abrir Zapping automáticamente. Si no está disponible, ábrelo desde Google TV. Los llamados se muestran solo si la TV admite el permiso. Vuelve a abrir Dr. Revelo TV para detener los avisos en segundo plano.").setPositiveButton("Activar",(d,w)->{
            enterTvMode();
        }).setNegativeButton("Cancelar",null).show();
    }
    private void destroyWeb(){displayReady=false;if(web!=null){web.stopLoading();web.onPause();web.destroy();web=null;}}
    @Override protected void onResume(){super.onResume();remoteStart();if(updater!=null)updater.resume();if(web!=null){web.onResume();web.resumeTimers();web.reload();immersive();}}
    @Override protected void onPause(){if(web!=null){web.onPause();web.pauseTimers();}remoteStop();if(updater!=null)updater.pause();super.onPause();}
    @Override protected void onDestroy(){remoteStop();if(updater!=null)updater.close();destroyWeb();super.onDestroy();}
    @Override public boolean dispatchKeyEvent(KeyEvent event){if(web!=null && event.getAction()==KeyEvent.ACTION_DOWN && (event.getKeyCode()==KeyEvent.KEYCODE_MENU || event.getKeyCode()==KeyEvent.KEYCODE_BACK)){new AlertDialog.Builder(this).setTitle("Dr. Revelo TV · v"+installedVersion()).setItems(new String[]{"Volver a publicidad y turnos","TV con ventana · Zapping","Cambiar último número de IP","Buscar actualización / forzar","Inicio automático","Audio sobre Zapping","Vincular voz privada","Salir a Google TV"},(d,n)->{if(n==1)startTvMode();else if(n==2)quickAddress();else if(n==3)updater.check(true);else if(n==4)bootSettings();else if(n==5)audioSettings();else if(n==6)pairPrivateVoice();else if(n==7)finish();else immersive();}).show();return true;}return super.dispatchKeyEvent(event);}
}
