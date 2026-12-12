import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {exactTemplateApproved,serveStudyDispatch,serveStudyPreflight,studyEnabled} from "../cloudflare/clinical_study_dispatch.mjs";
const template={name:"_entrega_estudio_clinico_v2",language:"es_EC",status:"APPROVED",category:"UTILITY",components:[{type:"HEADER",format:"IMAGE"},{type:"BODY",text:"Paciente {{1}} · vence {{2}}"},{type:"BUTTONS",buttons:[{type:"URL",url:"https://dr-revelo-whatsapp-cloud.drrevelo.workers.dev/estudio/{{1}}"}]}]};
assert(exactTemplateApproved(template));assert(!exactTemplateApproved({...template,status:"PENDING"}));assert(!exactTemplateApproved({...template,name:"entrega_estudio_clinico_v2"}));
assert(!studyEnabled({}));
const bytes=readFileSync(new URL("../cloudflare/clinical_study_header.png",import.meta.url));
assert.equal(bytes.length,1280130);
assert.equal(createHash("sha256").update(bytes).digest("hex"),"a517fd5c8bcebb2a13e72f3f0daa7b08f4eeb64333558abcc9f1f89afd0d5462");
const slug="b".repeat(43),payload={token:"a".repeat(43),slug,phone:"593900000000",name:"PRUEBA"};
const base="https://example.invalid/clinical/study/";
const req=op=>new Request(base+op,{method:"POST",body:JSON.stringify(payload)});
const manifest={slug,revoked:false,expires_epoch:Math.floor(Date.now()/1000)+3600,files:[{}]};
let sends=0,uploads=0,authorized=true,metaReject=false;
const env={CLINICAL_LINKS_R2:{get:async k=>k.endsWith("/manifest.json")?{size:100,text:async()=>JSON.stringify(manifest)}:null},DATABASE_URL:"test",WHATSAPP_ACCESS_TOKEN:"test",WHATSAPP_PHONE_NUMBER_ID:"123456789"};
const deps={headerAsset:bytes,sha256:async x=>x,withClient:async(e,fn)=>fn({query:async()=>({rows:authorized?[{}]:[]})}),rememberClinicalReceipt:async()=>{},fetcher:async(u,o={})=>{
 const url=new URL(u);
 if(url.pathname.endsWith("/media")){uploads++;assert(o.body instanceof FormData);assert.equal(o.body.get("file").size,bytes.length);return Response.json({id:"1234567890"});}
 if(url.pathname.endsWith("/messages")){sends++;const body=JSON.parse(o.body);assert.equal(body.template.name,template.name);assert.equal(body.template.language.code,"es_EC");assert.equal(body.template.components[0].parameters[0].image.id,"1234567890");assert.equal(body.template.components[2].parameters[0].text,slug);return metaReject?Response.json({error:{code:132001}},{status:400}):Response.json({messages:[{id:"synthetic-id"}]});}
 throw Error("Unexpected external call");
}};
assert.equal((await serveStudyDispatch(req("dispatch"),{},{})).status,503);
authorized=false;assert.equal((await serveStudyDispatch(req("dispatch"),env,deps)).status,403);authorized=true;
assert.equal((await serveStudyDispatch(req("check"),env,{...deps,headerAsset:new Uint8Array(32)})).status,503);
const checked=await serveStudyDispatch(req("check"),env,deps);assert.equal(checked.status,200);assert.equal((await checked.json()).approval_source,"operator_confirmed");assert.equal(sends,0);assert.equal(uploads,0);
const sent=await serveStudyDispatch(req("dispatch"),env,deps);assert.equal(sent.status,200);assert((await sent.json()).accepted_by_meta);assert.equal(sends,1);assert.equal(uploads,1);
metaReject=true;const rejected=await serveStudyDispatch(req("dispatch"),env,deps);assert.equal(rejected.status,409);assert((await rejected.json()).no_send);
const preflight=new Request(base+"preflight");assert.equal((await serveStudyPreflight(preflight,env,{...deps,authorized:async()=>false})).status,404);
const check=await serveStudyPreflight(preflight,env,{...deps,authorized:async()=>true});assert.equal(check.status,200);assert.equal((await check.json()).media_upload_verified,true);assert.equal(sends,2);assert.equal(uploads,3);
console.log("STUDY_EXACT_APPROVED_PNG_TEMPLATE_SYNTHETIC_DISPATCH_NO_MANAGEMENT_SCOPE_OK");
