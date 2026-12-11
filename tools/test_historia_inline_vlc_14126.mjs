import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync('historia-clinica/app/static/clinical_video_library.js','utf8');
const code=source.slice(source.indexOf('  function inlineVlc('),source.indexOf('  const html5Button=document.createElement'));
let tasks=new Map(),next=0,messages=[],listener,anchor,hit,hidden=false,active=true;
const owner={open:true};
const rect={left:20,top:40,width:640,height:360};
const host={insertBefore(a){anchor=a;a.isConnected=true;hit=a;}};
const player={parentElement:host,isConnected:true,style:{cssText:'original'},controls:true,pause(){},closest(){return owner;}};
const bridge={postMessage(m){messages.push(m);},addEventListener(_,cb){listener=cb;},removeEventListener(){}};
const window={__clinicalVlcInline:1,chrome:{webview:bridge},devicePixelRatio:1,addEventListener(){},removeEventListener(){}};
const document={createElement(){return {dataset:{},style:{},getBoundingClientRect(){return rect;},contains(){return false;},remove(){this.isConnected=false;}};},elementFromPoint(){return hit;},get hidden(){return hidden;}};
const context=vm.createContext({window,document,crypto:{getRandomValues(a){return a.fill(3);}},setTimeout(cb){tasks.set(++next,cb);return next;},clearTimeout(id){tasks.delete(id);}});
const create=vm.runInContext(code+'\ninlineVlc',context);
function tick(){const [id,fn]=tasks.entries().next().value;tasks.delete(id);fn();}
const statuses=[];
const stop=create(player,'ticket',()=>active,x=>statuses.push(x));
assert.equal(typeof stop,'function');
assert.equal(player.style.display,'none');
assert.equal(player._inlineActive,true);
assert.equal(messages.at(-1).action,'open');
for(let i=0;i<10;i++)tick();
assert.equal(messages.filter(x=>x.action==='layout').length,10);
assert.equal(messages.filter(x=>x.action==='close').length,0);
hit=host;tick();assert.equal(messages.at(-1).action,'layout');
hit={};tick();tick();assert.equal(messages.at(-1).action,'layout');
hit=anchor;tick();assert.equal(messages.at(-1).action,'layout');
active=false;tick();assert.equal(messages.at(-1).action,'close');
assert.equal(player._inlineActive,false);assert.equal(player.controls,true);
assert.equal(anchor.isConnected,false);assert.equal(tasks.size,0);
active=true;create(player,'ticket',()=>active,x=>statuses.push(x));owner.open=false;tick();assert.equal(messages.at(-1).action,'close');
console.log('HISTORIA INLINE VLC STABLE ANCHOR AND LIFECYCLE OK');

// Initial-stage regression: neither gallery nor grouped study assigns a media URL until the explicit HTML5 fallback.
assert.match(source,/prepareVlcStage\(player\);\s*openVerifiedWindows/);
assert.match(source,/style\.setProperty\('display','none','important'\)/);
assert.match(source,/html5Button\.onclick=\(\)=>\{[\s\S]*?source\.src=url\+'\/play\/'/);
