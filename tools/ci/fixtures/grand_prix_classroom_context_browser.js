/* Native qualification only; appended to the host-generated temporary page.
 * Use production UI buttons, modal handlers, WebSocket and actual controller.
 * Only the browser's blocking confirm response is supplied by the test.
 */
(function(){
'use strict';
const endpoint='http://127.0.0.1:__TRACE_PORT__/trace';
const qtFiles='__QT_FILES__'==='yes';
const chromeFiles='__CHROME_FILES__'==='yes';
const chromeRevocation='__CHROME_REVOCATION__'==='yes';
const firstAdmission='__FIRST_ADMISSION__'==='yes';
const reloadKey='wbb-classroom-probe-reload-__TRACE_PORT__';
const reloadSequence=sessionStorage.getItem(reloadKey);
let seq=reloadSequence===null?0:Number(reloadSequence);
const firstKey=reloadKey+'-first-admission';
const firstPrevious=firstAdmission ? JSON.parse(sessionStorage.getItem(firstKey)) : null;
let firstInterrupted=null;
if(firstAdmission && reloadSequence===null) {
  // Interrupt only the first real native connection at the initial context
  // GET, after its tagged HELLO. Do not fabricate any reply or admit a world.
  const send=WebSocket.prototype.send;
  WebSocket.prototype.send=function(message) {
    const get=typeof message==='string' && /^robot:.+:WEBEEBLOCKS_DOCUMENT_V1 DATA ([0-9a-f]{32}) [0-9a-f]{64} GP_CONTEXT_V1 GET nonce=[0-9a-f]{32}$/.exec(message);
    if(!get)return send.call(this,message);
    WebSocket.prototype.send=send;
    const c=window.WebeeBlocksClassroomContexts;
    firstInterrupted={socket:this, documentEpoch:get[1], authenticated:!!c?.recoveryKey,
      draftAbsent:sessionStorage.getItem(c.storageKey+'-draft')===null};
    this.close(1000,'CI first admission interruption');
  };
}
async function record(stage,value) {
  await fetch(endpoint,{method:'POST',mode:'no-cors',headers:{'Content-Type':'text/plain'},
    body:JSON.stringify({schema:'gp-route-native-pause-browser-v1',seq:seq++,stage,
      wall_ms:Math.round(performance.now()),value:value??null})});
}
const delay=ms=>new Promise(r=>setTimeout(r,ms));
async function until(f,limit=60000) {
  const end=Date.now()+limit;
  while(Date.now()<end){if(f())return;await delay(100);}
  throw Error('timeout '+(document.getElementById('runtimeDetail')||{}).textContent);
}
function requireThat(value,reason){if(!value)throw Error(reason);}
const button=()=>document.getElementById('projectActivity');
const ready=()=>!window.runtimeProjectPending && !button().disabled;
function click(text) {
  const dialog=document.getElementById('activityChooser');
  const control=Array.from(dialog.querySelectorAll('button')).find(b=>b.textContent===text);
  requireThat(control&&!control.disabled,'missing button '+text);control.click();
}
async function chooser(a,v) {
  requireThat(ready(),'activity action unavailable');button().click();
  await until(()=>document.getElementById('activityChooser')?.open,2000);
  const aSelect=document.getElementById('classroomActivity');
  const vSelect=document.getElementById('classroomVariant');
  aSelect.value=String(a);aSelect.dispatchEvent(new Event('change'));
  vSelect.value=String(v);
  requireThat(Number(aSelect.value)===a && Number(vSelect.value)===v,'choice not offered');
}
const pristine=()=>window.WebeeBlocksClassroomContexts;
const state=()=>document.body.dataset.runtimeState;
function snapshot() {
  const c=pristine();
  return {course:c.identity?.course??null,epoch:c.identity?.epoch??null,
    activity:c.choice?.activity??null,variant:c.choice?.variant??null,
    state:state(),backendReady:!!window.runtimeBackend?.ready,
    profile:window.runtimeProfile.id};
}
async function choose(a,v) {
  await chooser(a,v);click('Démarrer');
  try {await until(()=>ready()&&pristine().choice?.activity===a&&pristine().choice?.variant===v&&state()==='PRÊT');}
  catch(error) {
    throw Error(String(error)+' choice '+a+'/'+v+' '+JSON.stringify({...snapshot(),
      requested:pristine().requestedChoice?.course, pending:pristine().pending,
      projectPending:window.runtimeProjectPending, canChoose:pristine().canChoose(),
      fileStatus:document.getElementById('projectFileState').textContent}));
  }
  const c=pristine();
  requireThat(c.identity.course===c.choice.course && c.backend===window.runtimeBackend &&
    c.backend.ready && c.backend.capabilities.simulationAdmission===true,'native admission missing');
}
// Logical retirement alone does not establish that the real browser released
// its connections. Observe the actual native WebSocket state, without
// intercepting messages, retaining a transport in product code or forcing close.
async function socketRetirement(retired, active) {
  requireThat(new Set([...retired,active]).size===retired.length+1 &&
    [...retired,active].every(w=>w.socket instanceof WebSocket),
    'distinct native WebSocket objects required');
  await until(()=>retired.every(w=>w.socket.readyState===WebSocket.CLOSED),8000);
  const rows=retired.map(w=>({state:w.socket.readyState,closed:w.transportClosed,
    queued:w.pendingMsgs.length,listeners:w.closeListeners.length}));
  requireThat(rows.every(w=>w.closed&&w.queued===0&&w.listeners===0) &&
    active.socket.readyState===WebSocket.OPEN&&!active.transportClosed,
    'retired WebSocket retained pending work or current transport unavailable');
  return {retired:rows,active:active.socket.readyState};
}
// Diagnostic only: the existing flight and its oracles remain unchanged. No
// new requests, sleeps or samples of the simulator are introduced. Measure
// real sessionDraft calls (serialization only, not the subsequent Storage IO)
// and observe the already subscribed native clock, rather than polling it.
function observeFlightWork(ws,manager) {
  const original=manager.sessionDraft;
  const counters=()=>({ui:0,nonUi:0,drafts:0,draftTotalMs:0,draftMaxMs:0});
  const editing=counters(),flight=counters();
  let phase=editing,started=null,ticks=0,first=null,last=null,discontinuities=0;
  const changed=event=>{if(event)phase[event.isUiEvent?'ui':'nonUi']++;};
  const clock=event=>{
    const binding=window.WebeeBlocksRouteClockBinding?.();
    const match=/^GP_ROUTE_CLOCK_V1 TICK nonce=([0-9a-f]{32}) attempt=([1-9][0-9]*) seconds=(0|[1-9][0-9]*)$/.exec(event.detail?.raw||'');
    if(phase!==flight||!binding||!match||match[1]!==binding.nonce||Number(match[2])!==binding.attempt)return;
    const sample={attempt:Number(match[2]),seconds:Number(match[3]),wallMs:performance.now()};
    if(last&&(last.attempt!==sample.attempt||last.seconds+1!==sample.seconds))discontinuities++;
    if(!first)first=sample;
    last=sample;ticks++;
  };
  manager.sessionDraft=function(...args) {
    const measured=phase,t0=performance.now();
    try {return original.apply(this,args);}
    finally {
      const elapsed=performance.now()-t0;
      measured.drafts++;measured.draftTotalMs+=elapsed;measured.draftMaxMs=Math.max(measured.draftMaxMs,elapsed);
    }
  };
  ws.addChangeListener(changed);
  window.addEventListener('webeeblocks-route-native-clock',clock);
  return {
    start(){phase=flight;started=performance.now();},
    finish(){
      const elapsed=started===null?null:performance.now()-started;
      window.removeEventListener('webeeblocks-route-native-clock',clock);
      ws.removeChangeListener(changed);manager.sessionDraft=original;
      return {editing,flight,elapsedMs:elapsed,ticks,first,last,discontinuities,
        visibility:document.visibilityState};
    }
  };
}
// Exactly the same production flight action is used on both sides of the
// context round trip. No test-only command, policy or clock source.
async function completeFreeFlight(c,manager,bytes,observer) {
  const wire=c.wire,epoch=c.identity.epoch;
  requireThat(!document.getElementById('submit').disabled,'free-flight program unavailable');
  observer.start();
  document.getElementById('submit').click();
  await until(()=>window.runtimeRunning,5000);
  requireThat(button().disabled&&!c.canChoose(),'context change was possible during free-flight execution');
  await until(()=>!window.runtimeRunning&&!window.runtimeOutcomePending&&state()==='TERMINÉ',90000);
  requireThat(c.wire===wire&&c.identity.epoch===epoch&&manager.encodeCurrent()===bytes&&button().disabled&&
    document.getElementById('runtimeDetail').textContent.includes('drone posé'),'free-flight completion not confirmed');
}
function buildProgram(ws) {
  const takeoff=ws.newBlock('webeeblocks_v2_takeoff'), height=ws.newBlock('math_number');
  const land=ws.newBlock('webeeblocks_v2_land');
  height.setFieldValue('0.4','NUM');takeoff.getInput('HEIGHT').connection.connect(height.outputConnection);
  takeoff.nextConnection.connect(land.previousConnection);
  for(const block of [takeoff,height,land]){block.initSvg();block.render();}
  return {takeoff,height};
}
async function explicitNew(c) {
  const manager=window.WebeeBlocksProjectManager, ws=window.workspace;
  const bytes=manager.encodeCurrent(), stableWire=c.wire, stableEpoch=c.identity.epoch;
  const original=window.confirm;let consent=false,calls=0;
  window.confirm=()=>{calls++;return consent;};
  try {
    await chooser(4,1);click('Démarrer');await until(ready,5000);
    requireThat(calls===0&&c.wire===stableWire&&c.identity.epoch===stableEpoch&&
      manager.encodeCurrent()===bytes,'reselecting current context changed document or native context');
    await record('SAME_CONTEXT_RETAINED',{...snapshot(),bytes,consentCalls:calls});
    const newButton=document.getElementById('projectNew');
    requireThat(!newButton.hidden&&!newButton.disabled,'explicit Nouveau unavailable');
    newButton.click();await until(ready,5000);
    requireThat(calls===1&&c.wire===stableWire&&c.identity.epoch===stableEpoch&&
      manager.encodeCurrent()===bytes,'Nouveau discard refusal changed document or context');
    await record('NEW_DOCUMENT_REFUSED',{...snapshot(),bytes:manager.encodeCurrent(),consentCalls:calls});
    consent=true;newButton.click();await until(ready,5000);
    requireThat(calls===2&&c.wire===stableWire&&c.identity.epoch===stableEpoch&&
      c.backend.ready&&!stableWire.transportClosed&&ws.getAllBlocks(false).length===0&&
      !manager.hasCurrentTarget(),'explicit Nouveau did not replace document or reloaded context');
    await record('NEW_DOCUMENT_CREATED',{...snapshot(),bytes:manager.encodeCurrent(),consentCalls:calls});
  } finally {window.confirm=original;}
}
async function qtFileRebind(c) {
  requireThat(/Firefox\/155\.0\b/.test(navigator.userAgent)&&
    typeof window.showOpenFilePicker!=='function'&&typeof window.showSaveFilePicker!=='function'&&
    document.body.dataset.projectFileMode==='wwi'&&window.WebeeBlocksProjectTransport,
    'real Firefox/Qt file transport not observed');
  const manager=window.WebeeBlocksProjectManager, ws=window.workspace;
  const {height}=buildProgram(ws);
  async function fileAction(id) {
    const control=document.getElementById(id);
    requireThat(!control.disabled,'file action not available: '+id);control.click();
    requireThat(window.runtimeProjectPending,'file operation did not start: '+id);
    await until(()=>!window.runtimeProjectPending,35000);
  }
  const initial=manager.encodeCurrent(), firstEpoch=c.identity.epoch;
  const oldBroker=window.WebeeBlocksProjectTransport;
  await fileAction('projectSaveAs');
  requireThat(manager.hasCurrentTarget()&&manager.currentName()==='first.wbb'&&
    !document.getElementById('projectSave').disabled,'first native Save As did not adopt target');
  height.setFieldValue('0.5','NUM');const edited=manager.encodeCurrent();
  requireThat(edited!==initial,'missing unsaved modification');
  await choose(4,2);
  const intermediateEpoch=c.identity.epoch, newBroker=window.WebeeBlocksProjectTransport;
  requireThat(intermediateEpoch!==firstEpoch && newBroker!==oldBroker && oldBroker.robotWindow.transportClosed &&
    manager.currentName()==='first.wbb'&&!manager.hasCurrentTarget()&&document.getElementById('projectSave').disabled&&
    manager.encodeCurrent()===edited,'retired Qt target reused or document lost');
  await fileAction('projectSaveAs');
  requireThat(manager.hasCurrentTarget()&&manager.currentName()==='second.wbb'&&
    !document.getElementById('projectSave').disabled,'fresh Qt Save As did not adopt target');
  height.setFieldValue('0.6','NUM');
  requireThat(manager.encodeCurrent()!==edited,'Open stimulus did not edit current program');
  const confirm=window.confirm;let consent=0;window.confirm=()=>{consent++;return true;};
  try {await fileAction('projectOpen');}finally{window.confirm=confirm;}
  requireThat(consent===1&&manager.hasCurrentTarget()&&manager.currentName()==='second.wbb'&&
    manager.encodeCurrent()===edited,'real Qt Open did not restore the new saved document');
  await choose(4,1);
  requireThat(manager.encodeCurrent()===edited&&!manager.hasCurrentTarget()&&manager.currentName()==='second.wbb'&&
    newBroker.robotWindow.transportClosed&&c.identity.epoch!==intermediateEpoch&&c.identity.epoch!==firstEpoch,
    'second native retirement did not preserve the document / revoke target');
  await record('QT_FILE_REBIND',{...snapshot(),firstEpoch,intermediateEpoch,initial,edited,
    userAgent:navigator.userAgent,mode:document.body.dataset.projectFileMode,
    sockets:await socketRetirement([oldBroker.robotWindow,newBroker.robotWindow],c.wire)});
}
async function chromeTarget(c,settled=null) {
  const key=c.storageKey+'-target';
  const entry=history.state?.[key];
  const draft=JSON.parse(sessionStorage.getItem(c.storageKey+'-draft'));
  if(settled) Object.assign(settled,{binding:entry?.id??null,draftBinding:draft?.browserTarget??null,
    handleName:entry?.handle?.name??null});
  requireThat(entry?.handle instanceof FileSystemFileHandle && entry.id===draft?.browserTarget,
    'actual Chrome FileSystemFileHandle not bound to the session draft');
  const permission=await entry.handle.queryPermission({mode:'readwrite'});
  if(settled) {
    settled.permission=permission;
    // The old handle may still be bound but genuinely revoked. Do not mask
    // an unsuccessful Save As with the subsequent getFile rejection.
    requireThat(entry.id!==settled.originalBinding&&permission==='granted'&&
      settled.name==='chrome-reauthorized.wbb','explicit Save As did not adopt a fresh writable target');
  }
  return {binding:entry.id,permission,fileBytes:await (await entry.handle.getFile()).text()};
}
async function chromeSaveAs(c,manager,first=false) {
  const title=first?'WebeeBlocks First Admission File Probe':'WebeeBlocks Native File Probe';
  const name=first?'chrome-first-admission.wbb':'chrome-reload.wbb';
  requireThat(typeof showSaveFilePicker==='function' &&
    document.body.dataset.projectFileMode==='browser-native','actual Chrome file API unavailable');
  const control=document.getElementById('projectSaveAs');
  let trusted=false;
  // Same local, post-outcome observation as for reauthorization. Do not
  // publish or await anything from the activation path.
  const observation=window.__ciChromeSaveAs={first,click:null,admission:null,
    diagnostic:null,pendingObserved:false,settled:null};
  const onClick=event=>{
    const active=navigator.userActivation.isActive;
    trusted=event.isTrusted&&active;
    observation.click={trusted:event.isTrusted,active,focus:document.hasFocus()};
  };
  // After the production listener: pending is admission, not proof of picker
  // invocation; activation may already have been consumed.
  const onAdmission=()=>{observation.admission={pending:window.runtimeProjectPending,
    activeAfterListener:navigator.userActivation.isActive};};
  const onDiagnostic=event=>{
    if(event.detail?.operation==='save-as'){
      observation.diagnostic=String(event.detail.technicalMessage||'').slice(0,240);
      document.title=title+' — diagnostic '+observation.diagnostic.slice(0,120);
      window.removeEventListener('webeeblocks-project-file-diagnostic',onDiagnostic);
    }
  };
  control.addEventListener('click',onClick,{once:true,capture:true});
  control.addEventListener('click',onAdmission,{once:true});
  window.addEventListener('webeeblocks-project-file-diagnostic',onDiagnostic);
  try {
    requireThat(!control.disabled,'Chrome Save As unavailable');
    control.focus();
    document.title=title; // Native host sends real Enter to this focused control.
    await record(first?'FIRST_ADMISSION_PICKER_READY':'CHROME_PICKER_READY',{...snapshot(),title:document.title,
      origin:location.origin,userAgent:navigator.userAgent,focused:document.activeElement===control,visible:document.visibilityState});
    requireThat(!navigator.userAgent.includes('HeadlessChrome/') && document.activeElement===control,
      'Chrome graphical picker stimulus not ready: '+navigator.userAgent);
    await until(()=>window.runtimeProjectPending,30000);
    observation.pendingObserved=true;
    await until(()=>!window.runtimeProjectPending,35000);
    const status=document.getElementById('projectFileState');
    observation.settled={name:manager.currentName(),target:manager.hasCurrentTarget(),
      pending:window.runtimeProjectPending,error:status?.dataset.error??null};
  } finally {
    control.removeEventListener('click',onClick,true);
    control.removeEventListener('click',onAdmission);
    window.removeEventListener('webeeblocks-project-file-diagnostic',onDiagnostic);
  }
  requireThat(trusted&&manager.hasCurrentTarget()&&manager.currentName()===name,
    'genuine Chrome Save As did not adopt the external file');
  const actual=await chromeTarget(c);
  requireThat(actual.permission==='granted'&&actual.fileBytes===manager.encodeCurrent(),
    'Chrome picker did not establish writable external file: '+actual.permission);
  await record(first?'FIRST_ADMISSION_FILE_SAVED':'CHROME_FILE_INITIAL',{...snapshot(),...actual,trusted,bytes:manager.encodeCurrent(),
    name:manager.currentName(),userAgent:navigator.userAgent,saveAsObservation:observation,
    ...(first?{clean:manager.sessionDraft().clean,runDisabled:document.getElementById('submit').disabled,
      resetDisabled:document.getElementById('resetSimulation').disabled,contextDisabled:button().disabled}: {})});
  return actual;
}
// The host revokes the exact grant through Chromium's real settings handler.
// Disposable Chrome fixture. Only the explicit post-revocation Save As.
function installRelay(observation) {
  const descriptor=Object.getOwnPropertyDescriptor(window,'showSaveFilePicker');
  const native=window.showSaveFilePicker;
  const probe=observation.relay={attempts:0,calls:0,keys:[],clicks:0};
  const key=event=>probe.keys.push([event.type,event.key,event.isTrusted,event.repeat]);
  window.addEventListener('keydown',key,true);
  window.addEventListener('keyup',key,true);
  let cancel;
  function relay(...args) {
    const start=performance.now();
    return new Promise((resolve,reject)=>{
      let rx,tx,timer,closed=false;
      const topic=crypto.randomUUID(), nonce=crypto.randomUUID();
      function close(){
        closed=true;
        clearTimeout(timer);
        window.removeEventListener('blur',abort);
        window.removeEventListener('pagehide',abort);
        rx?.close();
        tx?.close();
      }
      function abort(){
        if(closed)return;
        close();
        reject(Error('relay cancelled'));
      }
      cancel=abort;
      try {
        requireThat(++probe.attempts===1 && probe.clicks===1 && probe.residual===false &&
          observation.click?.trusted && observation.click.active && observation.click.focus &&
          navigator.userActivation.isActive && document.hasFocus(),'missing fresh gesture');
        rx=new BroadcastChannel(topic);
        tx=new BroadcastChannel(topic);
        rx.onmessage=event=>{
          if(closed||event.data!==nonce)return;
          probe.receipt=performance.now()-start;
          close();
          try {
            probe.issue=performance.now()-start;
            requireThat(probe.receipt<=probe.issue && probe.issue<=1000 &&
              navigator.userActivation.isActive && document.hasFocus() &&
              document.visibilityState==='visible','activation lost');
            probe.calls++;
            resolve(Reflect.apply(native,this,args));
          } catch(error){reject(error);}
        };
        rx.onmessageerror=abort;
        window.addEventListener('blur',abort);
        window.addEventListener('pagehide',abort);
        timer=setTimeout(abort,1000); // Abort only, never dispatch on timeout.
        tx.postMessage(nonce);
      } catch(error){close();reject(error);}
    });
  }
  window.showSaveFilePicker=relay;
  return ()=>{
    cancel?.();
    window.removeEventListener('keydown',key,true);
    window.removeEventListener('keyup',key,true);
    if(descriptor)Object.defineProperty(window,'showSaveFilePicker',descriptor);
    else delete window.showSaveFilePicker;
  };
}
async function revokedChromeSave(c,manager,clean,saved,safe) {
  const key=c.storageKey+'-target', entry=history.state?.[key], ws=window.workspace;
  requireThat(entry?.id===saved.binding&&entry.handle instanceof FileSystemFileHandle&&
    await entry.handle.queryPermission({mode:'readwrite'})==='granted','no legitimate grant to revoke');
  const number=ws.getAllBlocks(false).find(b=>b.type==='math_number');
  requireThat(number,'revocation editing stimulus absent');
  number.setFieldValue(number.getFieldValue('NUM')==='0.6'?'0.5':'0.6','NUM');
  const bytes=manager.encodeCurrent(), name=manager.currentName();
  requireThat(bytes!==clean&&manager.sessionDraft().clean===clean,'revocation must start with dirty work');
  await record('CHROME_REVOKE_READY',{...snapshot(),origin:location.origin,binding:entry.id,
    name,bytes,clean,permission:'granted'});
  const permission=()=>entry.handle.queryPermission({mode:'readwrite'});
  let current='granted', end=Date.now()+15000;
  while(current==='granted'&&Date.now()<end){await delay(100);current=await permission();}
  requireThat(['prompt','denied'].includes(current),'real Chrome grant remained writable');
  requireThat(!navigator.userActivation.isActive,'revoked Save requires absence of a fresh activation');
  const status=document.getElementById('projectFileState'), save=document.getElementById('projectSave');
  let diagnostic=null;
  const onDiagnostic=event=>{if(event.detail?.operation==='save')diagnostic=event.detail.technicalMessage;};
  window.addEventListener('webeeblocks-project-file-diagnostic',onDiagnostic);
  requireThat(!save.disabled,'revoked Save control unavailable for explicit refusal');
  try {
    save.click(); await until(()=>!window.runtimeProjectPending,5000);
  } finally {window.removeEventListener('webeeblocks-project-file-diagnostic',onDiagnostic);}
  current=await permission();
  requireThat(['prompt','denied'].includes(current)&&status.dataset.error==='true'&&!!diagnostic&&
    manager.hasCurrentTarget()&&manager.currentName()===name&&manager.encodeCurrent()===bytes&&
    manager.sessionDraft().clean===clean&&history.state?.[key]?.id===entry.id&&safe(),
    'revoked Save lost work, adopted a different target, or falsely reported success');
  await record('CHROME_REVOKED_SAVE_REFUSED',{...snapshot(),binding:entry.id,name,bytes,clean,
    permission:current,activation:false,target:manager.hasCurrentTarget(),message:status.textContent,diagnostic});
  // Explicit Save As to a fresh external file: no implicit new permission or
  // alteration of the revoked file is acceptable. Keep the existing Open test.
  const saveAs=document.getElementById('projectSaveAs');let trusted=false;
  // Disposable fixture only. Retain observations locally; read them via the
  // private host CDP connection after the outcome, never during activation.
  const observation=window.__ciChromeReauthorize={click:null,admission:null,diagnostic:null,
    pendingObserved:false,settled:null};
  const restore=installRelay(observation);
  const onClick=event=>{
    observation.relay.clicks++;
    const active=navigator.userActivation.isActive;
    trusted=event.isTrusted&&active;
    observation.click={trusted:event.isTrusted,active,focus:document.hasFocus()};
  };
  const onAdmission=()=>{observation.admission={pending:window.runtimeProjectPending};};
  const onSaveDiagnostic=event=>{
    if(event.detail?.operation==='save-as'){
      observation.diagnostic=String(event.detail.technicalMessage||'').slice(0,240);
      window.removeEventListener('webeeblocks-project-file-diagnostic',onSaveDiagnostic);
    }
  };
  saveAs.addEventListener('click',onClick,{once:true,capture:true});
  // Registered after the production listener, observe synchronous admission.
  saveAs.addEventListener('click',onAdmission,{once:true});
  window.addEventListener('webeeblocks-project-file-diagnostic',onSaveDiagnostic);
  try {
    requireThat(!saveAs.disabled,'explicit recovery Save As unavailable');
    saveAs.focus();document.title='WebeeBlocks Reauthorize File Probe';
    observation.relay.residual=navigator.userActivation.isActive;
    requireThat(!observation.relay.residual,'residual activation before Enter');
    await record('CHROME_REAUTHORIZE_READY',{...snapshot(),focused:document.activeElement===saveAs,bytes});
    await until(()=>window.runtimeProjectPending,30000);
    observation.pendingObserved=true;
    await until(()=>!window.runtimeProjectPending,35000);
  } finally {
    restore();
    saveAs.removeEventListener('click',onClick,true);
    saveAs.removeEventListener('click',onAdmission);
    window.removeEventListener('webeeblocks-project-file-diagnostic',onSaveDiagnostic);
  }
  const probe=observation.relay;
  requireThat(probe.calls===1 && probe.attempts===1 && probe.clicks===1 &&
    JSON.stringify(probe.keys)===JSON.stringify([['keydown','Enter',true,false],['keyup','Enter',true,false]]),
    'ambiguous reauthorization gesture');
  // The actual operation has settled: no extra stimulus or work on its
  // activation path. Keep this witness even if the native read later fails.
  const baseline=manager.sessionDraft().clean;
  const settled=observation.settled={originalBinding:entry.id,permission:null,
    name:manager.currentName(),target:manager.hasCurrentTarget(),pending:window.runtimeProjectPending,
    error:status.dataset.error,message:status.textContent,workPreserved:manager.encodeCurrent()===bytes,
    baselineUnchanged:baseline===clean,baselineMatchesWork:baseline===bytes,safe:safe()};
  const actual=await chromeTarget(c,settled);
  requireThat(trusted&&manager.hasCurrentTarget()&&manager.currentName()==='chrome-reauthorized.wbb'&&
    actual.permission==='granted'&&actual.binding!==entry.id&&actual.fileBytes===bytes&&
    manager.encodeCurrent()===bytes&&manager.sessionDraft().clean===bytes&&status.dataset.error==='false'&&safe(),
    'explicit Save As did not recover exact dirty work');
  await record('CHROME_REAUTHORIZED',{...snapshot(),...actual,trusted,bytes,
    name:manager.currentName(),clean:manager.sessionDraft().clean});
}
// Interrupt a fully settled admission: native GUI close for Firefox/Qt,
// actual browser WebSocket close for Chrome. Neither the product state nor
// the filesystem APIs are replaced by the probe.
async function offlineDocument(c,manager) {
  const ws=window.workspace, wire=c.wire, before=manager.encodeCurrent();
  const control=id=>document.getElementById(id);
  const available=id=>!control(id).hidden&&!control(id).disabled;
  const safe=()=>state()==='ERREUR'&&!c.identity&&!c.backend.ready&&
    window.runtimeSafetyUnknown&&!window.runtimeRunning&&!window.runtimeOutcomePending&&
    control('submit').disabled&&control('resetSimulation').disabled&&button().disabled;
  requireThat(wire.socket instanceof WebSocket&&wire.socket.readyState===WebSocket.OPEN&&
    c.backend.ready&&!window.runtimeRunning&&!window.runtimeOutcomePending,'offline stimulus not settled');
  let closingBytes=before;
  if(qtFiles) {
    // The host will send a genuine WM_DELETE_WINDOW to the owned Webots
    // main window. Dirty the document *before* that event, never close its
    // transport here or fake a browser acknowledgement.
    const number=ws.getAllBlocks(false).find(b=>b.type==='math_number');
    requireThat(number,'native closure editing stimulus absent');
    number.setFieldValue(number.getFieldValue('NUM')==='0.8'?'0.7':'0.8','NUM');
    closingBytes=manager.encodeCurrent();
    const clean=manager.sessionDraft().clean;
    requireThat(closingBytes!==before&&closingBytes!==clean,'native closure requires dirty bytes');
    await record('NATIVE_CLOSE_READY',{...snapshot(),before,bytes:closingBytes,clean,
      name:manager.currentName(),socket:wire.socket.readyState});
  } else {
    wire.socket.close(1000,'CI offline witness');
  }
  await until(()=>wire.socket.readyState===WebSocket.CLOSED&&wire.transportClosed&&safe(),qtFiles?20000:8000);
  requireThat(available('projectNew')&&!ws.isReadOnly()&&!control('blocklyDiv').inert&&
    manager.encodeCurrent()===closingBytes,'native interruption locked or changed the document');
  if(qtFiles) {
    requireThat(available('projectRecover'),'native closure lost the document recovery action');
    control('projectRecover').click();
    const dialog=control('projectRecoveryDialog'), recovered=control('projectRecoveryText').value;
    requireThat(dialog.open&&recovered===closingBytes,'native closure lost the dirty program');
    dialog.close();
    await record('NATIVE_CLOSE_RECOVERED',{...snapshot(),bytes:recovered,clean:manager.sessionDraft().clean,
      name:manager.currentName(),socket:wire.socket.readyState,transportClosed:wire.transportClosed,
      safetyUnknown:window.runtimeSafetyUnknown});
  }
  const name=manager.currentName(), initial=chromeFiles?await chromeTarget(c):null;
  const number=ws.getAllBlocks(false).find(b=>b.type==='math_number');
  requireThat(number,'offline editing stimulus absent');
  number.setFieldValue('0.9','NUM');
  const bytes=manager.encodeCurrent();
  requireThat(bytes!==before&&manager.currentName()===name&&safe(),'offline edit failed');
  let saved=null,recovery=null,beforeWrite=null;
  const openAvailable=available('projectOpen'),saveAvailable=available('projectSave'),saveAsAvailable=available('projectSaveAs');
  if(chromeFiles) {
    const dirty=await chromeTarget(c);beforeWrite=dirty;
    requireThat(initial.permission==='granted'&&initial.fileBytes===before&&dirty.binding===initial.binding&&
      dirty.fileBytes===before&&openAvailable&&saveAvailable&&saveAsAvailable,'offline Chrome file authorization lost or implicit write');
    control('projectSave').click();await until(()=>!window.runtimeProjectPending,5000);
    saved=await chromeTarget(c);
    requireThat(saved.binding===initial.binding&&saved.permission==='granted'&&saved.fileBytes===bytes&&
      manager.sessionDraft().clean===bytes&&control('projectFileState').dataset.error==='false'&&safe(),
      'explicit offline Chrome Save failed or restored execution authority');
  } else {
    requireThat(!openAvailable&&!saveAvailable&&!saveAsAvailable&&available('projectRecover')&&
      !manager.hasCurrentTarget(),'closed Qt broker falsely offered file access');
    control('projectRecover').click();
    const dialog=control('projectRecoveryDialog');
    requireThat(dialog.open&&control('projectRecoveryText').value===bytes,'offline Qt recovery lost edited bytes');
    recovery=control('projectRecoveryText').value;dialog.close();
  }
  const savedOrRecovered=manager.encodeCurrent();
  if(chromeRevocation) await revokedChromeSave(c,manager,bytes,saved,safe);
  let calls=0;const confirm=window.confirm;
  window.confirm=()=>{calls++;return true;};
  try {control('projectNew').click();await until(()=>!window.runtimeProjectPending,5000);}
  finally {window.confirm=confirm;}
  requireThat(ws.getAllBlocks(false).length===0&&!manager.hasCurrentTarget()&&safe()&&
    wire.pendingMsgs.length===0&&wire.closeListeners.length===0,'offline Nouveau failed or native safety authority restored');
  await record('OFFLINE_DOCUMENT',{...snapshot(),before,name,bytes,saved,recovery,beforeWrite,savedOrRecovered,
    openAvailable,saveAvailable,saveAsAvailable,consentCalls:calls,newBytes:manager.encodeCurrent(),
    target:manager.hasCurrentTarget(),socket:wire.socket.readyState,transportClosed:wire.transportClosed,
    queued:wire.pendingMsgs.length,listeners:wire.closeListeners.length,safetyUnknown:window.runtimeSafetyUnknown,
    runDisabled:control('submit').disabled,resetDisabled:control('resetSimulation').disabled,contextDisabled:button().disabled});
  if(chromeFiles) {
    // Ouvrir must actually work, not just be enabled. Use a second trusted
    // XTEST activation and the original external file with different bytes.
    const open=control('projectOpen');let trusted=false;
    // Publish the actual browser-side activation in the X11 title without
    // an extra request or await before the native picker. A timeout can then
    // distinguish lost input from an activated but refused/unseen picker.
    open.addEventListener('click',event=>{
      trusted=event.isTrusted&&navigator.userActivation.isActive;
      document.title='WebeeBlocks Offline Open Probe — click '+(trusted?'trusted':'untrusted');
    },{once:true,capture:true});
    window.addEventListener('webeeblocks-project-file-diagnostic',event=>{
      if(event.detail?.operation==='open')document.title='WebeeBlocks Offline Open Probe — diagnostic '+String(event.detail?.technicalMessage||'').slice(0,120);
    },{once:true});
    requireThat(available('projectOpen'),'offline Open unavailable after Nouveau');
    open.focus();document.title='WebeeBlocks Offline Open Probe';
    await record('CHROME_OFFLINE_OPEN_READY',{...snapshot(),title:document.title,focused:document.activeElement===open});
    await until(()=>window.runtimeProjectPending,30000);
    await until(()=>!window.runtimeProjectPending,35000);
    const actual=await chromeTarget(c);
    const handle=history.state?.[c.storageKey+'-target']?.handle;
    const readable=await handle.queryPermission({mode:'read'});
    requireThat(trusted&&manager.hasCurrentTarget()&&manager.currentName()==='chrome-initial.wbb'&&
      readable==='granted'&&actual.fileBytes===manager.encodeCurrent()&&actual.fileBytes!==bytes&&
      control('projectFileState').dataset.error==='false'&&safe(),'native offline Open failed or restored execution authority');
    await record('CHROME_OFFLINE_OPENED',{...snapshot(),trusted,readable,name:manager.currentName(),
      bytes:manager.encodeCurrent(),fileBytes:actual.fileBytes,target:manager.hasCurrentTarget(),
      safetyUnknown:window.runtimeSafetyUnknown,runDisabled:control('submit').disabled,
      resetDisabled:control('resetSimulation').disabled,contextDisabled:button().disabled});
  }
}
// Read-only native capability on the actual authenticated wire. STOP ACK
// can precede physical ground confirmation; do not reload on that ACK alone.
async function waitResetOnly(c) {
  const wire=c.wire, nonce=Array.from(crypto.getRandomValues(new Uint8Array(16)),
    b=>b.toString(16).padStart(2,'0')).join('');
  const expected='GP_CONTEXT_V1 RESET_REQUIRED nonce='+nonce+
    ' course='+c.identity.course+' epoch='+c.identity.epoch;
  const previous=wire.receive;
  let observed=null;
  function receive(value,robot) {
    if(value===expected)observed=value;
    else previous.call(wire,value,robot);
  }
  wire.receive=receive;
  try {
    const end=Date.now()+35000;
    while(!observed&&!wire.transportClosed&&Date.now()<end) {
      wire.send('GP_CONTEXT_V1 GET nonce='+nonce);
      await delay(250);
    }
    requireThat(observed===expected,'terminal native RESET capability not confirmed');
    return observed;
  } finally {if(wire.receive===receive)wire.receive=previous;}
}
async function reloadTerminal(c,manager,previous,terminal,extra={}) {
  const documentEpoch=c.wire.documentSession.encode('GP_CONTEXT_V1 GET nonce='+'a'.repeat(32)).split(' ')[2];
  const saved={terminal,course:c.identity.course,epoch:c.identity.epoch,
    bytes:manager.encodeCurrent(),name:manager.currentName(),clean:manager.sessionDraft().clean,
    target:manager.hasCurrentTarget(),documentEpoch};
  requireThat(saved.bytes===previous.bytes&&saved.clean===previous.clean,
    'terminal simulation changed restored document');
  await record('TERMINAL_'+terminal+'_BEFORE_RELOAD',{...snapshot(),...saved,...extra,
    runDisabled:document.getElementById('submit').disabled,contextDisabled:button().disabled});
  sessionStorage.setItem(reloadKey+'-document',JSON.stringify(saved));
  sessionStorage.setItem(reloadKey,String(seq));
  window.location.reload();
}
async function stopThenReload(c,manager,previous) {
  const submit=document.getElementById('submit');
  let admitted=false;
  const tick=event=>{
    const binding=window.WebeeBlocksRouteClockBinding?.();
    const raw=event.detail?.raw||'';
    const match=/^GP_ROUTE_CLOCK_V1 TICK nonce=([0-9a-f]{32}) attempt=([1-9][0-9]*) seconds=([1-9][0-9]*)$/.exec(raw);
    if(binding&&match&&match[1]===binding.nonce&&Number(match[2])===binding.attempt)admitted=true;
  };
  window.addEventListener('webeeblocks-route-native-clock',tick);
  try {
    requireThat(!submit.disabled,'STOP witness program unavailable');
    submit.click();
    await until(()=>window.runtimeRunning&&admitted,35000);
    requireThat(button().disabled&&!submit.disabled,'STOP witness did not enter native execution');
    submit.click(); // real pupil STOP, not LAND or an injected terminal state
    await until(()=>state()==='ARRÊTÉ'&&!window.runtimeRunning&&!window.runtimeOutcomePending&&
      !window.runtimeStopPending&&!window.runtimeSafetyUnknown,35000);
  } finally {window.removeEventListener('webeeblocks-route-native-clock',tick);}
  const nativeResetOnly=await waitResetOnly(c);
  requireThat(state()==='ARRÊTÉ'&&!window.runtimeSafetyUnknown&&
    c.identity.epoch===previous.epoch&&manager.encodeCurrent()===previous.bytes&&
    manager.hasCurrentTarget()===previous.target,'STOP lost document or native context');
  await reloadTerminal(c,manager,previous,'STOP',{nativeResetOnly,admitted});
}
async function main() {
  if(firstAdmission && reloadSequence===null) {
    await until(()=>window.WebeeBlocksProjectManager && state()==='ERREUR' && document.body.dataset.projectFileMode);
    const c=pristine(), manager=window.WebeeBlocksProjectManager, ws=window.workspace;
    const control=id=>document.getElementById(id);
    const available=id=>!control(id).hidden&&!control(id).disabled;
    const safe=()=>!c.identity&&!window.runtimeBackend&&!window.runtimeRunning &&
      control('submit').disabled&&control('resetSimulation').disabled&&button().disabled;
    const firstChecks={
      authenticated: firstInterrupted?.authenticated===true, draftAbsent:firstInterrupted?.draftAbsent===true,
      socketClosed:firstInterrupted?.socket instanceof WebSocket&&firstInterrupted.socket.readyState===WebSocket.CLOSED,
      safe:safe(), editorReady:c.editorReady===true, editable:!ws.isReadOnly()&&!control('blocklyDiv').inert,
      toolboxItems:ws.getToolbox()?.getToolboxItems()?.length??0,
      newAvailable:available('projectNew'), openAvailable:available('projectOpen'), saveAsAvailable:available('projectSaveAs'),
      saveDisabled:!available('projectSave'), targetAbsent:!manager.hasCurrentTarget(), empty:!ws.getAllBlocks(false).length,
      mode:document.body.dataset.projectFileMode
    };
    requireThat(Object.entries(firstChecks).every(([key,value])=>key==='toolboxItems'?value>0:
      key==='mode'?value==='browser-native':value===true),
      'first legitimate document remained locked after native admission failure: '+JSON.stringify(firstChecks));
    await record('FIRST_ADMISSION_UNAVAILABLE',{...snapshot(),documentEpoch:firstInterrupted.documentEpoch,
      draftAbsent:firstInterrupted.draftAbsent,authenticated:firstInterrupted.authenticated,
      toolboxItems:firstChecks.toolboxItems,mode:firstChecks.mode,socket:firstInterrupted.socket.readyState,bytes:manager.encodeCurrent(),target:manager.hasCurrentTarget(),
      newAvailable:available('projectNew'),openAvailable:available('projectOpen'),saveAsAvailable:available('projectSaveAs'),
      saveDisabled:!available('projectSave'),runDisabled:control('submit').disabled,
      resetDisabled:control('resetSimulation').disabled,contextDisabled:button().disabled});
    control('projectNew').click();
    await until(()=>!window.runtimeProjectPending,5000);
    requireThat(!ws.getAllBlocks(false).length&&!manager.hasCurrentTarget()&&safe(),'first Nouveau changed native authority');
    buildProgram(ws);
    const bytes=manager.encodeCurrent();
    requireThat(ws.getAllBlocks(false).length===3&&manager.isDirty()&&safe(),'first document edit not available');
    const saved=await chromeSaveAs(c,manager,true);
    requireThat(saved.fileBytes===bytes&&manager.encodeCurrent()===bytes&&manager.sessionDraft().clean===bytes&&safe(),
      'first document save changed native authority or work');
    sessionStorage.setItem(firstKey,JSON.stringify({bytes,name:manager.currentName(),binding:saved.binding,
      documentEpoch:firstInterrupted.documentEpoch}));
    sessionStorage.setItem(reloadKey,String(seq));
    window.location.reload(); // clean document: no consent bypass
    return;
  }
  if(reloadSequence!==null && !firstPrevious) {
    const previous=JSON.parse(sessionStorage.getItem(reloadKey+'-document'));
    await until(()=>window.WebeeBlocksProjectManager &&
      (previous.terminal ? state()==='TERMINÉ' && !document.getElementById('resetSimulation').disabled :
        state()==='PRÊT' && ready()));
    const c=pristine(), manager=window.WebeeBlocksProjectManager;
    if(previous.interrupted || previous.terminal) {
      if(previous.interrupted) {
        const fileName=manager.currentName(), detail=document.getElementById('runtimeDetail').textContent;
        requireThat(c.choice?.course===previous.course && c.identity?.epoch===previous.epoch &&
          c.requestedChoice?.activity===0 && c.wire.documentSession.recovered() &&
          !window.runtimeRunning && !window.runtimeOutcomePending &&
          manager.encodeCurrent()===previous.bytes && fileName===previous.name &&
          manager.sessionDraft().clean===previous.clean &&
          detail.includes('Contexte demandé non confirmé : Vol libre') &&
          detail.includes('Contexte disponible : A4'),
          'interrupted LOAD reload did not preserve request, actual native context and document');
        if(qtFiles)requireThat(manager.hasCurrentTarget(),'interrupted LOAD revoked same-broker Qt authorization');
        if(chromeFiles)requireThat(manager.hasCurrentTarget()&&(await chromeTarget(c)).permission==='granted',
          'interrupted LOAD revoked valid Chrome authorization');
        await record('INTERRUPTED_RELOAD_RECOVERED',{...snapshot(),requested:c.requestedChoice.course,
          bytes:manager.encodeCurrent(),name:fileName,clean:manager.sessionDraft().clean,
          detail,target:manager.hasCurrentTarget(),running:window.runtimeRunning});
        const oldWire=c.wire;
        await choose(0,1);
        requireThat(oldWire.transportClosed && c.identity.epoch!==previous.epoch &&
          manager.encodeCurrent()===previous.bytes && manager.currentName()===fileName &&
          manager.sessionDraft().clean===previous.clean && c.requestedChoice===c.choice,
          'explicit return to free flight after interrupted LOAD failed or changed document');
        if(qtFiles)requireThat(!manager.hasCurrentTarget(),'old broker reference survived real retirement');
        if(chromeFiles)requireThat(manager.hasCurrentTarget()&&(await chromeTarget(c)).permission==='granted',
          'world retirement changed the valid Chrome target');
        await record('FREE_AFTER_INTERRUPTION',{...snapshot(),requested:c.requestedChoice.course,
          bytes:manager.encodeCurrent(),name:fileName,clean:manager.sessionDraft().clean,
          target:manager.hasCurrentTarget(),oldWireClosed:oldWire.transportClosed,
          sockets:await socketRetirement([oldWire],c.wire)});
        // Exercise a new interleaving, not a second READY-only reload:
        // complete the restored program in Vol libre, then reload BEFORE RESET.
        const observer=observeFlightWork(window.workspace,manager);
        try {await completeFreeFlight(c,manager,previous.bytes,observer);}
        finally {observer.finish();}
        await reloadTerminal(c,manager,previous,'LAND');
        return;
      }
      const reset=document.getElementById('resetSimulation');
      const documentEpoch=c.wire.documentSession.encode('GP_CONTEXT_V1 GET nonce='+'b'.repeat(32)).split(' ')[2];
      requireThat(c.identity?.kind==='RESET_REQUIRED'&&c.identity.epoch===previous.epoch&&
        c.identity.course===previous.course&&c.wire.documentSession.recovered()&&
        documentEpoch!==previous.documentEpoch&&window.runtimeTerminal&&!window.runtimeSafetyUnknown&&
        !window.runtimeRunning&&!window.runtimeOutcomePending&&!window.runtimeResetPending&&
        document.getElementById('submit').disabled&&button().disabled&&!reset.disabled&&!reset.hidden&&
        manager.encodeCurrent()===previous.bytes&&manager.currentName()===previous.name&&
        manager.sessionDraft().clean===previous.clean&&manager.hasCurrentTarget()===previous.target,
        'terminal reload did not preserve work and grant only an explicit RESET');
      if(chromeFiles)requireThat((await chromeTarget(c)).permission==='granted','terminal reload revoked Chrome permission');
      const brokerDeferred=qtFiles && previous.terminal==='STOP' ?
        document.body.dataset.projectFileMode==='unavailable' &&
        document.getElementById('projectOpen').disabled && document.getElementById('projectSaveAs').disabled &&
        !document.getElementById('projectNew').disabled : null;
      if(qtFiles&&previous.terminal==='STOP')requireThat(brokerDeferred,'terminal recovery waits on or invents native file capability');
      await record(previous.terminal==='STOP'?'STOP_RELOAD_RECOVERED':'TERMINAL_RELOAD_RECOVERED',{...snapshot(),bytes:manager.encodeCurrent(),name:manager.currentName(),
        clean:manager.sessionDraft().clean,target:manager.hasCurrentTarget(),documentEpoch,
        runDisabled:document.getElementById('submit').disabled,contextDisabled:button().disabled,
        resetEnabled:!reset.disabled,resetRequired:c.identity.kind==='RESET_REQUIRED',running:window.runtimeRunning,brokerDeferred});
      const terminalWire=c.wire;
      reset.click();
      await until(()=>ready()&&state()==='PRÊT',45000);
      requireThat(c.wire===terminalWire&&c.identity.epoch===previous.epoch&&c.identity.kind==='CURRENT'&&
        !window.runtimeTerminal&&!window.runtimeRunning&&!window.runtimeSafetyUnknown&&
        manager.encodeCurrent()===previous.bytes&&manager.currentName()===previous.name&&
        manager.sessionDraft().clean===previous.clean&&manager.hasCurrentTarget()===previous.target,
        'terminal recovery RESET changed work or failed to admit the same native context');
      if(qtFiles)await until(()=>document.body.dataset.projectFileMode==='wwi' && !document.getElementById('projectOpen').disabled,10000);
      await record(previous.terminal==='STOP'?'STOP_RELOAD_RESET':'TERMINAL_RELOAD_RESET',{...snapshot(),bytes:manager.encodeCurrent(),name:manager.currentName(),
        clean:manager.sessionDraft().clean,target:manager.hasCurrentTarget(),documentEpoch,
        running:window.runtimeRunning,ready:c.canChoose(),brokerAvailable:qtFiles?document.body.dataset.projectFileMode==='wwi':null});
      if(previous.terminal==='LAND') {await stopThenReload(c,manager,previous);return;}
      if(chromeFiles||qtFiles)await offlineDocument(c,manager);
      // The existing offline Open witness ends on a clean, authorized file.
      // Make a distinct edit and leave it unsaved for the host's real close
      // gesture. Do not install an unload handler or simulate a confirmation.
      let browserClose=null;
      if(chromeRevocation) {
        const clean=manager.sessionDraft().clean;
        const before=await chromeTarget(c);
        const number=window.workspace.getAllBlocks(false).find(b=>b.type==='math_number');
        const cleanEvent=new Event('beforeunload',{cancelable:true});
        requireThat(number&&clean===manager.encodeCurrent()&&before.fileBytes===clean&&
          window.dispatchEvent(cleanEvent)&&!cleanEvent.defaultPrevented,
          'clean browser close contrast absent or blocked');
        number.setFieldValue(number.getFieldValue('NUM')==='0.6'?'0.7':'0.6','NUM');
        const bytes=manager.encodeCurrent();
        const after=await chromeTarget(c);
        const dirtyEvent=new Event('beforeunload',{cancelable:true});
        requireThat(bytes!==clean&&manager.sessionDraft().clean===clean&&
          !window.dispatchEvent(dirtyEvent)&&dirtyEvent.defaultPrevented&&
          before.binding===after.binding&&after.fileBytes===clean&&
          navigator.userActivation.hasBeenActive&&manager.hasCurrentTarget(),
          'dirty browser close contrast absent');
        document.title='WebeeBlocks Dirty Close Probe';
        browserClose={origin:location.origin,title:document.title,bytes,clean,
          name:manager.currentName(),binding:after.binding,stickyActivation:true};
      }
      sessionStorage.removeItem(reloadKey);
      sessionStorage.removeItem(reloadKey+'-document');
      await record('PASS',{...snapshot(),browserClose});
      return;
    }
    requireThat(c.choice?.course===previous.course && c.identity?.epoch===previous.epoch &&
      c.backend.ready && c.wire.documentSession.recovered() && !window.runtimeRunning &&
      manager.encodeCurrent()===previous.bytes && manager.currentName()===previous.name,
      'reload did not recover exact edited program and admit only a fresh document');
    const newEnvelope=c.wire.documentSession.encode('GP_CONTEXT_V1 GET nonce='+previous.probe);
    const documentEpoch=newEnvelope.split(' ')[2];
    requireThat(documentEpoch!==previous.stale.split(' ')[2],'document authority did not rotate');
    const raw=new c.RobotWindow({preserveDocument:true});
    let staleAccepted=false;
    raw.receive=value=>{if(value.includes(previous.probe))staleAccepted=true;};
    raw.send(previous.stale);
    await delay(800);raw.endSession();
    requireThat(!staleAccepted,'retired document could still query native context');
    let chromeRecovered=null;
    if(chromeFiles) {
      const actual=await chromeTarget(c);
      requireThat(manager.hasCurrentTarget()&&actual.binding===previous.chromeBinding&&
        actual.permission==='granted'&&actual.fileBytes===previous.saved,
        'Chrome reload did not preserve the authorized target / unchanged disk: '+JSON.stringify(actual));
      chromeRecovered=actual;
    }
    if(qtFiles||chromeFiles) {
      requireThat(manager.hasCurrentTarget()&&!document.getElementById('projectSave').disabled,
        'same native broker lost its legitimately retained reference: '+JSON.stringify({
          target:manager.hasCurrentTarget(), saveDisabled:document.getElementById('projectSave').disabled,
          mode:document.body.dataset.projectFileMode, epochMatches:manager.sessionDraft().brokerEpoch===c.identity.epoch}));
      // Same-file Save must not open another dialog or change the program.
      document.getElementById('projectSave').click();
      await until(()=>!window.runtimeProjectPending,5000);
      requireThat(document.getElementById('projectFileState').dataset.error==='false' &&
        manager.currentName()===previous.name && manager.encodeCurrent()===previous.bytes,
        'same-file Save after recovery failed');
    }
    if(chromeFiles) {
      const afterSave=await chromeTarget(c);
      requireThat(afterSave.binding===chromeRecovered.binding&&afterSave.fileBytes===previous.bytes,
        'explicit Chrome Save did not commit exact recovered bytes at the same target');
    }
    await record('RELOAD_RECOVERED',{...snapshot(),previousEpoch:previous.epoch,
      bytes:manager.encodeCurrent(),name:manager.currentName(),staleAccepted,
      documentEpoch,previousDocumentEpoch:previous.stale.split(' ')[2],
      target:manager.hasCurrentTarget(),chromeRecovered,sockets:await socketRetirement([raw],c.wire)});
    // Interrupt precisely after the real UI persists the requested course
    // and before the browser emits LOAD. Do not fabricate a native response.
    const wire=c.wire, originalSend=wire.send.bind(wire);
    let withheld=false;
    wire.send=function(message) {
      if(/^GP_CONTEXT_V1 LOAD index=35 nonce=[0-9a-f]{32} epoch=[0-9a-f]{32}$/.test(message)){
        requireThat(!withheld && c.requestedChoice.activity===0 &&
          sessionStorage.getItem(c.storageKey+'-course')===c.requestedChoice.course,
          'LOAD interruption was not after persisted intent');
        withheld=true;return;
      }
      return originalSend(message);
    };
    await chooser(0,1);click('Démarrer');
    await until(()=>withheld,3000);
    const interrupted={interrupted:true,course:c.identity.course,epoch:c.identity.epoch,
      bytes:manager.encodeCurrent(),name:manager.currentName(),clean:manager.sessionDraft().clean};
    await record('INTERRUPTED_LOAD',{...snapshot(),requested:c.requestedChoice.course,
      bytes:interrupted.bytes,name:interrupted.name,clean:interrupted.clean,
      target:manager.hasCurrentTarget(),withheld});
    sessionStorage.setItem(reloadKey+'-document',JSON.stringify(interrupted));
    sessionStorage.setItem(reloadKey,String(seq));
    window.location.reload();
    return;
  }
  await until(()=>window.WebeeBlocksProjectManager && pristine()?.identity && ready());
  const c=pristine();
  if(firstAdmission) {
    const manager=window.WebeeBlocksProjectManager, target=await chromeTarget(c);
    requireThat(firstPrevious && c.wire.documentSession.recovered() &&
      manager.encodeCurrent()===firstPrevious.bytes&&manager.sessionDraft().clean===firstPrevious.bytes&&
      manager.currentName()===firstPrevious.name&&manager.hasCurrentTarget()&&
      target.binding===firstPrevious.binding&&target.permission==='granted'&&target.fileBytes===firstPrevious.bytes&&
      !window.runtimeRunning,'first document changed or lost its target on admission');
    const documentEpoch=c.wire.documentSession.encode('GP_CONTEXT_V1 GET nonce='+'d'.repeat(32)).split(' ')[2];
    requireThat(documentEpoch!==firstPrevious.documentEpoch,'initial failed admission reused document authority');
    await record('FIRST_ADMISSION_RECOVERED',{...snapshot(),...target,bytes:manager.encodeCurrent(),
      clean:manager.sessionDraft().clean,name:manager.currentName(),documentEpoch,recovered:c.wire.documentSession.recovered(),
      target:manager.hasCurrentTarget(),running:window.runtimeRunning});
    sessionStorage.removeItem(firstKey);
  }
  requireThat(state()==='PRÊT' && c.choice?.activity===0 && c.identity.course==='gp-free-flight-v1' &&
    window.runtimeBackend===c.backend && c.backend.ready && document.getElementById('activityTitle').textContent==='Vol libre',
    'startup did not admit canonical free-flight context');
  const counts=Array.from({length:8},(_,i)=>c.catalog.filter(x=>x.activity===i+1).length);
  requireThat(JSON.stringify(counts)==='[1,1,1,3,5,5,7,12]','catalogue does not represent all prepared alternatives');
  const homeWire=c.wire, homeEpoch=c.identity.epoch;
  requireThat(c.catalog.length===36&&c.catalog.filter(x=>x.activity===0).length===1,'missing or duplicated free flight');
  await record('FREE_READY',snapshot());
  await chooser(4,1);click('Annuler');await until(ready,3000);
  requireThat(c.wire===homeWire&&c.identity.epoch===homeEpoch&&c.choice?.activity===0,'cancel produced native effect');
  await record('CANCELLED',snapshot());
  // A4-v3 is removed from the temporary project by the independent host after
  // staging; the browser still offers it, so the real native resource check
  // must refuse it rather than admit a nonexistent context.
  await chooser(4,3);click('Démarrer');await until(ready,8000);
  requireThat(c.wire===homeWire&&c.identity.epoch===homeEpoch&&c.choice?.activity===0,'unavailable world changed context');
  const refusal=document.getElementById('projectFileState');
  requireThat(refusal.dataset.error==='true'&&refusal.textContent.includes('Parcours non démarré'),
    'native refusal did not produce explicit pupil-facing context feedback');
  await record('UNAVAILABLE_REFUSED',{...snapshot(),userMessage:refusal.textContent});
  // Refute stale epoch and out-of-range requests through the actual owner wire;
  // the retired home-only Python dispatcher is no longer involved.
  async function refused(index, epoch, nonce) {
    const previous=c.wire.receive;
    let reply=null;
    c.wire.receive=function(message,robot) {
      if(message.includes(nonce) && message.startsWith('GP_CONTEXT_V1 '))reply=message;
      else previous.call(c.wire,message,robot);
    };
    try {
      c.wire.send('GP_CONTEXT_V1 LOAD index='+index+' nonce='+nonce+' epoch='+epoch);
      await until(()=>reply!==null,5000);
      requireThat(reply==='GP_CONTEXT_V1 REFUSED nonce='+nonce,'invalid native context request not refused');
    } finally {c.wire.receive=previous;}
  }
  await refused(35,homeEpoch==='a'.repeat(32)?'b'.repeat(32):'a'.repeat(32),'c'.repeat(32));
  await refused(36,homeEpoch,'d'.repeat(32));
  const ws=window.workspace;
  const documentManager=window.WebeeBlocksProjectManager;
  const observer=observeFlightWork(ws,documentManager);
  let takeoff,freeBytes,flightWork;
  try {
    // Reuse the program created before first admission.
    if(firstAdmission) {
      takeoff=ws.getAllBlocks(false).find(b=>b.type==='webeeblocks_v2_takeoff');
      requireThat(takeoff&&ws.getAllBlocks(false).length===3,'first program was not recovered');
    } else ({takeoff}=buildProgram(ws));
    freeBytes=documentManager.encodeCurrent();
    await completeFreeFlight(c,documentManager,freeBytes,observer);
    requireThat(c.wire===homeWire&&c.identity.epoch===homeEpoch,'initial flight changed incarnation');
  } finally {flightWork=observer.finish();}
  await record('FREE_FLIGHT_COMPLETED',{...snapshot(),bytes:freeBytes,transitionBlocked:true,completionDetail:document.getElementById('runtimeDetail').textContent,flightWork});
  document.getElementById('resetSimulation').click();
  await until(()=>ready()&&state()==='PRÊT',45000);
  requireThat(c.wire===homeWire&&c.identity.epoch===homeEpoch&&documentManager.encodeCurrent()===freeBytes,'RESET did not preserve free-flight document');
  const cleanBeforeRepeat=documentManager.sessionDraft().clean;
  await record('FREE_RESET',{...snapshot(),bytes:freeBytes,clean:cleanBeforeRepeat});
  // Pareto: one repeat of the exact first flight, after three ordinary LOADs.
  // Keep the original program, document manager and workspace untouched.
  const repeatedRetired=[],repeatedEpochs=new Set([homeEpoch]);
  for(const [a,v,stage] of [[4,1,'REPEAT_A4'],[1,1,'REPEAT_A1'],[0,1,'FREE_REPEAT_READY']]) {
    const retired=c.wire;
    await choose(a,v);
    requireThat(retired.transportClosed&&!repeatedEpochs.has(c.identity.epoch)&&
      window.workspace===ws&&window.WebeeBlocksProjectManager===documentManager&&
      documentManager.encodeCurrent()===freeBytes&&documentManager.sessionDraft().clean===cleanBeforeRepeat,
      'repeat transition lost document or reused incarnation');
    repeatedRetired.push(retired);repeatedEpochs.add(c.identity.epoch);
    await record(stage,{...snapshot(),bytes:freeBytes,clean:cleanBeforeRepeat});
  }
  const repeatWire=c.wire,repeatEpoch=c.identity.epoch;
  const repeatObserver=observeFlightWork(ws,documentManager);
  let repeatWork;
  try {await completeFreeFlight(c,documentManager,freeBytes,repeatObserver);}
  finally {repeatWork=repeatObserver.finish();}
  await record('FREE_REPEAT_COMPLETED',{...snapshot(),bytes:documentManager.encodeCurrent(),
    clean:documentManager.sessionDraft().clean,transitionBlocked:true,completionDetail:document.getElementById('runtimeDetail').textContent,flightWork:repeatWork});
  document.getElementById('resetSimulation').click();
  await until(()=>ready()&&state()==='PRÊT',45000);
  requireThat(c.wire===repeatWire&&c.identity.epoch===repeatEpoch&&documentManager.encodeCurrent()===freeBytes&&
    documentManager.sessionDraft().clean===cleanBeforeRepeat,'repeat RESET changed document or incarnation');
  await record('FREE_REPEAT_RESET',{...snapshot(),bytes:freeBytes,clean:cleanBeforeRepeat});
  await choose(4,1);
  requireThat(homeWire.transportClosed && repeatWire.transportClosed && !repeatedEpochs.has(c.identity.epoch),'stale home connection');
  const firstWire=c.wire, firstEpoch=c.identity.epoch;
  requireThat(documentManager.encodeCurrent()===freeBytes,'free-flight program lost crossing into A4');
  await record('A4_V1',{...snapshot(),bytes:freeBytes});
  // A4's lateral movement is not admitted by A1. The source contract
  // remains A4, the simulation execution contract must become A1.
  const land=takeoff.getNextBlock(), lateral=ws.newBlock('webeeblocks_v2_move'), distance=ws.newBlock('math_number');
  takeoff.nextConnection.disconnect();lateral.setFieldValue('left','DIRECTION');
  distance.setFieldValue('0.2','NUM');lateral.getInput('DISTANCE').connection.connect(distance.outputConnection);
  takeoff.nextConnection.connect(lateral.previousConnection);lateral.nextConnection.connect(land.previousConnection);
  for(const block of [lateral,distance]){block.initSvg();block.render();}
  const edited=documentManager.encodeCurrent(), clean=documentManager.sessionDraft().clean;
  requireThat(edited.includes(takeoff.id)&&edited!==clean,'program not serialized or not dirty');
  let consentCalls=0;
  const originalConfirm=window.confirm;
  window.confirm=()=>{consentCalls++;return false;};
  try {
    await record('A4_DIRTY',{...snapshot(),bytes:edited});
    await choose(4,2);
    requireThat(consentCalls===0&&firstWire.transportClosed&&c.identity.epoch!==firstEpoch&&
      window.workspace===ws&&window.WebeeBlocksProjectManager===documentManager&&
      documentManager.encodeCurrent()===edited,'variant change lost document or reused context');
    const secondEpoch=c.identity.epoch, secondWire=c.wire;
    await record('A4_V2_DOCUMENT_RETAINED',{...snapshot(),bytes:documentManager.encodeCurrent()});
    await choose(1,1);
    requireThat(consentCalls===0&&secondWire.transportClosed&&c.identity.epoch!==secondEpoch&&
      documentManager.encodeCurrent()===edited&&documentManager.sessionDraft().clean===clean,'activity change lost or retagged document');
    let rejected=false;
    try {
      window.WebeeBlocksActivityContract.preflightWorkspace(window.runtimeProfile,ws);
      window.WebeeBlocksActivityContract.preflightAst(window.runtimeProfile,window.WebeeBlocksSemanticAst.compileWorkspace(ws));
    } catch(error) {rejected=error.code==='PROGRAM_INVALID';}
    requireThat(rejected,'new context failed to reject incompatible lateral program');
    await record('A1',{...snapshot(),bytes:documentManager.encodeCurrent(),incompatibleRefused:rejected});
    const thirdEpoch=c.identity.epoch, thirdWire=c.wire;
    await choose(0,1);
    requireThat(c.identity.epoch!==homeEpoch&&c.identity.epoch!==thirdEpoch&&thirdWire.transportClosed&&
      documentManager.encodeCurrent()===edited&&documentManager.sessionDraft().clean===clean,'return to Vol libre lost document or reused epoch');
    const freeEpoch=c.identity.epoch, freeWire=c.wire;
    await record('FREE_RETURN',{...snapshot(),bytes:documentManager.encodeCurrent()});
    await choose(4,1);
    requireThat(c.identity.epoch!==firstEpoch&&c.identity.epoch!==secondEpoch&&c.identity.epoch!==thirdEpoch&&c.identity.epoch!==freeEpoch&&freeWire.transportClosed&&
      consentCalls===0&&documentManager.encodeCurrent()===edited&&documentManager.sessionDraft().clean===clean,
      'return reused old incarnation or lost modified document');
    await record('A4_V1_RETURN',{...snapshot(),bytes:documentManager.encodeCurrent(),
      sockets:await socketRetirement([...repeatedRetired,repeatWire,firstWire,secondWire,thirdWire,freeWire],c.wire)});
  } finally {window.confirm=originalConfirm;}
  await explicitNew(c);
  if(qtFiles)await qtFileRebind(c);
  // Reload/new page is a new document, not a licence to reuse the old
  // native owner. Probe through the real broker (no CLAIM reuse, no flight).
  const owner=c.wire, ownerEpoch=c.identity.epoch;
  const foreign=new c.RobotWindow({preserveDocument:true,
    documentSession:window.WebeeBlocksWwiBackend.createDocumentSession()});
  const foreignBackend=new window.WebeeBlocksWwiBackend(foreign,{timeoutMs:35000,
    simulationDebug:true,simulationReset:true,simulationStop:true});
  foreign.receive=value=>foreignBackend.handleMessage(value);
  try { await foreignBackend.waitUntilReady(); }
  catch (error) {
    requireThat(foreign.transportClosed && foreign.transportFailureCode==='DOCUMENT_IN_USE' &&
      !foreignBackend.ready,'foreign document was not explicitly refused: '+error);
  }
  finally {foreign.endSession();}
  requireThat(foreign.transportFailureCode==='DOCUMENT_IN_USE' && !foreignBackend.ready &&
    c.wire===owner&&c.identity.epoch===ownerEpoch&&c.backend.ready&&ready(),
    'foreign document acquired or modified the owner');
  await record('FOREIGN_DOCUMENT_REFUSED',{...snapshot(),foreignDocument:foreign.transportFailureCode,
    sockets:await socketRetirement([foreign],c.wire)});
  const manager=window.WebeeBlocksProjectManager;
  if(!ws.getAllBlocks(false).length)buildProgram(ws);
  let chromeInitial=null;
  if(chromeFiles)chromeInitial=await chromeSaveAs(c,manager);
  if(qtFiles) {
    document.getElementById('projectSaveAs').click();
    await until(()=>!window.runtimeProjectPending,35000);
    requireThat(manager.hasCurrentTarget() && manager.currentName()==='reload.wbb','reload target not authorized');
  }
  const before=manager.encodeCurrent();
  const number=ws.getAllBlocks(false).find(b=>b.type==='math_number');
  number.setFieldValue('0.7','NUM');
  const bytes=manager.encodeCurrent();requireThat(bytes!==before,'reload stimulus was not dirty');
  const probe='d'.repeat(32);
  const stale=c.wire.documentSession.encode('GP_CONTEXT_V1 GET nonce='+probe);
  document.title='WebeeBlocks Dirty Reload Probe';
  const stickyActivation=navigator.userActivation.hasBeenActive;
  if(chromeFiles)requireThat(stickyActivation,'dirty reload lacks real browser activation');
  await record('RELOAD_DIRTY',{...snapshot(),bytes,name:manager.currentName(),target:manager.hasCurrentTarget(),
    stickyActivation,title:document.title});
  if(qtFiles) {
    const draft=manager.sessionDraft();
    requireThat(!!draft.reference && draft.brokerEpoch===c.identity.epoch,'pre-reload target lacks native broker binding');
  }
  sessionStorage.setItem(reloadKey+'-document',JSON.stringify({course:c.identity.course,epoch:c.identity.epoch,
    bytes,name:manager.currentName(),probe,stale,saved:before,chromeBinding:chromeInitial?.binding}));
  sessionStorage.setItem(reloadKey,String(seq));
  window.location.reload();
}
main().catch(async error=>{
  const failure=(String(error)+'\n'+String(error.stack||'')).slice(0,1500);
  let startup=null;
  // Windows injects the passive observer before loading the real scripts.
  // Keep the original error even if the diagnostic itself cannot be read.
  try {startup=window.__wbbProbeStartupEvidence?.()??null;}catch(_){}
  let value=startup?{failure,startup}:failure;
  // The host journal has a strict 8192-byte packet limit. Preserve a bounded
  // useful diagnostic rather than risk losing the actual terminal failure.
  if(new TextEncoder().encode(JSON.stringify(value)).length>7000)
    value={failure,startup:{...startup,resources:[]}};
  if(new TextEncoder().encode(JSON.stringify(value)).length>7000)value=failure;
  try{await record('FAIL',value);}catch(_){}
});
})();
