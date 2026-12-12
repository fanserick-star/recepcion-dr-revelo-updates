import assert from "node:assert/strict";
import {exactTemplateApproved,serveStudyDispatch,serveStudyPreflight,studyEnabled} from "../cloudflare/clinical_study_dispatch.mjs";
const template={id:"123456789",name:"_entrega_estudio_clinico_v2",language:"es_EC",status:"APPROVED",category:"UTILITY",components:[{type:"HEADER",format:"IMAGE",example:{header_handle:["https://scontent.whatsapp.net/sample"]}},{type:"BODY",text:"Paciente {{1}} · vence {{2}}"},{type:"BUTTONS",buttons:[{type:"URL",url:"https://dr-revelo-whatsapp-cloud.drrevelo.workers.dev/estudio/{{1}}"}]}]};
assert(exactTemplateApproved(template));assert(!exactTemplateApproved({...template,status:"PENDING"}));assert(!exactTemplateApproved({...template,language:"es"}));assert(!exactTemplateApproved({...template,name:"entrega_estudio_clinico_v2"}));
assert(!exactTemplateApproved({...template,components:template.components.slice(1)}));
assert(!studyEnabled({}));
const slug="b".repeat(43),payload={token:"a".repeat(43),slug,phone:"593900000000",name:"PRUEBA"};
const base="https://example.invalid/clinical/study/";
const req=(op)=>new Request(base+op,{method:"POST",body:JSON.stringify(payload)});
const bytes=new Uint8Array(32);bytes.set([137,80,78,71,13,10,26,10]);
const manifest={slug,revoked:false,expires_epoch:Math.floor(Date.now()/1000)+3600,files:[{}]};
let cache=null,sends=0,uploads=0,queries=0,mode="PENDING";
const env={CLINICAL_LINKS_R2:{put:async(k,v,m)=>{assert.match(k,/^clinical-assets\/study-header-/);cache={size:v.length,httpMetadata:m.httpMetadata,arrayBuffer:async()=>v.buffer};},get:async k=>k.endsWith("/manifest.json")?{size:100,text:async()=>JSON.stringify(manifest)}:cache},DATABASE_URL:"test",WHATSAPP_ACCESS_TOKEN:"test",WHATSAPP_PHONE_NUMBER_ID:"123456789"};
const deps={sha256:async x=>x,withClient:async(e,fn)=>fn({query:async()=>({rows:[{}]})}),rememberClinicalReceipt:async()=>{},fetcher:async(u,o={})=>{
 const url=new URL(u);
 if(url.searchParams.get("fields")==="health_status"){queries++;return Response.json({health_status:{entities:[{entity_type:"WABA",id:"987654321"}]}});}
 if(url.pathname.endsWith("/message_templates"))return Response.json({data:[{...template,status:mode}]});
 if(url.hostname==="scontent.whatsapp.net")return new Response(bytes,{headers:{"Content-Type":"image/png"}});
 if(url.pathname.endsWith("/media")){uploads++;assert(o.body instanceof FormData);return Response.json({id:"1234567890"});}
 if(url.pathname.endsWith("/messages")){sends++;const body=JSON.parse(o.body);assert.equal(body.template.name,template.name);assert.equal(body.template.components[0].parameters[0].image.id,"1234567890");assert.equal(body.template.components[2].parameters[0].text,slug);return Response.json({messages:[{id:"synthetic-id"}]});}
 throw Error("Unexpected call");
}};
assert.equal((await serveStudyDispatch(req("dispatch"),{},{})).status,503);
assert.equal((await serveStudyDispatch(req("dispatch"),env,deps)).status,409);
assert.equal(sends,0);
mode="APPROVED";
const checked=await serveStudyDispatch(req("check"),env,deps);assert.equal(checked.status,200);assert((await checked.json()).header_ready);assert.equal(sends,0);
const sent=await serveStudyDispatch(req("dispatch"),env,deps);assert.equal(sent.status,200);assert((await sent.json()).accepted_by_meta);assert.equal(sends,1);assert.equal(uploads,1);assert(queries>=3);
console.log("STUDY_APPROVED_IMAGE_TEMPLATE_EXACT_NAME_SYNTHETIC_DISPATCH_OK");

const preflight=new Request(base+"preflight");
assert.equal((await serveStudyPreflight(preflight,env,{...deps,authorized:async()=>false})).status,404);
const check=await serveStudyPreflight(preflight,env,{...deps,authorized:async()=>true});
assert.equal(check.status,200);
assert.equal((await check.json()).media_upload_verified,true);
assert.equal(sends,1);assert.equal(uploads,2);
console.log("STUDY_PRIVILEGED_HEADER_PREFLIGHT_NO_REAL_MESSAGE_OK");
