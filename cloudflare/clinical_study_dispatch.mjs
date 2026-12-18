// Manual study delivery: approved image template and one-use operation-bound authorization.
const TEMPLATE="_entrega_estudio_clinico_v2";
const ORIGIN="https://dr-revelo-whatsapp-cloud.drrevelo.workers.dev";
const HEADER_URL=ORIGIN+"/estudio/encabezado-v2.png";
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
// The operator explicitly confirmed the Meta template is Active on 2026-12-11.
// The management scope is not required to SEND an approved template. Meta
// enforces template status on the actual send. Never substitute another name.
// The banner is the identical approved institutional PNG, bundled at deployment.
const HEADER_SHA256="a517fd5c8bcebb2a13e72f3f0daa7b08f4eeb64333558abcc9f1f89afd0d5462";
async function approvedHeader(asset){
  const bytes=asset instanceof Uint8Array?asset:new Uint8Array(asset||0);
  if(bytes.length!==1280130||![137,80,78,71,13,10,26,10].every((b,i)=>bytes[i]===b))throw Error("invalid institutional image");
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
  if(hash!==HEADER_SHA256)throw Error("institutional image integrity");
  return {bytes,mime:"image/png"};
}
// Public institutional artwork only. No patient-specific material is ever served here.
export async function serveStudyHeader(request,asset){
  if(!["GET","HEAD"].includes(request.method))return new Response(null,{status:405,headers:{Allow:"GET, HEAD"}});
  try{
    const header=await approvedHeader(asset);
    return new Response(request.method==="HEAD"?null:header.bytes,{headers:{"Content-Type":"image/png","Content-Length":String(header.bytes.length),"Cache-Control":"public, max-age=86400","X-Content-Type-Options":"nosniff"}});
  }catch{return new Response("Header unavailable",{status:503,headers:{"Cache-Control":"no-store"}});}
}
async function boundedJson(request){
  const r=request.body?.getReader();if(!r)throw Error("body");let size=0,raw="",decoder=new TextDecoder();
  try{for(;;){const {value,done}=await r.read();if(done)break;size+=value.length;if(size>4096){await r.cancel();throw Error("large");}raw+=decoder.decode(value,{stream:true});}return JSON.parse(raw+decoder.decode());}finally{r.releaseLock();}
}
export async function serveStudyDispatch(request,env,deps){
  const path=new URL(request.url).pathname;
  if(path==="/clinical/study/status"&&request.method==="GET")return response({ok:true,enabled:studyEnabled(env),template:TEMPLATE,header:"IMAGE",header_source:"public_original_v2",direct_access_version:2});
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
  let header;
  try{header=await approvedHeader(deps.headerAsset);}catch{return unsent("approved_header_unavailable",503);}
  if(operation==="check")return response({ok:true,approved:true,approval_source:"operator_confirmed",header_ready:true});
  let record;
  try{
    const obj=await env.CLINICAL_LINKS_R2.get("clinical-temp/studies/"+slug+"/manifest.json");
    if(!obj||obj.size>65536)return unsent("manifest_unavailable");
    record=JSON.parse(await obj.text());
    const now=Math.floor(Date.now()/1000);
    if(record.slug!==slug||record.revoked!==false||!Number.isSafeInteger(record.expires_epoch)||record.expires_epoch<=now||record.expires_epoch>now+604800||!Array.isArray(record.files)||!record.files.length)return unsent("manifest_invalid");
  }catch{return unsent("manifest_unavailable");}
  const expiry=new Date(record.expires_epoch*1000).toLocaleString("es-EC",{timeZone:"America/Guayaquil",dateStyle:"short",timeStyle:"short"});
  // Select from the verified manifest only. Reuse Reception's four-field document
  // template and the private portal URL, never an individual storage link.
  const docsOnly=record.files.some(f=>["receta","informe","certificado","reposo"].includes(f.kind))&&
    record.files.every(f=>["receta","informe","certificado","reposo","zip"].includes(f.kind));
  const count=record.files.filter(f=>f.kind!=="zip").length;
  const docLabel=count===1?"DOCUMENTO MÉDICO (1 PDF)":"DOCUMENTOS MÉDICOS ("+count+" PDF)";
  const message={messaging_product:"whatsapp",recipient_type:"individual",to:phone,type:"template",template:docsOnly?{
    name:"entrega_documento_clinico",language:{code:"es_EC"},components:[
      {type:"body",parameters:[name,docLabel,expiry,ORIGIN+"/estudio/"+slug].map(text=>({type:"text",text}))}
    ]
  }:{name:TEMPLATE,language:{code:"es_EC"},components:[
    {type:"header",parameters:[{type:"image",image:{link:HEADER_URL}}]},
    {type:"body",parameters:[{type:"text",text:name},{type:"text",text:expiry}]},
    {type:"button",sub_type:"url",index:"0",parameters:[{type:"text",text:slug}]}
  ]}};
  try{
    const r=await fetcher(graph(env,env.WHATSAPP_PHONE_NUMBER_ID+"/messages").toString(),{method:"POST",headers:{Authorization:"Bearer "+env.WHATSAPP_ACCESS_TOKEN,"Content-Type":"application/json"},body:JSON.stringify(message),redirect:"manual",signal:AbortSignal.timeout(20000)});
    // Workers before 2026-12-22 do not support redirect:error without a flag.
    // Manual mode never forwards the bearer token to a redirect destination.
    if(r.status>=300&&r.status<400)return response({ok:false,error:"meta_outcome_unconfirmed_no_retry",uncertain:true,meta_http:r.status},502);
    const raw=await r.text();
    let result;
    try{result=JSON.parse(raw);}catch{result={};}
    const mid=String(result?.messages?.[0]?.id||"");
    const code=Number(result?.error?.code),subcode=Number(result?.error?.error_subcode);
    const diagnostic={meta_http:r.status,...(Number.isInteger(code)&&code>0&&code<1000000?{meta_code:code}:{}),...(Number.isInteger(subcode)&&subcode>0&&subcode<10000000?{meta_subcode:subcode}:{})};
    // No raw Graph payload, recipient, slug, token or study data in diagnostics.
    if(!r.ok&&r.status>=400&&r.status<500&&r.status!==408&&r.status!==429&&result?.error)
      return response({ok:false,error:"meta_rejected",no_send:true,...diagnostic},409);
    if(!r.ok||!mid)return response({ok:false,error:"meta_outcome_unconfirmed_no_retry",uncertain:true,...diagnostic},502);
    try{await deps.rememberClinicalReceipt(env,mid);}catch{}
    return response({ok:true,accepted_by_meta:true,message_id:mid});
  }catch(err){return response({ok:false,error:"meta_outcome_unconfirmed_no_retry",uncertain:true,transport_error:["TimeoutError","AbortError"].includes(err?.name)?"timeout":"network_or_response"},502);}
}

/** Privileged deployment preflight; institutional header only, no patient, no message. */
export async function serveStudyPreflight(request,env,deps){
  if(request.method!=="GET"||!await deps.authorized(request))return response({ok:false,error:"not_found"},404);
  if(!studyEnabled(env))return response({ok:false,enabled:false,error:"study_delivery_disabled"},503);
  try{await approvedHeader(deps.headerAsset);}catch{return response({ok:false,enabled:true,error:"approved_header_unavailable"},503);}
  return response({ok:true,enabled:true,approval_source:"operator_confirmed",header_ready:true,header_source:"public_original_v2",header_url:HEADER_URL,template:TEMPLATE,language:"es_EC",sent_messages:0});
}
