/* v4.8.68 · Reception-only patient clinical document delivery.
   No automatic sends, no exposure of medical content in search results. */
(()=>{
  'use strict';
  const $=(s,r=document)=>r.querySelector(s);
  const escText=v=>String(v==null?'':v);
  const safeId=v=>String(v||'').replace(/[^a-zA-Z0-9_-]/g,'');
  const state={pid:0,name:'',phone:'',documents:[],videos:[],images:[],ready_document:false,ready_video:false,ready_r2:false,sending:false,saving_video:false,benchmarking:false};
  async function api(path,options={}){
    const response=await fetch(path,{cache:'no-store',...options});
    const data=await response.json().catch(()=>({}));
    if(!response.ok||data.ok===false)throw Error(data.error||data.detail||'No se pudo completar la operación');
    return data;
  }
  function notice(value,type='info'){
    if(typeof window.showAppToast==='function')window.showAppToast(value,type);
    else window.alert(value);
  }
  let closeClinicalPreview=null;
  function patientDownloadFileName(kind,extension){
    const labels={receta:'RECETA',certificado:'CERTIFICADO',reposo:'REPOSO',informe:'INFORME_MEDICO',video:'VIDEOCISTOSCOPIA'};
    const name=String(state.name||'PACIENTE').normalize('NFD').replace(/[\u0300-\u036f]/g,'')
      .toUpperCase().replace(/[^A-Z0-9]+/g,'_').replace(/^_+|_+$/g,'').slice(0,64)||'PACIENTE';
    const date=new Date().toLocaleDateString('sv-SE',{timeZone:'America/Guayaquil'});
    return (labels[kind]||'DOCUMENTO')+'_'+name+'_'+date+'.'+extension;
  }
  function showSignedPdf(blob,label,unsigned=false,kind='informe'){
    // PDF stays in browser memory; never upload or alter the signed original.
    if(closeClinicalPreview)closeClinicalPreview();
    const blobUrl=URL.createObjectURL(blob);
    const shade=document.createElement('div');
    shade.style.cssText='position:fixed;inset:0;z-index:2147483000;background:rgba(12,23,38,.77);display:flex;align-items:center;justify-content:center;padding:12px;box-sizing:border-box';
    shade.setAttribute('role','dialog');
    shade.setAttribute('aria-modal','true');
    shade.setAttribute('aria-label',unsigned?'Vista previa sin firma electrónica':'Vista previa de PDF firmado');
    const panel=document.createElement('div');
    panel.style.cssText='width:min(1100px,98vw);height:min(900px,94vh);background:#fff;border-radius:12px;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 14px 65px #0008';
    const bar=document.createElement('div');
    bar.style.cssText='padding:12px 16px;display:flex;align-items:center;gap:12px;flex-wrap:wrap;border-bottom:1px solid #d8e0ea';
    const caption=cell('strong',(unsigned?'SIN FIRMA ELECTRÓNICA · Solo consulta · ':'PDF firmado · ')+label);
    caption.style.cssText='flex:1;font-size:15px;color:#18273d';
    const external=document.createElement('button');
    external.type='button';
    external.textContent=unsigned?'Abrir vista sin firma (opcional)':'Abrir en visor externo (opcional)';
    external.onclick=()=>window.open(blobUrl,'_blank','noopener,noreferrer');
    const close=document.createElement('button');
    close.type='button';
    close.textContent='Cerrar PDF';
    close.style.cssText='font-weight:700';
    const frame=document.createElement('iframe');
    frame.title=unsigned?'Documento guardado sin firma electrónica':'Documento PDF firmado';
    if(unsigned)frame.setAttribute('sandbox','');
    frame.src=blobUrl;
    frame.style.cssText='width:100%;flex:1;border:0;min-height:200px';
    const help=cell('p',unsigned?'VISTA PREVIA SIN FIRMA ELECTRÓNICA. No es un PDF firmado, no tiene QR de validación y no puede enviarse desde aquí.':'Si el visor integrado de esta PC no admite PDF, usa «Abrir en visor externo». La consulta no firma ni envía documentos.','');
    help.style.cssText='margin:5px 12px 9px;font-size:12px;color:#5d6777';
    let closed=false;
    function dismiss(){
      if(closed)return;
      closed=true;
      document.removeEventListener('keydown',onKey);
      frame.removeAttribute('src');
      shade.remove();
      URL.revokeObjectURL(blobUrl);
      if(closeClinicalPreview===dismiss)closeClinicalPreview=null;
    }
    function onKey(e){if(e.key==='Escape')dismiss();}
    close.onclick=dismiss;
    bar.append(caption);
    if(!unsigned){
      const download=document.createElement('a');
      download.href=blobUrl;download.download=patientDownloadFileName(kind,'pdf');
      download.textContent='Descargar PDF';download.className='rp-clinical-download-pdf';
      bar.append(download,external);
    }
    bar.append(close);
    panel.append(bar,frame,help);
    shade.append(panel);
    document.body.append(shade);
    document.addEventListener('keydown',onKey);
    closeClinicalPreview=dismiss;
    close.focus();
  }
  async function previewSignedPdf(kind,id,pid,button,row,label){
    if(state.pid!==pid||button.disabled)return;
    const original=button.textContent;
    button.disabled=true;
    button.textContent='Consultando documento…';
    try{
      const path='/api/clinical-delivery/patients/'+pid+'/signed/'+kind+'/'+id;
      let response=await fetch(path,{cache:'no-store',credentials:'same-origin',headers:{Accept:'application/pdf'}});
      let unsigned=false;
      if(!response.ok){
        const data=await response.json().catch(()=>({}));
        const message=data.detail||data.error||'No fue posible recuperar el documento firmado.';
        if(response.status===404 && /todavía no tiene PDF firmado/i.test(message)){
          // Only a proven unsigned document may use the isolated HTML preview.
          response=await fetch('/api/clinical-delivery/patients/'+pid+'/unsigned/'+kind+'/'+id,{cache:'no-store',credentials:'same-origin',headers:{Accept:'text/html'}});
          unsigned=true;
          if(!response.ok){const problem=await response.json().catch(()=>({}));throw Error(problem.detail||problem.error||'Historia no pudo generar la vista sin firma.');}
        }else throw Error(message);
      }
      const media=(response.headers.get('Content-Type')||'').split(';')[0].trim().toLowerCase();
      if(media!==(unsigned?'text/html':'application/pdf'))throw Error('Historia no devolvió una vista válida.');
      if(unsigned && response.headers.get('X-Clinical-Preview-Unsigned')!=='1')throw Error('La vista no está identificada como sin firma.');
      const blob=await response.blob();
      if(blob.size<5||blob.size>(unsigned?2:20)*1024*1024)throw Error('La vista no supera la verificación de tamaño.');
      if(state.pid!==pid)return;
      showSignedPdf(blob,label,unsigned,kind);
      const note=row.querySelector('.rp-clinical-signature-state');
      if(note)note.textContent=unsigned?'Sin firma electrónica · Solo vista previa':'Firmado electrónicamente · PDF original';
      const send=row.querySelector('.rp-clinical-send-document');
      if(unsigned && send)send.disabled=true;
    }catch(e){
      const message=e.message||'No se pudo abrir el PDF firmado.';
      const previous=row.querySelector('.rp-clinical-pdf-error');
      if(previous)previous.remove();
      const error=cell('p',message,'rp-clinical-pdf-error');
      error.style.cssText='color:#ad3e2c;font-size:13px;font-weight:650;margin:8px 12px';
      row.append(error);
      notice(message,'error');
    }finally{
      button.disabled=false;
      button.textContent=original;
    }
  }
  function container(){return $('#rpClinicalDocs');}
  function cell(tag,text,cls=''){
    const node=document.createElement(tag);if(cls)node.className=cls;
    node.textContent=escText(text);return node;
  }
  function addButton(parent,text,fn,disabled=false){
    const b=document.createElement('button');b.type='button';b.textContent=text;
    b.disabled=disabled;b.addEventListener('click',fn);parent.appendChild(b);return b;
  }
  function addSelfTest(host,data){
    const block=document.createElement('div');block.className='rp-clinical-test';
    block.append(cell('strong','📱 Prueba de WhatsApp en mi celular'));
    block.append(cell('p','Esta prueba usa un PDF ficticio y solo podrá enviarse al número configurado como WHATSAPP_TEST_PHONE en la PC. No incluye datos de pacientes.','rp-clinical-help'));
    const preview=document.createElement('a');
    preview.href='https://fanserick-star.github.io/recepcion-dr-revelo-updates/prueba-envio-clinico.html';
    preview.target='_blank';preview.rel='noopener noreferrer';
    preview.textContent='Ver ejemplo en mi iPhone (no envía nada)';
    preview.className='rp-clinical-preview';
    block.append(preview);
    addButton(block,'Comprobar Cloudflare R2 sin pacientes',async()=>{
      try{
        const r=await api('/api/clinical-delivery/check-r2',{method:'POST'});
        notice(r.lifecycle_7_day_header_verified?
          'Cloudflare R2 correcto: subida, descarga y regla de 7 días detectadas.':
          'Subida y descarga R2 correctas, pero no se confirmó la regla de borrado desde la cabecera del objeto. Revisa Cloudflare.',r.lifecycle_7_day_header_verified?'success':'info');
      }catch(e){notice(e.message||'No se pudo comprobar R2','error');}
    },!data.ready_r2);
    block.append(cell('p','Motor de envío: Worker WhatsApp de Cloudflare (el mismo de las citas), con autorización clínica independiente. No requiere token Meta local.','rp-clinical-help'));
    const input=document.createElement('input');
    input.type='tel';input.inputMode='tel';input.autocomplete='off';
    input.placeholder='Tu número de prueba: 09XXXXXXXX';
    input.maxLength=20;input.setAttribute('aria-label','Celular propio autorizado para prueba');
    block.append(input);
    const allowed=!!data.ready_test;
    addButton(block,'Enviar PRUEBA REAL a mi WhatsApp',async()=>{
      if(!window.confirm('Se enviará un mensaje real al número de prueba autorizado. El archivo contiene solo texto ficticio y puede generar un cargo de WhatsApp. ¿Continuar?'))return;
      const number=String(input.value||'').trim();
      if(!number){notice('Ingresa el número de tu celular de prueba','error');return;}
      try{
        const response=await api('/api/clinical-delivery/send-self-test',{
          method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({phone:number,confirmation:'ENVIAR PRUEBA'})
        });
        notice('Meta aceptó la prueba. Abre WhatsApp en tu iPhone y revisa el PDF. Vence el '+new Date(response.expires_at).toLocaleString('es-EC')+'.','success');
      }catch(e){notice(e.message||'No se pudo enviar la prueba','error');}
    },!allowed);
    block.append(cell('p','🎬 Video de prueba: MP4 sintético de 2 segundos (sin pacientes). Se envía con la plantilla de documento aprobada para comprobar la descarga y reproducción; no mide aún los videos de 500 MB.','rp-clinical-help'));
    const videoButton=addButton(block,'Enviar VIDEO DE PRUEBA a mi WhatsApp',async()=>{
      if(!window.confirm('Se enviará un video ficticio de 2 segundos al celular autorizado. No se utilizará ningún video de pacientes. ¿Continuar?'))return;
      const number=String(input.value||'').trim();
      if(!number){notice('Ingresa el número autorizado para pruebas','error');return;}
      videoButton.disabled=true;
      try{
        const result=await api('/api/clinical-delivery/send-self-test-video',{
          method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({phone:number,confirmation:'ENVIAR PRUEBA'})
        });
        notice('Meta aceptó el MP4 ficticio. Abre el enlace corto en WhatsApp y verifica el video de 2 segundos. Caduca el '+new Date(result.expires_at).toLocaleString('es-EC')+'.','success');
      }catch(err){notice(err.message||'No se pudo enviar el MP4 de prueba','error');}
      finally{videoButton.disabled=!allowed;}
    },!allowed);
    if(!allowed){
      const missing=(data.test_missing||[]);
      block.append(cell('p','Envío real aún bloqueado: '+(missing.length?missing.join('; '):'falta configurar Cloudflare R2 y WhatsApp')+'.','rp-clinical-warning'));
    }
    host.append(block);
  }
  function addPrivateVideoLanTools(section){
    const box=document.createElement('div');
    box.className='rp-clinical-lan-video-tools';
    const stateLine=cell('p','Comprobando el servicio privado de reproducción LAN…','rp-clinical-help');
    box.append(stateLine);
    const btn=addButton(box,'Habilitar acceso de Historia (Windows)',async()=>{
      btn.disabled=true;
      try{
        const answer=await api('/api/clinical-videos/lan-firewall',{method:'POST'});
        stateLine.textContent=answer.message||'Permiso de red solicitado a Windows.';
        notice(answer.message||'Confirma el permiso de Windows.','success');
      }catch(e){
        stateLine.textContent=e.message||'No se pudo pedir el permiso de Windows.';
        notice(stateLine.textContent,'error');
      }finally{btn.disabled=false;}
    });
    section.append(box);
    api('/api/clinical-videos/lan-status').then(data=>{
      if(!box.isConnected)return;
      const status=data.ready?'Servicio privado de videos activo en el puerto '+data.port+'.':
        'El servicio privado de videos no pudo iniciarse en esta PC.';
      if(data.firewall_rule===true){
        stateLine.textContent=status+' Permiso privado de Windows registrado.';
      }else if(data.firewall_rule===false){
        stateLine.textContent=status+' Falta permitir videos al doctor desde Windows. Pulsa «Habilitar acceso de Historia» y acepta la ventana de Windows.';
      }else{
        stateLine.textContent=status+' Comprueba que el puerto de videos esté permitido en la red privada.';
      }
      btn.disabled=!data.ready;
    }).catch(()=>{
      if(box.isConnected)stateLine.textContent='No se pudo comprobar el acceso privado de Historia. Reinicia Recepción.';
      btn.disabled=true;
    });
  }

  function clinicalSection(title,count,subtitle){
    const section=document.createElement('section');section.className='rp-clinical-section';
    const header=document.createElement('div');header.className='rp-clinical-section-head';
    const text=document.createElement('div');
    text.append(cell('h3',title),cell('p',subtitle,'rp-clinical-help'));
    header.append(text,cell('span',String(count),'rp-clinical-count'));
    section.append(header);return section;
  }
  function deliveryHistory(kind,id){
    return Array.isArray(state.delivery_history)?state.delivery_history.find(x=>x.kind===kind&&String(x.id)===String(id)):null;
  }
  function deliveryMark(kind,id){
    const item=deliveryHistory(kind,id),status=item?.status;
    const stamp=item?.sent_at?new Date(item.sent_at).toLocaleString('es-EC',{timeZone:'America/Guayaquil'}):'';
    const labels={sent:'✓ Enviado a WhatsApp',delivered:'✓✓ Entregado al teléfono',read:'✓✓ Leído',failed:'No entregado · Meta informó un fallo',unknown_legacy:'Registro anterior · destinatario sin verificar'};
    const label=(labels[status]|| (state.delivery_history===null?'Estado no disponible':'Sin constancia de envío'))+(stamp?' · '+stamp:'');
    const mark=cell('small',label,'rp-clinical-delivery-mark');
    mark.style.cssText='display:block;font-weight:700;margin-top:4px;color:'+(['sent','delivered','read'].includes(status)?'#167044':status==='failed'?'#b42318':'#65748a');
    if(status==='sent')mark.title='WhatsApp aceptó el mensaje. La entrega al teléfono no está confirmada.';
    return mark;
  }
  function repeatApproved(kind,id){
    const old=deliveryHistory(kind,id);
    if(!old&&state.delivery_history!==null)return true;
    return window.confirm(['sent','delivered','read'].includes(old?.status)?'Este archivo ya fue enviado. ¿Deseas iniciar otro envío manual?':
      'Verifica el estado en WhatsApp antes de repetir. ¿Continuar?');
  }

  // The native video surface is leased only while the exact player is visible.
  function prepareVlcStage(player,message='Preparando video…'){
    if(!player._vlcPlaceholder){
      const anchor=document.createElement('div');
      anchor.style.cssText='width:100%;min-height:180px;max-height:65vh;aspect-ratio:16/9;background:#102536;border-radius:8px;grid-area:1/1;flex:1 1 auto;align-self:stretch;box-sizing:border-box;display:grid;place-items:center;color:#dceaf5;font-size:15px;font-weight:600;text-align:center;padding:12px;';
      anchor.setAttribute('role','status');
      player.parentElement.insertBefore(anchor,player);
      player._vlcPlaceholder=anchor;
    }
    player._html5Enabled=false;
    player.pause();player.controls=false;
    // Historia's gallery has display:block!important in its stylesheet.
    player.style.setProperty('display','none','important');
    player._vlcPlaceholder.style.display='grid';
    player._vlcPlaceholder.textContent=message;
    return player._vlcPlaceholder;
  }
  function enableHtml5Stage(player){
    player._stopInline?.();
    player._html5Enabled=true;
    if(player._vlcPlaceholder)player._vlcPlaceholder.style.display='none';
    player.style.removeProperty('display');player.controls=true;
  }
  function removeVlcStage(player){
    player._stopInline?.();
    player._vlcPlaceholder?.remove();
    player._vlcPlaceholder=null;
  }

  function inlineVlc(player,ticket,stillActive,onStatus){
    if(!window.__clinicalVlcInline||!window.chrome?.webview||!ticket||!player.parentElement)return null;
    const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
    const bridge=window.chrome.webview;
    const host=player.parentElement;
    const owner=player.closest('dialog');
    const prior=player.style.cssText;
    const priorControls=player.controls;
    const persistent=player._vlcPlaceholder||null;
    const anchor=persistent||document.createElement('div');
    anchor.dataset.clinicalVlcSurface=id;
    if(!persistent)anchor.style.cssText='width:100%;height:100%;min-height:180px;max-height:65vh;aspect-ratio:16/9;background:#102536;border-radius:8px;grid-area:1/1;flex:1 1 auto;align-self:stretch;box-sizing:border-box;';
    let stopped=false,timer=0,misses=0;
    player._inlineActive=true;
    // A native surface must not compete with HTML5 overlays, decoder or controls.
    player.pause();player.controls=false;player.style.display='none';
    if(player.style.setProperty)player.style.setProperty('display','none','important');
    if(!persistent)host.insertBefore(anchor,player);
    const send=(action)=>{
      const r=anchor.getBoundingClientRect();
      bridge.postMessage({type:'clinical-vlc-inline',id,action,ticket:action==='open'?ticket:undefined,
        rect:{x:r.left,y:r.top,w:r.width,h:r.height,scale:window.devicePixelRatio||1}});
    };
    function stop(){
      if(stopped)return;stopped=true;clearTimeout(timer);
      bridge.removeEventListener('message',receive);window.removeEventListener('pagehide',stop);
      try{send('close');}catch(_ignored){}
      if(!persistent){anchor.remove();player.style.cssText=prior;player.controls=priorControls;}
      else anchor.textContent='Motor VLC detenido · selecciona una opción de reproducción';
      player._inlineActive=false;player._stopInline=null;
    }
    function receive(event){
      const x=event.data;
      if(x?.type!=='clinical-vlc-inline-status'||x.id!==id)return;
      if(x.status==='playing'&&persistent)anchor.textContent='';
      if(x.status==='error'||x.status==='closed')stop();
      onStatus(x.status);
    }
    function tick(){
      if(stopped)return;
      if(!anchor.isConnected||!player.isConnected||!stillActive()||document.hidden||(owner&&!owner.open)){stop();return;}
      // The video uses an ordinary, stable DOM anchor instead of a video element
      // with its own UA shadow DOM. Allow the owning stage during transient layout.
      const r=anchor.getBoundingClientRect();
      const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
      const visible=r.width>=80&&r.height>=90&&hit&&(hit===anchor||anchor.contains(hit)||hit===host);
      if(!visible){
        if(++misses>=4){stop();onStatus('closed');return;}
        timer=setTimeout(tick,250);return;
      }
      misses=0;send('layout');timer=setTimeout(tick,250);
    }
    bridge.addEventListener('message',receive);window.addEventListener('pagehide',stop,{once:true});
    try{if(persistent)anchor.textContent='Iniciando motor VLC…';send('open');timer=setTimeout(tick,250);return stop;}
    catch(_ignored){stop();return null;}
  }

  function openOriginalVideo(pid,id){
    if(Number(state.pid)!==pid||!/^[0-9a-f]{32}$/.test(id))return;
    if(closeClinicalPreview)closeClinicalPreview();
    const shade=document.createElement('div');
    shade.style.cssText='position:fixed;inset:0;z-index:2147483000;background:#0b1425cf;display:grid;place-items:center;padding:16px';
    shade.setAttribute('role','dialog');shade.setAttribute('aria-modal','true');
    shade.setAttribute('aria-label','Reproductor de videocistoscopia');
    const panel=document.createElement('section');
    panel.style.cssText='background:#fff;border-radius:14px;width:min(1000px,94vw);max-height:94vh;overflow:auto;padding:15px;display:grid;gap:10px;box-sizing:border-box';
    const top=document.createElement('div');top.style.cssText='display:flex;justify-content:space-between;gap:12px;align-items:center';
    const title=cell('strong','Videocistoscopia · '+state.name);
    const close=cell('button','Cerrar');close.type='button';
    const player=document.createElement('video');player.controls=false;player.preload='none';player.playsInline=true;
    player.style.cssText='width:100%;max-height:70vh;background:#111;border-radius:8px';
    const hint=cell('div','Verificando ficha una sola vez para reproducción local…');
    hint.style.cssText='color:#22334a;font-size:14px;line-height:1.45;overflow-wrap:anywhere';
    hint.setAttribute('role','status');
    const perf=cell('small','');perf.style.color='#46586e';
    const tools=cell('div');tools.style.cssText='display:flex;gap:8px;flex-wrap:wrap';
    const resultNote=cell('div','');resultNote.style.cssText='color:#22334a;font-size:14px;line-height:1.45';resultNote.setAttribute('role','status');
    const verify=cell('button','Comprobar archivo guardado');verify.type='button';verify.disabled=true;
    const external=cell('button','Abrir en reproductor de Windows');external.type='button';external.disabled=true;
    const retry=cell('button','Reproductor anterior (HTML5)');retry.type='button';retry.disabled=true;
    const compat=cell('button','Modo compatible');compat.type='button';compat.disabled=true;compat.hidden=true;
    compat.style.cssText='font-weight:700;color:#145da0';
    const vlc=cell('button','Reproducir con VLC');vlc.type='button';vlc.disabled=true;
    vlc.style.cssText='font-weight:700;background:#145da0;color:white';
    tools.append(vlc,verify,external,retry,compat);
    const base='/api/clinical-videos/patients/'+pid+'/play/'+id;
    let grant='',compatMode='',compatBusy=false,attemptedRemux=false,stopInline=null,inlineEpoch=0;
    async function tryInline(){
      if(!window.__clinicalVlcInline||closed||!grant)return false;
      const generation=++inlineEpoch;
      prepareVlcStage(player);
      try{
        const answer=await api(base+'/inline-vlc?token='+encodeURIComponent(grant),{method:'POST'});
        if(closed||generation!==inlineEpoch||Number(state.pid)!==pid)return true;
        if(!answer.available)return false;
        if(stopInline)stopInline();
        stopInline=inlineVlc(player,answer.ticket,()=>!closed&&Number(state.pid)===pid,status=>{
          if(status==='playing'){hint.textContent='Motor VLC integrado · original verificado';}
          else{stopInline=null;hint.textContent='Visor VLC cerrado o no disponible. Puedes reintentar VLC o usar el reproductor anterior.';}
        });
        return !!stopInline;
      }catch(e){return false;}
    }
    function closeInline(){inlineEpoch++;if(stopInline){stopInline();stopInline=null;}}
    async function compatible(){
      if(closed||!grant||compatBusy||Number(state.pid)!==pid)return;
      closeInline();
      const mode=attemptedRemux?'software':'remux';
      if(mode==='software'&&!window.confirm('Preparar una copia temporal H.264 para visualización compatible? Se recodifica solo la copia; el original clínico y el archivo que se envía al paciente no cambian.'))return;
      compatBusy=true;compat.disabled=true;verify.disabled=external.disabled=retry.disabled=true;
      player.pause();
      hint.style.color='#22334a';
      hint.textContent=mode==='remux'?'Preparando MP4 compatible sin recomprimir…':'Preparando copia temporal H.264 por software…';
      resultNote.style.color='#22334a';
      resultNote.textContent='Procesamiento local. El original permanece intacto.';
      try{
        await api(base+'/compatible?token='+encodeURIComponent(grant)+'&mode='+mode,{method:'POST'});
        if(closed||Number(state.pid)!==pid)return;
        compatMode=mode;attemptedRemux=true;
        enableHtml5Stage(player);
        player.src=base+'/compatible?token='+encodeURIComponent(grant)+'&mode='+mode;
        hint.textContent='Copia compatible lista · pulsa reproducir.';
        player.play().catch(()=>{});
      }catch(e){
        if(!closed){resultNote.style.color='#b42318';resultNote.textContent=String(e.message||'No se pudo preparar la copia');if(mode==='remux'&&!/FFmpeg|Espacio|preparación/.test(String(e.message)))attemptedRemux=true;}
      }finally{
        compatBusy=false;
        if(!closed){verify.disabled=external.disabled=retry.disabled=compat.disabled=false;compat.textContent=attemptedRemux?'Compatibilidad avanzada (H.264)':'Modo compatible';}
      }
    }
    compat.onclick=compatible;
    async function localAction(action){
      if(closed||Number(state.pid)!==pid||!grant||compatBusy)return;
      verify.disabled=external.disabled=retry.disabled=compat.disabled=true;
      resultNote.style.color='#22334a';
      resultNote.textContent='Comprobando la integridad del original en esta PC…';
      try{
        if(action==='windows'){closeInline();player.pause();}
        const data=await api(base+'/'+action+'?token='+encodeURIComponent(grant),{method:'POST'});
        if(closed||Number(state.pid)!==pid)return;
        resultNote.textContent=action==='windows'?'Windows recibió la solicitud para abrir el original.':'El archivo guardado coincide con la huella de importación ('+(Number(data.size_bytes)/1048576).toFixed(1)+' MiB). Si el visor falla, prueba el reproductor de Windows.';
      }catch(e){
        if(!closed){resultNote.style.color='#b42318';resultNote.textContent=String(e.message||'No se pudo comprobar el original');}
      }finally{
        if(!closed&&Number(state.pid)===pid)verify.disabled=external.disabled=retry.disabled=compat.disabled=false;
      }
    }
    verify.onclick=()=>localAction('verify');
    external.onclick=()=>localAction('windows');
    vlc.onclick=async()=>{
      if(closed||!grant||compatBusy||Number(state.pid)!==pid||vlc.disabled)return;
      closeInline();prepareVlcStage(player);player.removeAttribute('src');player.load();vlc.disabled=true;
      resultNote.style.color='#22334a';resultNote.textContent='Verificando original e iniciando el motor VLC…';
      try{
        if(await tryInline())return;
        if(closed)return;
        const result=await api(base+'/vlc?token='+encodeURIComponent(grant),{method:'POST'});
        if(!closed){resultNote.textContent=result.installing?'Preparando motor VLC automáticamente. Consulta la ventana de progreso.':'Motor VLC iniciado en una ventana clínica nativa. El original se mantiene intacto.';player._vlcPlaceholder.textContent=result.installing?'Descargando motor VLC…':'Reproducción en ventana nativa';}
      }catch(error){if(!closed){resultNote.style.color='#b42318';resultNote.textContent=String(error.message||'No se pudo iniciar VLC');player._vlcPlaceholder.textContent='VLC no disponible · elige una alternativa';}}
      finally{if(!closed)vlc.disabled=false;}
    };
    retry.onclick=()=>{closeInline();if(!closed&&grant&&Number(state.pid)===pid){enableHtml5Stage(player);hint.style.color='#22334a';hint.textContent='Reproducción alternativa HTML5…';compatMode='';player.src=base+'?token='+encodeURIComponent(grant);player.play().catch(()=>{});}};
    const revoke=token=>{if(token)fetch(base+'/authorize?token='+encodeURIComponent(token),{method:'DELETE',keepalive:true}).catch(()=>{});};
    player.addEventListener('waiting',()=>{if(!player._html5Enabled)return;hint.textContent='Cargando segmento local…';});
    player.addEventListener('playing',()=>{if(!player._html5Enabled)return;hint.style.color='#22334a';hint.textContent=compatMode==='software'?'Vista temporal H.264 recodificada · original clínico intacto.':compatMode==='remux'?'Reproducción compatible sin recomprimir · original intacto.':'Reproducción local del original · sin consultas repetidas a Neon.';});
    player.addEventListener('timeupdate',()=>{const q=player.getVideoPlaybackQuality?.();if(q&&q.totalVideoFrames>0)perf.textContent=player.videoWidth+' × '+player.videoHeight+' · fotogramas perdidos: '+q.droppedVideoFrames+' de '+q.totalVideoFrames;});
    player.addEventListener('error',()=>{
      if(closed||!player._html5Enabled)return;
      const errors={1:'Reproducción interrumpida',2:'Error de lectura local',3:'Error de decodificación del video',4:'Formato no admitido por el visor'};
      hint.style.color='#b42318';
      hint.textContent=(errors[player.error?.code]||'No se pudo reproducir este archivo')+'. Pulsa Reproducir con VLC o abre el original en Windows.';
      if([3,4].includes(player.error?.code)){compat.hidden=false;compat.textContent=attemptedRemux?'Compatibilidad avanzada (H.264)':'Modo compatible';}
      if(compatMode==='software'){hint.textContent='El visor no pudo decodificar la copia compatible. Abre el original en Windows.';compat.hidden=true;}
    });
    let closed=false;
    const onKey=e=>{if(e.key==='Escape')dismiss()};
    function dismiss(){if(closed)return;closed=true;closeInline();removeVlcStage(player);player.pause();player.removeAttribute('src');player.load();revoke(grant);grant='';shade.remove();document.removeEventListener('keydown',onKey);if(closeClinicalPreview===dismiss)closeClinicalPreview=null;}
    close.onclick=dismiss;shade.addEventListener('click',e=>{if(e.target===shade)dismiss()});
    top.append(title,close);panel.append(top,player,hint,perf,tools,resultNote);shade.append(panel);document.body.append(shade);prepareVlcStage(player);
    document.addEventListener('keydown',onKey);closeClinicalPreview=dismiss;close.focus();
    api(base+'/authorize',{method:'POST'}).then(result=>{
      if(closed||state.pid!==pid){revoke(result.token);return;}
      if(!result.token)throw Error('No se pudo autorizar la reproducción');
      grant=result.token;hint.textContent='Preparando video original con VLC…';
      verify.disabled=external.disabled=retry.disabled=compat.disabled=vlc.disabled=false;
      vlc.onclick();
    }).catch(error=>{if(!closed)hint.textContent=String(error.message||'No se pudo verificar la ficha');});
  }
  let clinicalTab='studies',studyConfirmation=null;
  const expandedStudies=new Set();
  let studyArchiveActionOpen=false,finishedStudyPanel=null;
  function confirmArchiveAction(title,message,acceptLabel,destructive=false){
    if(studyArchiveActionOpen)return Promise.resolve(false);
    studyArchiveActionOpen=true;
    const pid=state.pid,opener=document.activeElement;
    return new Promise(resolve=>{
      const dialog=cell('dialog','','rp-study-confirm-dialog rp-archive-action-dialog');
      dialog.setAttribute('aria-label',title);
      const head=cell('div','','rp-study-confirm-head'),intro=cell('div');
      intro.append(cell('small','ARCHIVO CLÍNICO · RECEPCIÓN'),cell('h2',title));
      head.append(cell('span',destructive?'!':'↻','rp-study-confirm-symbol'),intro);
      const patient=cell('div','','rp-study-confirm-patient');patient.append(cell('small','PACIENTE'),cell('strong',state.name||'Paciente'));
      const footer=cell('div','','rp-study-confirm-actions');
      let done=false;
      const finish=ok=>{if(done)return;done=true;studyArchiveActionOpen=false;if(dialog.open)dialog.close();dialog.remove();if(opener?.isConnected)opener.focus();resolve(Boolean(ok&&state.pid===pid));};
      const cancel=addButton(footer,'Cancelar',()=>finish(false));cancel.className='rp-study-confirm-cancel';
      const accept=addButton(footer,acceptLabel,()=>finish(true));accept.className='rp-study-confirm-accept'+(destructive?' rp-archive-danger':'');
      dialog.append(head,patient,cell('p',message,'rp-archive-action-message'),footer);
      dialog.addEventListener('cancel',e=>{e.preventDefault();finish(false);});
      dialog.addEventListener('close',()=>finish(false),{once:true});
      document.body.append(dialog);
      try{dialog.showModal();cancel.focus();}catch(e){finish(false);}
    });
  }
  function createStudyCornerProgress(){
    if(finishedStudyPanel){finishedStudyPanel.remove();finishedStudyPanel=null;}
    const panel=cell('section','','rp-clinical-corner-progress rp-study-corner-progress');
    panel.setAttribute('role','status');panel.setAttribute('aria-live','polite');
    const title=cell('strong','Entrega por WhatsApp · Recepción');
    const headline=cell('div','','rp-study-upload-head'),phase=cell('strong','Preparando…'),percent=cell('strong','—');
    headline.append(phase,percent);
    const bar=document.createElement('progress');bar.max=100;bar.setAttribute('aria-label','Progreso de subida de archivos a Cloudflare');
    const metrics=cell('div','Calculando tamaño total…','rp-study-upload-metrics');
    const detail=cell('small','No cierres Recepción durante el envío.');
    panel.append(title,headline,bar,metrics,detail);document.body.append(panel);
    const prevent=e=>{e.preventDefault();e.returnValue='';};
    window.addEventListener('beforeunload',prevent);
    return {phase,percent,bar,metrics,detail,finish(result,error){
      window.removeEventListener('beforeunload',prevent);
      const accepted=result?.accepted===true;
      panel.classList.add(accepted?'is-success':'is-warning');
      title.textContent=accepted?'✓ Mensaje aceptado por WhatsApp':error?'No se completó el envío':'Envío no confirmado';
      phase.textContent=accepted?'Entrega al teléfono aún por confirmar':'Revisa el estado antes de reenviar';
      if(accepted){bar.value=100;percent.textContent='100%';metrics.textContent='Archivos preparados y subida confirmada.';}
      else{bar.hidden=true;percent.textContent='';metrics.textContent=String(error||result?.diagnostic||'WhatsApp no confirmó el resultado.');}
      detail.textContent=accepted?'El paciente puede abrir el enlace directo recibido.':'No repitas el envío sin revisar WhatsApp. Puedes consultar el estudio para ver sus opciones.';
      const close=addButton(panel,'Cerrar',()=>{panel.remove();if(finishedStudyPanel===panel)finishedStudyPanel=null;});close.classList.add('rp-clinical-secondary-button');
      finishedStudyPanel=panel;
    }};
  }
  async function manageStudy(study,pid,action){
    if(state.pid!==pid||state.sending||state.saving_video||state.benchmarking)return false;
    const message=action==='delete'?'¿Eliminar la agrupación de este estudio? Los originales quedarán en la ficha, sin agrupar. Se invalidará su entrega vigente y se eliminarán las copias temporales asociadas.':'¿Cancelar el enlace anterior y sus copias temporales? Si el mensaje anterior llegó, ese enlace dejará de funcionar. Después podrás enviar nuevamente con autorización del paciente.';
    if(!await confirmArchiveAction(action==='delete'?'Eliminar estudio':'Cancelar enlace',message,action==='delete'?'Eliminar estudio':'Cancelar enlace',true)||state.pid!==pid||state.sending||state.saving_video||state.benchmarking)return false;
    state.sending=true;
    try{
      const result=await api('/api/clinical-delivery/patients/'+pid+'/study/'+safeId(study.id)+'/manage',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,confirmed:true})});
      if(state.pid!==pid)return false;
      notice(action==='delete'?'Estudio eliminado; originales conservados.':'Entrega anterior cancelada. Copias eliminadas: '+result.removed_objects,'success');
      return true;
    }catch(e){notice(String(e.message||'No se pudo completar la operación'),'error');return false;}
    finally{state.sending=false;}
  }
  async function prepareStudyDelivery(study,pid){
    if(state.pid!==pid||state.sending||state.saving_video||state.benchmarking)return;
    const opener=document.activeElement;
    const dialog=cell('dialog','','rp-study-confirm-dialog rp-study-delivery-dialog');
    dialog.setAttribute('aria-label','Entrega del estudio');
    const top=cell('div','','rp-study-confirm-head');
    const title=cell('div');title.append(cell('small','ENTREGA PRIVADA · WHATSAPP'),cell('h2','Enviar estudio completo'));top.append(cell('span','↗','rp-study-confirm-symbol'),title);
    const body=cell('div');body.append(cell('p','Verificando archivos vinculados…'));
    const footer=cell('div','','rp-study-confirm-actions');
    const close=addButton(footer,'Cerrar',()=>dialog.close());close.className='rp-study-confirm-cancel';
    dialog.append(top,body,footer);document.body.append(dialog);
    dialog.addEventListener('close',()=>{dialog.remove();if(opener?.isConnected)opener.focus();},{once:true});
    dialog.showModal();
    try{
      const data=await api('/api/clinical-delivery/patients/'+pid+'/study/'+safeId(study.id)+'/prepare');
      if(!dialog.open||state.pid!==pid){if(dialog.open)dialog.close();return;}
      const patient=cell('div','','rp-study-confirm-patient');patient.append(cell('small','PACIENTE'),cell('strong',data.name||state.name),cell('small',data.phone?'WhatsApp: +'+data.phone:'Número de WhatsApp no verificado'));
      const target=cell('div','','rp-study-confirm-destination');target.append(cell('small','ESTUDIO'),cell('strong',data.title+' · '+clinicalDate(data.performed_at)));
      const list=cell('div','','rp-study-delivery-files');
      const files=data.files||[];
      const pdfOnly=files.length>0&&files.every(f=>['informe','receta','certificado','reposo'].includes(f.kind));
      if(pdfOnly){
        title.querySelector('h2').textContent='Enviar documentos médicos';
        target.querySelector('small').textContent='DOCUMENTOS';
        target.querySelector('strong').textContent=clinicalDate(data.performed_at);
      }
      for(const f of files){const row=cell('div','','rp-study-delivery-file');row.append(cell('strong',f.label),cell('small',f.size==null?'PDF: firma y tamaño pendientes de verificar':clinicalSize(f.size)));list.append(row);}
      const estimate=cell('p',(data.known_bytes?'Archivos originales: '+clinicalSize(data.known_bytes)+'. ':'')+(data.pdf_sizes_pending?'Falta calcular el tamaño de los PDF. ':'')+'Se comprobará el espacio antes de subir cada archivo una sola vez.','rp-study-confirm-note');
      const status=cell('div',data.ready?'Entrega manual disponible. Se verificará la plantilla y el encabezado antes de subir los archivos.':data.previous_delivery?'Este estudio ya tiene un intento de entrega vigente.':'Comprueba la conexión a WhatsApp, R2 y los archivos del estudio.','rp-study-delivery-pending');
      body.replaceChildren(patient,target,cell('strong',pdfOnly?files.length+' PDF en un enlace privado':files.length+' archivos del estudio'),list,estimate,status);
      for(const problem of (data.problems||[]))body.append(cell('p',problem,'rp-clinical-warning'));
      const demo=cell('a','Ver portal de demostración (sin datos reales)','rp-clinical-preview');demo.href='https://dr-revelo-whatsapp-cloud.drrevelo.workers.dev/estudio/demo';demo.target='_blank';demo.rel='noopener noreferrer';if(!pdfOnly)body.append(demo);
      const showCode=result=>{
        const accepted=result.accepted===true||result.status==='accepted';
        const legacy=Boolean(result.access_code);
        const code=document.createElement('input');code.readOnly=true;code.value=result.access_code||'';code.setAttribute('aria-label','Código privado de acceso');
        const heading=cell('strong',accepted?'WhatsApp aceptó el mensaje · entrega aún por confirmar':'WhatsApp: envío NO confirmado',accepted?'':'rp-clinical-error');
        const info=cell('p',accepted?(legacy?'Esta entrega antigua requiere su código privado.':'El paciente abre sus resultados directamente desde WhatsApp, sin contraseña. No debe compartir el enlace.'):'No hay constancia de que haya recibido el enlace. Verifica WhatsApp antes de repetir el envío.');
        body.replaceChildren(heading,info);
        if(result.diagnostic)body.append(cell('p',String(result.diagnostic),'rp-clinical-warning'));
        body.append(cell('small',(legacy?'Código privado del portal':'Enlace privado de acceso directo')+' · Disponible hasta '+clinicalDate(result.expires_at)+'.'));
        if(legacy){body.append(code);addButton(body,'Copiar código privado',async()=>{try{await navigator.clipboard.writeText(code.value);notice('Código copiado','success');}catch{code.focus();code.select();}});}
        const retry=addButton(body,'Cancelar enlace y reenviar',async()=>{
          retry.disabled=true;close.disabled=true;
          try{
            if(await manageStudy(study,pid,'revoke')){
              dialog.close();if(state.pid===pid)await prepareStudyDelivery(study,pid);
            }
          }finally{retry.disabled=false;close.disabled=false;}
        });
      };
      if(data.previous_delivery){showCode(data.previous_delivery);return;}
      const checks=[];
      for(const text of ['Verifiqué la identidad y el número de WhatsApp del paciente.','El paciente autorizó el envío de todos los archivos y conoce la vigencia de 7 días. Sabe que cualquier persona con el enlace podría acceder y que no debe compartirlo.']){
        const line=cell('label','','rp-video-confirm-checkbox'),check=document.createElement('input');check.type='checkbox';check.disabled=!data.ready;line.append(check,cell('span',text));body.append(line);checks.push(check);
      }
      const send=addButton(footer,'Enviar por WhatsApp',async()=>{
        if(!data.ready||state.pid!==pid||state.sending||!checks.every(c=>c.checked))return;
        state.sending=true;send.disabled=true;close.disabled=true;
        status.textContent='Preparando estudio… No cierres Recepción.';
        const job=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
        const prefix='/api/clinical-delivery/patients/'+pid+'/study/'+safeId(study.id);
        const corner=createStudyCornerProgress();
        const {phase,percent,bar,metrics,detail}=corner;
        dialog.close();
        let polling=true,reading=false;
        const labels={preparando:'Preparando estudio',originales:'Verificando originales y PDF firmado',plantilla:'Verificando plantilla',cupo:'Comprobando espacio disponible',subiendo:'Subiendo a Cloudflare',confirmando:'Confirmando archivo en Cloudflare',validando:'Verificando estudio',whatsapp:'Enviando mensaje por WhatsApp',limpiando:'Limpiando copias temporales',aceptado:'WhatsApp aceptó el mensaje',incierto:'Envío no confirmado',error:'No se completó la entrega'};
        const poll=async()=>{
          if(!polling||reading)return;reading=true;
          try{
            const x=await api(prefix+'/progress/'+job);
            if(!polling)return;
            phase.textContent=labels[x.stage]||'Preparando estudio';
            const total=Number(x.total_bytes)||0,sent=Number(x.sent_bytes)||0,verified=Number(x.verified_bytes)||0;
            if(total>0){
              const pct=Math.min(100,Math.floor(sent*100/total));
              bar.value=pct;percent.textContent=pct+'%';
              metrics.textContent=clinicalSize(sent)+' / '+clinicalSize(total)+' · '+clinicalSize(verified)+' confirmados';
              if(x.stage==='subiendo'&&x.upload_mibps>0){
                metrics.textContent+=' · '+Number(x.upload_mibps).toFixed(2)+' MiB/s';
                if(Number.isFinite(x.eta_seconds))metrics.textContent+=' · aprox. '+Math.ceil(x.eta_seconds)+' s restantes';
              }
            }else{bar.removeAttribute('value');percent.textContent='—';metrics.textContent='Calculando tamaño total…';}
            detail.textContent=x.file_label&&x.file_count?'Archivo '+x.file_index+' de '+x.file_count+': '+x.file_label+' · No cierres Recepción.':'No cierres Recepción.';
            // Progress remains in the corner, independent of the patient view.
          }catch(_e){if(polling)detail.textContent='Consultando progreso local… No cierres Recepción.';}
          finally{reading=false;}
        };
        const timer=window.setInterval(poll,700);
        try{
          const result=await api('/api/clinical-delivery/patients/'+pid+'/study/'+safeId(study.id)+'/send',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirmed_phone:data.phone,identity_confirmed:true,consent_confirmed:true,selection_digest:data.selection_digest,progress_id:job})});
          polling=false;corner.finish(result,null);
        }catch(e){polling=false;corner.finish(null,String(e.message||'No se confirmó la entrega. Verifica WhatsApp antes de repetir.'));}
        finally{polling=false;window.clearInterval(timer);state.sending=false;}
      },true);send.className='rp-study-confirm-accept';
      for(const check of checks)check.onchange=()=>{send.disabled=!data.ready||!checks.every(c=>c.checked);};
    }catch(e){if(dialog.open)body.replaceChildren(cell('p',String(e.message||'No se pudo preparar el estudio'),'rp-clinical-error'));}
  }
  function confirmStudyArchive(snapshot){
    if(studyConfirmation||state.pid!==snapshot.pid)return Promise.resolve(false);
    return new Promise(resolve=>{
      const opener=document.activeElement;
      const dialog=cell('dialog','','rp-study-confirm-dialog');
      dialog.setAttribute('aria-labelledby','rpStudyConfirmTitle');
      dialog.setAttribute('aria-describedby','rpStudyConfirmDesc');
      const head=cell('div','','rp-study-confirm-head');
      const symbol=cell('span','＋','rp-study-confirm-symbol');symbol.setAttribute('aria-hidden','true');
      const documentsOnly=!snapshot.study_id&&!snapshot.video_ids.length&&!snapshot.image_ids.length;
      const title=cell('div');const heading=cell('h2',documentsOnly?'Agrupar documentos médicos':snapshot.study_id?'Agregar archivos al estudio':'Crear estudio clínico');heading.id='rpStudyConfirmTitle';
      title.append(cell('small','ARCHIVO CLÍNICO'),heading);head.append(symbol,title);
      const desc=cell('p','Revisa la ficha y los archivos seleccionados antes de guardar.');desc.id='rpStudyConfirmDesc';
      const patient=cell('div','','rp-study-confirm-patient');patient.append(cell('small','PACIENTE'),cell('strong',snapshot.name||'Paciente'));
      const study=cell('div','','rp-study-confirm-destination');study.append(cell('small',documentsOnly?'GRUPO':'ESTUDIO'),cell('strong',snapshot.studyLabel));
      if(!snapshot.study_id)study.append(cell('small',clinicalDate(snapshot.performed_at)));
      const stats=cell('div','','rp-study-confirm-stats');
      for(const [label,count] of [['Videos',snapshot.video_ids.length],['Imágenes',snapshot.image_ids.length],['Documentos',snapshot.documents.length]]){
        if(!count)continue;
        const box=cell('div');box.append(cell('strong',String(count)),cell('small',label));stats.append(box);
      }
      stats.style.gridTemplateColumns='repeat('+stats.childElementCount+',1fr)';
      if(documentsOnly){
        const detail=cell('div','','rp-pdf-review');
        for(const d of snapshot.documents){
          const doc=state.documents.find(x=>x.kind===d.kind&&String(x.id)===d.id);
          detail.append(cell('div',(doc?.label||d.kind)+' · '+(doc?.date||'PDF')));
        }
        study.append(detail);
      }
      const note=cell('p','Solo se agrupan archivos de esta ficha. No se envía WhatsApp ni se sube contenido a la nube.','rp-study-confirm-note');
      const actions=cell('div','','rp-study-confirm-actions');
      const cancel=addButton(actions,'Cancelar',()=>finish(false));
      const accept=addButton(actions,documentsOnly?'Guardar grupo':snapshot.study_id?'Agregar archivos':'Crear estudio',()=>finish(true));
      cancel.className='rp-study-confirm-cancel';accept.className='rp-study-confirm-accept';
      let settled=false;
      function finish(ok){
        if(settled)return;settled=true;studyConfirmation=null;
        if(dialog.open)dialog.close();dialog.remove();
        if(opener?.isConnected)opener.focus();
        resolve(Boolean(ok&&state.pid===snapshot.pid));
      }
      studyConfirmation=()=>finish(false);
      dialog.addEventListener('cancel',e=>{e.preventDefault();finish(false);});
      dialog.addEventListener('close',()=>finish(false));
      dialog.append(head,desc,patient,study,stats,note,actions);
      document.body.append(dialog);
      try{dialog.showModal();cancel.focus();}catch(e){finish(false);}
    });
  }
  function clinicalDate(value){
    const date=new Date(value);
    return Number.isFinite(date.getTime())?date.toLocaleString('es-EC',{timeZone:'America/Guayaquil',dateStyle:'short',timeStyle:'short'}):String(value||'Sin fecha');
  }
  function clinicalSize(n){return n>=1048576?(n/1048576).toFixed(1)+' MiB':Math.round(n/1024)+' KiB';}
  function galleryPreview(token,label){
    const thumb=cell('div',label,'rp-gallery-thumb');
    if(token){
      const image=document.createElement('img');image.alt='Vista previa local';image.loading='lazy';image.decoding='async';
      image.src='/api/clinical-videos/usb/preview/'+encodeURIComponent(token);
      image.onerror=()=>image.remove();
      thumb.prepend(image);
    }
    return thumb;
  }
  function openLocalMedia(url,kind,label,pid){
    if(state.pid!==pid)return;
    if(closeClinicalPreview)closeClinicalPreview();
    const shade=cell('div','','rp-gallery-viewer');shade.setAttribute('role','dialog');shade.setAttribute('aria-modal','true');shade.setAttribute('aria-label',label);
    const panel=cell('section','','rp-gallery-viewer-panel'),top=cell('div','','rp-gallery-viewer-top');
    top.append(cell('strong',label));
    const opener=document.activeElement;
    const close=addButton(top,'Cerrar ×',dismiss);
    const media=document.createElement(kind==='video'?'video':'img');
    media.className='rp-gallery-viewer-media';
    const hint=cell('small','Vista previa local · no se sube a internet.');
    if(kind==='video'){media.controls=true;media.playsInline=true;media.preload='metadata';}
    else media.alt=label;
    media.onerror=()=>{hint.textContent='No se pudo abrir el archivo. Comprueba el USB y el formato; actualiza la lista si fue retirado.';};
    let closed=false;
    function key(e){if(e.key==='Escape')dismiss();}
    function dismiss(){if(closed)return;closed=true;if(kind==='video')media.pause();media.removeAttribute('src');if(kind==='video')media.load();shade.remove();document.removeEventListener('keydown',key);if(closeClinicalPreview===dismiss)closeClinicalPreview=null;if(opener?.isConnected)opener.focus();}
    shade.onclick=e=>{if(e.target===shade)dismiss();};
    panel.append(top,media,hint);shade.append(panel);document.body.append(shade);
    closeClinicalPreview=dismiss;document.addEventListener('keydown',key);close.focus();media.src=url;
  }
  // Independent of the patient panel; file names never appear in the floating notice.
  function createImportProgress(count){
    const panel=cell('section');panel.setAttribute('role','status');panel.setAttribute('aria-live','polite');
    panel.style.cssText='position:fixed;right:20px;bottom:20px;z-index:2147482000;width:min(380px,calc(100vw - 40px));background:#fff;color:#24364d;border:1px solid #cbd5e1;border-radius:14px;padding:15px;box-shadow:0 12px 36px #18273d35;display:grid;gap:9px';
    const title=cell('strong','Importación local · Recepción'),line=cell('div','Preparando '+count+' archivos…'),bar=document.createElement('progress'),info=cell('small','No retires el USB ni cierres el programa.');
    bar.max=100;bar.style.width='100%';panel.append(title,line,bar,info);document.body.append(panel);
    const prevent=e=>{e.preventDefault();e.returnValue='';};
    window.addEventListener('beforeunload',prevent);
    return {update(index,done,total,stage){
      const copy=stage==='copying',pct=total>0?Math.min(100,Math.floor(done/total*100)):0;
      line.textContent='Archivo '+(index+1)+' de '+count+' · '+(stage==='verifying'?'Verificando y guardando…':stage==='converting'?'Preparando formato MP4…':copy?'Copiando · '+pct+'%':'Preparando…');
      if(copy&&total>0){bar.value=pct;info.textContent=clinicalSize(done)+' de '+clinicalSize(total)+' · no retires el USB.';}
      else{bar.removeAttribute('value');info.textContent='No retires el USB ni cierres el programa.';}
    },finish(saved,duplicates,failed){
      window.removeEventListener('beforeunload',prevent);bar.value=100;
      title.textContent=failed?'Importación finalizada con errores':'✓ Importación finalizada';
      line.textContent=saved+' guardados · '+duplicates+' repetidos · '+failed+' errores';
      info.textContent=failed?'Revisa los errores en la ficha original antes de retirar el USB.':'La copia local terminó. Puedes retirar el USB de forma segura.';
      const close=cell('button','Cerrar');close.type='button';close.onclick=()=>panel.remove();panel.append(close);
    }};
  }
  async function importWithProgress(pid,item,display,index){
    display.update(index,0,item.size,'preparing');
    const prefix='/api/clinical-videos/patients/'+pid;
    if(item.usb_token){
      const job=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
      let polling=false,finished=false;
      const timer=window.setInterval(async()=>{
        if(polling||finished)return;
        polling=true;
        try{const p=await api(prefix+'/import-progress/'+job);if(!finished)display.update(index,p.bytes,p.total,p.stage);}
        catch(_ignored){}finally{polling=false;}
      },350);
      try{return await api(prefix+'/import-usb/'+encodeURIComponent(item.usb_token)+'?job='+job,{method:'POST'});}
      finally{finished=true;window.clearInterval(timer);}
    }
    const image=/\.(jpg|jpeg|png|bmp)$/i.test(item.name);
    return await new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest();
      xhr.open('POST',prefix+(image?'/import-image?filename=':'/import?filename=')+encodeURIComponent(item.name));
      if(!image)xhr.setRequestHeader('Content-Type','video/mp4');
      xhr.upload.onprogress=e=>display.update(index,e.loaded,item.size,'copying');
      xhr.upload.onload=()=>display.update(index,item.size,item.size,'verifying');
      xhr.onload=()=>{let data={};try{data=JSON.parse(xhr.responseText);}catch(_ignored){}if(xhr.status>=200&&xhr.status<300&&data.ok)resolve(data);else reject(Error(data.detail||data.error||'No se confirmó el guardado'));};
      xhr.onerror=xhr.onabort=()=>reject(Error('Se interrumpió la copia local'));
      xhr.send(item);
    });
  }
  async function importUsbSelection(items,pid){
    if(!items.length||state.pid!==pid||state.sending||state.saving_video||state.benchmarking)return;
    const videos=items.filter(x=>x.kind==='video'),images=items.filter(x=>x.kind==='image');
    if(videos.length>20||images.length>100||items.reduce((n,x)=>n+x.size,0)>10*1024**3){notice('Reduce el lote: máximo 20 videos, 100 imágenes y 10 GiB.','error');return;}
    const selected=items.map(x=>({name:x.name,size:x.size,usb_token:x.token}));
    if(!await confirmVideoArchive(selected)||state.pid!==pid||state.sending||state.saving_video||state.benchmarking)return;
    const phone=state.phone,name=state.name;
    state.saving_video=true;
    const progress=createImportProgress(items.length);
    let saved=0,duplicates=0,failed=0;const errors=[];
    try{
      for(const [i,item] of items.entries()){
        try{
          const r=await importWithProgress(pid,{...item,usb_token:item.token},progress,i);
          if(r.duplicate)duplicates++;else saved++;
        }catch(e){failed++;errors.push(item.name+': '+String(e.message));}
      }
    }finally{state.saving_video=false;progress.finish(saved,duplicates,failed);}
    if(state.pid===pid){clinicalTab='studies';await load(pid,phone,name,true);if(errors.length&&container())container().append(cell('p',errors.join('\n'),'rp-clinical-batch-failures'));notice(saved+' guardados · '+duplicates+' ya existían · '+failed+' errores. Selecciona los archivos guardados para crear un estudio.',failed?'error':'success');}
  }
  function monitorUsb(status,details,list,refresh){
    let running=false,timer=null,signature=null;
    const pid=Number(state.pid);
    async function check(force=false){
      if(!status.isConnected){if(timer)clearInterval(timer);return;}
      if(running||document.hidden||!details.getClientRects().length||state.pid!==pid||state.sending||state.saving_video||state.benchmarking)return;
      running=true;refresh.disabled=true;
      try{
        const r=await api('/api/clinical-videos/usb');
        const drives=(r.drives||[]).join(', ');
        if(!drives){
          status.textContent='Conecta una memoria USB o utiliza el selector manual.';
          signature='';list.replaceChildren();return;
        }
        if(!force&&signature===drives)return;
        status.textContent='USB detectado: '+drives+' · buscando grabaciones…';
        const result=await api('/api/clinical-videos/usb/recordings');
        if(!status.isConnected||state.pid!==pid)return;
        signature=(result.drives||[]).join(', ');
        list.replaceChildren();
        const recordings=result.recordings||[];
        status.textContent='USB detectado: '+signature+' · '+recordings.length+' archivo(s)'+(result.truncated?' · búsqueda parcial, usa el selector manual si falta alguna.':'');
        details.open=true;
        if(recordings.length)list.append(cell('p','ClearClick: detén REC antes de retirar el USB. Verifica el paciente y la fecha; importar no consume Cloudflare.','rp-clinical-help'));
        if(!recordings.length)list.append(cell('p','No se encontraron videos ni imágenes. Actualiza la búsqueda o elige los archivos manualmente.','rp-clinical-help'));
        const technical=Number(result.technical_thumbnails||0);
        const main=recordings.filter(item=>!/_ths\.jpe?g$/i.test(item.name));
        status.textContent='USB detectado: '+signature+' · '+main.filter(x=>x.kind==='video').length+' videos · '+main.filter(x=>x.kind==='image').length+' imágenes'+(technical?' · '+technical+' miniaturas técnicas ocultas':'')+(result.truncated?' · búsqueda parcial':'');
        const toolbar=cell('div','','rp-gallery-toolbar'),grid=cell('div','','rp-usb-columns'),selected=new Map();
        const grids={};
        for(const [kind,label] of [['video','Videos detectados'],['image','Imágenes detectadas']]){const column=cell('section','','rp-usb-column');const n=main.filter(x=>x.kind===kind).length;column.append(cell('h3',label+' ('+n+')'));grids[kind]=cell('div','','rp-gallery-grid rp-usb-grid');column.append(grids[kind]);if(!n)column.append(cell('p','Sin archivos de este tipo.','rp-clinical-help'));grid.append(column);}
        const count=cell('strong','0 seleccionados');
        const choose=addButton(toolbar,'Seleccionar todos',()=>{const checks=grid.querySelectorAll('input[type=checkbox]:not(:disabled)');const all=Array.from(checks).every(c=>c.checked);checks.forEach(c=>{c.checked=!all;c.dispatchEvent(new Event('change'));});});
        const batch=addButton(toolbar,'Importar seleccionados',()=>importUsbSelection([...selected.values()],pid),true);
        toolbar.prepend(count);list.append(toolbar,grid);
        const update=()=>{count.textContent=selected.size+' seleccionados · '+clinicalSize([...selected.values()].reduce((n,x)=>n+x.size,0));batch.disabled=!selected.size||state.sending||state.saving_video||state.benchmarking;};
        for(const item of main){
          const row=cell('article','','rp-gallery-card');
          const thumb=galleryPreview(item.kind==='image'?item.token:item.preview_token,item.kind==='image'?'IMAGEN':'▶ VIDEO');
          const mark=document.createElement('input');mark.type='checkbox';mark.disabled=!item.supported||!item.token;mark.setAttribute('aria-label','Seleccionar '+item.name);
          mark.onchange=()=>{if(mark.checked)selected.set(item.token,item);else selected.delete(item.token);row.classList.toggle('is-selected',mark.checked);update();};
          thumb.append(mark);row.append(thumb);
          const info=cell('div','','rp-clinical-info');
          const label=cell('div','');
          label.append(cell('strong',item.kind==='image'?'Fotografía clínica':'Grabación de video'),cell('small',clinicalDate(item.modified)+' · '+clinicalSize(item.size)),cell('small',item.name,'rp-gallery-filename'));
          if(item.size>550*1048576)label.append(cell('small','Archivo local permitido · supera 550 MiB para WhatsApp','rp-clinical-warning'));
          info.append(label);row.append(info);
          const actions=cell('div','','rp-clinical-actions');
          if(item.supported&&item.token){
            if(item.kind==='image')addButton(actions,'Ver imagen',()=>openLocalMedia('/api/clinical-videos/usb/preview/'+encodeURIComponent(item.token),'image',item.name,pid));
            else addButton(actions,'Ver video',()=>openLocalMedia('/api/clinical-videos/usb/play/'+encodeURIComponent(item.token),'video',item.name,pid),!/\.mp4$/i.test(item.name));
            addButton(actions,item.needs_conversion?'Preparar MP4 e importar':'Importar',()=>{
              if(state.pid!==pid||!status.isConnected)return;
              if(item.kind==='image')saveImages([{name:item.name,size:item.size,usb_token:item.token}]);
              else saveVideo({files:[{name:item.name,size:item.size,usb_token:item.token}]});
            },state.sending||state.saving_video||state.benchmarking);
          }else{
            actions.append(cell('small','Formato o tamaño no admitido; para convertir instala FFmpeg en Herramientas técnicas','rp-clinical-warning'));
          }
          row.append(actions);grids[item.kind==='image'?'image':'video'].append(row);
        }
      }catch(e){signature=null;status.textContent='No se pudo detectar el USB. Actualiza o usa el selector manual.';list.replaceChildren();}
      finally{running=false;refresh.disabled=false;}
    }
    refresh.onclick=()=>check(true);
    timer=setInterval(()=>check(),4000);
    setTimeout(()=>check(),0);
  }
  async function changeMediaArchive(item,kind,action,pid){
    if(Number(state.pid)!==pid||state.saving_video||state.sending||state.benchmarking)return;
    const label=kind==='video'?'video':'imagen';
    const message=action==='trash'?'¿Eliminar '+label+' de los archivos activos? Se moverá a la papelera y podrás restaurarlo. No se elimina el original del USB ni se revocan enlaces ya enviados.':action==='purge'?'¿Eliminar definitivamente este '+label+' de Recepción? No podrás restaurarlo desde la papelera. Se libera su registro para volver a importarlo. No se borran documentos médicos, respaldos externos ni enlaces enviados.':'¿Restaurar '+label+' en los archivos del paciente?';
    if(!await confirmArchiveAction(action==='trash'?'Mover a papelera':action==='purge'?'Eliminar definitivamente':'Restaurar archivo',label+' · '+clinicalDate(item.recorded_at)+'\n\n'+message,action==='trash'?'Mover a papelera':action==='purge'?'Eliminar definitivamente':'Restaurar',action!=='restore')||Number(state.pid)!==pid||state.saving_video||state.sending||state.benchmarking)return;
    state.saving_video=true;
    try{
      const result=await api('/api/clinical-videos/patients/'+pid+'/media-archive',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind,id:String(item.id),action,...(action==='purge'?{confirmation:'ELIMINAR DEFINITIVAMENTE'}:{})})});
      if(Number(state.pid)===pid){state.saving_video=false;await load(pid,state.phone,state.name,true);notice(action==='trash'?'Archivo movido a la papelera.':action==='purge'?(result.cleanup_pending?'Registro eliminado; queda pendiente la limpieza física local. Puedes importar de nuevo.':'Archivo eliminado definitivamente de Recepción. Puedes volver a importarlo.'):'Archivo restaurado.',result.cleanup_pending?'error':'success');}
    }catch(e){notice(String(e.message||'No se pudo actualizar el archivo'),'error');}
    finally{state.saving_video=false;}
  }
  function draw(data={}){
    const host=container();if(!host)return;
    host.replaceChildren();
    const docs=Array.isArray(data.documents)?data.documents:[];
    const archived=Array.isArray(data.videos)?data.videos:state.videos;
    const images=Array.isArray(data.images)?data.images:state.images||[];
    host.classList.add('rp-clinical-gallery');
    const hero=document.createElement('header');hero.className='rp-clinical-hero';
    const heading=document.createElement('div');heading.className='rp-clinical-hero-title';
    heading.append(cell('span','ARCHIVO CLÍNICO · DOCUMENTOS Y VIDEOS','rp-clinical-eyebrow'),
      cell('h2',state.name||'Paciente'),cell('p','Archivos vinculados a esta ficha, organizados para consulta y entrega privada.','rp-clinical-help'));
    hero.append(heading);
    const metrics=document.createElement('div');metrics.className='rp-clinical-metrics';
    metrics.append(cell('strong',data.ok?docs.length+' documentos':'— documentos'),cell('strong',data.ok?archived.length+' videos':'— videos'),cell('strong',data.ok?images.length+' imágenes':'— imágenes'));
    hero.append(metrics);host.append(hero);
    if(!data.ok){
      host.append(cell('p',data.error||'No se pudo consultar la ficha clínica.','rp-clinical-error'));
      host.append(cell('p','El listado no se cargó; esto no significa que los documentos o videos se hayan borrado.','rp-clinical-help'));
      const controls=cell('div','','rp-clinical-actions');
      addButton(controls,'Reintentar consulta',()=>load(state.pid,state.phone,state.name,true));
      host.append(controls);
      return;
    }
    const status=cell('div',data.ready_document&&data.ready_video?
      '✓ Envíos clínicos habilitados · Confirma identidad y consentimiento antes de cada entrega.':
      'Envíos al paciente pendientes de activación local y verificación de plantillas Meta. La consulta y el archivo local siguen disponibles.',
      'rp-clinical-status '+(data.ready_document&&data.ready_video?'is-ready':'is-pending'));
    host.append(status);
    const tabs=cell('nav','','rp-gallery-tabs');tabs.setAttribute('aria-label','Archivos clínicos');host.append(tabs);
    const panels={usb:cell('section','','rp-gallery-panel'),studies:cell('section','','rp-gallery-panel'),deliveries:cell('section','','rp-gallery-panel')};
    const tabButtons={};
    function showTab(key){clinicalTab=key;for(const [id,panel] of Object.entries(panels)){panel.hidden=id!==key;tabButtons[id].classList.toggle('is-active',id===key);tabButtons[id].setAttribute('aria-pressed',String(id===key));}}
    for(const [key,label] of [['usb','USB detectado'],['studies','Estudios y documentos'],['deliveries','Entregas']])tabButtons[key]=addButton(tabs,label,()=>showTab(key));
    host.append(...Object.values(panels));
    const receiptRefresh=cell('div','','rp-clinical-actions');
    addButton(receiptRefresh,'Actualizar estados de WhatsApp',()=>load(state.pid,state.phone,state.name,true),state.sending||state.saving_video||state.benchmarking);
    panels.deliveries.append(receiptRefresh);
    const docSection=clinicalSection('Documentos sin agrupar',docs.filter(d=>!d.study).length,'Recetas, informes y certificados guardados por el doctor');
    if(!docs.length)docSection.append(cell('p','Todavía no hay documentos médicos en esta ficha.','rp-clinical-empty'));
    const docGrid=cell('div','','rp-gallery-grid rp-gallery-docs');docSection.append(docGrid);
    const docChecks=[],docCards=[];
    for(const doc of docs){
      const row=document.createElement('div');row.className='rp-clinical-row rp-gallery-card';
      const info=document.createElement('div');info.className='rp-clinical-info';
      const icon=cell('span','PDF','rp-clinical-file-type');
      const labelBox=document.createElement('div');
      labelBox.append(cell('strong',doc.label),
        cell('small',(doc.date||'Fecha no disponible')+' · Firma electrónica: se comprueba al abrir','rp-clinical-signature-state'));
      labelBox.append(deliveryMark(doc.kind,doc.id));
      if(!doc.study&&['receta','informe','certificado','reposo'].includes(doc.kind)){const check=document.createElement('input');check.type='checkbox';check.setAttribute('aria-label','Seleccionar '+doc.label+' para estudio');docChecks.push({check,id:String(doc.id),kind:doc.kind});info.append(check);}
      info.append(icon,labelBox);row.append(info);
      const actions=document.createElement('div');actions.className='rp-clinical-actions';
      const kind=safeId(doc.kind),id=safeId(doc.id),pid=Number(state.pid);
      const view=addButton(actions,'Ver PDF',()=>previewSignedPdf(kind,id,pid,view,row,doc.label));
      view.classList.add('rp-clinical-secondary-button');
      const send=addButton(actions,'Enviar al paciente',()=>sendDoc(doc),!state.ready_document||state.sending);
      send.classList.add('rp-clinical-send-document');
      row.append(actions);docCards.push({doc,row});
    }
    const studySection=clinicalSection('Estudios clínicos',new Set([...archived,...images,...docs].filter(x=>x.study).map(x=>x.study.id)).size,'Estudios y grupos de documentos guardados por fecha');
    const groups=new Map();
    async function addToStudy(study){
      const pid=Number(state.pid),phone=state.phone,name=state.name;
      if(state.sending||state.saving_video||state.benchmarking)return;
      const candidates=[
        ...archived.filter(x=>!x.study).map(x=>({id:x.id,kind:'video',label:'Video · '+clinicalDate(x.recorded_at)})),
        ...images.filter(x=>!x.study).map(x=>({id:x.id,kind:'image',label:'Fotografía · '+clinicalDate(x.recorded_at)})),
        ...docs.filter(x=>!x.study&&['receta','informe','certificado','reposo'].includes(x.kind)).map(x=>({id:String(x.id),kind:x.kind,label:x.label||x.kind}))
      ];
      const opener=document.activeElement;
      const dlg=cell('dialog','','rp-study-confirm-dialog rp-study-delivery-dialog');
      const body=cell('div','','rp-study-delivery-files'),footer=cell('div','','rp-study-confirm-actions');
      dlg.append(cell('h2','Agregar archivos al estudio'),cell('p',study.title+' · '+clinicalDate(study.performed_at)),cell('p','Selecciona archivos existentes de esta misma ficha. Los archivos nuevos de USB o PC deben importarse primero.'),body,footer);
      const selected=[];
      for(const item of candidates){const line=cell('label','','rp-video-confirm-checkbox'),check=document.createElement('input');check.type='checkbox';line.append(check,cell('span',item.label));body.append(line);selected.push({check,item});}
      if(!candidates.length)body.append(cell('p','No hay archivos sin agrupar. Importa nuevos videos o fotografías desde USB o PC.'));
      const close=addButton(footer,'Cerrar',()=>dlg.close());
      const save=addButton(footer,'Agregar seleccionados',async()=>{
        const chosen=selected.filter(x=>x.check.checked).map(x=>x.item);
        if(!chosen.length||state.pid!==pid||state.sending||state.saving_video||state.benchmarking)return;
        const snapshot={pid,name,study_id:study.id,studyLabel:study.title,performed_at:study.performed_at,video_ids:chosen.filter(x=>x.kind==='video').map(x=>x.id),image_ids:chosen.filter(x=>x.kind==='image').map(x=>x.id),documents:chosen.filter(x=>!['video','image'].includes(x.kind)).map(x=>({kind:x.kind,id:x.id}))};
        if(!await confirmStudyArchive(snapshot)||state.pid!==pid||state.sending||state.saving_video||state.benchmarking)return;
        state.saving_video=true;save.disabled=true;close.disabled=true;
        const prevent=e=>e.preventDefault();dlg.addEventListener('cancel',prevent);
        try{
          const {pid:_,name:__,studyLabel:___,...payload}=snapshot;
          await api('/api/clinical-videos/patients/'+pid+'/studies',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
          dlg.close();
          if(state.pid===pid){await load(pid,phone,name,true);notice('Archivos agregados. Si ya enviaste el estudio, usa reenviar para actualizar su contenido.','success');}
        }catch(e){notice(String(e.message||'No se pudieron agregar los archivos'),'error');}
        finally{state.saving_video=false;save.disabled=false;close.disabled=false;dlg.removeEventListener('cancel',prevent);}
      },!candidates.length);
      dlg.addEventListener('close',()=>{dlg.remove();if(opener?.isConnected)opener.focus();},{once:true});
      document.body.append(dlg);dlg.showModal();
    }
    const studyGallery=cell('div','','rp-study-gallery-overview');studySection.append(studyGallery);
    const groupGrid=(study)=>{
      if(groups.has(study.id))return groups.get(study.id);
      const block=cell('article','','rp-gallery-study rp-study-gallery-tile');
      const photos=images.filter(x=>x.study?.id===study.id),videos=archived.filter(x=>x.study?.id===study.id),documents=docs.filter(x=>x.study?.id===study.id);
      const pdfOnly=!videos.length&&!photos.length&&documents.length>0;
      if(pdfOnly){study={...study,title:'Documentos médicos'};block.classList.add('rp-pdf-group');}
      const members=[[videos.length,'video','videos'],[photos.length,'imagen','imágenes'],[documents.length,'PDF','PDF']].filter(([n])=>n).map(([n,s,p])=>n+' '+(n===1?s:p)).join(' · ');
      const cover=cell('button','','rp-study-gallery-cover');cover.type='button';cover.setAttribute('aria-label','Abrir '+study.title+' · '+clinicalDate(study.performed_at));
      if(photos.length){
        const img=document.createElement('img');img.alt='Vista del estudio';img.loading='lazy';img.decoding='async';img.src='/api/clinical-videos/patients/'+Number(state.pid)+'/image/'+safeId(photos[0].id);img.onerror=()=>img.remove();cover.append(img);
      }
      cover.append(cell('span',pdfOnly?'PDF   ·   '+documents.length+(documents.length===1?' documento':' documentos'):videos.length?'▶  Estudio con video':'▤  Estudio clínico','rp-study-gallery-cover-label'));
      const header=cell('div','','rp-gallery-study-head');
      const title=cell('div','','rp-study-gallery-title');title.append(cell('strong',study.title),cell('small',clinicalDate(study.performed_at)),cell('small',pdfOnly?[...new Set(documents.map(d=>({receta:'Receta',certificado:'Certificado',reposo:'Reposo',informe:'Informe'})[d.kind]||'PDF'))].join(' · '):members));
      const actions=cell('div','','rp-clinical-actions');
      header.append(title,actions);
      const grid=cell('div','','rp-gallery-grid rp-study-grid');
      const open=addButton(actions,'Ver archivos',()=>toggle(!expandedStudies.has(study.id)));
      function toggle(value){if(value)expandedStudies.add(study.id);else expandedStudies.delete(study.id);grid.hidden=!value;block.classList.toggle('is-expanded',value);open.textContent=value?'Ocultar archivos':'Ver archivos';open.setAttribute('aria-expanded',String(value));cover.setAttribute('aria-expanded',String(value));}
      cover.onclick=()=>toggle(!expandedStudies.has(study.id));
      const deliveryButton=addButton(actions,pdfOnly?'Enviar documentos / reenviar':'Enviar estudio al paciente / reenviar',()=>prepareStudyDelivery(study,Number(state.pid)));deliveryButton.classList.add('rp-study-delivery-button');
      addButton(actions,'Agregar archivos',()=>addToStudy(study));
      const trash=addButton(actions,pdfOnly?'Eliminar grupo':'Eliminar estudio',async()=>{const pid=Number(state.pid),phone=state.phone,name=state.name;if(await manageStudy(study,pid,'delete')&&state.pid===pid){expandedStudies.delete(study.id);await load(pid,phone,name,true);}});trash.classList.add('rp-study-gallery-delete');
      block.append(cover,header,grid);studyGallery.append(block);groups.set(study.id,grid);toggle(expandedStudies.has(study.id));return grid;
    };
    for(const s of [...new Map([...archived,...images,...docs].filter(x=>x.study).map(x=>[x.study.id,x.study])).values()].sort((a,b)=>String(b.performed_at).localeCompare(String(a.performed_at))))groupGrid(s);
    panels.studies.append(studySection);
    const videoSection=clinicalSection('Videos sin agrupar',archived.filter(x=>!x.study).length,'Videos MP4 originales para crear un estudio');
    if(!archived.length)videoSection.append(cell('p','Este paciente aún no tiene videocistoscopias archivadas.','rp-clinical-empty'));
    const studyPid=state.pid;
    const studyChecks=[];
    const imageChecks=[];
    const studyControls=cell('div','','rp-clinical-actions');
    const videoGrid=cell('div','','rp-gallery-grid');videoSection.append(videoGrid);
    archived.forEach((v,i)=>{
      const row=document.createElement('div');row.className='rp-clinical-row rp-gallery-card';
      row.append(galleryPreview(null,'▶ VIDEO ORIGINAL'));
      const info=document.createElement('div');info.className='rp-clinical-info';
      info.append(cell('span','MP4','rp-clinical-file-type is-video'));
      const detail=document.createElement('div');
      const stamp=String(v.recorded_at||'').slice(0,16).replace('T',' ');
      const mb=(Number(v.size_bytes||0)/1048576).toFixed(1);
      detail.append(cell('strong','Videocistoscopia '+(archived.length-i)),
        cell('small',(stamp||'Sin fecha')+' · '+mb+' MiB · '+(v.backup?'Con respaldo':'Respaldo pendiente')));
      if(v.study){detail.append(cell('small','Estudio: '+v.study.title+' · '+String(v.study.performed_at||'').slice(0,10)));}
      else{const check=document.createElement('input');check.type='checkbox';check.setAttribute('aria-label','Seleccionar video para estudio');studyChecks.push({check,id:v.id});info.append(check);}
      detail.append(deliveryMark('video',v.id));
      info.append(detail);row.append(info);
      const actions=document.createElement('div');actions.className='rp-clinical-actions';
      const play=addButton(actions,'▶ Reproducir',()=>openOriginalVideo(Number(state.pid),safeId(v.id)));
      play.classList.add('rp-clinical-secondary-button');
      const send=addButton(actions,'Enviar MP4 al paciente',()=>sendArchivedVideoPatient(v),
        !state.ready_video||state.sending||state.saving_video||state.benchmarking);
      send.classList.add('rp-clinical-send-video-patient');
      const trash=addButton(actions,'Eliminar video',()=>changeMediaArchive(v,'video','trash',studyPid),state.sending||state.saving_video||state.benchmarking);trash.style.color='#b42318';
      row.append(actions);(v.study?groupGrid(v.study):videoGrid).append(row);
    });
    const imageSection=clinicalSection('Imágenes sin agrupar',images.filter(x=>!x.study).length,'Fotografías originales del grabador');
    const imageGrid=cell('div','','rp-gallery-grid');imageSection.append(imageGrid);
    for(const image of images){
      const row=cell('div','','rp-clinical-row rp-gallery-card'), info=cell('div','','rp-clinical-info');
      const thumb=galleryPreview(null,'FOTOGRAFÍA');const img=document.createElement('img');img.alt='Fotografía clínica';img.loading='lazy';img.decoding='async';img.src='/api/clinical-videos/patients/'+studyPid+'/image/'+safeId(image.id);img.onerror=()=>img.remove();thumb.prepend(img);row.append(thumb);
      if(!image.study){const check=document.createElement('input');check.type='checkbox';check.setAttribute('aria-label','Seleccionar fotografía');imageChecks.push({check,id:image.id});info.append(check);}
      info.append(cell('strong','Fotografía · '+String(image.recorded_at||'').slice(0,16).replace('T',' ')));
      if(image.study)info.append(cell('small','Estudio: '+image.study.title));
      const actions=cell('div','','rp-clinical-actions');
      addButton(actions,'Ver imagen',()=>openLocalMedia('/api/clinical-videos/patients/'+studyPid+'/image/'+safeId(image.id),'image','Fotografía clínica',studyPid));
      const trash=addButton(actions,'Eliminar imagen',()=>changeMediaArchive(image,'image','trash',studyPid),state.sending||state.saving_video||state.benchmarking);trash.style.color='#b42318';
      row.append(info,actions);(image.study?groupGrid(image.study):imageGrid).append(row);
    }
    for(const {doc,row} of docCards)(doc.study?groupGrid(doc.study):docGrid).append(row);
    if(!groups.size&&(docs.length||archived.length||images.length))studySection.classList.add('rp-group-hidden');
    if(!groups.size&&!docs.length&&!archived.length&&!images.length)studySection.append(cell('p','Todavía no hay estudios agrupados. Selecciona archivos guardados para crear uno.','rp-clinical-help'));
    panels.studies.append(videoSection,imageSection,docSection);
    const trashed=Array.isArray(data.trashed_media)?data.trashed_media:[];
    if(trashed.length){
      const bin=cell('details','','rp-clinical-tools');
      bin.append(cell('summary','Papelera de videos e imágenes ('+trashed.length+') · originales conservados'));
      for(const item of trashed){const row=cell('div','','rp-clinical-row');row.append(cell('strong',item.kind==='video'?'Video':'Imagen'),cell('small',clinicalDate(item.recorded_at)+' · '+clinicalSize(item.size_bytes)));addButton(row,'Restaurar',()=>changeMediaArchive(item,item.kind,'restore',studyPid));const purge=addButton(row,'Eliminar definitivamente',()=>changeMediaArchive(item,item.kind,'purge',studyPid));purge.style.color='#b42318';bin.append(row);}
      panels.studies.append(bin);
    }
    if(studyChecks.length||imageChecks.length||docChecks.length){
      const kind=document.createElement('select');
      for(const [value,label] of [['cistoscopia','Cistoscopia'],['ecografia','Ecografía'],['otro','Otro estudio']]){
        const o=cell('option',label);o.value=value;kind.append(o);
      }
      const date=document.createElement('input');date.type='datetime-local';
      const now=new Date();date.value=new Date(now.getTime()-now.getTimezoneOffset()*60000).toISOString().slice(0,16);
      date.setAttribute('aria-label','Fecha y hora del estudio');
      const existing=document.createElement('select');
      const blank=cell('option','Nuevo estudio');blank.value='';existing.append(blank);
      const found=new Map();
      for(const item of [...archived,...images,...docs])if(item.study)found.set(item.study.id,item.study);
      for(const [sid,s] of found){const o=cell('option',s.title+' · '+String(s.performed_at).slice(0,16));o.value=sid;existing.append(o);}
      let pdfMode=false;
      const builder=cell('div','','rp-delivery-builder'),modes=cell('div','','rp-delivery-modes');
      const summary=cell('span');summary.setAttribute('aria-live','polite');
      const mediaMode=addButton(modes,'Estudio clínico',()=>choose(false));
      const docsMode=addButton(modes,'Documentos clínicos',()=>choose(true));
      mediaMode.append(cell('small','Fotos o videos con PDF opcionales'));
      docsMode.append(cell('small','Solo recetas, certificados e informes'));
      existing.setAttribute('aria-label','Destino de archivos');kind.setAttribute('aria-label','Tipo de estudio');
      studyControls.append(existing,kind,date,summary);
      builder.append(modes,studyControls);
      const mediaChecks=[...studyChecks,...imageChecks];
      function choose(pdf){
        pdfMode=pdf;
        if(pdf){existing.value='';for(const {check} of mediaChecks)check.checked=false;}
        mediaMode.setAttribute('aria-pressed',String(!pdf));docsMode.setAttribute('aria-pressed',String(pdf));
        for(const section of [videoSection,imageSection])section.classList.toggle('rp-group-hidden',pdf);
        docSection.classList.toggle('rp-group-hidden',false);
        if(pdf&&!docChecks.length)summary.textContent='No hay PDF disponibles para agrupar';
        refreshSelection();
      }
      function refreshSelection(){
        const media=mediaChecks.filter(x=>x.check.checked).length,pdfs=docChecks.filter(x=>x.check.checked).length;
        const count=media+pdfs;
        for(const {check} of [...mediaChecks,...docChecks])check.closest('.rp-gallery-card')?.classList.toggle('rp-picked',check.checked);
        existing.hidden=pdfMode;kind.hidden=pdfMode||!!existing.value;date.hidden=!!existing.value;
        summary.textContent=pdfMode&&!docChecks.length?'No hay PDF sin agrupar':count?count+(count===1?' seleccionado':' seleccionados'):'Selecciona archivos';
        group.disabled=!count||pdfs>40||media>120;
        group.textContent=existing.value?'Agregar al estudio':pdfMode||(!media&&pdfs)?'Agrupar documentos':'Crear estudio';
        if(pdfs>40)summary.textContent='Máximo 40 PDF por grupo';
      }
      const group=addButton(studyControls,'Guardar archivos seleccionados en estudio',async()=>{
        if(state.pid!==studyPid||state.sending||state.saving_video||state.benchmarking)return;
        const pid=studyPid,name=state.name,phone=state.phone;
        const ids=studyChecks.filter(x=>x.check.checked).map(x=>x.id);
        const imageIds=imageChecks.filter(x=>x.check.checked).map(x=>x.id);
        const documents=docChecks.filter(x=>x.check.checked).map(x=>({kind:x.kind,id:x.id}));
        if((!ids.length&&!imageIds.length&&!documents.length)||!date.value){notice('Selecciona archivos y fecha del estudio.','error');return;}
        const documentsOnly=!existing.value&&!ids.length&&!imageIds.length;
        const snapshot={pid,name,type:documentsOnly?'otro':kind.value,performed_at:new Date(date.value).toISOString(),video_ids:ids,image_ids:imageIds,documents,study_id:existing.value||null,studyLabel:documentsOnly?'Documentos médicos':existing.value?existing.selectedOptions[0].textContent:kind.selectedOptions[0].textContent};
        if(!await confirmStudyArchive(snapshot))return;
        if(state.pid!==pid||state.sending||state.saving_video||state.benchmarking||!group.isConnected||group.disabled)return;
        group.disabled=true;
        state.saving_video=true;
        try{
          const {pid:_,name:__,studyLabel:___,...payload}=snapshot;
          await api('/api/clinical-videos/patients/'+pid+'/studies',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
          if(state.pid===pid){await load(pid,phone,name,true);notice(documentsOnly?'Documentos agrupados. Ya puedes enviarlos juntos.':snapshot.study_id?'Archivos agregados.':'Estudio creado.','success');}
        }catch(e){notice(String(e.message||'No se pudo crear el estudio'),'error');}
        finally{state.saving_video=false;group.disabled=false;}
      });
      studyControls.classList.add('rp-gallery-toolbar');
      for(const {check} of [...mediaChecks,...docChecks])check.addEventListener('change',refreshSelection);
      existing.addEventListener('change',refreshSelection);
      panels.studies.prepend(builder);
      group.classList.add('rp-group-save');
      const saved=addButton(studyControls,'Ver guardados',()=>{builder.after(studySection);studySection.scrollIntoView({block:'nearest'});});
      saved.hidden=!groups.size;
      if(groups.size){
        const prepare=()=>{builder.after(videoSection,imageSection,docSection);};
        for(const button of [mediaMode,docsMode])button.addEventListener('click',prepare);

      }
      choose(!mediaChecks.length&&!!docChecks.length);
    }
    const upload=document.createElement('details');upload.className='rp-clinical-tools';
    upload.append(cell('summary','＋ Agregar videos e imágenes desde USB'));
    const uploadBody=document.createElement('div');uploadBody.className='rp-clinical-tool-content';
    uploadBody.append(cell('p','Guarda archivos MP4 originales en esta PC y en la ficha de Historia Clínica (hasta 20 por lote). No se suben a internet al archivarlos.','rp-clinical-help'));
    const file=document.createElement('input');file.type='file';file.accept='.mp4,video/mp4';
    file.id='rpClinicalVideoFile';file.multiple=true;file.disabled=state.sending||state.saving_video||state.benchmarking;
    const usbStatus=cell('p','Comprobando unidades USB…','rp-clinical-help');
    const usbList=cell('div','','rp-clinical-usb-list');
    const usbRefresh=cell('button','Actualizar grabaciones USB','rp-clinical-secondary-button');
    usbRefresh.type='button';
    uploadBody.append(usbStatus,usbRefresh,usbList,cell('p','Selección manual (opcional)','rp-clinical-help'),file);
    monitorUsb(usbStatus,upload,usbList,usbRefresh);
    addButton(uploadBody,'Guardar videos en Recepción',()=>saveVideo(file),
      state.sending||state.saving_video||state.benchmarking);
    const photos=document.createElement('input');photos.type='file';photos.multiple=true;photos.accept='.jpg,.jpeg,.png,.bmp';
    photos.setAttribute('aria-label','Seleccionar imágenes');
    uploadBody.append(cell('p','Importar fotografías JPG, PNG o BMP','rp-clinical-help'),photos);
    addButton(uploadBody,'Guardar imágenes',()=>saveImages(Array.from(photos.files||[])),state.sending||state.saving_video||state.benchmarking);
    upload.append(uploadBody);upload.open=true;panels.usb.append(upload);
    const deliveryList=clinicalSection('Registro de entregas individuales',Array.isArray(state.delivery_history)?state.delivery_history.length:0,'Estado confirmado por WhatsApp, cuando está disponible');
    for(const item of (Array.isArray(state.delivery_history)?state.delivery_history:[])){const card=cell('div','','rp-clinical-row rp-gallery-card');card.append(cell('strong',item.kind==='video'?'Video':item.kind==='receta'?'Receta':item.kind==='informe'?'Informe':'Documento'),deliveryMark(item.kind,item.id));deliveryList.append(card);}
    panels.deliveries.append(deliveryList,cell('p','Para consultar o reenviar una entrega conjunta, abre el estudio en la galería. Los envíos individuales se muestran en este registro.','rp-clinical-help'));
    showTab(clinicalTab);
    const foot=cell('p','Los enlaces de entrega duran 7 días y pueden abrirse por quien los reciba. La subida comprueba el espacio del bucket: 8 GB para videos, 9 GB para otras copias. Los originales permanecen en Historia Clínica. Nunca compartas un archivo sin verificar el número y la autorización del paciente.','rp-clinical-footnote');
    host.append(foot);
    const maintenance=document.createElement('details');maintenance.className='rp-clinical-maintenance';
    maintenance.append(cell('summary','Herramientas técnicas y pruebas (solo personal autorizado)'));
    const tools=document.createElement('div');tools.className='rp-clinical-maintenance-body';
    addSelfTest(tools,data);
    const testPhone=document.createElement('input');
    testPhone.type='tel';testPhone.inputMode='tel';testPhone.autocomplete='off';
    testPhone.placeholder='WhatsApp personal autorizado: 09XXXXXXXX';
    testPhone.maxLength=20;testPhone.setAttribute('aria-label','Celular de prueba autorizado');
    if(archived.length){
      tools.append(cell('strong','Prueba de videocistoscopia real','rp-clinical-subtitle'),testPhone);
      archived.forEach(v=>{
        const btn=addButton(tools,'Enviar ESTE video para DESCARGAR a MI WhatsApp de pruebas',
          ()=>sendArchivedVideoTest(v,testPhone),
          !state.ready_test||state.sending||state.saving_video||state.benchmarking);
        btn.classList.add('rp-clinical-send-archived-test');
        const diagnose=addButton(tools,'Diagnosticar reproducción en iPhone',()=>diagnoseVideoIphone(v),
          state.sending||state.saving_video||state.benchmarking);
        diagnose.classList.add('rp-clinical-iphone-diagnostic');
      });
    }
    const bench=document.createElement('div');bench.className='rp-clinical-video';
    bench.append(cell('p','Pruebas técnicas opcionales. No se enviará WhatsApp al medir velocidad. La descarga del MP4 original funciona sin FFmpeg.','rp-clinical-help'));
    addButton(bench,'Medir subida REAL a Cloudflare R2',()=>benchmarkVideo(file),
      !data.ready_r2||state.sending||state.saving_video||state.benchmarking);
    addButton(bench,'Enviar un video por WhatsApp (no guarda)',()=>sendVideo(file),
      !state.ready_video||state.sending||state.saving_video||state.benchmarking);
    if(data.ffmpeg_available===false){
      addButton(bench,'Instalar FFmpeg aquí (sin requerir WinGet)',()=>installFFmpeg(),
        state.sending||state.saving_video||state.benchmarking);
    }
    addPrivateVideoLanTools(bench);
    tools.append(bench);
    const warning=data.missing||[];
    if(warning.length)tools.append(cell('p','Pendiente para activación: '+warning.join('; ')+'.','rp-clinical-warning'));
    maintenance.append(tools);host.append(maintenance);
  }
  let clinicalLoadSerial=0,clinicalLoadedRoot=null,clinicalLoadedPid=0,clinicalStatus=null,clinicalPending=null;
  async function load(pid,phone,name,refresh=false){
    const root=container();if(!root)return;
    pid=Number(pid);
    const changed=state.pid!==pid;
    if(changed){if(studyConfirmation)studyConfirmation();if(closeClinicalPreview)closeClinicalPreview();clinicalTab='studies';expandedStudies.clear();state.images=[];state.documents=[];state.videos=[];clinicalStatus=null;}
    state.pid=pid;state.phone=String(phone||'');state.name=String(name||'');
    const keep=!changed&&clinicalLoadedRoot===root&&clinicalLoadedPid===pid&&root.childElementCount>0;
    if(!refresh&&clinicalPending?.root===root&&clinicalPending?.pid===pid)return clinicalPending.promise;
    const serial=++clinicalLoadSerial;
    if(!keep)root.replaceChildren(cell('p','Consultando documentos de Historia Clínica...','rp-clinical-help'));
    else{
      root.querySelector('.rp-clinical-refresh-warning')?.remove();
      const hint=cell('div','Actualizando archivos…','rp-clinical-refresh-warning');hint.setAttribute('role','status');root.prepend(hint);
    }
    const valid=()=>container()===root&&state.pid===pid&&serial===clinicalLoadSerial;
    const reportFailure=message=>{
      if(!valid())return;
      if(!keep){draw({...clinicalStatus,ok:false,error:message});return;}
      const hint=root.querySelector('.rp-clinical-refresh-warning');if(hint){hint.textContent='No se pudo actualizar la ficha. Se conserva la última vista; vuelve a intentar antes de enviar.';addButton(hint,'Actualizar',()=>load(pid,state.phone,state.name,true));}
    };
    const task=(async()=>{
      let status=clinicalStatus||{ready_test:false,test_missing:[]};
      if(!keep||!clinicalStatus){try{status=await api('/api/clinical-delivery/status');}catch(_ignored){}}
      if(!valid())return;
      clinicalStatus=status;
      try{
        const data=await api('/api/clinical-delivery/patients/'+pid+'/documents'+(refresh?'?refresh=true':''));
        if(!valid())return;
        if(!data.ok){reportFailure(data.error||'Historia no está disponible');return;}
        const scroll=[];for(let e=root;e;e=e.parentElement)if(e.scrollHeight>e.clientHeight)scroll.push([e,e.scrollTop]);
        Object.assign(state,{delivery_history:data.delivery_history??null,documents:data.documents||[],videos:data.videos||[],images:data.images||[],ready_document:!!data.ready_document,ready_video:!!data.ready_video,ready_r2:!!data.ready_r2,ready_test:!!status.ready_test,test_missing:status.test_missing||[]});
        draw({...status,...data});clinicalLoadedRoot=root;clinicalLoadedPid=pid;
        for(const [e,top] of scroll)e.scrollTop=top;
      }catch(e){reportFailure(e.message||'Historia no está disponible');}
    })();
    clinicalPending={root,pid,promise:task};
    try{return await task;}finally{if(clinicalPending?.promise===task)clinicalPending=null;}
  }
  // Un solo diálogo profesional y dos autorizaciones independientes obligatorias.
  let deliveryConfirmationOpen=false;
  function confirmDelivery(label){
    const raw=String(state.phone||'').replace(/\D/g,'');
    const phone=raw.startsWith('09')?'593'+raw.slice(1):raw;
    if(!/^5939\d{8}$/.test(phone)){notice('Primero verifica el número del paciente en su ficha.','error');return Promise.resolve(null);}
    if(deliveryConfirmationOpen)return Promise.resolve(null);
    deliveryConfirmationOpen=true;
    const currentPatientId=state.pid,currentPhone=state.phone,opener=document.activeElement;
    return new Promise(resolve=>{
      const shade=document.createElement('div');
      shade.className='rp-video-confirm-shade rp-clinical-delivery-confirm-shade';
      shade.setAttribute('role','presentation');
      const dialog=document.createElement('section');
      dialog.className='rp-video-confirm-dialog rp-clinical-delivery-confirm-dialog';
      dialog.setAttribute('role','dialog');dialog.setAttribute('aria-modal','true');
      dialog.setAttribute('aria-labelledby','rpClinicalDeliveryConfirmTitle');
      dialog.setAttribute('aria-describedby','rpClinicalDeliveryConfirmDesc');
      const head=document.createElement('div');head.className='rp-video-confirm-head';
      const mark=cell('div','✉','rp-video-confirm-icon rp-clinical-delivery-confirm-icon');
      mark.setAttribute('aria-hidden','true');
      const intro=document.createElement('div');
      intro.append(cell('span','ENTREGA PRIVADA · WHATSAPP','rp-video-confirm-kicker'),
        cell('h2','Confirmar envío al paciente','rp-video-confirm-title'));
      intro.lastChild.id='rpClinicalDeliveryConfirmTitle';head.append(mark,intro);
      const description=cell('p','Antes de enviar este documento médico, confirma la identidad, el número y el consentimiento del paciente.','rp-video-confirm-desc');
      description.id='rpClinicalDeliveryConfirmDesc';
      const details=document.createElement('div');details.className='rp-video-confirm-details';
      const addDetail=(caption,value)=>{
        const item=document.createElement('div');item.className='rp-video-confirm-detail';
        item.append(cell('span',caption),cell('strong',value));details.append(item);
      };
      addDetail('PACIENTE',state.name||'Paciente sin nombre');
      addDetail('WHATSAPP DESTINO','+'+phone);
      addDetail('DOCUMENTO',String(label||'Documento médico'));
      const caution=cell('p','Contenido médico confidencial. El enlace vence en 7 días y puede abrirlo quien lo reciba. Verifica el número antes de continuar.','rp-clinical-delivery-confirm-warning');
      const checkbox=(description)=>{
        const line=document.createElement('label');
        line.className='rp-video-confirm-checkbox rp-clinical-delivery-confirm-check';
        const input=document.createElement('input');input.type='checkbox';input.checked=false;
        line.append(input,cell('span',description));return [line,input];
      };
      const [identity,identityCheck]=checkbox('Verifiqué personalmente que este número de WhatsApp pertenece al paciente indicado.');
      const [consent,consentCheck]=checkbox('El paciente autorizó recibir este documento médico por WhatsApp y conoce que el enlace vence en 7 días.');
      const actions=document.createElement('div');
      actions.className='rp-video-confirm-actions rp-clinical-delivery-confirm-actions';
      const cancel=cell('button','Cancelar','rp-video-confirm-cancel');cancel.type='button';
      const accept=cell('button','Enviar por WhatsApp','rp-video-confirm-accept');
      accept.type='button';accept.disabled=true;
      const refresh=()=>{accept.disabled=!(identityCheck.checked&&consentCheck.checked);};
      identityCheck.addEventListener('change',refresh);consentCheck.addEventListener('change',refresh);
      actions.append(cancel,accept);
      dialog.append(head,description,details,caution,identity,consent,actions);
      shade.append(dialog);
      let settled=false;
      function finish(approved){
        if(settled)return;settled=true;document.removeEventListener('keydown',onKey,true);
        shade.remove();deliveryConfirmationOpen=false;
        if(opener&&opener.isConnected&&typeof opener.focus==='function')opener.focus();
        resolve(approved&&identityCheck.checked&&consentCheck.checked
          &&currentPatientId===state.pid&&currentPhone===state.phone
          ?{confirmed_phone:phone,identity_confirmed:true,consent_confirmed:true}:null);
      }
      function onKey(e){
        if(e.key==='Escape'){e.preventDefault();finish(false);return;}
        if(e.key!=='Tab')return;
        const focusable=[identityCheck,consentCheck,cancel,accept].filter(x=>!x.disabled);
        if(!focusable.length)return;
        const first=focusable[0],last=focusable[focusable.length-1];
        if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}
        else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
      }
      cancel.addEventListener('click',()=>finish(false));
      accept.addEventListener('click',()=>finish(true));
      shade.addEventListener('click',e=>{if(e.target===shade)finish(false);});
      document.body.append(shade);document.addEventListener('keydown',onKey,true);identityCheck.focus();
    });
  }
  async function sendDoc(doc){
    if(state.sending||!state.ready_document)return;
    const pid=state.pid;
    if(!repeatApproved(doc.kind,doc.id))return;
    const approval=await confirmDelivery(doc.label);if(!approval||!approval.identity_confirmed||!approval.consent_confirmed||state.pid!==pid||state.sending)return;
    state.sending=true;
    try{
      const r=await api('/api/clinical-delivery/patients/'+pid+'/send-document',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...approval,kind:doc.kind,document_id:doc.id})
      });
      notice('Mensaje aceptado por WhatsApp. Vence el '+new Date(r.expires_at).toLocaleString('es-EC')+'.','success');
    }catch(e){notice(e.message||'No se envió el documento','error');}
    finally{state.sending=false;if(state.pid===pid&&container())await load(pid,state.phone,state.name);}
  }
  // Independent patient-identity gate for local MP4 archive. Never uses the
  // browser's native confirm/alert or sends data until the operator accepts.
  let archiveConfirmationOpen=false;
  function confirmVideoArchive(chosen){
    // FileList is snapshotted before the operator is allowed to proceed.
    if(!Array.isArray(chosen)||!chosen.length)return Promise.resolve(false);
    if(archiveConfirmationOpen)return Promise.resolve(false);
    archiveConfirmationOpen=true;
    const currentPatientId=state.pid;
    const opener=document.activeElement;
    return new Promise(resolve=>{
      const shade=document.createElement('div');
      shade.className='rp-video-confirm-shade';
      shade.setAttribute('role','presentation');
      const dialog=document.createElement('section');
      dialog.className='rp-video-confirm-dialog';
      dialog.setAttribute('role','dialog');
      dialog.setAttribute('aria-modal','true');
      dialog.setAttribute('aria-labelledby','rpVideoArchiveTitle');
      dialog.setAttribute('aria-describedby','rpVideoArchiveDesc');
      const head=document.createElement('div');
      head.className='rp-video-confirm-head';
      const mark=cell('div','🎥','rp-video-confirm-icon');
      mark.setAttribute('aria-hidden','true');
      const intro=document.createElement('div');
      intro.append(
        cell('span','ARCHIVO CLÍNICO · RECEPCIÓN','rp-video-confirm-kicker'),
        cell('h2',chosen.length===1?'Guardar videocistoscopía':'Guardar '+chosen.length+' videocistoscopías','rp-video-confirm-title')
      );
      intro.lastChild.id='rpVideoArchiveTitle';
      head.append(mark,intro);
      const info=cell('p','Antes de guardar, verifica que '+(chosen.length===1?'esta grabación pertenece':'todas las grabaciones pertenecen')+' a la ficha clínica indicada.','rp-video-confirm-desc');
      info.id='rpVideoArchiveDesc';
      const details=document.createElement('div');
      details.className='rp-video-confirm-details';
      const appendDetail=(label,value)=>{
        const group=document.createElement('div');
        group.className='rp-video-confirm-detail';
        group.append(cell('span',label),cell('strong',value));
        details.append(group);
      };
      appendDetail('PACIENTE',state.name||'Paciente sin nombre');
      appendDetail(chosen.length===1?'ARCHIVO ORIGINAL':'ARCHIVOS ORIGINALES ('+chosen.length+')',chosen.map((f,i)=>(chosen.length>1?(i+1)+'. ':'')+f.name).join('\n'));
      const totalBytes=chosen.reduce((sum,f)=>sum+f.size,0);
      appendDetail('TAMAÑO TOTAL',(totalBytes/(1024*1024)).toLocaleString('es-EC',{maximumFractionDigits:1})+' MB');
      const local=cell('p','Se guardará únicamente en esta PC. No se enviará por WhatsApp ni se subirá a Cloudflare o Neon.','rp-video-confirm-local');
      const checkLine=document.createElement('label');
      checkLine.className='rp-video-confirm-checkbox';
      const check=document.createElement('input');
      check.type='checkbox';
      const checkCopy=cell('span',chosen.length===1?'Confirmo que el video corresponde a este paciente y que revisé la ficha correcta.':'Confirmo que TODOS los videos corresponden a este mismo paciente y que revisé la ficha correcta.');
      checkLine.append(check,checkCopy);
      const actions=document.createElement('div');
      actions.className='rp-video-confirm-actions';
      const cancel=cell('button','Cancelar','rp-video-confirm-cancel');
      cancel.type='button';
      const accept=cell('button',chosen.length===1?'Guardar video en Recepción':'Guardar '+chosen.length+' videos en Recepción','rp-video-confirm-accept');
      accept.type='button';
      accept.disabled=true;
      check.addEventListener('change',()=>{accept.disabled=!check.checked;});
      actions.append(cancel,accept);
      dialog.append(head,info,details,local,checkLine,actions);
      shade.append(dialog);
      let settled=false;
      function finish(approved){
        if(settled)return;
        settled=true;
        document.removeEventListener('keydown',onKey,true);
        shade.remove();
        archiveConfirmationOpen=false;
        if(opener && opener.isConnected && typeof opener.focus==='function')opener.focus();
        resolve(Boolean(approved&&check.checked&&currentPatientId===state.pid));
      }
      function onKey(e){
        if(e.key==='Escape'){e.preventDefault();finish(false);return;}
        if(e.key!=='Tab')return;
        const focusable=[check,cancel,accept].filter(el=>!el.disabled);
        if(!focusable.length)return;
        const first=focusable[0],last=focusable[focusable.length-1];
        if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}
        else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
      }
      cancel.addEventListener('click',()=>finish(false));
      accept.addEventListener('click',()=>finish(true));
      shade.addEventListener('click',e=>{if(e.target===shade)finish(false);});
      document.body.append(shade);
      document.addEventListener('keydown',onKey,true);
      check.focus();
    });
  }
  function createSpeedProgress(host){
    const wrap=document.createElement('div');
    wrap.setAttribute('role','status');wrap.setAttribute('aria-live','polite');
    wrap.style.cssText='border:1px solid #9cbad6;border-radius:13px;background:#f3f8ff;color:#173550;padding:16px;margin:14px 0;max-width:780px';
    const label=cell('strong','Preparando la prueba de velocidad…');
    label.style.cssText='display:block;font-size:16px;margin-bottom:12px';
    const track=document.createElement('div');
    track.style.cssText='height:18px;border-radius:16px;background:#dce8f4;overflow:hidden;width:100%';
    const fill=document.createElement('div');
    fill.style.cssText='height:100%;width:0%;border-radius:16px;background:linear-gradient(90deg,#1765b3,#2aab9f);transition:width .25s';
    track.append(fill);
    const detail=cell('p','0 % · 0 / 0 MiB','rp-clinical-help');
    detail.style.cssText='margin:12px 0 4px;font-size:14px;font-weight:700;font-variant-numeric:tabular-nums';
    const help=cell('p','El porcentaje indica bytes transmitidos. Cloudflare debe confirmar la carga antes de declararla completa.','rp-clinical-help');
    wrap.append(label,track,detail,help);
    host.append(wrap);
    return {
      update(stage,bytes,total,elapsed,rate,mode='velocidad'){
        const mib=v=>(Math.max(0,Number(v)||0)/1048576).toFixed(1);
        const percent=total?Math.max(0,Math.min(100,Math.floor(bytes/total*100))):0;
        fill.style.width=percent+'%';
        const titles={
          preparando:'Preparando prueba…',
          recibiendo_archivo:'Copiando el video desde el selector a Recepción…',
          preparando_r2:'Archivo recibido. Conectando con Cloudflare R2…',
          preparando_iphone:'Preparando copia optimizada para iPhone (sin recomprimir)…',
          preparando_descarga:'Preparando descarga del MP4 original sin convertirlo…',
          subiendo_r2:'Enviando videocistoscopía a Cloudflare R2…',
          verificando_r2:'100 % enviado. Confirmando la copia en R2…',
          eliminando_copia:'Copia confirmada. Eliminando video temporal de la nube…',
          preparando_enlace:'Video verificado. Creando enlace corto seguro…',
          enviando_whatsapp:'Solicitando a Meta el envío a tu WhatsApp de pruebas…',
          complete:'Prueba completada: R2 confirmó el video y eliminó la copia.',
          error:'Prueba incompleta'
        };
        label.textContent=stage==='complete'&&mode==='envio_prueba'?
          'Meta aceptó el enlace de descarga: revisa tu WhatsApp de pruebas.':titles[stage]||'Procesando transferencia…';
        const active=['subiendo_r2','verificando_r2','eliminando_copia','preparando_enlace','enviando_whatsapp','complete'].includes(stage);
        const rateNum=Number(rate)||0;
        const extra=active?' · '+rateNum.toFixed(2)+' MiB/s':'';
        const eta=stage==='subiendo_r2'&&rateNum>0?' · faltan aprox. '+Math.ceil((total-bytes)/1048576/rateNum)+' s':'';
        detail.textContent=percent+' % · '+mib(bytes)+' / '+mib(total)+' MiB'+extra+
          (elapsed?' · '+Number(elapsed).toFixed(1)+' s':'')+eta;
        if(stage==='preparando_iphone'){
          help.textContent='Preparando reproducción optimizada; no altera la grabación original.';
        }
        if(stage==='preparando_descarga'){
          help.textContent='El MP4 original se enviará como archivo descargable; no requiere FFmpeg, no se comprime ni se convierte.';
        }
        if(stage==='complete'){
          wrap.style.background='#edf9f3';wrap.style.borderColor='#83b99a';
          help.textContent=mode==='envio_prueba'?
            'Meta aceptó el enlace para DESCARGAR el MP4 original. Comprueba que el iPhone pueda guardarlo en Archivos. Disponible hasta 7 días.':
            'El original sigue guardado en la PC. La copia temporal de la nube se eliminó. No se envió WhatsApp.';
        }else if(stage==='error'){
          wrap.style.background='#fff5f2';wrap.style.borderColor='#d28c81';
        }
      },
      fail(message){
        label.textContent='No se completó la prueba';
        help.textContent=message||'Comprueba la conexión a Cloudflare.';
        wrap.style.background='#fff5f2';wrap.style.borderColor='#d28c81';
      }
    };
  }
  async function benchmarkVideo(input){
    if(state.benchmarking||state.sending||state.saving_video||!state.ready_r2)return;
    const chosen=input.files&&input.files[0];
    if(!chosen||(input.files||[]).length!==1){
      notice('Selecciona exactamente un archivo MP4 para medir la subida.','error');return;
    }
    if(!/\.mp4$/i.test(chosen.name)||chosen.size<1024||chosen.size>550*1024*1024){
      notice('Selecciona un MP4 válido de hasta 550 MiB.','error');return;
    }
    if(!window.confirm('PRUEBA DE SUBIDA REAL\nPaciente: '+state.name+
      '\nArchivo: '+chosen.name+'\nTamaño: '+(chosen.size/1048576).toFixed(1)+
      ' MiB\n\n¿Confirmas que el video corresponde a la ficha correcta?'))return;
    if(!window.confirm('¿Existe autorización para subir temporalmente este video médico a Cloudflare R2 SOLO para medir la velocidad? Después se intentará borrar la copia. No se enviará WhatsApp.'))return;
    const pid=Number(state.pid),host=container();
    if(!host)return;
    state.benchmarking=true;
    const display=createSpeedProgress(host);
    let timer=null;
    try{
      const started=await api('/api/clinical-delivery/patients/'+pid+'/video-speed-test/start',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({size_bytes:chosen.size,confirmed_patient:true,upload_consent:true})
      });
      const progressUrl='/api/clinical-delivery/patients/'+pid+'/video-speed-test/'+encodeURIComponent(started.job_id);
      const refresh=async()=>{
        try{
          const progress=await api(progressUrl);
          const r2=['subiendo_r2','verificando_r2','eliminando_copia','complete'].includes(progress.stage);
          display.update(progress.stage,r2?progress.r2_bytes:progress.local_bytes,
            progress.total_bytes,progress.elapsed_seconds,progress.upload_mibps);
          if(progress.done&&timer){window.clearInterval(timer);timer=null;}
        }catch(_e){/* UI polling is local only; the upload continues independently. */}
      };
      timer=window.setInterval(refresh,1000);
      const result=await new Promise((resolve,reject)=>{
        const xhr=new XMLHttpRequest();
        xhr.open('POST',progressUrl+'/upload');
        xhr.setRequestHeader('Content-Type','video/mp4');
        xhr.upload.onprogress=e=>{
          if(e.lengthComputable)display.update('recibiendo_archivo',e.loaded,chosen.size,0,0);
        };
        xhr.onload=()=>{
          let payload={};
          try{payload=JSON.parse(xhr.responseText||'{}');}catch(_e){}
          if(xhr.status>=200&&xhr.status<300&&payload.ok!==false)resolve(payload);
          else reject(Error(payload.detail||payload.error||'No se completó la prueba'));
        };
        xhr.onerror=()=>reject(Error('Se interrumpió la conexión local'));
        xhr.onabort=()=>reject(Error('Se canceló el envío a Recepción'));
        xhr.send(chosen);
      });
      await refresh();
      if(result.stage!=='complete'||!result.r2_verified||!result.r2_deleted){
        throw Error('R2 no confirmó la verificación o eliminación de la copia temporal.');
      }
      notice('Subida comprobada: '+(chosen.size/1048576).toFixed(1)+' MiB a '+
        Number(result.upload_mibps).toFixed(2)+' MiB/s. Copia temporal eliminada.','success');
    }catch(e){
      display.fail(e.message||'No se pudo completar la prueba');
      notice(e.message||'Falló la subida de prueba','error');
    }finally{
      if(timer)window.clearInterval(timer);
      state.benchmarking=false;
    }
  }
  async function installFFmpeg(){
    if(state.benchmarking||state.sending||state.saving_video)return;
    if(!window.confirm('INSTALAR FFMPEG EN ESTA PC\n\nSe instalará FFmpeg únicamente en esta PC de Recepción. Si WinGet no existe, se descargará desde PyPI la versión verificada imageio-ffmpeg 0.6.0, comprobando SHA-256. Requiere internet, no mueve videos ni envía WhatsApp.\n\n¿Autorizas la instalación de esta herramienta gratuita?'))return;
    const host=container();if(!host)return;
    state.benchmarking=true;
    const info=document.createElement('div');
    info.setAttribute('role','status');
    info.setAttribute('aria-live','polite');
    info.style.cssText='border:1px solid #afc8da;background:#f3f9ff;border-radius:12px;padding:16px;margin:12px 0';
    const heading=cell('strong','Solicitando instalación de FFmpeg en esta computadora…');
    const details=cell('p','Recepción verificará el ejecutable y su origen. No se envía ningún documento.','rp-clinical-help');
    info.append(heading,details);host.append(info);
    let handle=null;
    try{
      const started=await api('/api/clinical-delivery/ffmpeg/install',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:'{}'
      });
      if(started.state==='ready'){
        heading.textContent='FFmpeg ya está disponible';
        details.textContent='Puedes ejecutar nuevamente el diagnóstico de iPhone.';
        state.benchmarking=false;
        return;
      }
      heading.textContent='Instalando FFmpeg en la PC de Recepción…';
      const start=Date.now();
      const refresh=async()=>{
        const status=await api('/api/clinical-delivery/ffmpeg/status');
        if(status.state==='running'){
          heading.textContent='Instalación de FFmpeg en curso…';
          details.textContent='Descargando, verificando e instalando la herramienta. No cierres Recepción hasta terminar.';
          if(Date.now()-start<8*60*1000)return;
          throw Error('La instalación tardó demasiado. Ejecuta nuevamente el diagnóstico para comprobar FFmpeg.');
        }
        if(handle){window.clearInterval(handle);handle=null;}
        state.benchmarking=false;
        if(status.available&&status.state==='ready'){
          heading.textContent='FFmpeg instalado y verificado';
          details.textContent='Ya se puede preparar una copia Faststart sin recomprimir. El video original no cambia.';
          info.style.background='#edf9f3';
          notice('FFmpeg instalado correctamente. Ejecuta Diagnosticar reproducción en iPhone antes de volver a enviar.','success');
        }else{
          heading.textContent='No se pudo completar la instalación';
          details.textContent=String(status.detail||'No se completó la descarga o comprobación de FFmpeg. Comprueba internet y espacio libre.');
          info.style.background='#fff6f2';
          notice('FFmpeg no está disponible. Prueba la instalación oficial o revisa WinGet.','error');
        }
      };
      handle=window.setInterval(()=>refresh().catch(e=>{
        if(handle){window.clearInterval(handle);handle=null;}
        state.benchmarking=false;heading.textContent='No se confirmó la instalación';
        details.textContent=e.message||'Revisa el diagnóstico.';
      }),2500);
      await refresh();
    }catch(e){
      if(handle){window.clearInterval(handle);handle=null;}
      state.benchmarking=false;
      heading.textContent='FFmpeg no está instalado';
      details.textContent=(e.message||'WinGet no disponible')+
        ' · Alternativa: https://ffmpeg.org/download.html#build-windows';
      info.style.background='#fff6f2';
      notice(e.message||'No se pudo iniciar la instalación de FFmpeg','error');
    }
  }

  async function sendArchivedVideoPatient(video){
    if(state.sending||state.saving_video||state.benchmarking||!state.ready_video)return;
    const id=safeId(video&&video.id),pid=Number(state.pid);
    if(!/^[0-9a-f]{32}$/.test(id)){notice('Video no válido','error');return;}
    if(!repeatApproved('video',id))return;
    const approval=await confirmDelivery('Videocistoscopia archivada · '+state.name);
    if(!approval)return;
    const host=container();if(!host)return;
    state.sending=true;
    const display=createSpeedProgress(host);
    let timer=null;
    try{
      const res=await api('/api/clinical-delivery/patients/'+pid+'/archived-video/'+id+'/send-to-patient',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(approval)
      });
      const url='/api/clinical-delivery/patients/'+pid+'/video-speed-test/'+encodeURIComponent(res.job_id);
      const poll=async()=>{
        let progress;
        try{progress=await api(url);}catch(err){
          if(timer)window.clearInterval(timer);
          timer=null;state.sending=false;
          display.fail('No se confirmó el estado. Consulta WhatsApp antes de intentar otro envío.');
          return;
        }
        display.update(progress.stage,progress.r2_bytes,progress.total_bytes,
                       progress.elapsed_seconds,progress.upload_mibps,progress.mode);
        if(progress.done){
          if(timer)window.clearInterval(timer);
          timer=null;state.sending=false;
          if(progress.stage==='complete'&&progress.whatsapp_accepted){
            notice('WhatsApp aceptó la videocistoscopia descargable. El enlace dura 7 días.','success');
            if(state.pid===pid&&container())await load(pid,state.phone,state.name);
          }else{
            display.fail(progress.error||'No se confirmó la entrega. Antes de repetir, verifica WhatsApp.');
            notice('Comprueba WhatsApp antes de reenviar para evitar duplicados.','error');
          }
        }
      };
      timer=window.setInterval(poll,1000);
      await poll();
    }catch(err){
      if(timer)window.clearInterval(timer);
      state.sending=false;
      display.fail(err.message||'No se pudo iniciar el envío');
      notice(err.message||'No se pudo enviar el video','error');
    }
  }
  async function sendArchivedVideoTest(video,input){
    if(state.sending||state.saving_video||state.benchmarking||!state.ready_test)return;
    const id=safeId(video&&video.id),pid=Number(state.pid);
    const supplied=String(input.value||'').trim();
    const digits=supplied.replace(/\D/g,'');
    const phone=digits.startsWith('09')?'593'+digits.slice(1):digits;
    if(!/^[0-9a-f]{32}$/.test(id)||!/^5939\d{8}$/.test(phone)){
      notice('Selecciona una videocistoscopía archivada e ingresa tu celular autorizado de pruebas.','error');return;
    }
    const size=(Number(video.size_bytes||0)/1048576).toFixed(1);
    if(!window.confirm('CONFIRMAR FICHA Y VIDEO REAL\n\nPaciente: '+state.name+
      '\nVideocistoscopía archivada: '+size+' MiB\nDestino: +'+phone+
      '\n\n¿Confirmas que este video pertenece a la ficha del paciente y es exactamente el que deseas enviar?'))return;
    if(!window.confirm('CONFIDENCIALIDAD CLÍNICA\n\n¿El paciente autorizó expresamente que su videocistoscopía REAL se comparta a TU número WhatsApp +'+phone+
      ' para esta prueba?\n\nEl enlace permite DESCARGAR el archivo original y podría abrirlo quien lo reciba durante 7 días. No se enviará a otros pacientes.'))return;
    const host=container();if(!host)return;
    state.benchmarking=true;
    const display=createSpeedProgress(host);
    let timer=null;
    try{
      const res=await api('/api/clinical-delivery/patients/'+pid+'/archived-video/'+id+'/send-to-test-phone',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({phone,identity_confirmed:true,patient_authorized_staff_delivery:true})
      });
      const url='/api/clinical-delivery/patients/'+pid+'/video-speed-test/'+encodeURIComponent(res.job_id);
      const poll=async()=>{
        let progress;
        try{progress=await api(url);}
        catch(err){
          if(timer)window.clearInterval(timer);
          timer=null;state.benchmarking=false;
          display.fail('No se pudo consultar el resultado. Verifica primero tu WhatsApp antes de volver a intentar.');
          return;
        }
        display.update(progress.stage,progress.r2_bytes,progress.total_bytes,
          progress.elapsed_seconds,progress.upload_mibps,progress.mode);
        if(progress.done){
          if(timer)window.clearInterval(timer);
          timer=null;state.benchmarking=false;
          if(progress.stage==='complete'&&progress.whatsapp_accepted){
            notice('Meta aceptó el enlace de descarga del MP4. Ábrelo en tu iPhone y comprueba que puedes guardar el archivo completo en Archivos.','success');
          }else{
            display.fail(progress.error||'No se confirmó el envío. Antes de repetir, revisa tu WhatsApp.');
            notice('No se confirmó el mensaje. Revisa primero tu WhatsApp para evitar duplicados.','error');
          }
        }
      };
      timer=window.setInterval(poll,1000);
      await poll();
    }catch(err){
      if(timer)window.clearInterval(timer);
      display.fail(err.message||'No se inició el envío de prueba');
      notice(err.message||'Falló la autorización del envío','error');
      state.benchmarking=false;
    }
  }
  async function diagnoseVideoIphone(video){
    if(state.sending||state.saving_video||state.benchmarking)return;
    const pid=Number(state.pid),id=safeId(video?.id);
    if(!/^[0-9a-f]{32}$/.test(id)){
      notice('Selecciona un video archivado de la ficha correcta.','error');return;
    }
    const host=container();if(!host)return;
    state.benchmarking=true;
    const panel=document.createElement('div');
    panel.style.cssText='border:1px solid #b5c6d5;border-radius:12px;padding:14px;margin:12px 0;background:#f4f8fc;max-width:770px';
    panel.setAttribute('role','status');panel.setAttribute('aria-live','polite');
    const heading=cell('strong','Comprobando formato MP4 y rangos R2 sin reenviar el video…');
    const details=cell('p','Leyendo solo metadatos del archivo local y enviando bytes ficticios para probar R2.','rp-clinical-help');
    panel.append(heading,details);host.append(panel);
    try{
      const r=await api('/api/clinical-delivery/patients/'+pid+'/archived-video/'+id+'/iphone-diagnostic',{method:'POST'});
      if(state.pid!==pid)return;
      const codec=Array.isArray(r.codec)&&r.codec.length?r.codec.join(', '):'No identificado';
      const range=r.r2_range_status==='ok'&&r.r2_range_206?
        'Correcto: R2 respondió HTTP 206':r.r2_range_status==='incompatible'?
        'R2 no respondió HTTP 206 correctamente':'No se pudo comprobar R2';
      const moov=r.moov_found?(r.metadata_before_video?'Índice al inicio (faststart)':'Índice al final del video'):
        'Índice MP4 no encontrado';
      heading.textContent='Diagnóstico técnico de reproducción en iPhone';
      const faststartNote=r.faststart_preparation_needed?
        (r.faststart_tool_available?
          ' · FFmpeg disponible: al reenviar manualmente, se preparará una copia faststart sin recomprimir.' :
          ' · FFmpeg no disponible en Recepción: no se podrá preparar la copia hasta instalarlo.') :
        ' · Este archivo ya tiene índice al principio.';
      details.textContent='Códec detectado: '+codec+' · '+moov+' · Rangos: '+range+
        '. '+String(r.recommendation||'')+faststartNote;
      if(r.iphone_codec_hint==='possible_unsupported_codec' || !r.r2_range_206){
        panel.style.background='#fff7ec';panel.style.borderColor='#d2aa73';
      }else{
        panel.style.background='#f0faf6';panel.style.borderColor='#95bda5';
      }
      notice('Diagnóstico completado sin modificar ni enviar el video. Revisa el resultado debajo de los archivos.','success');
    }catch(e){
      heading.textContent='No se pudo completar el diagnóstico';
      details.textContent=e.message||'Reintenta solamente el diagnóstico, sin enviar WhatsApp.';
      panel.style.background='#fff5f2';
      notice(e.message||'Falló el diagnóstico de video','error');
    }finally{state.benchmarking=false;}
  }
  async function saveImages(selected){
    if(state.saving_video||state.sending||state.benchmarking)return;
    if(!selected.length||selected.length>100||selected.some(f=>/_ths\.jpe?g$/i.test(f.name)||!/\.(jpg|jpeg|png|bmp)$/i.test(f.name)||f.size<16||f.size>25*1048576)){
      notice('Selecciona hasta 100 fotografías JPG, PNG o BMP de máximo 25 MiB.','error');return;
    }
    const pid=state.pid,phone=state.phone,name=state.name;
    if(!await confirmVideoArchive(selected)||state.pid!==pid||state.saving_video||state.sending||state.benchmarking)return;
    state.saving_video=true;
    let saved=0,failed=0,duplicates=0;
    const display=createImportProgress(selected.length);
    try{
      for(const [i,photo] of selected.entries()){
        try{
          const result=await importWithProgress(pid,photo,display,i);
          if(result.duplicate)duplicates++;else saved++;
        }catch(e){failed++;notice(photo.name+': '+String(e.message),'error');}
      }
    }finally{state.saving_video=false;display.finish(saved,duplicates,failed);}
    if(state.pid===pid){await load(pid,phone,name,true);notice(saved+' imágenes guardadas · '+duplicates+' duplicadas · '+failed+' errores',failed?'error':'success');}
  }
  async function saveVideo(file){
    if(state.saving_video||state.sending||state.benchmarking)return;
    const selected=Array.from(file.files||[]);
    if(!selected.length){notice('Selecciona los videos MP4 que deseas archivar.','error');return;}
    if(selected.length>20){notice('Puedes guardar hasta 20 videos por lote.','error');return;}
    const invalid=selected.find(f=>(!f.usb_token&&!/\.mp4$/i.test(f.name))||f.size<1024||f.size>2*1024*1024*1024);
    if(invalid){notice('Hay un archivo no válido o que supera 2 GB. Selecciona únicamente MP4 de máximo 2 GB cada uno.','error');return;}
    const total=selected.reduce((sum,f)=>sum+f.size,0);
    if(total>10*1024*1024*1024){notice('Este lote supera 10 GB. Divídelo en dos grupos para proteger el espacio de esta PC.','error');return;}
    const pid=state.pid,phone=state.phone,name=state.name;
    if(!await confirmVideoArchive(selected))return;
    if(state.sending||state.saving_video||state.benchmarking||state.pid!==pid)return;
    state.saving_video=true;
    const display=createImportProgress(selected.length);
    const host=container();
    const progress=document.createElement('div');
    progress.className='rp-clinical-batch-progress';
    progress.setAttribute('role','status');
    progress.setAttribute('aria-live','polite');
    const headline=cell('strong','Preparando '+selected.length+' video(s)…');
    const rows=selected.map((f,i)=>cell('div',(i+1)+'. '+f.name+' · Pendiente','rp-clinical-batch-row'));
    progress.append(headline,...rows);
    if(host)host.append(progress);
    let saved=0,duplicates=0;
    const failed=[];
    try{
      for(let i=0;i<selected.length;i++){
        const chosen=selected[i];
        headline.textContent='Guardando video '+(i+1)+' de '+selected.length+' en Recepción…';
        rows[i].textContent=(i+1)+'. '+chosen.name+' · Guardando…';
        try{
          const result=await importWithProgress(pid,chosen,display,i);
          if(result.duplicate){duplicates++;rows[i].textContent=(i+1)+'. '+chosen.name+' · Ya estaba archivado';}
          else{saved++;rows[i].textContent=(i+1)+'. '+chosen.name+' · Guardado correctamente'+(result.backup?' con respaldo':' · Respaldo externo pendiente');}
        }catch(error){
          const reason=String(error.message||'No se pudo importar').slice(0,160);
          rows[i].textContent=(i+1)+'. '+chosen.name+' · Error: '+reason;
          failed.push((i+1)+'. '+chosen.name+': '+reason);
        }
      }
      headline.textContent='Lote finalizado: '+saved+' guardado(s), '+duplicates+' repetido(s), '+failed.length+' error(es).';
    }finally{
      state.saving_video=false;
      display.finish(saved,duplicates,failed.length);
      // The original stored files are never deleted or overwritten on a failed batch.
    }
    if(state.pid!==pid)return;
    await load(pid,phone,name);
    const report=cell('div','Resultado: '+saved+' nuevo(s), '+duplicates+' ya archivado(s) y '+failed.length+' error(es).','rp-clinical-batch-summary');
    if(failed.length){
      const details=cell('p',failed.join('\n'),'rp-clinical-batch-failures');
      report.append(details);
    }
    if(container()&&state.pid===pid)container().append(report);
    notice(failed.length?'Se completó el lote con errores. Revisa el resumen debajo.':'Videos procesados: '+saved+' nuevos y '+duplicates+' ya archivados.',failed.length?'error':'success');
  }
  async function sendVideo(file){
    if(state.sending||state.benchmarking||!state.ready_video)return;
    const chosen=file.files&&file.files[0];
    if((file.files||[]).length>1){
      notice('WhatsApp admite un video por envío. Para enviarlo, selecciona únicamente ese MP4.','error');
      return;
    }
    if(!chosen){notice('Selecciona primero un archivo MP4.','error');return;}
    if(!/\.mp4$/i.test(chosen.name)||chosen.size>550*1024*1024){notice('Archivo no válido. Selecciona un MP4 de hasta 550 MB.','error');return;}
    const approval=await confirmDelivery('Videocistoscopía · '+chosen.name);
    if(!approval)return;
    const qs=new URLSearchParams(approval);
    state.sending=true;
    const host=container();
    const progress=cell('p','Subiendo video de forma segura… No cierres Recepción.','rp-clinical-help');
    if(host)host.append(progress);
    try{
      const r=await api('/api/clinical-delivery/patients/'+state.pid+'/send-video?'+qs,{
        method:'POST',headers:{'Content-Type':'video/mp4'},body:chosen
      });
      notice('Video enviado. Acceso temporal hasta '+new Date(r.expires_at).toLocaleString('es-EC')+'.','success');
    }catch(e){notice(e.message||'No se pudo completar la subida y el envío','error');}
    finally{state.sending=false;draw({ok:true,documents:state.documents,missing:[],...state});}
  }
  window.loadClinicalDelivery=load;
})();
