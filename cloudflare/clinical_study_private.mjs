// Isolated clinical portal. Not installed in the live Worker by this draft.
const BASE="/estudio/";
const ID=/^[A-Za-z0-9_-]{32,64}$/;
const TYPES={video:"video/mp4",jpg:"image/jpeg",png:"image/png",bmp:"image/bmp",informe:"application/pdf",receta:"application/pdf",certificado:"application/pdf",reposo:"application/pdf",zip:"application/zip",fotos:"application/zip"};
const MAX=7*86400;
const SAFE={"Cache-Control":"private, no-store, max-age=0","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","X-Robots-Tag":"noindex, nofollow, noarchive","X-Frame-Options":"DENY","Content-Security-Policy":"default-src 'none'; img-src 'self'; media-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"};
const reply=(body,status=200,type="text/html; charset=utf-8",extra={})=>new Response(body,{status,headers:{...SAFE,"Content-Type":type,...extra}});
const deny=()=>reply("Enlace no disponible o caducado",404,"text/plain; charset=utf-8");
const esc=v=>String(v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const css=" *{box-sizing:border-box}body{margin:0;background:#edf4f8;color:#10283c;font:15px/1.45 -apple-system,BlinkMacSystemFont,\"Segoe UI\",Arial,sans-serif}main{max-width:880px;margin:0 auto;padding:14px 16px 30px}header{background:linear-gradient(120deg,#0a2b40,#03546b);padding:19px 16px;text-align:center;color:white;border-radius:0 0 18px 18px}header img{width:min(340px,90%);height:auto;background:#fff;border-radius:9px;padding:6px;display:block;margin:auto}header p{margin:9px 0 0;font-size:12px;letter-spacing:1.4px}.secure{display:flex;gap:7px;justify-content:center;align-items:center;color:#32566d;background:#dceaf2;border-radius:9px;padding:8px;margin:0 0 10px;font-size:13px}.demo{font-size:12px;text-align:center;color:#734a11;background:#fff2d9;padding:6px 10px;border-radius:7px;margin-bottom:12px}h1{font-size:clamp(25px,5.2vw,34px);text-align:center;letter-spacing:-.8px;margin:12px 0 16px;line-height:1.15}h2{font-size:19px;margin:0 0 11px;display:flex;align-items:center;gap:7px;letter-spacing:-.25px}h2 svg{color:#076580;flex:none}.card{background:#fff;border:1px solid #dbe6ed;border-radius:13px;padding:15px;margin:0 0 12px;box-shadow:0 2px 10px #12364b09}.study{background:linear-gradient(100deg,#e5f3fa,#f7fafc);border-color:#cde4ee}.study h2{font-size:26px;margin:0 0 3px}.study p{margin:0;color:#49687b}.stats{display:grid;grid-template-columns:repeat(4,1fr);margin-top:14px;border-top:1px solid #d5e6ef;padding-top:12px;gap:5px}.stats span{display:flex;align-items:center;justify-content:center;gap:4px;font-size:12px;white-space:nowrap}.stats svg{width:18px;color:#076580}.media{display:grid;grid-template-columns: minmax(0,1fr) 160px;gap:12px;align-items:center}video{display:block;width:100%;aspect-ratio:16/9;max-height:420px;background:#0d1a24;border-radius:10px}.side{text-align:center;display:grid;gap:8px}.muted{font-size:12px;color:#577287}.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;border:1px solid #126784;border-radius:8px;padding:10px 12px;font-weight:650;font-size:13px;text-decoration:none;cursor:pointer;text-align:center;min-height:42px}.primary{background:#075c76;color:#fff}.outline{background:white;color:#075c76}.side .btn{min-height:65px;flex-direction:column;line-height:1.25}.photos{display:grid;grid-template-columns:repeat(3,1fr);gap:7px}.photo{display:block;overflow:hidden;border-radius:8px;background:#142b38;aspect-ratio:360/220}.photo img{width:100%;height:100%;object-fit:cover}.tip{margin:9px 0 0;color:#587384;font-size:12px}.document{display:flex;align-items:center;gap:11px;background:#fff;border:1px solid #dbe6ed;border-radius:12px;padding:13px;margin:0 0 10px}.fileicon{display:grid;place-items:center;color:#bd3a43;background:#fff0f1;border-radius:8px;padding:10px;flex:none}.fileicon.receta{color:#15769c;background:#e7f4fc}.fileicon small{font-size:9px;font-weight:bold}.filetext{flex:1;min-width:0}.filetext strong,.filetext span{display:block}.filetext span{font-size:12px;color:#657887;margin-top:3px}.actions{display:flex;gap:7px}.all{display:flex;justify-content:center;align-items:center;gap:12px;text-decoration:none;background:linear-gradient(110deg,#073a50,#08778c);color:#fff;border-radius:11px;padding:16px;margin:15px 0 10px;text-align:center}.all strong,.all small{display:block}.all strong{font-size:17px}.all small{font-size:12px;color:#d4e8ef}.expiry{border-radius:9px;padding:13px;text-align:center;color:#694b1e;background:#fbf2dd;font-size:13px}.expiry strong{display:block}.footer{text-align:center;font-size:12px;color:#667c8b;margin:17px 0}dialog{border:none;padding:13px;border-radius:15px;width:min(94vw,760px);background:#fff;color:#153248}dialog::backdrop{background:#05141bdc}dialog img{display:block;width:100%;margin:10px 0;border-radius:8px}dialog .bar{display:flex;justify-content:space-between;align-items:center}button.btn{font-family:inherit}.close{border:0;background:#e6edf4;border-radius:8px;padding:8px 13px;cursor:pointer}a:focus-visible,button:focus-visible{outline:3px solid #159fc5;outline-offset:3px}@media(max-width:520px){main{padding:10px 11px 25px}header{padding:15px 12px}header img{width:min(280px,90%)}.card{padding:12px}.media{grid-template-columns:1fr}.side .btn{min-height:42px;flex-direction:row}.side{gap:5px}.stats span{font-size:11px;gap:3px}.stats svg{width:15px}.document{flex-wrap:wrap;padding:11px;gap:9px}.document .actions{width:100%;padding-left:0}.actions a{flex:1}.photo{border-radius:6px}h2{font-size:17px}}@media(prefers-reduced-motion:no-preference){.btn:hover,.photo:hover{filter:brightness(.96)}}";
const digest=async s=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(s))),b=>b.toString(16).padStart(2,"0")).join("");
function equal(a,b){if(typeof a!=="string"||typeof b!=="string"||a.length!==b.length)return false;let d=0;for(let i=0;i<a.length;i++)d|=a.charCodeAt(i)^b.charCodeAt(i);return d===0;}
function validated(record,slug,now){
 if(!record||![1,2].includes(record.version)||record.slug!==slug||record.revoked!==false||!Number.isSafeInteger(record.expires_epoch)||record.expires_epoch<=now||record.expires_epoch>now+MAX||(record.version===1?!/^[a-f0-9]{64}$/.test(record.access_digest||""):(slug.length!==43||record.access_mode!=="direct"||Object.hasOwn(record,"access_digest")))||!["Cistoscopia","Ecografía","Estudio clínico"].includes(record.title)||!/^\d{4}-\d{2}-\d{2}$/.test(record.date||"")||!Array.isArray(record.files)||!record.files.length||record.files.length>125)return null;
 const ids=new Set();
 for(const f of record.files){
  if(!f||!ID.test(f.id)||ids.has(f.id)||!Object.hasOwn(TYPES,f.kind)||f.mime!==TYPES[f.kind]||f.key!=="clinical-temp/studies/"+slug+"/"+f.id||!Number.isSafeInteger(f.size)||f.size<1||f.size>2*1024**3)return null;
  ids.add(f.id);
 }
 return record;
}
function document(body){
 return '<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="robots" content="noindex,nofollow"><title>Portal de resultados médicos</title><style>'+css+' header{padding-top:calc(12px + env(safe-area-inset-top,0px));padding-bottom:12px}header img{width:min(245px,82%)}header p{font-size:10px;letter-spacing:1px;margin:6px 0 0}main{padding-left:max(12px,env(safe-area-inset-left));padding-right:max(12px,env(safe-area-inset-right));padding-bottom:calc(24px + env(safe-area-inset-bottom,0px))}@media(max-width:520px){header img{width:min(205px,78%)}h1{font-size:25px}} form{display:grid;gap:12px;max-width:380px;margin:auto}input{font:inherit;padding:12px;border:1px solid #8099ab;border-radius:8px;width:100%}</style><body><header><img src="/estudio/demo/logo.png" alt="Dr. Armando Revelo"><p>ESPECIALISTA EN UROLOGÍA</p></header><main>'+body+'</main></body></html>';
}
function login(path,invalid=false){
 return document('<h1>Portal privado de resultados</h1><section class="card"><h2>Acceso seguro</h2><p>Ingresa el código de acceso entregado por el consultorio.</p>'+(invalid?'<p role="alert">Código incorrecto. Verifica el código con el consultorio.</p>':'')+'<form method="post" action="'+path+'"><label for="code">Código privado</label><input id="code" name="code" type="password" autocomplete="off" maxlength="64" required><button class="btn primary">Consultar mis resultados</button></form></section>');
}
function directEntry(path){
 // Link preview fetches receive only this generic page. A browser opens the
 // results automatically through a same-origin POST, without a password.
 return document('<h1>Portal privado de resultados</h1><section class="card"><h2>Abriendo tus resultados…</h2><p>Acceso privado mediante enlace temporal.</p><form id="direct-entry" method="post" action="'+path+'"><input type="hidden" name="direct" value="1"><button class="btn primary">Consultar mis resultados</button></form></section><script>document.getElementById("direct-entry").submit()</script>');
}
const directSession=slug=>digest("clinical-study-direct-v2|"+slug);
function downloads(files,url){
 if(files.length<2)return "";
 const names={video:"Video",jpg:"Fotografía",bmp:"Fotografía",png:"Fotografía",receta:"Receta",informe:"Informe",certificado:"Certificado",reposo:"Reposo"};
 const counts={};
 const links=files.map(f=>{
   const name=names[f.kind];
   counts[name]=(counts[name]||0)+1;
   return '<li><a download class="btn outline" href="'+url(f)+'?descargar=1">'+name+' '+counts[name]+'</a></li>';
 }).join("");
 return `<section class="card" id="downloads">
 <button type="button" class="all" style="width:100%;border:0;cursor:pointer;margin-top:0" id="batch"><strong>Descargar todos (${files.length})</strong></button>
 <p class="tip">Cada archivo se guarda por separado. Si el navegador pide permiso para descargar varios archivos, elige «Permitir».</p>
 <p role="status" id="batch-status"></p>
 <details><summary style="cursor:pointer">Descargar uno por uno</summary><ul style="list-style:none;padding:0;display:grid;gap:8px">${links}</ul></details>
 </section><script>
 (()=>{
   const box=document.getElementById("downloads"),button=box.querySelector("button"),status=box.querySelector("[role=status]");
   const links=box.querySelectorAll("a[download]");
   let timer=null,index=0;
   function next(){
     links[index++].click();
     status.textContent="Solicitando archivo "+index+" de "+links.length;
     if(index<links.length){timer=setTimeout(next,1000);return;}
     timer=null; index=0;
     button.firstElementChild.textContent="Volver a solicitar todos";
     status.textContent="Revisa las descargas de tu navegador. Si falta algún archivo, descárgalo abajo.";
   }
   button.onclick=()=>{
     if(timer!==null){
       clearTimeout(timer); timer=null;
       button.firstElementChild.textContent="Continuar descargas";
       status.textContent="En pausa. Se solicitaron "+index+" de "+links.length+" archivos.";
       return;
     }
     button.firstElementChild.textContent="Pausar solicitudes";
     next();
   };
 })();
 </script>`;
}
function render(record,path){
 const files=record.files.filter(f=>f.kind!=="zip"&&f.kind!=="fotos"),by=k=>files.filter(f=>f.kind===k),images=files.filter(f=>["jpg","png","bmp"].includes(f.kind)),url=f=>path+"/archivo/"+f.id;
 const button=(f,label)=>'<a class="btn outline" href="'+url(f)+'?descargar=1">'+label+'</a>';
 const onlyDocs=files.some(f=>["informe","receta","certificado","reposo"].includes(f.kind))&&!by("video").length&&!images.length;
 const counts=[[by("video").length,"video","videos"],[images.length,"imagen","imágenes"],[by("informe").length,"informe","informes"],[by("receta").length,"receta","recetas"],[by("certificado").length,"certificado","certificados"],[by("reposo").length,"reposo","reposos"]];
 const stats=counts.filter(([n])=>n).map(([n,s,p])=>"<span>"+n+" "+(n===1?s:p)+"</span>").join("");
 const videos=by("video").map(f=>'<section class="card"><h2>Video del procedimiento</h2><p class="muted">Archivo MP4 original · '+(f.size>=1000000000?(f.size/1000000000).toFixed(2)+" GB":f.size>=1000000?(f.size/1000000).toFixed(1)+" MB":Math.max(1,Math.ceil(f.size/1000))+" KB")+'</p><div class="side"><a class="btn primary" href="'+url(f)+'?descargar=1">Descargar video original</a></div><p class="tip">Guárdalo en tu dispositivo. Si no se reproduce, utiliza VLC u otro reproductor compatible.</p></section>').join("");
 const gallery=images.length?'<section class="card"><h2>Galería fotográfica</h2><div class="media" style="grid-template-columns:1fr"><div class="photos">'+images.map((f,i)=>'<a class="photo" href="'+url(f)+'" data-photo="'+(i+1)+'"><img loading="lazy" src="'+url(f)+'" alt="Imagen '+(i+1)+'"></a>').join("")+'</div></div><p class="tip">Toca cualquier fotografía para ampliarla.</p></section>':'';
 const docs=files.filter(f=>["informe","receta","certificado","reposo"].includes(f.kind)).map(f=>'<article class="document"><div class="fileicon '+f.kind+'">PDF</div><div class="filetext"><strong>'+({receta:"Receta médica",informe:"Informe médico",certificado:"Certificado médico",reposo:"Certificado de reposo"}[f.kind])+'</strong><span>Documento PDF</span></div><div class="actions"><a class="btn outline" href="'+url(f)+'" target="_blank" rel="noopener">Ver</a>'+button(f,"Descargar")+'</div></article>').join("");
 const all=downloads(files,url);
 const date=new Date(record.expires_epoch*1000).toLocaleString("es-EC",{timeZone:"America/Guayaquil",dateStyle:"short",timeStyle:"short"});
 return document('<div class="secure">Portal privado de resultados</div><h1>Mis resultados médicos</h1><section class="card study"><h2>'+(onlyDocs?'Documentos médicos':esc(record.title))+'</h2><p>'+esc(record.date)+'</p><div class="stats" style="display:flex;flex-wrap:wrap;justify-content:space-evenly;gap:9px">'+stats+'</div></section>'+all+videos+gallery+docs+'<div class="expiry"><strong>Disponible hasta '+esc(date)+'</strong>'+(record.version===2?"No comparta este enlace privado.":"No comparta su código ni enlace.")+'</div><p class="footer">Información médica confidencial · Quevedo, Ecuador</p><dialog id="viewer"><div class="bar"><strong>Imagen</strong><button class="close" id="close">Cerrar ×</button></div><img id="large" alt="Imagen ampliada"><a class="btn outline" id="save">Descargar imagen</a></dialog><script>const d=document.getElementById("viewer");document.querySelectorAll("[data-photo]").forEach(a=>a.addEventListener("click",e=>{if(!d.showModal)return;e.preventDefault();document.getElementById("large").src=a.href;document.getElementById("save").href=a.href+"?descargar=1";d.showModal()}));document.getElementById("close").onclick=()=>d.close();d.addEventListener("close",()=>document.getElementById("large").removeAttribute("src"));</script>');
}
export async function servePrivateClinicalStudy(request,env){
 // Active portal; version 1 requires code; version 2 uses an opaque bearer link.
 if(env.CLINICAL_STUDY_PORTAL_ENABLED==="0"||!env.CLINICAL_LINKS_R2)return deny();
 const u=new URL(request.url),m=/^\/estudio\/([A-Za-z0-9_-]{32,64})(?:\/archivo\/([A-Za-z0-9_-]{32,64}))?$/.exec(u.pathname);
 if(!m)return deny();
 const [,slug,fid]=m,path=BASE+slug,bucket=env.CLINICAL_LINKS_R2,now=Math.floor(Date.now()/1000);
 let record;
 try{const obj=await bucket.get("clinical-temp/studies/"+slug+"/manifest.json");if(!obj||obj.size>65536)return deny();const raw=await obj.text();if(raw.length>65536)return deny();record=validated(JSON.parse(raw),slug,now);}catch{return deny();}
 if(!record)return deny();
 if(request.method==="POST"&&!fid){
  const origin=request.headers.get("Origin"),site=request.headers.get("Sec-Fetch-Site");
  // Referrer-Policy: no-referrer can yield Origin:null for browser form POSTs.
  // V2 already requires the unguessable bearer path; reject known cross-site
  // requests, but allow privacy-suppressed Origin. Legacy PIN remains strict.
  const originOK=record.version===2
    ?(origin===u.origin||origin===null||origin==="null")&&(!site||site==="same-origin"||site==="none")
    :origin===u.origin;
  if(!originOK||!String(request.headers.get("Content-Type")||"").startsWith("application/x-www-form-urlencoded")||Number(request.headers.get("Content-Length")||0)>1024)return deny();
  // Read a bounded body; no unbounded formData parsing.
  let body="",reader=request.body?.getReader(),total=0,decoder=new TextDecoder();
  if(!reader)return deny();
  try{for(;;){const {value,done}=await reader.read();if(done)break;total+=value.length;if(total>1024){await reader.cancel();return deny();}body+=decoder.decode(value,{stream:true});}body+=decoder.decode();}catch{return deny();}
  if(record.version===2){
   if(body!=="direct=1")return deny();
   return reply(null,303,"text/plain",{"Location":path,"Set-Cookie":"study_direct="+await directSession(slug)+"; Path="+path+"; Secure; HttpOnly; SameSite=Lax; Max-Age="+Math.min(3600,record.expires_epoch-now)});
  }
  const code=new URLSearchParams(body).get("code")||"";
  if(!ID.test(code)||!equal(await digest(slug+"|"+code),record.access_digest))return reply(login(path,true),403);
  return reply(null,303,"text/plain",{"Location":path,"Set-Cookie":"study_access="+code+"; Path="+path+"; Secure; HttpOnly; SameSite=Strict; Max-Age="+Math.min(3600,record.expires_epoch-now)});
 }
 if(request.method!=="GET"&&request.method!=="HEAD")return reply(null,405,"text/plain",{Allow:"GET, HEAD, POST"});
 const cookie=(request.headers.get("Cookie")||"").split(";").map(x=>x.trim()).find(x=>x.startsWith("study_access="))?.slice(13)||"";
 const directCookie=(request.headers.get("Cookie")||"").split(";").map(x=>x.trim()).find(x=>x.startsWith("study_direct="))?.slice(13)||"";
 const allowed=record.version===2?equal(directCookie,await directSession(slug)):ID.test(cookie)&&equal(await digest(slug+"|"+cookie),record.access_digest);
 if(!allowed)return fid?deny():reply(request.method==="HEAD"?null:record.version===2?directEntry(path):login(path));
 if(!fid)return reply(request.method==="HEAD"?null:render(record,path));
 const f=record.files.find(x=>x.id===fid);if(!f)return deny();
 // Private R2 object streaming, no signed URLs in the page. Recheck expiry
 // on every new request and enforce the manifest allowlist for every file.
 const range=request.headers.get("Range"),extra={"Accept-Ranges":"bytes"};
 const suffix={video:"mp4",jpg:"jpg",png:"png",bmp:"bmp",informe:"pdf",receta:"pdf",certificado:"pdf",reposo:"pdf",zip:"zip",fotos:"zip"}[f.kind];
 const filename=f.kind+"-"+f.id.slice(0,6)+"."+suffix;
 extra["Content-Disposition"]=(u.searchParams.get("descargar")==="1"||["video","zip","fotos"].includes(f.kind)?"attachment":"inline")+'; filename="'+filename+'"';
 let offset=0,length=f.size,status=200;
 if(range){
  const r=/^bytes=(\d*)-(\d*)$/.exec(range);
  if(!r||(!r[1]&&!r[2])||range.length>100)return reply(null,416,f.mime,{"Content-Range":"bytes */"+f.size});
  offset=r[1]?Number(r[1]):Math.max(0,f.size-Number(r[2]));
  const end=r[1]&&r[2]?Math.min(f.size-1,Number(r[2])):f.size-1;
  if(!Number.isSafeInteger(offset)||!Number.isSafeInteger(end)||offset<0||offset>=f.size||end<offset)return reply(null,416,f.mime,{"Content-Range":"bytes */"+f.size});
  length=end-offset+1;status=206;extra["Content-Range"]="bytes "+offset+"-"+end+"/"+f.size;
 }
 try{
  const obj=request.method==="HEAD"?await bucket.head(f.key):await bucket.get(f.key,range?{range:{offset,length}}:{});
  if(!obj||obj.size!==f.size)return deny();
  return reply(request.method==="HEAD"?null:obj.body,status,f.mime,{...extra,"Content-Length":String(length)});
 }catch{return deny();}
}
