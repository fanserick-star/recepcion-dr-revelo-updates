/* Historia Clínica 1.4.99: larger LAN player and single-click chronological entries.
   Only the verified patient's localhost catalogue and existing LAN video stream.
   No image scraping or download of other MP4s just to render gallery cards. */
(()=>{
  'use strict';
  if(window.__reveloVideoLibraryInstalled)return;
  const host=document.querySelector('[data-clinical-video-patient]');
  const open=document.getElementById('patient-videos-open');
  const dialog=document.getElementById('patient-videos-dialog');
  if(!host||!open||!dialog)return;
  window.__reveloVideoLibraryInstalled=true;

  const id=host.getAttribute('data-clinical-video-patient');
  const timeline=document.querySelector('.cp-history-window .cp-timeline');
  // Style only; the video metadata comes from the existing patient-scoped LAN endpoint.
  if(!document.querySelector('link[data-clinical-video-timeline]')){
    const stylesheet=document.createElement('link');
    stylesheet.rel='stylesheet';
    stylesheet.href='/static/clinical_video_timeline.css?v=1.4.99&study=1.4.130';
    stylesheet.dataset.clinicalVideoTimeline='1';
    document.head.append(stylesheet);
  }
  const status=host.querySelector('.cp-video-status');
  const list=host.querySelector('.cp-video-list');
  const refresh=host.querySelector('.cp-video-refresh');
  const label=host.querySelector('.cp-video-section-head strong');
  const url='/api/clinical-videos/patient/'+encodeURIComponent(id);
  let clinicalImages=[],clinicalDocuments=[],catalogVideos=[];
  const previewById=new Map(); // Session-only screenshots of a video *after* the doctor plays it.
  const durationById=new Map();
  let busy=false,loaded=false,activeVideo=null,activeId=null,activeCard=null,pendingId=null;
  let activeCanvasCapture=false,activePhoto=null,activePhotoNav=null;

  const counter=document.createElement('strong');
  counter.className='cp-video-trigger-count';
  counter.setAttribute('aria-live','polite');
  open.append(counter);
  function setCount(count,unavailable=false){
    const available=!unavailable&&Number.isInteger(count)&&count>=0;
    const state=!available?'unavailable':count>0?'ready':'empty';
    open.dataset.videoState=state;
    counter.textContent=available?String(count):'—';
    open.setAttribute('aria-label',available?
      'Abrir archivos clínicos del paciente: '+count+' archivo'+(count===1?'':'s'):
      'Abrir videocistoscopías: recuento no disponible. Consultar Recepción.');
    counter.title=available?'Archivos de esta ficha':'No se pudo consultar el catálogo';
    label.textContent=available?'🎥 Videocistoscopías ('+count+')':'🎥 Videocistoscopías';
  }
  open.dataset.videoState='loading';
  counter.textContent='…';

  const viewer=document.createElement('aside');
  viewer.className='cp-video-gallery-viewer';
  viewer.setAttribute('aria-label','Reproductor grande de videocistoscopía');
  const viewerHead=document.createElement('div');
  viewerHead.className='cp-video-gallery-viewer-head';
  const viewerTitle=document.createElement('strong');
  viewerTitle.className='cp-video-gallery-viewer-title';
  viewerTitle.textContent='Selecciona una videocistoscopía';
  const fullscreen=document.createElement('button');
  fullscreen.type='button';fullscreen.textContent='⛶ Pantalla completa';
  fullscreen.className='cp-video-gallery-fullscreen';fullscreen.hidden=true;
  viewerHead.append(viewerTitle,fullscreen);
  const nativeButton=document.createElement('button');
  nativeButton.type='button';nativeButton.className='cp-video-gallery-fullscreen';
  nativeButton.textContent='Abrir en Windows';nativeButton.hidden=true;
  nativeButton.style.cssText='font-weight:700;color:#145da0';
  const vlcButton=document.createElement('button');
  vlcButton.type='button';vlcButton.className='cp-video-gallery-fullscreen';
  vlcButton.textContent='Reproducir con VLC';vlcButton.hidden=true;
  vlcButton.style.cssText='font-weight:700;color:#145da0';
  viewerHead.append(vlcButton,nativeButton);
  const viewerMeta=document.createElement('p');
  viewerMeta.className='cp-video-gallery-viewer-meta';
  viewerMeta.textContent='Elige un video de la galería para reproducirlo.';
  const stage=document.createElement('div');
  stage.className='cp-video-gallery-stage';
  const placeholder=document.createElement('div');
  placeholder.className='cp-video-gallery-placeholder';
  placeholder.textContent='▶';
  const bigPlay=document.createElement('button');
  bigPlay.className='cp-video-gallery-big-play';
  bigPlay.type='button';
  bigPlay.setAttribute('aria-label','Reproducir o pausar');
  bigPlay.textContent='▶';
  bigPlay.hidden=true;
  stage.append(placeholder,bigPlay);
  viewer.append(viewerHead,viewerMeta,stage);
  host.append(viewer);


  // The native video surface is leased only while the exact player is visible.
  function prepareVlcStage(player,message='Preparando video…'){
    if(!player._vlcPlaceholder){
      const anchor=document.createElement('div');
      anchor.className='cp-vlc-stage-anchor';anchor.style.cssText='width:100%;height:100%;min-height:0;background:#102536;border-radius:8px;grid-area:1/1;flex:1 1 auto;align-self:stretch;box-sizing:border-box;display:grid;place-items:center;color:#dceaf5;font-size:15px;font-weight:600;text-align:center;padding:12px;';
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

  const html5Button=document.createElement('button');
  html5Button.type='button';html5Button.className='cp-video-gallery-fullscreen';html5Button.textContent='Reproductor anterior';html5Button.hidden=true;viewerHead.append(html5Button);

  const cacheButton=document.createElement('button');
  cacheButton.type='button';cacheButton.className='cp-video-gallery-fullscreen';cacheButton.textContent='Copia completa';cacheButton.hidden=true;viewerHead.append(cacheButton);

  async function recoverVlcLauncher(button,detail,stillActive){
    if(button.disabled||!stillActive())return;
    if(!window.confirm('Descargar el launcher oficial 1.0.11 desde Historia Clínica? Puedes continuar trabajando mientras se descarga. No se instalará hasta que lo autorices y cierres Historia.'))return;
    button.disabled=true;
    const request=async(action)=>{
      const response=await fetch('/api/clinical-vlc/launcher-recovery/'+action,{method:'POST',cache:'no-store',headers:{'X-Clinical-Launcher-Recovery':'1'}});
      const data=await response.json().catch(()=>({}));
      if(!response.ok)throw Error(data.detail||'No se pudo preparar la actualización');return data;
    };
    try{
      let result=await request('begin');
      while(stillActive()&&result.state==='downloading'){
        detail.textContent='Descargando launcher verificado · '+Math.floor(100*result.bytes/result.total)+'%';
        await new Promise(resolve=>setTimeout(resolve,800));
        if(!stillActive())return;
        result=await request('status');
      }
      if(!stillActive())return;
      if(result.state==='waiting-close'){detail.textContent='Guarda la atención y cierra Historia normalmente para actualizar.';return;}
      if(result.state!=='ready')throw Error(result.error||'Actualización no disponible');
      detail.textContent='Launcher descargado y verificado. Listo para instalar.';
      if(!window.confirm('El launcher oficial está verificado. Guarda cualquier atención pendiente antes de continuar. Después de aceptar, cierra Historia normalmente; Windows puede pedir autorización de administrador. ¿Preparar instalación?'))return;
      await request('install');
      if(stillActive())detail.textContent='Actualización preparada. Cierra Historia normalmente; acepta el permiso de Windows si aparece.';
    }catch(error){if(stillActive())detail.textContent=String(error.message||'No se pudo actualizar el launcher');}
    finally{button.disabled=false;}
  }
  const recoveryButton=document.createElement('button');
  recoveryButton.type='button';recoveryButton.className='cp-video-gallery-fullscreen';recoveryButton.textContent='Actualizar launcher';recoveryButton.hidden=true;viewerHead.append(recoveryButton);

  function stopPlayer(){
    activePhoto?.remove();activePhoto=null;activePhotoNav?.remove();activePhotoNav=null;
    stage.classList.remove('cp-photo-mode');
    if(activeVideo){
      activeVideo._vlcRequest=(activeVideo._vlcRequest||0)+1;
      removeVlcStage(activeVideo);
      activeVideo.pause();
      activeVideo.removeAttribute('src');
      const source=activeVideo.querySelector('source');
      if(source)source.removeAttribute('src');
      activeVideo.load();
      activeVideo.remove();
    }
    activeVideo=null;activeId=null;activeCanvasCapture=false;
    if(activeCard){activeCard.classList.remove('is-selected');activeCard.setAttribute('aria-pressed','false');}
    activeCard=null;
    fullscreen.hidden=true;
    nativeButton.hidden=true;nativeButton.disabled=false;
    html5Button.hidden=true;cacheButton.hidden=true;cacheButton.disabled=false;recoveryButton.hidden=true;
    vlcButton.hidden=true;vlcButton.disabled=false;
    bigPlay.hidden=true;
    bigPlay.textContent='▶';
    placeholder.hidden=false;
    viewerTitle.textContent='Selecciona una videocistoscopía';
    viewerMeta.textContent='Elige un video de la galería para reproducirlo.';
  }
  dialog.addEventListener('close',stopPlayer);
  dialog.addEventListener('cancel',()=>stopPlayer());

  function formatDuration(seconds){
    if(!Number.isFinite(seconds)||seconds<0)return '';
    const whole=Math.round(seconds);
    return String(Math.floor(whole/60)).padStart(2,'0')+':'+String(whole%60).padStart(2,'0');
  }
  function capturePreview(video,videoId){
    if(previewById.has(videoId)||activeCanvasCapture||!video.videoWidth||!video.videoHeight)return;
    activeCanvasCapture=true;
    try{
      const canvas=document.createElement('canvas');
      canvas.width=320;canvas.height=180;
      const ctx=canvas.getContext('2d');
      if(!ctx)return;
      ctx.fillStyle='#0c1925';ctx.fillRect(0,0,320,180);
      const scale=Math.min(320/video.videoWidth,180/video.videoHeight);
      const w=video.videoWidth*scale,h=video.videoHeight*scale;
      ctx.drawImage(video,(320-w)/2,(180-h)/2,w,h);
      const image=canvas.toDataURL('image/jpeg',0.68);
      previewById.set(videoId,image);
      document.querySelectorAll('[data-video-thumb="'+videoId+'"]').forEach(thumb=>{
        thumb.style.backgroundImage='url('+JSON.stringify(image)+')';
        thumb.classList.add('has-preview');
      });
    }catch(_ignored){
      // Canvas snapshot unsupported: leave the lightweight visual placeholder.
    }finally{activeCanvasCapture=false;}
  }

  async function openVerifiedWindows(item,button,detail,stillActive,engine='windows',player=null){
    if(button.disabled||!stillActive())return;
    const generation=player?(player._vlcRequest=(player._vlcRequest||0)+1):0;
    const originalActive=stillActive;
    stillActive=()=>originalActive()&&(!player||player._vlcRequest===generation);
    const wantsVlc=engine!=='windows';
    if(player&&wantsVlc){player._stopInline?.();prepareVlcStage(player);player.removeAttribute('src');player.querySelector('source')?.removeAttribute('src');player.load();if(player===activeVideo){bigPlay.hidden=true;fullscreen.hidden=true;}}
    button.disabled=true;
    const videoId=encodeURIComponent(item.id);
    const request=async(path,method='GET')=>{
      const response=await fetch(url+path+'/'+videoId,{method,cache:'no-store',headers:{Accept:'application/json'}});
      const data=await response.json().catch(()=>({}));
      if(!response.ok||data.ok===false)throw Error(data.detail||data.error||'No se pudo acceder a la copia local');
      return data;
    };
    function attachInline(grant,progressive){
      if(!grant.available||!stillActive())return false;
      player._stopInline?.();
      player._stopInline=inlineVlc(player,grant.ticket,stillActive,status=>{
        if(!stillActive())return;
        if(player===activeVideo){bigPlay.hidden=true;fullscreen.hidden=true;}
        detail.textContent=status==='playing'?(progressive?'VLC · reproducción progresiva por LAN':'VLC · copia completa verificada'):
          status==='buffering'?'VLC · cargando búfer por LAN…':
          'Visor detenido. Reintenta VLC o selecciona Copia completa.';
      });
      return !!player._stopInline;
    }
    try{
      if(engine==='vlc'&&player&&window.__clinicalVlcStream===1){
        detail.textContent='Conectando con Recepción · reproducción progresiva…';
        player._vlcPlaceholder.textContent='Preparando búfer de video…';
        const grant=await request('/stream-vlc','POST');
        if(!stillActive())return;
        if(attachInline(grant,true))return;
        // No local engine: retain the established automatic download and verified copy route.
        if(grant.available)throw Error('No se pudo iniciar la transmisión. Selecciona Copia completa.');
      }
      detail.textContent=engine==='vlc'&&window.__clinicalVlcStream!==1?'Launcher anterior · usando copia completa. Actualiza el launcher desde esta ventana.':'Preparando copia original por la red local…';
      let data=await request('/prepare','POST');
      const until=Date.now()+15*60*1000;
      while(stillActive()&&data.state==='downloading'&&Date.now()<until){
        const n=Number(data.downloaded_bytes)||0,total=Number(data.total_bytes)||0;
        const pct=total?Math.min(100,Math.round(n/total*100)):0;
        detail.textContent='Copiando a la PC del doctor · '+pct+'% · '+(n/1048576).toFixed(1)+' MB';
        if(player?._vlcPlaceholder)player._vlcPlaceholder.textContent='Preparando video… '+pct+'%';
        await new Promise(resolve=>setTimeout(resolve,500));
        if(!stillActive())return;
        data=await request('/cache-status');
      }
      if(!stillActive())return;
      if(data.state!=='ready')throw Error(data.error||'La copia no se completó. Reintenta cuando Recepción esté disponible.');
      detail.textContent='Verificando integridad e iniciando '+(wantsVlc?'el motor VLC…':'Windows…');
      if(wantsVlc&&player&&window.__clinicalVlcInline){
        const grant=await request('/inline-vlc','POST');
        if(!stillActive())return;
        if(attachInline(grant,false))return;
      }
      const opened=await request(wantsVlc?'/open-vlc':'/open-windows','POST');
      if(stillActive()&&player?._vlcPlaceholder)player._vlcPlaceholder.textContent=opened.installing?'Descargando motor VLC…':'Reproducción en ventana nativa';
      if(stillActive())detail.textContent=wantsVlc?(opened.installing?'Preparando motor VLC automáticamente. Consulta la ventana de progreso.':'Motor VLC iniciado · original verificado, sin conversiones.'):'Original verificado · abierto en el reproductor de Windows de esta PC.';
    }catch(error){if(stillActive()){detail.textContent=String(error.message||'No se pudo abrir el original');if(player?._vlcPlaceholder)player._vlcPlaceholder.textContent='VLC no disponible · elige una alternativa';}}
    finally{button.disabled=false;}
  }

  // Every card belongs to the catalogue of this exact patient.
  function photoGalleryItems(selected,items){
    if(!selected||!items.some(x=>x.id===selected.id))return [];
    return selected.study?.id?items.filter(x=>x.study?.id===selected.study.id):items.filter(x=>!x.study?.id);
  }
  function photoNavigation(items,selected,onPick){
    const nav=document.createElement('div');nav.className='cp-photo-navigation';
    const index=items.findIndex(x=>x.id===selected.id);
    const prev=studyButton('‹ Anterior',()=>{if(index>0)onPick(items[index-1]);});
    const next=studyButton('Siguiente ›',()=>{if(index+1<items.length)onPick(items[index+1]);});
    prev.disabled=index<=0;next.disabled=index>=items.length-1;
    const count=studyEl('strong','',String(index+1)+' de '+items.length);
    const expand=studyButton('⛶ Ampliar',()=>{
      const area=nav.previousElementSibling;
      if(document.fullscreenElement)document.exitFullscreen?.().catch(()=>{});
      else area?.requestFullscreen?.().catch(()=>{});
    });
    nav.append(prev,count,next,expand);return nav;
  }
  function selectPhoto(item,card){
    const photos=photoGalleryItems(item,clinicalImages);
    if(!photos.length)return;
    stopPlayer();
    activeCard=card||Array.from(list.children).find(x=>x.dataset.photoId===item.id);
    if(activeCard){activeCard.classList.add('is-selected');activeCard.setAttribute('aria-pressed','true');}
    viewerTitle.textContent='Galería fotográfica · '+videoDate(item);
    viewerMeta.textContent='Fotografía original · Red LAN · '+(photos.findIndex(x=>x.id===item.id)+1)+' de '+photos.length;
    placeholder.hidden=true;bigPlay.hidden=true;
    stage.classList.add('cp-photo-mode');
    const image=studyEl('img','cp-gallery-full-photo');image.alt='Fotografía clínica original';
    image.onerror=()=>{if(activePhoto===image)viewerMeta.textContent='No se pudo cargar la fotografía. Comprueba Recepción.';};
    activePhoto=image;stage.prepend(image);image.src=url+'/image/'+encodeURIComponent(item.id);
    activePhotoNav=photoNavigation(photos,item,next=>selectPhoto(next));
    stage.after(activePhotoNav);
    activePhotoNav.dataset.photoIndex=String(photos.findIndex(x=>x.id===item.id));
    activePhotoNav._move=step=>{const index=photos.findIndex(x=>x.id===item.id)+step;if(index>=0&&index<photos.length)selectPhoto(photos[index]);};
  }
  function selectVideo(item,card){
    if(activeId===item.id&&activeVideo){
      if(!activeVideo._html5Enabled)return;
      if(activeVideo.paused)activeVideo.play().catch(()=>{bigPlay.hidden=false;});
      else activeVideo.pause();
      return;
    }
    stopPlayer();
    const when=String(item.recorded_at||'').slice(0,16).replace('T',' ');
    const title='Videocistoscopía '+(when||'sin fecha');
    const mb=(Math.max(0,Number(item.size_bytes)||0)/1048576).toFixed(1);
    activeId=item.id;
    activeCard=card;
    card.classList.add('is-selected');
    card.setAttribute('aria-pressed','true');
    viewerTitle.textContent=title;
    viewerMeta.textContent=mb+' MB · '+(when||'Grabación clínica')+' · Recepción (LAN)';
    nativeButton.hidden=false;vlcButton.hidden=false;html5Button.hidden=false;cacheButton.hidden=false;
    recoveryButton.hidden=window.__clinicalVlcStream===1;
    recoveryButton.onclick=()=>recoverVlcLauncher(recoveryButton,viewerMeta,()=>dialog.open&&activeId===item.id);
    nativeButton.onclick=()=>{if(activeVideo){activeVideo._vlcRequest=(activeVideo._vlcRequest||0)+1;activeVideo._stopInline?.();activeVideo.pause();}openVerifiedWindows(item,nativeButton,viewerMeta,()=>dialog.open&&activeId===item.id);};
    vlcButton.onclick=()=>{if(activeVideo){activeVideo.pause();openVerifiedWindows(item,vlcButton,viewerMeta,()=>dialog.open&&activeId===item.id,'vlc',activeVideo);}};
    const player=document.createElement('video');
    player.className='cp-video-gallery-player';
    player.controls=true;
    player.preload='none';
    player.playsInline=true;
    player.setAttribute('aria-label','Reproducir '+title);
    const source=document.createElement('source');
    source.type='video/mp4';
    player.append(source);
    cacheButton.onclick=()=>openVerifiedWindows(item,cacheButton,viewerMeta,()=>dialog.open&&activeVideo===player,'vlc-cache',player);
    html5Button.onclick=()=>{
      if(activeVideo!==player)return;
      player._vlcRequest=(player._vlcRequest||0)+1;
      enableHtml5Stage(player);
      source.src=url+'/play/'+encodeURIComponent(item.id);
      fullscreen.hidden=false;player.load();player.play().catch(()=>{bigPlay.hidden=false;});
    };
    player.addEventListener('loadedmetadata',()=>{
      if(activeVideo!==player)return;
      durationById.set(item.id,player.duration);
      const badge=card.querySelector('.cp-video-card-duration');
      if(badge){badge.textContent=formatDuration(player.duration)||'▶';}
    });
    player.addEventListener('loadeddata',()=>{if(activeVideo===player)capturePreview(player,item.id);});
    player.addEventListener('timeupdate',()=>{
      if(activeVideo===player&&!previewById.has(item.id)&&player.currentTime>0.15)capturePreview(player,item.id);
    });
    player.addEventListener('play',()=>{if(activeVideo===player&&player._html5Enabled){bigPlay.hidden=true;bigPlay.textContent='Ⅱ';}});
    player.addEventListener('pause',()=>{if(activeVideo===player&&player._html5Enabled){bigPlay.hidden=false;bigPlay.textContent='▶';}});
    player.addEventListener('ended',()=>{if(activeVideo===player&&player._html5Enabled){bigPlay.hidden=false;bigPlay.textContent='▶';}});
    player.addEventListener('error',()=>{
      if(activeVideo!==player||!player._html5Enabled)return;
      viewerMeta.textContent=[3,4].includes(player.error?.code)?'El visor no decodifica esta grabación. Pulsa Reproducir con VLC para reproducir el original verificado.':'No se pudo reproducir por LAN. Puedes intentar Abrir en Windows con una copia verificada.';
      nativeButton.hidden=false;
      bigPlay.hidden=false;bigPlay.textContent='▶';
    });
    activeVideo=player;
    placeholder.hidden=true;
    bigPlay.hidden=true;
    fullscreen.hidden=true;
    stage.prepend(player);prepareVlcStage(player);
    openVerifiedWindows(item,vlcButton,viewerMeta,()=>dialog.open&&activeVideo===player,'vlc',player);
  }

  bigPlay.addEventListener('click',()=>{
    if(!activeVideo||!activeVideo._html5Enabled)return;
    if(activeVideo.paused)activeVideo.play().catch(()=>{bigPlay.hidden=false;});
    else activeVideo.pause();
  });
  fullscreen.addEventListener('click',()=>{
    if(!document.fullscreenElement&&stage.requestFullscreen)stage.requestFullscreen().catch(()=>{});
    else if(document.fullscreenElement&&document.exitFullscreen)document.exitFullscreen().catch(()=>{});
  });
  dialog.addEventListener('keydown',event=>{
    if(activePhoto&&activePhotoNav&&['ArrowLeft','ArrowRight'].includes(event.key)){
      event.preventDefault();activePhotoNav._move(event.key==='ArrowLeft'?-1:1);return;
    }
    if(!activeVideo||!activeVideo._html5Enabled||event.code!=='Space')return;
    const tag=document.activeElement?.tagName||'';
    if(['BUTTON','INPUT','TEXTAREA','SELECT','VIDEO'].includes(tag))return;
    event.preventDefault();
    if(activeVideo.paused)activeVideo.play().catch(()=>{});
    else activeVideo.pause();
  });

  function makeCard(item,index){
    const when=String(item.recorded_at||'').slice(0,16).replace('T',' ');
    const button=document.createElement('button');
    button.type='button';
    button.className='cp-video-gallery-card';
    button.dataset.videoId=item.id;
    button.setAttribute('aria-pressed','false');
    button.setAttribute('aria-label','Abrir videocistoscopía '+(when||'#'+(index+1)));
    const thumbnail=document.createElement('span');
    thumbnail.className='cp-video-card-thumbnail';
    thumbnail.dataset.videoThumb=item.id;
    if(previewById.has(item.id)){
      thumbnail.style.backgroundImage='url('+JSON.stringify(previewById.get(item.id))+')';
      thumbnail.classList.add('has-preview');
    }
    const icon=document.createElement('span');
    icon.className='cp-video-card-play-icon';icon.textContent='▶';
    const duration=document.createElement('span');
    duration.className='cp-video-card-duration';
    duration.textContent=formatDuration(durationById.get(item.id))||'VIDEO';
    thumbnail.append(icon,duration);
    const info=document.createElement('span');info.className='cp-video-card-info';
    const name=document.createElement('strong');
    name.textContent='Videocistoscopía '+(when||'#'+(index+1));
    const meta=document.createElement('small');
    meta.textContent=(Math.max(0,Number(item.size_bytes)||0)/1048576).toFixed(1)+' MB · '+(when||'Fecha no disponible');
    info.append(name,meta);
    button.append(thumbnail,info);
    button.addEventListener('click',()=>selectVideo(item,button));
    return button;
  }


  // A study is an explicit membership, never guessed from timestamps.
  // Separate native modal, no external browser, no prefetch of MP4 bytes.
  const studyDialog=document.createElement('dialog');
  studyDialog.className='cp-study-dialog';
  studyDialog.setAttribute('aria-label','Estudio clínico');
  document.body.append(studyDialog);
  let studyPlayer=null,studyFrame=null,studyOpener=null,studyPhotoNav=null;
  function studyEl(tag,cls='',text=''){
    const node=document.createElement(tag);if(cls)node.className=cls;if(text)node.textContent=text;return node;
  }
  function studyButton(label,action){
    const b=studyEl('button','cp-study-button',label);b.type='button';b.onclick=action;return b;
  }
  function stopStudyMedia(){
    studyPhotoNav?.remove();studyPhotoNav=null;
    if(studyPlayer){studyPlayer._vlcRequest=(studyPlayer._vlcRequest||0)+1;removeVlcStage(studyPlayer);studyPlayer._nativeActions?.remove();studyPlayer.pause();studyPlayer.removeAttribute('src');studyPlayer.load();studyPlayer=null;}
    if(studyFrame){studyFrame.removeAttribute('src');studyFrame=null;}
  }
  studyDialog.addEventListener('keydown',event=>{if(studyPhotoNav&&['ArrowLeft','ArrowRight'].includes(event.key)){event.preventDefault();studyPhotoNav._move(event.key==='ArrowLeft'?-1:1);}});
  studyDialog.addEventListener('close',()=>{stopStudyMedia();studyDialog.replaceChildren();if(studyOpener?.isConnected)studyOpener.focus();studyOpener=null;});
  function openStudy(study,onlyImage=null){
    if(studyDialog.open)studyDialog.close();
    stopPlayer();stopStudyMedia();
    const matches=x=>x.study?.id===study?.id;
    const videos=onlyImage?[]:catalogVideos.filter(matches);
    const photos=onlyImage?photoGalleryItems(onlyImage,clinicalImages):clinicalImages.filter(matches);
    const docs=onlyImage?[]:clinicalDocuments.filter(matches);
    studyOpener=document.activeElement;
    const header=studyEl('header','cp-study-head');
    const title=studyEl('div');
    title.append(studyEl('h2','',onlyImage?'Galería fotográfica':'Estudio de '+study.title),studyEl('p','',onlyImage?videoDate(onlyImage):videoDate({recorded_at:study.performed_at})+' · '+videos.length+' videos · '+photos.length+' imágenes · '+docs.length+' documentos'));
    header.append(title,studyButton('Cerrar ×',()=>studyDialog.close()));
    const content=studyEl('div','cp-study-content');
    const media=studyEl('section','cp-study-section'),stage=studyEl('div','cp-study-stage');
    const detail=studyEl('p','cp-study-note','Selecciona un archivo para visualizarlo.');
    media.append(studyEl('h3','','Visualización'),stage,detail);
    stage.append(studyEl('span','cp-study-placeholder','Selecciona un video, imagen o documento'));
    const photoCards=new Map();
    function clearStage(){stopStudyMedia();stage.classList.remove('cp-photo-mode');stage.replaceChildren();for(const card of photoCards.values()){card.classList.remove('is-selected');card.setAttribute('aria-pressed','false');}}
    function showVideo(item){
      clearStage();const player=document.createElement('video');
      player.controls=true;player.playsInline=true;player.preload='none';
      const html5=studyButton('Reproductor anterior',()=>{if(studyPlayer!==player)return;player._vlcRequest=(player._vlcRequest||0)+1;enableHtml5Stage(player);player.src=url+'/play/'+encodeURIComponent(item.id);player.play().catch(()=>{});});
      const external=studyButton('Abrir en Windows',()=>{player._vlcRequest=(player._vlcRequest||0)+1;player._stopInline?.();player.pause();openVerifiedWindows(item,external,detail,()=>studyDialog.open&&studyPlayer===player);});
      external.style.cssText='font-weight:700;color:#145da0;flex-shrink:0';
      const actions=studyEl('div','cp-study-note');actions.style.cssText='display:flex;justify-content:center;padding:6px';const vlc=studyButton('Reproducir con VLC',()=>{player.pause();openVerifiedWindows(item,vlc,detail,()=>studyDialog.open&&studyPlayer===player,'vlc',player);});
      vlc.style.cssText='font-weight:700;color:#145da0;flex-shrink:0';actions.style.gap='8px';const cached=studyButton('Copia completa',()=>openVerifiedWindows(item,cached,detail,()=>studyDialog.open&&studyPlayer===player,'vlc-cache',player));actions.style.flexWrap='wrap';actions.append(vlc,cached,external,html5);
      if(window.__clinicalVlcStream!==1){const recover=studyButton('Actualizar launcher',()=>recoverVlcLauncher(recover,detail,()=>studyDialog.open&&studyPlayer===player));actions.append(recover);}
      player.onerror=()=>{if(!player._html5Enabled)return;detail.textContent=[3,4].includes(player.error?.code)?'El visor no decodifica este video. Pulsa Reproducir con VLC para ver el original verificado.':'No se pudo reproducir por LAN. Prueba Abrir en Windows con una copia verificada.';};
      player.onloadedmetadata=()=>{if(!player._html5Enabled)return;detail.textContent='Video original · '+player.videoWidth+' × '+player.videoHeight+' · Red LAN';};
      studyPlayer=player;stage.append(player);stage.after(actions);player._nativeActions=actions;
      prepareVlcStage(player);
      openVerifiedWindows(item,vlc,detail,()=>studyDialog.open&&studyPlayer===player,'vlc',player);
    }
    function showPhoto(item){
      clearStage();stage.classList.add('cp-photo-mode');const image=studyEl('img','cp-gallery-full-photo');image.alt='Fotografía clínica original';
      image.onerror=()=>{if(image.isConnected)detail.textContent='No se pudo cargar la fotografía. Comprueba Recepción.';};
      image.src=url+'/image/'+encodeURIComponent(item.id);stage.append(image);
      const index=photos.findIndex(x=>x.id===item.id);
      detail.textContent='Fotografía original · Red LAN · '+(index+1)+' de '+photos.length;
      const card=photoCards.get(item.id);if(card){card.classList.add('is-selected');card.setAttribute('aria-pressed','true');}
      studyPhotoNav=photoNavigation(photos,item,showPhoto);stage.after(studyPhotoNav);
      studyPhotoNav._move=step=>{if(index+step>=0&&index+step<photos.length)showPhoto(photos[index+step]);};
    }
    function showDocument(doc,print=false){
      clearStage();const frame=studyEl('iframe');frame.title=doc.label;
      // URLs are constructed by the verified local patient document resolver.
      frame.src=print?doc.print_url:doc.preview_url;studyFrame=frame;stage.append(frame);
      detail.textContent=doc.signed?'PDF original firmado · Usa el botón de impresión del visor.':'Documento guardado sin firma electrónica.';
    }
    const aside=studyEl('div','cp-study-files');
    if(videos.length){
      const section=studyEl('section','cp-study-section');section.append(studyEl('h3','','Videos del estudio'));
      const grid=studyEl('div','cp-study-grid');
      videos.forEach((item,i)=>{const b=studyButton('▶ Video '+(i+1),()=>showVideo(item));b.classList.add('cp-study-video-card');grid.append(b);});section.append(grid);aside.append(section);
    }
    if(photos.length){
      const section=studyEl('section','cp-study-section');section.append(studyEl('h3','','Galería fotográfica'));
      const grid=studyEl('div','cp-study-grid');
      photos.forEach((image,i)=>{const b=studyButton('',()=>showPhoto(image));b.classList.add('cp-study-photo-card');b.setAttribute('aria-pressed','false');photoCards.set(image.id,b);const img=studyEl('img');img.alt='Imagen '+(i+1);img.loading='lazy';img.decoding='async';img.onerror=()=>img.remove();img.src=url+'/image/'+encodeURIComponent(image.id);b.append(img,studyEl('span','','Imagen '+(i+1)));grid.append(b);});section.append(grid);aside.append(section);
    }
    if(docs.length){
      const section=studyEl('section','cp-study-section');section.append(studyEl('h3','','Documentos del estudio'));
      for(const doc of docs){
        const row=studyEl('article','cp-study-document');const copy=studyEl('div');
        copy.append(studyEl('strong','',doc.label),studyEl('small','',doc.signed?'Firmado electrónicamente':'Guardado · sin firma'));
        row.append(copy,studyButton('Ver',()=>showDocument(doc)),studyButton('Imprimir',()=>showDocument(doc,true)));section.append(row);
      }
      aside.append(section);
    }
    if(!videos.length&&!photos.length&&!docs.length)aside.append(studyEl('p','cp-study-note','No hay archivos disponibles en este estudio.'));
    content.append(media,aside);studyDialog.replaceChildren(header,content);studyDialog.showModal();
    if(onlyImage)showPhoto(onlyImage);
    else if(videos.length)showVideo(videos[0]);
    else if(photos.length)showPhoto(photos[0]);
    else if(docs.length)showDocument(docs[0]);
  }

  // Merge only presentation: the original consultation cards keep their content
  // and order. Videos stay in Reception and are never copied to clinical SQLite.
  function stampKey(rawValue, separateTime=''){
    const raw=String(rawValue||'').trim();
    const iso=/^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ](\d{1,2}):(\d{2}))?/.exec(raw);
    const dmy=/^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:\s+(\d{1,2}):(\d{2}))?/.exec(raw);
    const match=iso||dmy;
    if(!match)return '';
    const year=Number(iso?iso[1]:dmy[3]);
    const month=Number(iso?iso[2]:dmy[2]);
    const day=Number(iso?iso[3]:dmy[1]);
    const extraTime=/^(\d{1,2}):(\d{2})/.exec(String(separateTime||'').trim());
    const hour=Number((extraTime&&extraTime[1])||match[4]||0);
    const minute=Number((extraTime&&extraTime[2])||match[5]||0);
    const check=new Date(Date.UTC(year,month-1,day));
    if(check.getUTCFullYear()!==year||check.getUTCMonth()+1!==month||
       check.getUTCDate()!==day||hour>23||minute>59)return '';
    return String(year).padStart(4,'0')+
      String(month).padStart(2,'0')+String(day).padStart(2,'0')+
      String(hour).padStart(2,'0')+String(minute).padStart(2,'0');
  }

  function videoDate(item){
    const key=stampKey(item.recorded_at);
    if(!key)return 'Sin fecha registrada';
    return key.slice(6,8)+'/'+key.slice(4,6)+'/'+key.slice(0,4);
  }

  function visibleInSearch(item){
    const term=(new URLSearchParams(window.location.search).get('histq')||'')
      .normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
    if(!term)return true;
    const raw=String(item.recorded_at||'');
    const searchable=('videocistoscopia video grabacion '+(item.study?.title||'')+' '+raw+' '+videoDate(item))
      .normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
    return searchable.includes(term);
  }

  function entryKey(entry){
    if(entry.classList.contains('cp-video-timeline-entry'))
      return entry.dataset.videoTimestamp||'';
    const date=entry.querySelector('.legacy-segment-date > strong');
    const time=entry.querySelector('.legacy-segment-date > time');
    return stampKey(date?.textContent,time?.textContent);
  }

  function makeTimelineEntry(item){
    const row=document.createElement('section');
    row.className='legacy-segment compact cp-flat-history-entry cp-video-timeline-entry';
    row.dataset.videoTimestamp=stampKey(item.recorded_at);
    const heading=document.createElement('div');
    heading.className='legacy-segment-date';
    const date=document.createElement('strong');
    date.textContent=videoDate(item);
    const clock=document.createElement('time');
    const found=/[T ](\d{2}:\d{2})/.exec(String(item.recorded_at||''));
    if(found)clock.textContent=found[1];
    heading.append(date,clock);
    const origin=document.createElement('small');
    origin.textContent=item.study?'Estudio clínico · Archivo de Recepción':item.kind==='image'?'Fotografía clínica · Archivo de Recepción':'Videocistoscopía · Archivo de Recepción';
    const body=document.createElement('div');
    body.className='cp-video-timeline-body';
    const thumb=document.createElement('div');
    thumb.className='cp-video-timeline-thumb';
    thumb.dataset.videoThumb=item.id;
    const playIcon=document.createElement('span');
    playIcon.textContent=item.kind==='image'?'▧':'▶';
    thumb.append(playIcon);
    if(previewById.has(item.id)){
      thumb.style.backgroundImage='url('+JSON.stringify(previewById.get(item.id))+')';
      thumb.classList.add('has-preview');
    }
    const info=document.createElement('div');
    info.className='cp-video-timeline-info';
    const title=document.createElement('strong');
    title.textContent=item.study?'Estudio de '+item.study.title:item.kind==='image'?'Fotografía clínica':'Grabación de cistoscopía';
    const meta=document.createElement('small');
    const mb=(Math.max(0,Number(item.size_bytes)||0)/1048576).toFixed(1);
    meta.textContent=item.study?((item.studyCount||0)+' video(s) · '+(item.imageCount||0)+' imagen(es) · '+(item.documentCount||0)+' documento(s)'):mb+' MB · Original disponible en Recepción (LAN)';
    info.append(title,meta);
    // Toda la tarjeta se comporta como botón accesible, sin controles
    // anidados ni llamadas adicionales al catálogo de Recepción.
    row.setAttribute('role','button');
    row.tabIndex=0;
    row.setAttribute('aria-label',(item.study?'Abrir estudio clínico del ':item.kind==='image'?'Ver fotografía del ':'Reproducir videocistoscopía del ')+videoDate(item));
    const openRecording=()=>{
      if(item.study){openStudy(item.study);return;}
      if(item.kind==='image'){openStudy(null,item);return;}
      pendingId=item.id;
      // El botón del encabezado abre el modal nativo y preserva el foco.
      // Si el catálogo ya se consultó, seleccionar inicia la reproducción
      // inmediatamente; si todavía se consulta, load() procesa pendingId.
      open.click();
      if(loaded&&dialog.open){
        const card=Array.from(list.children).find(x=>x.dataset.videoId===item.id);
        if(card){pendingId=null;selectVideo(item,card);}
      }
    };
    row.addEventListener('click',openRecording);
    row.addEventListener('keydown',event=>{
      if(event.key!=='Enter'&&event.key!==' ')return;
      event.preventDefault();
      openRecording();
    });
    body.append(thumb,info);
    row.append(heading,origin,body);
    return row;
  }

  function renderTimeline(videos){
    if(!timeline)return;
    const grouped=new Map(), timelineItems=[];
    for(const item of [...videos,...clinicalImages,...clinicalDocuments]){
      if(!item.study){timelineItems.push(item);continue;}
      const existing=grouped.get(item.study.id);
      if(existing){if(item.kind==='image')existing.imageCount++;else if(item.kind==='document')existing.documentCount++;else existing.studyCount++;continue;}
      const date=new Date(item.study.performed_at);
      const localStamp=Number.isFinite(date.getTime())?new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,19):item.recorded_at;
      const representative={...item,recorded_at:localStamp,studyCount:item.kind==='image'||item.kind==='document'?0:1,imageCount:item.kind==='image'?1:0,documentCount:item.kind==='document'?1:0};
      grouped.set(item.study.id,representative);timelineItems.push(representative);
    }
    const shown=timelineItems.filter(visibleInSearch);
    let wrapper=timeline.querySelector('.cp-flat-history');
    let root=wrapper?.querySelector('.cp-history-content');
    const empty=timeline.querySelector(':scope > .empty');
    if(!root&&shown.length){
      wrapper=document.createElement('article');
      wrapper.className='history-card cp-history-card open cp-flat-history cp-video-only-history';
      root=document.createElement('div');
      root.className='history-content cp-history-content';
      root.style.display='block';
      wrapper.append(root);
      if(empty)empty.hidden=true;
      timeline.append(wrapper);
    }
    if(!root)return;
    const consultationEntries=Array.from(root.children).filter(
      node=>node.classList.contains('cp-flat-history-entry')&&
        !node.classList.contains('cp-video-timeline-entry')
    );
    const videoEntries=shown.map(makeTimelineEntry);
    // Stable chronological merge. Equal dates preserve the clinical order.
    const merged=consultationEntries.concat(videoEntries);
    merged.sort((a,b)=>entryKey(b).localeCompare(entryKey(a)));
    root.replaceChildren(...merged);
    if(!merged.length&&wrapper.classList.contains('cp-video-only-history')){
      wrapper.remove();
      if(empty)empty.hidden=false;
    }
  }

  async function load(force=false){
    if(busy||(loaded&&!force))return;
    busy=true;
    status.textContent='Consultando archivos de Recepción…';
    try{
      const response=await fetch(url,{cache:'no-store',headers:{Accept:'application/json'}});
      const media=(response.headers.get('Content-Type')||'').toLowerCase();
      let data=null;
      if(media.includes('application/json')){
        try{data=await response.json();}catch(_ignored){}
      }
      if(!data||typeof data!=='object'){
        throw new Error(response.ok?
          'Historia devolvió una respuesta inesperada. Actualiza Historia y vuelve a intentarlo.':
          'Historia no pudo consultar las videocistoscopías (HTTP '+response.status+'). Actualiza Historia y pulsa Actualizar.');
      }
      if(!response.ok||!data.ok)throw new Error(data.error||data.detail||'No se pudo consultar Recepción.');
      const videos=(Array.isArray(data.videos)?data.videos:[]).filter(
        item=>item&&typeof item.id==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(item.id)
      );
      clinicalImages=(Array.isArray(data.images)?data.images:[]).filter(item=>item&&typeof item.id==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(item.id)).map(item=>({...item,kind:'image'}));
      catalogVideos=videos;
      clinicalDocuments=(Array.isArray(data.study_documents)?data.study_documents:[]).filter(item=>item&&item.study&&typeof item.id==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(item.id)&&typeof item.preview_url==='string'&&/^\/(api\/firma\/original\/(receta|informe|certificado|reposo)\/[A-Za-z0-9_-]+|recetas\/[A-Za-z0-9_-]+\/vista|informes\/[A-Za-z0-9_-]+\/vista|certificados\/(reposo\/)?[A-Za-z0-9_-]+\/vista)$/.test(item.preview_url)).map(item=>({...item,print_url:item.signed?item.preview_url:item.preview_url+'?print_now=1',kind:'document'}));
      setCount(videos.length+clinicalImages.length);
      if(activeVideo)stopPlayer();
      list.replaceChildren();
      // Reception returns latest-first, but sort to keep visual order stable.
      videos.sort((a,b)=>String(b.recorded_at||'').localeCompare(String(a.recorded_at||'')));
      videos.forEach((item,index)=>list.append(makeCard(item,index)));
      for(const image of clinicalImages){
        const card=document.createElement('button');card.type='button';card.className='cp-video-card cp-video-gallery-card cp-photo-gallery-card';card.dataset.photoId=image.id;
        card.setAttribute('aria-pressed','false');
        const thumb=studyEl('img','cp-photo-card-thumb');thumb.alt='';thumb.loading='lazy';thumb.decoding='async';thumb.src=url+'/image/'+encodeURIComponent(image.id);thumb.onerror=()=>{thumb.removeAttribute('src');thumb.alt='Foto';};
        const info=studyEl('span','cp-photo-card-info');info.append(studyEl('strong','','Fotografía'),studyEl('small','',videoDate(image)+(image.study?' · '+image.study.title:'')));
        card.append(thumb,info);card.onclick=()=>selectPhoto(image,card);
        list.append(card);
      }
      renderTimeline(videos);
      if(pendingId){
        const selected=videos.find(item=>item.id===pendingId);
        const card=Array.from(list.children).find(item=>item.dataset.videoId===pendingId);
        pendingId=null;
        if(selected&&card&&dialog.open)selectVideo(selected,card);
      }
      status.textContent=(videos.length||clinicalImages.length)?
        videos.length+' video(s) · '+clinicalImages.length+' imagen(es) · Selecciona un archivo':
        'Este paciente aún no tiene videocistoscopías guardadas en Recepción.';
      loaded=true;
    }catch(error){
      status.textContent=(error&&error.message)||'No se pudo conectar con Recepción. Pulsa Actualizar para reintentar.';
      if(activeVideo)stopPlayer();
      list.replaceChildren();
      clinicalImages=[];clinicalDocuments=[];catalogVideos=[];
      if(studyDialog.open)studyDialog.close();
      renderTimeline([]);
      pendingId=null;
      loaded=false;
      setCount(null,true);
    }finally{busy=false;}
  }
  open.addEventListener('click',()=>load(false));
  refresh?.addEventListener('click',()=>load(true));
  // Count read on entering a patient chart; no periodic catalogue or video polling.
  load();
})();
