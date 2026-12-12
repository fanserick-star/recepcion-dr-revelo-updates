// Manual study delivery: approved image template and one-use operation-bound authorization.
const TEMPLATE="_entrega_estudio_clinico_v2";
const ORIGIN="https://dr-revelo-whatsapp-cloud.drrevelo.workers.dev";
const ID=/^[A-Za-z0-9_-]{40,64}$/;
const response=(body,status=200)=>Response.json(body,{status,headers:{"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"}});
const unsent=(error,status=409)=>response({ok:false,error,no_send:true},status);
export function studyEnabled(env){
  return env.CLINICAL_STUDY_LIVE_ENABLED!=="0"&&env.CLINICAL_STUDY_PORTAL_ENABLED!=="0"&&!!env.CLINICAL_LINKS_R2&&
    !!env.DATABASE_URL&&!!env.WHATSAPP_ACCESS_TOKEN&&/^\d{8,32}$/.test(String(env.WHATSAPP_PHONE_NUMBER_ID||""));
}
export function exactTemplateApproved(item){
  if(!item||item.name!==TEMPLATE||item.language!=="es_EC"||item.status!=="APPROVED"||item.category!=="UTILITY"||!Array.isArray(item.components))return false;
  const parts=item.components;
  if(parts.some(x=>!["HEADER","BODY","FOOTER","BUTTONS"].includes(x.type)))return false;
  const headers=parts.filter(x=>x.type==="HEADER"),body=parts.filter(x=>x.type==="BODY"),buttons=parts.filter(x=>x.type==="BUTTONS");
  if(headers.length!==1||headers[0].format!=="IMAGE"||body.length!==1||buttons.length!==1||!Array.isArray(buttons[0].buttons)||buttons[0].buttons.length!==1)return false;
  const placeholders=String(body[0].text||"").match(/\{\{\d+\}\}/g)||[];
  const b=buttons[0].buttons[0];
  return placeholders.join(",")==="{{1}},{{2}}"&&b.type==="URL"&&b.url===ORIGIN+"/estudio/{{1}}";
}
function graph(env,path){
  const version=String(env.GRAPH_VERSION||"v26.0").replace(/^\//,"");
  if(!/^v\d{2,3}\.\d+$/.test(version))throw Error("invalid graph version");
  return new URL("https://graph.facebook.com/"+version+"/"+path);
}
async function graphGet(env,path,query,fetcher){
  const u=graph(env,path);for(const [key,value] of Object.entries(query))u.searchParams.set(key,value);
  const r=await fetcher(u.toString(),{headers:{Authorization:"Bearer "+env.WHATSAPP_ACCESS_TOKEN},redirect:"error",signal:AbortSignal.timeout(12000)});
  if(!r.ok)throw Error("graph read");
  return r.json();
}
async function approvedTemplate(env,fetcher){
  let waba=String(env.WHATSAPP_BUSINESS_ACCOUNT_ID||"");
  if(!/^\d{8,32}$/.test(waba)){
    // Graph Health Status provides the owning WABA for this existing phone ID.
    const info=await graphGet(env,env.WHATSAPP_PHONE_NUMBER_ID,{fields:"health_status"},fetcher);
    const entity=(info.health_status?.entities||[]).find(e=>["WABA","MESSAGING_ACCOUNT"].includes(e.entity_type)&&/^\d{8,32}$/.test(String(e.id)));
    waba=String(entity?.id||"");
  }
  if(!/^\d{8,32}$/.test(waba))return null;
  const data=await graphGet(env,waba+"/message_templates",{name:TEMPLATE,fields:"id,name,language,status,category,components",limit:"100"},fetcher);
  return Array.isArray(data.data)?data.data.find(exactTemplateApproved)||null:null;
}
function safeHeaderUrl(raw){
  try{
    const u=new URL(raw);
    return u.protocol==="https:"&&!u.username&&!u.password&&!u.port&&
      (u.hostname==="scontent.whatsapp.net"||u.hostname.endsWith(".whatsapp.net")||u.hostname.endsWith(".fbcdn.net")||u.hostname==="lookaside.fbsbx.com")?u.toString():null;
  }catch{return null;}
}
async function limitedBytes(r,max){
  const reader=r.body?.getReader();if(!reader)throw Error("empty media");
  const chunks=[];let size=0;
  try{for(;;){const {value,done}=await reader.read();if(done)break;size+=value.length;if(size>max){await reader.cancel();throw Error("media too large");}chunks.push(value);}}
  finally{reader.releaseLock();}
  const result=new Uint8Array(size);let offset=0;
  for(const chunk of chunks){result.set(chunk,offset);offset+=chunk.length;}return result;
}
async function approvedHeader(env,item,fetcher){
  // Sample image comes ONLY from the exact approved Meta template. Cache the
  // institutional header (not patient data) under the template's verified ID.
  const id=String(item.id||"");
  if(!/^\d{8,32}$/.test(id))throw Error("missing template ID");
  const key="clinical-assets/study-header-"+id;
  let bytes,mime;
  const sample=item.components.find(x=>x.type==="HEADER")?.example?.header_handle?.[0];
  const url=safeHeaderUrl(sample);
  if(url){
    try{
      const r=await fetcher(url,{redirect:"error",signal:AbortSignal.timeout(12000)});
      if(!r.ok)throw Error("header download");
      mime=String(r.headers.get("Content-Type")||"").split(";")[0].toLowerCase();
      bytes=await limitedBytes(r,5*1024*1024);
    }catch{bytes=null;}
  }
  const valid=(data,type)=>data?.length>16&&data.length<=5*1024*1024&&((type==="image/png"&&[137,80,78,71,13,10,26,10].every((b,i)=>data[i]===b))||(type==="image/jpeg"&&data[0]===255&&data[1]===216&&data[2]===255));
  if(valid(bytes,mime)){
    // Retain the approved banner if Meta rotates its temporary CDN URL.
    try{await env.CLINICAL_LINKS_R2.put(key,bytes,{httpMetadata:{contentType:mime}});}catch{}
    return {bytes,mime};
  }
  const cached=await env.CLINICAL_LINKS_R2.get(key);
  if(cached&&cached.size<=5*1024*1024){
    mime=cached.httpMetadata?.contentType;
    bytes=new Uint8Array(await cached.arrayBuffer());
    if(valid(bytes,mime))return {bytes,mime};
  }
  throw Error("approved header unavailable");
}
async function uploadHeader(env,header,fetcher){
  const form=new FormData();
  form.append("messaging_product","whatsapp");form.append("type",header.mime);
  form.append("file",new Blob([header.bytes],{type:header.mime}),header.mime==="image/png"?"resultados.png":"resultados.jpg");
  const r=await fetcher(graph(env,env.WHATSAPP_PHONE_NUMBER_ID+"/media").toString(),{method:"POST",headers:{Authorization:"Bearer "+env.WHATSAPP_ACCESS_TOKEN},body:form,redirect:"error",signal:AbortSignal.timeout(20000)});
  if(!r.ok)throw Error("header upload");
  const data=await r.json();const id=String(data.id||"");
  if(!/^\d{8,32}$/.test(id))throw Error("header media id");return id;
}
async function boundedJson(request){
  const r=request.body?.getReader();if(!r)throw Error("body");let size=0,raw="",decoder=new TextDecoder();
  try{for(;;){const {value,done}=await r.read();if(done)break;size+=value.length;if(size>4096){await r.cancel();throw Error("large");}raw+=decoder.decode(value,{stream:true});}return JSON.parse(raw+decoder.decode());}finally{r.releaseLock();}
}
export async function serveStudyDispatch(request,env,deps){
  const path=new URL(request.url).pathname;
  if(path==="/clinical/study/status"&&request.method==="GET")return response({ok:true,enabled:studyEnabled(env),template:TEMPLATE,header:"IMAGE"});
  if(!studyEnabled(env))return unsent("study_delivery_disabled",503);
  if(request.method!=="POST"||!["/clinical/study/check","/clinical/study/dispatch"].includes(path))return unsent("invalid_method",405);
  const operation=path.endsWith("/check")?"check":"dispatch";
  let payload;try{payload=await boundedJson(request);}catch{return unsent("invalid_request",400);}
  const {token,phone,slug,name}=payload||{};
  if(typeof token!=="string"||typeof slug!=="string"||!ID.test(token)||!ID.test(slug)||typeof phone!=="string"||!/^5939\d{8}$/.test(phone)||
    (operation==="dispatch"&&(typeof name!=="string"||!name.trim()||name.length>180)))return unsent("invalid_request",400);
  let claimed=false;
  try{
    const digest=await deps.sha256(token),recipient=await deps.sha256(token+"|"+phone+"|"+slug+"|"+operation+"|"+(name||""));
    claimed=await deps.withClient(env,async c=>{
      const r=await c.query("UPDATE whatsapp_cloud.clinical_delivery_caps SET claimed_at=now() WHERE token_hash=$1 AND recipient_hash=$2 AND mode='patient' AND expires_at>now() AND claimed_at IS NULL RETURNING token_hash",[digest,recipient]);return !!r.rows?.length;
    });
  }catch{return unsent("permission_unavailable",503);}
  if(!claimed)return unsent("invalid_or_used_permission",403);
  const fetcher=deps.fetcher||fetch;
  let template,header;
  try{template=await approvedTemplate(env,fetcher);}catch{return unsent("template_query_unavailable",503);}
  if(!template)return unsent("template_not_verified_approved");
  try{header=await approvedHeader(env,template,fetcher);}catch{return unsent("approved_header_unavailable",503);}
  if(operation==="check")return response({ok:true,approved:true,header_ready:true});
  let record;
  try{
    const obj=await env.CLINICAL_LINKS_R2.get("clinical-temp/studies/"+slug+"/manifest.json");
    if(!obj||obj.size>65536)return unsent("manifest_unavailable");
    record=JSON.parse(await obj.text());
    const now=Math.floor(Date.now()/1000);
    if(record.slug!==slug||record.revoked!==false||!Number.isSafeInteger(record.expires_epoch)||record.expires_epoch<=now||record.expires_epoch>now+604800||!Array.isArray(record.files)||!record.files.length)return unsent("manifest_invalid");
  }catch{return unsent("manifest_unavailable");}
  let media;
  try{media=await uploadHeader(env,header,fetcher);}catch{return unsent("header_upload_failed",503);}
  const expiry=new Date(record.expires_epoch*1000).toLocaleString("es-EC",{timeZone:"America/Guayaquil",dateStyle:"short",timeStyle:"short"});
  const message={messaging_product:"whatsapp",recipient_type:"individual",to:phone,type:"template",template:{name:TEMPLATE,language:{code:"es_EC"},components:[
    {type:"header",parameters:[{type:"image",image:{id:media}}]},
    {type:"body",parameters:[{type:"text",text:name},{type:"text",text:expiry}]},
    {type:"button",sub_type:"url",index:"0",parameters:[{type:"text",text:slug}]}
  ]}};
  try{
    const r=await fetcher(graph(env,env.WHATSAPP_PHONE_NUMBER_ID+"/messages").toString(),{method:"POST",headers:{Authorization:"Bearer "+env.WHATSAPP_ACCESS_TOKEN,"Content-Type":"application/json"},body:JSON.stringify(message),redirect:"error",signal:AbortSignal.timeout(20000)});
    const result=await r.json(),mid=String(result?.messages?.[0]?.id||"");
    if(!r.ok&&r.status>=400&&r.status<500&&r.status!==408&&r.status!==429&&result?.error)return unsent("meta_rejected",409);
    if(!r.ok||!mid)return response({ok:false,error:"meta_outcome_unconfirmed_no_retry"},502);
    try{await deps.rememberClinicalReceipt(env,mid);}catch{}
    return response({ok:true,accepted_by_meta:true,message_id:mid});
  }catch{return response({ok:false,error:"meta_outcome_unconfirmed_no_retry"},502);}
}

/** Privileged deployment preflight; institutional header only, no patient, no message. */
export async function serveStudyPreflight(request,env,deps){
  if(request.method!=="GET"||!await deps.authorized(request))return response({ok:false,error:"not_found"},404);
  if(!studyEnabled(env))return response({ok:false,enabled:false,error:"study_delivery_disabled"},503);
  const fetcher=deps.fetcher||fetch;
  let template,header;
  try{template=await approvedTemplate(env,fetcher);}catch{return response({ok:false,enabled:true,error:"template_query_unavailable"},503);}
  if(!template)return response({ok:false,enabled:true,error:"template_not_verified_approved"},409);
  try{header=await approvedHeader(env,template,fetcher);}catch{return response({ok:false,enabled:true,approved:true,error:"approved_header_unavailable"},503);}
  try{await uploadHeader(env,header,fetcher);}catch{return response({ok:false,enabled:true,approved:true,header_ready:true,error:"header_upload_failed"},503);}
  return response({ok:true,enabled:true,approved:true,header_ready:true,media_upload_verified:true,template:TEMPLATE,language:"es_EC",sent_messages:0});
}
