'use strict';
// Research only. Real storage, full production UI, Blockly and manager;
// no native simulator (WebSocket fails closed). No picker or stream injection.
const diag = [];
window.addEventListener('webeeblocks-project-file-diagnostic', e => diag.push(e.detail));
const sleep = ms => new Promise(r=>setTimeout(r,ms));
const check = (v,m) => {if (!v) throw Error(m);};
async function waitFor(fn,m,ms=12000) {
  const end=Date.now()+ms;
  while(Date.now()<end) {if(fn())return; await sleep(30);}
  throw Error('timeout '+m);
}
const status=()=>{const el=document.getElementById('projectFileState');return {text:el.textContent,error:el.dataset.error,visible:!!el.getClientRects().length};};
async function report(stage,detail={}) {
  const r=await fetch('/trace',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({stage,...detail})});
  check(r.ok,'trace write failed');
}
const marker='arch-p1-stage', filler='arch-p1-quota';
const warning='Récupération automatique indisponible';
const draftKey=()=>WebeeBlocksClassroomContexts.storageKey+'-draft';
const draft=()=>JSON.parse(sessionStorage.getItem(draftKey()));
const json=v=>JSON.stringify(v);
const live=()=>Blockly.serialization.workspaces.save(workspace);
const same=(a,b)=>json(a)===json(b);
const draftErrors=()=>diag.filter(d=>d.operation==='session-draft');
function saturate() {
  // Browser's actual per-area quota, never replace Storage methods.
  let lo=0, hi=12*1024*1024;
  while(lo+1<hi) {
    const mid=Math.floor((lo+hi)/2);
    try {sessionStorage.setItem(filler,'x'.repeat(mid));lo=mid;}
    catch(e){check(e.name==='QuotaExceededError','unexpected storage failure '+e);hi=mid;}
  }
  sessionStorage.setItem(filler,'x'.repeat(lo));
  return lo;
}
function ensureQuota(key,value) {
  try {sessionStorage.setItem(key,value);}
  catch(e){check(e.name==='QuotaExceededError',e.name);return e.name;}
  throw Error('write unexpectedly fits quota');
}
function compressCurrentDraft() {
  const d=draft();
  const full=json(d);
  for(const k of ['source','name','reference','brokerEpoch','browserTarget'])
    if(d[k]===null)delete d[k];
  const short=json(d);
  check(short.length<full.length,'no optional null fields to omit');
  sessionStorage.setItem(draftKey(),short);
  return full;
}
function changeNumber(value) {
  const b=workspace.getBlocksByType('math_number',false)[0];
  check(b,'neutral block missing'); b.setFieldValue(String(value),'NUM');
}
window.addEventListener('load',async()=>{
try {
  await waitFor(()=>window.WebeeBlocksProjectManager && WebeeBlocksClassroomContexts.editorReady &&
    !document.getElementById('projectSaveAs').disabled,'real offline document initialization',45000);
  const m=window.WebeeBlocksProjectManager;
  check(Blockly.VERSION==='13.2.1','Blockly version');
  check(document.body.dataset.projectFileMode==='browser-native','native file API absent');
  check(!!WebeeBlocksClassroomContexts.recoveryKey && !WebeeBlocksClassroomContexts.identity &&
        !runtimeBackend && document.getElementById('submit').disabled,'unexpected authority');
  if(sessionStorage.getItem(marker)!=='recover') {
    const b=workspace.newBlock('math_number');b.initSvg();b.render();b.setFieldValue('12','NUM');
    await waitFor(()=>draft()&&same(draft().workspace,live()),'first durable draft');
    sessionStorage.setItem(marker,'recover');
    const full=compressCurrentDraft();
    const chars=saturate();
    const nativeError=ensureQuota(draftKey(),full);
    await report('RELOAD_PREPARED',{status:status(),chars,nativeError,workspace:live(),controller:'absent'});
    location.reload();
    return;
  }
  check(performance.getEntriesByType('navigation')[0].type==='reload','not a real reload');
  check(same(draft().workspace,live()),'recovered workspace mismatch');
  check(draftErrors().length>0,'no failed initialization persistence');
  await report('A_INITIAL_RECOVERY',{status:status(),errors:draftErrors(),workspace:live(),
    expectedWarning:status().text.includes(warning)&&status().error==='true',navigation:'reload'});
  sessionStorage.removeItem(filler);
  changeNumber(2);
  await waitFor(()=>same(draft().workspace,live()),'storage restored');
  const normal=status();
  const chars=saturate(), count=draftErrors().length;
  changeNumber(123.45);
  await waitFor(()=>draftErrors().length>count,'edit overflow');
  check(!same(draft().workspace,live()),'draft unexpectedly updated');
  const failed=status();
  sessionStorage.removeItem(filler);
  changeNumber(67);
  await waitFor(()=>same(draft().workspace,live()),'subsequent successful persistence');
  await report('C_FAILURE_RECOVERY',{normal,failed,recovered:status(),chars,
    error:draftErrors().slice(count),warningCleared:!status().text.includes(warning),
    workspace:live(),draftMatches:true});
  check(normal.error==='false'&&!normal.text.includes(warning),'stale initialization warning');
  check(failed.error==='true'&&failed.text.includes(warning),'missing failure warning');
  check(status().error==='false'&&!status().text.includes(warning),'stale recovery warning');
  check(normal.text==='Programme récupéré'&&status().text===normal.text,'document result changed');
  await report('DONE');
} catch(error){await report('FAIL',{error:String(error),stack:error.stack,diag,status:status()});}
});
