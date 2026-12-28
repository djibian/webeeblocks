'use strict';
// Browser research only. Storage observes real native methods, not fake failures.
// No actual broker or picker; provenance is explicitly inert neutral test data.
const arm=window.archArm, variant=arm==='variant';
const PAGE='/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html?name=neutral';
const marker='arch-a08-stage', keyMarker='arch-a08-draft-key';
const malformedOld='{arch-a08-previous', malformedInitial='{arch-a08-initial';
const provenance={name:'neutral.wbb',reference:'neutral-test-ref',brokerEpoch:'a'.repeat(32)};
const diag=[], nativeGet=Storage.prototype.getItem, nativeSet=Storage.prototype.setItem;
const get=k=>nativeGet.call(sessionStorage,k), set=(k,v)=>nativeSet.call(sessionStorage,k,v);
window.addEventListener('webeeblocks-project-file-diagnostic',e=>diag.push(e.detail));
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const check=(v,m)=>{if(!v)throw Error(m);};
async function waitFor(fn,m,ms=12000){
  const end=Date.now()+ms;
  while(Date.now()<end){if(fn())return;await sleep(30);}
  throw Error('timeout '+m);
}
const status=()=>{const el=document.getElementById('projectFileState');return el?{text:el.textContent,error:el.dataset.error,visible:!!el.getClientRects().length}:null;};
const warning='Récupération automatique indisponible';
async function report(stage,detail={}){
 const r=await fetch('/trace',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({arm,stage,...detail})});
 check(r.ok,'trace write');
}
const draftKey=()=>WebeeBlocksClassroomContexts.storageKey+'-draft';
const raw=()=>get(draftKey());
const draft=()=>{try{return JSON.parse(raw());}catch{return null;}};
const live=()=>Blockly.serialization.workspaces.save(workspace);
const same=()=>draft()&&JSON.stringify(draft().workspace)===JSON.stringify(live());
const block=()=>workspace.getBlocksByType('math_number',false)[0];
const number=()=>block().getFieldValue('NUM');
const change=value=>{check(block(),'neutral block missing');block().setFieldValue(String(value),'NUM');};
const errors=()=>diag.filter(d=>d.operation==='session-draft');
let reads=0,writes=0;
function observe(){
  const key=draftKey();
  Storage.prototype.getItem=function(k){if(this===sessionStorage&&k===key)reads++;return nativeGet.call(this,k);};
  Storage.prototype.setItem=function(k,v){if(this===sessionStorage&&k===key)writes++;return nativeSet.call(this,k,v);};
}
async function reset(){await sleep(200);reads=writes=0;}
const counts=()=>({reads,writes});
const disabled=id=>document.getElementById(id).disabled;
function stage(next){location.replace('/stage.html?'+next);}
async function go(){
 if(location.pathname==='/stage.html'){
   const key=get(keyMarker), next=location.search.slice(1);
   check(key,'missing genuine draft key');
   if(next==='provenance'){
     const d=JSON.parse(get(key));
     check(d&&d.version===1,'missing valid prior draft');
     Object.assign(d,provenance,{browserTarget:null});set(key,JSON.stringify(d));
   }else if(next==='invalid')set(key,malformedInitial);
   else throw Error('unknown stage');
   set(marker,next);location.replace(PAGE);return;
 }
 const phase=get(marker);
 if(phase==='invalid'){
   await waitFor(()=>diag.some(d=>d.operation==='initialisation-manager')&&document.body.dataset.projectFileMode==='unavailable','fail closed',45000);
   check(raw()===malformedInitial,'initial malformed bytes overwritten');
   check(!!WebeeBlocksClassroomContexts.recoveryKey&&!WebeeBlocksClassroomContexts.editorReady,'editor admission not closed');
   check(['projectOpen','projectNew','projectSave','projectSaveAs'].every(disabled),'project action enabled');
   check(workspace.isReadOnly(),'editor not read only');
   await report('INVALID_INITIAL',{status:status(),diagnostics:diag,raw:raw(),editorReady:false,actionsDisabled:true});
   await report('DONE');return;
 }
 await waitFor(()=>window.WebeeBlocksProjectManager&&WebeeBlocksClassroomContexts.editorReady&&!disabled('projectSaveAs'),'offline document',45000);
 const m=window.WebeeBlocksProjectManager;
 check(Blockly.VERSION==='13.2.1'&&document.body.dataset.projectFileMode==='browser-native','wrong subject/browser');
 check(!!WebeeBlocksClassroomContexts.recoveryKey&&!WebeeBlocksClassroomContexts.identity&&!runtimeBackend&&disabled('submit'),'unexpected native authority');
 check(!m.hasCurrentTarget()&&disabled('projectSave'),'unexpected target authority');
 set(keyMarker,draftKey());observe();
 if(phase==='provenance'){
   check(m.currentName()===provenance.name,'restored neutral name');
   check(Number(number())===89,'recovered neutral program');
   await reset();change(90);await waitFor(same,'provenance edit');await sleep(200);
   check(reads===writes&&writes>0,'required provenance read removed');
   const observed=Object.fromEntries(Object.keys(provenance).map(k=>[k,draft()[k]]));
   check(JSON.stringify(observed)===JSON.stringify(provenance)&&!draft().browserTarget,'unconfirmed provenance changed');
   check(!m.hasCurrentTarget()&&disabled('projectSave'),'inert provenance promoted');
   await report('PROVENANCE',{counts:counts(),provenance:observed,target:false,saveDisabled:true,workspace:live()});
   stage('invalid');return;
 }
 check(!phase&&!m.currentName(),'not fresh unnamed workspace');
 const b=workspace.newBlock('math_number');b.initSvg();b.render();b.setFieldValue('12','NUM');
 await waitFor(same,'first draft');
 await reset();change(23);await waitFor(same,'normal edit');await sleep(200);
 check(Number(number())===23&&writes>0&&(variant?reads===0:reads===writes),'ordinary dependency contrast');
 check(status().error==='false'&&!status().text.includes(warning),'unexpected warning');
 await report('NORMAL',{counts:counts(),liveNumber:number(),status:status(),workspace:live(),target:false});
 const good=raw();
 await reset();const previousErrors=errors().length;
 set(draftKey(),malformedOld);change(67);
 await waitFor(()=>variant?same():errors().length>previousErrors,'malformed prior contrast');
 await sleep(200);
 check(Number(number())===67,'live edit lost');
 if(variant){
   check(reads===0&&writes>0&&same()&&errors().length===previousErrors,'candidate could not replace irrelevant malformed prior');
   check(status().error==='false'&&!status().text.includes(warning),'candidate warning');
 }else{
   check(reads>0&&writes===0&&raw()===malformedOld,'baseline failure not isolated');
   check(status().visible&&status().error==='true'&&status().text.includes(warning),'baseline warning absent');
 }
 await report('MALFORMED_PREVIOUS',{counts:counts(),status:status(),draftMatches:!!same(),diagnostics:errors().slice(previousErrors),workspace:live(),injectedNeutralMalformation:true});
 // Restore only the neutral fixture input for equal subsequent comparison.
 if(!variant)set(draftKey(),good);
 change(89);await waitFor(same,'neutral fixture alignment');await sleep(200);
 stage('provenance');
}
window.addEventListener('load',async()=>{try{await go();}catch(e){await report('FAIL',{error:String(e),stack:e.stack,diag,status:status(),counts:counts()});}});
