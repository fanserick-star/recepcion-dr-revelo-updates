// Recepción 5.0.14 - full page Nueva atención regression contract.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const read=p=>readFileSync(new URL('../'+p,import.meta.url),'utf8');
const html=read('recepcion/app/static/index.html');
const app=read('recepcion/app/static/app.js');
const ui=read('recepcion/app/static/reception_new_attention_507.js');
const css=read('recepcion/app/static/reception_new_attention_507.css');
const m=JSON.parse(read('recepcion/app/update_manifest.json'));
const v=JSON.parse(read('recepcion/app/recepcion-version.json')).version;
assert.match(v,/^5[.]0[.][1-9][0-9]*$/,'Supported Reception 5.0.x release');assert.equal(m.version,v);
for(const x of ['static/reception_new_attention_507.js','static/reception_new_attention_507.css']){
 assert.ok(m.copy.includes(x)&&m.required_dependencies.includes(x),x+' required for launcher');
 assert.ok(html.includes('/'+x+'?v='+v),x+' cache-busted reference');
}
const start=html.indexOf('<section id="atencion"'),end=html.indexOf('<section id="tv"',start);
assert.ok(start>=0&&end>start,'native page must exist separately from tv and other modules');
const page=html.slice(start,end);
for(const id of ['aSearch','aResults','r507PickedPatient','r507VisitSlot','r507BillingSummary','r507HistoryList','r507ClinicalPanel','v4504Payment']){
 assert.ok(page.includes('id="'+id+'"'),id);
}
assert.match(page,/Identificación del paciente/);
assert.match(page,/Facturación y pago/);
assert.match(page,/Última atención/);
assert.match(page,/Historia Clínica/);
assert.doesNotMatch(page,/Agenda del día|Historial breve/);
assert.match(page,/newPatient\(true\)/);
const first=app.slice(app.indexOf('function newAttention(){'),app.indexOf('\nfunction procedureByName('));
assert.match(first,/show\('atencion'\)/);
assert.doesNotMatch(first,/openModal\(/);
const search=app.slice(app.indexOf('function attentionSearch(immediate=false)'),app.indexOf('\nfunction attentionWeekKey('));
assert.match(search,/attentionFor\(\$\{Number\(p\.id\)\}\)/);
assert.doesNotMatch(search,/openPatient\(\$\{Number\(p\.id\)\},'attention-search'\)/);
const form=app.slice(app.indexOf('async function attentionFor('),app.indexOf('async function refreshAttentionClinicalHistory('));
assert.match(form,/show\('atencion'\)/);
assert.match(form,/r507VisitSlot/);
assert.match(form,/r512OpenServicePicker/);
assert.match(ui,/serviceCardsHtml\(\)/);
assert.match(ui,/r512DismissServicePicker/);
assert.match(ui,/originalServices/);
assert.match(ui,/originalValues/);
assert.match(form,/id="aFecha"/);
assert.match(form,/id="aObs"/);
assert.match(form,/id="attentionStatus"/);
assert.match(form,/id="procedureValuesBox"/);
assert.match(form,/id="saveAttentionBtn"/);
assert.match(form,/saveAttention\(\$\{id\}\)/);
assert.match(form,/saveExamReviewTurn\(\$\{id\}\)/);
assert.doesNotMatch(form,/openModal\(/);
const save=app.slice(app.indexOf('async function saveAttention('),app.indexOf('\nfunction ',app.indexOf('async function saveAttention(')+8));
assert.match(save,/\/api\/visits\/batch/);
assert.match(save,/selectedServiceOrder\(\)/);
assert.match(save,/clinicalLink===true/);
assert.match(save,/type|tipo/);
assert.match(save,/showAttentionSlip/);
assert.match(app,/\/api\/visits\/exam-review/);
assert.match(ui,/r507AttentionSelected/);
assert.match(ui,/r507ClinicalStatusChanged/);
assert.match(ui,/r507AttentionPriceChanged/);
assert.match(ui,/r507AttentionReset/);
assert.match(ui,/\/api\/patients\/'?\+Number\(patientId\)\+'?\/profile/);
assert.doesNotMatch(ui,/\/api\/agenda\/week/);
assert.doesNotMatch(ui,/method:\s*['"](?:POST|PUT|DELETE)['"]|setInterval\s*\(/);
assert.match(css,/grid-template-columns:minmax\(0,1\.55fr\) minmax\(390px,\.95fr\)/);
assert.match(css,/#atencion\.r507-new-attention/);
assert.equal((css.match(/\{/g)||[]).length,(css.match(/\}/g)||[]).length);
new vm.Script(ui,{filename:'reception_new_attention_507.js'});
for(const key of ['patient_data_changes','database_schema_changes','history_logic_changes','tv_turn_logic_changes'])
 assert.equal(m.notes[key],false,key);
// The home/attention contract still rejects unrelated fiscal changes; only the separately tested 5.0.23 remaster is explicitly declared.
if (m.notes.billing_logic_changes === true) {
 assert.equal(m.notes.billing_remaster_5023,true);
 assert.equal(m.notes.azur_reconcile_never_reissues,true);
 assert.equal(m.notes.billing_cancelled_not_issued,true);
} else assert.equal(m.notes.billing_logic_changes,false);

// Run the actual legacy overlay against the native workspace. It must not
// render a card or perform an identity read even after repeated boot/focus.
const identity=read('recepcion/app/reception_history_identity_consolidated.py');
const legacy=identity.split('V4613_JS = r"""')[1].split('"""')[0];
assert.match(page,/data-clinical-owner="native"/);
assert.match(app,/attentionContext!==context\|\|context\.clinicalRequest!==request/);
let nativeInsertions=0,identityReads=0;
const nativeHost={
 dataset:{patientId:'7'},
 matches:selector=>selector==='[data-clinical-owner="native"]'||selector==='.attention-form-modal',
 querySelector:()=>null,
 querySelectorAll:()=>[],
 prepend:()=>{nativeInsertions++}
};
const timers=[],listeners={};
const doc={
 readyState:'complete',documentElement:{},
 querySelectorAll:()=>[nativeHost],
 addEventListener:()=>{},
 createElement:()=>{nativeInsertions++;return {dataset:{},classList:{add(){}},querySelector:()=>({})}}
};
const fakeWindow={api:async()=>{identityReads++;return {ok:true,linked:true}},addEventListener:(name,fn)=>{listeners[name]=fn}};
vm.runInNewContext(legacy,{window:fakeWindow,document:doc,MutationObserver:class{observe(){}},
 setTimeout:fn=>{timers.push(fn);return timers.length},clearTimeout:()=>{},console});
for(let i=0;i<30&&timers.length;i++)timers.shift()();
for(let i=0;i<10;i++)listeners.focus();
await Promise.resolve();
assert.equal(nativeInsertions,0,'Legacy overlay must not create cards in native attention');
assert.equal(identityReads,0,'Legacy overlay must not query identity in native attention');

console.log('RECEPTION_507_NATIVE_NEW_ATTENTION_CLINICAL_CONTRACT_OK');
