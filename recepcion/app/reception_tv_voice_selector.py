from __future__ import annotations


def _inject_before_body(html: bytes, fragment: str) -> bytes:
    text = html.decode("utf-8", errors="replace")
    marker = "</body>"
    if marker in text:
        text = text.replace(marker, fragment + marker, 1)
    else:
        text += fragment
    return text.encode("utf-8")


DISPLAY_VOICE_SCRIPT = r"""
<script id="tvVoiceSelectorRuntime">
;(()=>{
  if(window.__tvVoiceSelectorRuntime)return;
  window.__tvVoiceSelectorRuntime=true;
  let lastVoiceTest=null;
  let lastReport='';
  let voiceTimer=0;

  function voices(){
    try{return ('speechSynthesis' in window)?(window.speechSynthesis.getVoices()||[]):[]}catch(_){return []}
  }
  function cleanVoice(v){
    return {voiceURI:String(v.voiceURI||v.name||'').slice(0,240),name:String(v.name||'').slice(0,180),lang:String(v.lang||'').slice(0,40),default:!!v.default,localService:!!v.localService};
  }

  // Capability probes are read-only; do not invoke TTS, media playback or settings.
  function tvCapabilities(){
    function safe(fn,fallback){try{return fn()}catch(_){return fallback}}
    function get(name){return safe(()=>{const api=window.fully;return api&&typeof api[name]==='function'?String(api[name]()||'').slice(0,80):''},'')}
    function has(name){return safe(()=>!!window.fully&&typeof window.fully[name]==='function',false)}
    const ua=String(navigator.userAgent||'');
    const match=(pattern)=>{const m=ua.match(pattern);return m?m[1]:''};
    const video=document.createElement('video');
    const media=(mime)=>safe(()=>video.canPlayType(mime)||'', '');
    return {
      android:get('getAndroidVersion')||match(/Android\s+([\d.]+)/i),
      webview:get('getWebviewVersion')||match(/Chrome\/([\d.]+)/i),
      fully_version:get('getFullyVersion'),
      native_bridge:!!safe(()=>window.fully,null),
      native_tts:has('textToSpeech'),
      native_volume:has('setAudioVolume'),
      native_brightness:has('setScreenBrightness'),
      browser_tts:('speechSynthesis' in window)&&typeof window.SpeechSynthesisUtterance==='function',
      h264:media('video/mp4; codecs="avc1.42E01E"'),
      vp9:media('video/webm; codecs="vp9"'),
      av1:media('video/mp4; codecs="av01.0.05M.08"'),
      width:Math.round(Number(screen.width)||0),height:Math.round(Number(screen.height)||0),
      pixel_ratio:Math.round((Number(window.devicePixelRatio)||1)*100)/100,
      viewport_width:Math.round(Number(window.innerWidth)||0),viewport_height:Math.round(Number(window.innerHeight)||0)
    };
  }
  function reportVoices(){
    const list=voices().slice(0,64).map(cleanVoice),payload={supported:('speechSynthesis' in window)&&list.length>0,voices:list,capabilities:tvCapabilities()};
    const signature=JSON.stringify(payload);
    if(signature===lastReport)return;
    lastReport=signature;
    fetch('/api/tv/voices',{method:'POST',headers:{'Content-Type':'application/json'},body:signature,cache:'no-store'}).catch(()=>{});
  }
  function fallbackVoice(list){
    return list.find(v=>String(v.lang||'').toLowerCase()==='es-ec')||list.find(v=>String(v.lang||'').toLowerCase().startsWith('es-'))||list.find(v=>String(v.lang||'').toLowerCase().startsWith('es'))||null;
  }
  function configuredVoice(cfg){
    const list=voices().filter(v=>v.localService===true&&String(v.lang||'').toLowerCase().startsWith('es'));
    if(cfg){
      const uri=String(cfg.voice_uri||'');
      if(uri){const exact=list.find(v=>String(v.voiceURI||v.name||'')===uri);if(exact)return exact}
      const name=String(cfg.voice_name||''),lang=String(cfg.voice_lang||'');
      if(name){const named=list.find(v=>String(v.name||'')===name&&(!lang||String(v.lang||'')===lang));if(named)return named}
    }
    return fallbackVoice(list);
  }
  function showAudioUnlock(){
    try{const button=document.getElementById('audioEnable');if(button)button.style.display='block'}catch(_){ }
  }
  function playReceptionVoice(turn,review,fromCall,sampleEvent){
    try{
      const audio=document.getElementById('voiceAudio');
      if(!audio)return;
      audio.onerror=showAudioUnlock;
      // Names never enter the URL: only the live call event counter does.
      const callEvent=(fromCall&&state&&state.display_mode==='live'&&state.mode==='calling'&&!state.sound_test)?Number(state.event_id||0):0;
      const sampleId=Number(sampleEvent||0);
      // Never place a real or fictitious surname in the public URL.
      audio.src='/api/turn-voice.wav?turn='+encodeURIComponent(turn)+'&review='+(review?'1':'0')+'&event='+encodeURIComponent(callEvent)+'&sample_test='+encodeURIComponent(sampleId)+'&t='+Date.now();
      const result=audio.play();
      if(result&&typeof result.catch==='function')result.catch(showAudioUnlock);
    }catch(_){showAudioUnlock()}
  }
  function speak(turn,cfg,delay,fromCall,sampleEvent){
    const n=parseInt(turn||0,10);if(!n)return;
    clearTimeout(voiceTimer);
    voiceTimer=setTimeout(()=>{
      const isExamReview=false; // The public TV only announces the turn number.
      const nativeVoices=voices();
      // Chromium WebView 52 in Fully can have no speech engine at all.
      // A self-contained WAV generated on Reception then works in every browser.
      if(Number(sampleEvent||0)>0||!!(state&&state.call_audio)||!!(cfg&&cfg.announce_surnames)||!('speechSynthesis' in window)||typeof window.SpeechSynthesisUtterance!=='function'||!nativeVoices.length){
        playReceptionVoice(n,isExamReview,fromCall,sampleEvent);return;
      }
      try{
        const synth=window.speechSynthesis;synth.cancel();
        const u=new SpeechSynthesisUtterance('Turno número '+n+', por favor pasar a consulta.');
        const v=configuredVoice(cfg);if(!v){playReceptionVoice(n,isExamReview,fromCall,sampleEvent);return}u.voice=v;u.lang=v.lang||'es-EC';
        const rate=Number(cfg&&cfg.rate);u.rate=Number.isFinite(rate)?Math.max(.6,Math.min(1.3,rate)):.9;
        const pitch=Number(cfg&&cfg.pitch);u.pitch=Number.isFinite(pitch)?Math.max(.7,Math.min(1.3,pitch)):1;
        u.volume=1;u.onerror=()=>playReceptionVoice(n,isExamReview,fromCall,sampleEvent);
        synth.speak(u);
      }catch(_){playReceptionVoice(n,isExamReview,fromCall,sampleEvent)}
    },Math.max(0,Number(delay||0)));
  }

  // Sustituye únicamente la fuente de voz. El evento de llamado/ding original no cambia.
  try{window.announceTurn=function(turn){let cfg=null;try{cfg=state&&state.voice}catch(_){ }speak(turn,cfg,650,true)}}catch(_){ }
  try{announceTurn=function(turn){let cfg=null;try{cfg=state&&state.voice}catch(_){ }speak(turn,cfg,650,true)}}catch(_){ }

  try{
    const originalRender=render;
    render=function(s){
      originalRender(s);
      const id=Number(s&&s.voice_test_id||0);
      if(lastVoiceTest===null){lastVoiceTest=id;return}
      if(id&&id!==lastVoiceTest){
        lastVoiceTest=id;
        // Fictitious surname tests always play the exact Reception-generated WAV,
        // even if announcing real patients' surnames is currently disabled.
        speak(Number(s.voice_test_turn||6),s.voice||null,0,false,s.voice_test_has_surnames?id:0);
      }
    };
  }catch(_){ }

  try{
    if('speechSynthesis' in window){
      if(typeof window.speechSynthesis.addEventListener==='function')window.speechSynthesis.addEventListener('voiceschanged',reportVoices);
      else window.speechSynthesis.onvoiceschanged=reportVoices;
    }
  }catch(_){ }
  setTimeout(reportVoices,250);setTimeout(reportVoices,1200);setTimeout(reportVoices,3000);setInterval(()=>{lastReport='';reportVoices()},10000);
})();
</script>
"""


CONTROL_VOICE_UI = r"""
<style id="tvVoiceControlStyle">
#voiceCard select{width:100%;background:#08151c;border:1px solid #365968;border-radius:11px;color:#fff;padding:11px;font-size:15px;font-weight:700}#voiceCard .voicegrid{display:grid;grid-template-columns:2fr 1fr 1fr;gap:12px;align-items:end}#voiceCard .voicestatus{margin-top:10px;padding:10px 12px;border-radius:10px;background:#0a1a22;border:1px solid #294b59;color:#a9bec8;font-size:12px}#voiceCard .voicestatus.ok{color:#79d7a4}@media(max-width:800px){#voiceCard .voicegrid{grid-template-columns:1fr}}
</style>
<script id="tvVoiceControlRuntime">
;(()=>{
 if(window.__tvVoiceControlRuntime)return;window.__tvVoiceControlRuntime=true;
 function el(id){return document.getElementById(id)}
 function request(url,opts){return fetch(url,Object.assign({cache:'no-store'},opts||{})).then(r=>r.json())}
 function pct(v){return Math.round(Number(v||0)*100)+'%'}
 function card(){
   const host=el('test')||document.querySelector('.wrap')||document.body;if(el('voiceCard'))return;
   const c=document.createElement('div');c.className='card';c.id='voiceCard';
   c.innerHTML='<h2 style="margin-top:0">🗣️ Voz de llamado en el televisor</h2><p class="muted">La APK utiliza la voz de Windows (Recepción) para los llamados con apellidos. Ajusta velocidad, tono y voz.</p><div class="voicegrid"><label>Voz del navegador (Chrome)<select id="voiceSelect"><option value="">Automática · mejor voz en español disponible</option></select></label><label>Velocidad <span id="voiceRateLabel">90%</span><input id="voiceRate" type="range" min="60" max="130" step="5" value="90"></label><label>Tono <span id="voicePitchLabel">100%</span><input id="voicePitch" type="range" min="70" max="130" step="5" value="100"></label></div><div class="buttons"><button class="primary" id="voiceSave">💾 Guardar voz</button><button class="green" id="voiceTest">🔊 Probar voz en TV</button><button id="voiceRefresh">↻ Actualizar voces</button></div><div class="voicestatus" id="voiceStatus">Esperando información del televisor…</div><div class="help">Para estas pruebas de voz específicas usa el modo publicidad. Para comprobar la ventana y el audio sobre Zapping usa Llamar turno en Ajustes y pruebas. En la TV se conserva el número visible: los apellidos solo se oyen. Esta prueba no cambia los turnos ni la configuración de privacidad de pacientes reales.</div>';
   const details=document.createElement('details');details.className='card advanced';const summary=document.createElement('summary');summary.textContent='Configuración de voz y apellidos';details.appendChild(summary);details.appendChild(c);c.style.cssText='border:0!important;box-shadow:none!important;padding:4px!important;margin:0';host.appendChild(details);
   const fallbackLabel=document.createElement('label');
   fallbackLabel.innerHTML='<b>Voz de Recepción (Windows)</b><select id="windowsVoiceSelect"><option value="">Automática · voz disponible en Recepción</option></select>';
   el('voiceSelect').parentElement.style.display='none';
   const grid=c.querySelector('.voicegrid');
   if(grid)grid.insertBefore(fallbackLabel,grid.firstChild);
   const privacy=document.createElement('label');
   privacy.style.cssText='display:block;margin-top:12px;padding:12px;border:1px solid #b9cfe0;border-radius:10px';
   privacy.innerHTML='<input type="checkbox" id="voiceAnnounceSurnames"> <b>Anunciar únicamente dos apellidos por voz</b><div class="help">En la pantalla seguirá apareciendo solo el número. Se pronuncian las primeras dos palabras de «Apellidos y nombres» únicamente al llamar a un paciente real. Esta opción divulga apellidos de forma audible en la sala: utilízala solo conforme a las políticas y autorizaciones de privacidad del consultorio. Si no hay coincidencia segura, se anunciará solo el número.</div>';
   const buttons=c.querySelector('.buttons');
   if(buttons)c.insertBefore(privacy,buttons);
   const examples=document.createElement('div');
   examples.style.cssText='margin-top:12px;padding:12px;border:1px solid #b9cfe0;border-radius:10px';
   examples.innerHTML='<label><b>Prueba de apellidos ficticios (sin paciente)</b><select id="voiceSampleSelect"><option value="perez_garcia">Pérez García</option><option value="zambrano_velez">Zambrano Vélez</option><option value="lopez_mendoza">López Mendoza</option><option value="rodriguez_andrade">Rodríguez Andrade</option></select></label><div class="help">La TV dirá: “Turno número seis, [apellidos elegidos], por favor pasar a consulta”. Esta prueba usa la voz de Windows y no anuncia pacientes reales.</div><button type="button" class="green" id="voiceSampleTest" style="margin-top:10px">🗣️ Probar apellidos en TV</button>';
   if(buttons)c.insertBefore(examples,buttons);
   el('voiceRate').oninput=()=>el('voiceRateLabel').textContent=el('voiceRate').value+'%';
   el('voicePitch').oninput=()=>el('voicePitchLabel').textContent=el('voicePitch').value+'%';
   el('voiceRefresh').onclick=load;
   el('voiceSave').onclick=()=>save(false);
   el('voiceTest').onclick=()=>save('number');
   el('voiceSampleTest').onclick=()=>save('sample');
 }


 function nativeLab(){
   const c=document.createElement('div');c.className='card';c.id='tvNativeLab';
   c.innerHTML='<h2>Google TV · Laboratorio de voz y controles</h2><p>Pruebas aisladas, solo fuera del horario de atención. Cierra otras pestañas de Fully y abre en la TV la ruta /TV-NATIVA del mismo servidor. Habilita temporalmente la interfaz PLUS y limita la navegación a este servidor local. Al terminar, desactiva PLUS y vuelve a /TV.</p><p id="tvNativeState" role="status">Sin sesión de prueba.</p><div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr))"><label>Idioma / voz<select id="tvNativeVoice"><option value="es_EC">Español Ecuador</option><option value="es_US">Español EE. UU.</option><option value="es_MX">Español México</option><option value="es_ES">Español España</option></select></label><label>Volumen multimedia (10–80 %)<input type="number" min="10" max="80" value="50" id="tvNativeVolume"></label><label>Brillo de ventana (25–100 %)<input type="number" min="25" max="100" value="75" id="tvNativeBrightness"></label></div><div class="buttons"><button id="tvNativeRefresh">Consultar voces / estado</button><button id="tvNativeSpeak" class="green">Probar voz nativa</button><button id="tvNativeSetVolume">Aplicar volumen</button><button id="tvNativeSetBrightness">Probar brillo</button><button id="tvNativeRestore">Restaurar controles</button></div><p class="help">Solo se pronuncia una frase ficticia. La voz de los turnos reales no se cambia. Los controles requieren licencia/permisos y confirmación física; el brillo de ventana puede no afectar al panel de la TV.</p>';
   (el('test')||document.querySelector('.wrap')||document.body).appendChild(c);
   let busy=false;
   function status(){return request('/api/tv/native/status').then(d=>{
     el('tvNativeState').textContent=d.active?('Sesión de prueba activa · '+(d.message||'Conectada')+' · '+(d.voice_count||0)+' voces detectadas'):'Sin sesión activa. Abre /TV-NATIVA en la TV.';
     const sel=el('tvNativeVoice'),prior=sel.value;
     [...sel.options].filter(o=>o.dataset.native==='1').forEach(o=>o.remove());
     (d.voices||[]).forEach(v=>{const o=document.createElement('option');o.value=v;o.textContent=v;o.dataset.native='1';sel.appendChild(o)});
     if([...sel.options].some(o=>o.value===prior))sel.value=prior;
   })}
   function send(action,value){
     if(busy)return;busy=true;
     request('/api/tv/native/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,value})}).then(d=>{
       el('tvNativeState').textContent=d.ok?'Orden enviada; confirma el resultado en la TV.':(d.error||'No disponible');
       if(d.ok)setTimeout(()=>status().catch(()=>{}),1800);
     }).catch(()=>{el('tvNativeState').textContent='No se pudo enviar la orden local.'}).finally(()=>{busy=false});
   }
   el('tvNativeRefresh').onclick=()=>status().catch(()=>{});
   el('tvNativeSpeak').onclick=()=>send('speak',el('tvNativeVoice').value);
   el('tvNativeSetVolume').onclick=()=>send('volume',Number(el('tvNativeVolume').value));
   el('tvNativeSetBrightness').onclick=()=>send('brightness',Number(el('tvNativeBrightness').value));
   el('tvNativeRestore').onclick=()=>send('restore',0);
   status().catch(()=>{});
 }
 function diagnostics(){
   if(el('tvCompatibilityCard'))return;
   const c=document.createElement('div');c.className='card';c.id='tvCompatibilityCard';
   c.innerHTML='<h2 style="margin-top:0">Diagnóstico · Google TV</h2><p class="muted">Capacidades informadas por el televisor en la red local. No cambia la voz, los turnos ni la configuración. Las API detectadas no equivalen a permisos o licencia confirmados.</p><div id="tvCompatStatus" role="status" class="voicestatus">Esperando informe…</div><div id="tvCompatGrid" class="grid" style="margin-top:12px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr))"></div><div class="buttons"><button type="button" id="tvCompatRefresh">Actualizar diagnóstico</button></div><p class="help">Para obtener versiones exactas y probar la interfaz nativa puede ser necesario habilitar JavaScript Interface (PLUS) en Fully Kiosk. Los códecs son declarados por el navegador, no una prueba de reproducción ni de aceleración. La resolución informada corresponde a CSS, no necesariamente al panel físico.</p>';
   (el('test')||document.querySelector('.wrap')||document.body).appendChild(c);
   el('tvCompatRefresh').onclick=loadDiagnostics;
   loadDiagnostics();
 }
 function loadDiagnostics(){
   request('/api/tv/capabilities').then(d=>{
     const status=el('tvCompatStatus'),grid=el('tvCompatGrid');grid.textContent='';
     if(!d||!d.capabilities){status.textContent='Sin informe de la TV. Abre o recarga Fully Kiosk y vuelve a actualizar.';return}
     const x=d.capabilities;
     status.textContent=(d.fresh?'Informe reciente':'Informe antiguo; puede estar desconectada')+' · hace '+d.age_seconds+' s · '+(d.remote_ip||'red local');
     const yes=v=>v===true?'Detectada':'No detectada';
     const codec=v=>v==='probably'?'Probable':v==='maybe'?'Posible':'No declarado';
     const rows=[['Android',x.android||'No identificado'],['WebView / Chromium',x.webview||'No identificado'],['Fully Kiosk',x.fully_version||'No identificado'],['Interfaz nativa',yes(x.native_bridge)],['TTS de Fully',yes(x.native_tts)],['TTS del navegador',yes(x.browser_tts)],['Voces del navegador',String(d.voice_count||0)+' · español: '+String(d.spanish_voice_count||0)],['API de volumen',yes(x.native_volume)],['API de brillo',yes(x.native_brightness)],['Pantalla CSS',x.width&&x.height?x.width+' × '+x.height:'No identificada'],['Área visible CSS',x.viewport_width&&x.viewport_height?x.viewport_width+' × '+x.viewport_height:'No identificada'],['Densidad de píxeles',String(x.pixel_ratio||'—')],['H.264',codec(x.h264)],['VP9',codec(x.vp9)],['AV1',codec(x.av1)]];
     rows.forEach(pair=>{const box=document.createElement('div');box.className='stat';const label=document.createElement('span'),value=document.createElement('b');label.textContent=pair[0];value.textContent=pair[1];value.style.fontSize='15px';value.style.overflowWrap='anywhere';box.appendChild(label);box.appendChild(value);grid.appendChild(box)});
   }).catch(()=>{el('tvCompatStatus').textContent='No se pudo leer el diagnóstico local.'});
 }
 function render(d){
   card();const sel=el('voiceSelect'),current=String((d.config||{}).voice_uri||'');
   const all=Array.isArray(d.voices)?d.voices:[],spanish=all.filter(v=>String(v.lang||'').toLowerCase().startsWith('es')),list=spanish.length?spanish:all;
   sel.innerHTML='<option value="">Automática · mejor voz en español disponible</option>'+list.map(v=>'<option value="'+esc(v.voiceURI||v.name||'')+'">'+esc((v.name||'Voz')+' · '+(v.lang||'sin idioma')+(v.default?' · predeterminada':'')+(v.localService?' · local':''))+'</option>').join('');
   if(current&&Array.from(sel.options).some(o=>o.value===current))sel.value=current;else sel.value='';
   const windowsSelect=el('windowsVoiceSelect'),windowsItems=Array.isArray(d.windows_voices)?d.windows_voices:[],selected=String((d.config||{}).windows_voice_name||'');
   windowsSelect.innerHTML='<option value="">Automática · voz disponible en Recepción</option>'+windowsItems.map(v=>'<option value="'+esc(v.name||'')+'">'+esc((v.name||'Voz de Windows')+' · '+(v.lang||'sin idioma'))+'</option>').join('');
   if(selected&&Array.from(windowsSelect.options).some(o=>o.value===selected))windowsSelect.value=selected;else windowsSelect.value='';
   el('voiceAnnounceSurnames').checked=!!((d.config||{}).announce_surnames);
   el('voiceRate').value=Math.round(Number((d.config||{}).rate||.9)*100);el('voiceRateLabel').textContent=el('voiceRate').value+'%';
   el('voicePitch').value=Math.round(Number((d.config||{}).pitch||1)*100);el('voicePitchLabel').textContent=el('voicePitch').value+'%';
   const st=el('voiceStatus');
   if(!d.tv_voice_supported){st.className='voicestatus'+(windowsItems.length?' ok':'');st.textContent=windowsItems.length?'Dr. Revelo TV utiliza la voz de Recepción · '+windowsItems.length+' voz(es) detectada(s). Velocidad y tono ajustables.':'No se enumeraron voces de Windows. El sonido actual conserva la voz automática; si instalas otras voces en Windows, reinicia Recepción.'}
   else{st.className='voicestatus ok';st.textContent='TV detectada · '+all.length+' voz(es), '+spanish.length+' en español.'}
 }
 function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
 function load(){request('/api/voice-settings?t='+Date.now()).then(render).catch(()=>{card();el('voiceStatus').textContent='No se pudo leer la configuración de voz.'})}
 function save(test){
   const testing=!!test;
   const sample=test==='sample'?el('voiceSampleSelect').value:'';
   const selectedLabel=test==='sample'?el('voiceSampleSelect').options[el('voiceSampleSelect').selectedIndex].text:'';
   const payload={voice_uri:el('voiceSelect').value,windows_voice_name:el('windowsVoiceSelect').value,announce_surnames:el('voiceAnnounceSurnames').checked,rate:Number(el('voiceRate').value)/100,pitch:Number(el('voicePitch').value)/100};
   request('/api/voice/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}).then(d=>{render(d);if(testing)return request('/api/voice/test',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({turn:6,sample:sample})})}).then(x=>{if(testing&&x&&x.ok){el('voiceStatus').className='voicestatus ok';el('voiceStatus').textContent=sample?'Prueba de apellidos ficticios enviada: “Turno número seis, '+selectedLabel+', por favor pasar a consulta.”':'Prueba enviada a la TV: “Turno número seis, por favor pasar a consulta.”'}}).catch(e=>alert(String(e)));
 }
 card();load();
})();
</script>
"""


def inject_display(html: bytes) -> bytes:
    return _inject_before_body(html, DISPLAY_VOICE_SCRIPT)


def inject_control(html: bytes) -> bytes:
    return _inject_before_body(html, CONTROL_VOICE_UI)
