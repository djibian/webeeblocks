'use strict';
// Exercise the production context consumer and actual Runtime backend against
// discriminating simulated transports. This is not a native/GUI qualification.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const {webcrypto}=require('node:crypto');
const root='../../plugins/robot_windows/blockly/webeeblocks/';
const activities=require(root+'activities');
const progression=require(root+'grand_prix_progression');
const Backend=require(root+'wwi_backend');
const FileTransport=require(root+'project_file_wwi_transport');
const ProjectFiles=require(root+'project_files');
const source=fs.readFileSync('plugins/robot_windows/grand_prix_route_v2/setup.js','utf8');
const free={activity:0,variant:1,index:35,course:'gp-free-flight-v1'};
const choices=[
  {activity:2,variant:1,index:1,course:'gp-progression-v1-a2-v1'},
  {activity:4,variant:2,index:4,course:'gp-progression-v1-a4-v2'},free
];

function fixture(catalog=choices, initialCourse=free.course, tab={}) {
  let native={course:initialCourse,epoch:'a'.repeat(32)}, serial=0;
  let outcome='switch', earlyRetirement=false, nativeReady=true, terminal=!!tab.terminal;
  const loads=[], wires=[], states=[], discovers=[], resets=[], queries=[];
  class Wire {
    constructor(options) {
      this.options=options;this.listeners=[];this.transportClosed=false;
      this.preserveDocument=true;this.transportFailureCode=null;
      wires.push(this);
    }
    receive() {}
    addCloseListener(callback){this.listeners.push(callback);}
    endSession(code='TRANSPORT_CLOSED'){
      if(this.transportClosed)return;
      this.transportClosed=true;this.transportFailureCode=code;
      this.listeners.splice(0).forEach(f=>f());
    }
    send(raw){
      assert(!this.transportClosed);
      if(raw==='WEBEEBLOCKS_RUNTIME_V2 HELLO') {
        assert(this.options.documentSession,'fresh claimed document transport required');
        if(initialCourse!==free.course && !tab.store && serial===0){this.endSession('DOCUMENT_IN_USE');return;}
        if(earlyRetirement){earlyRetirement=false;this.endSession();return;}
        this.receive('WEBEEBLOCKS_RUNTIME_V2 READY HELLO');
        return;
      }
      const reset=/^WEBEEBLOCKS_RUNTIME_V2 REQUEST ([0-9]+) RESET$/.exec(raw);
      if(reset){
        resets.push(Number(reset[1]));nativeReady=false;terminal=false;
        this.receive('WEBEEBLOCKS_RUNTIME_V2 RESPONSE '+reset[1]+' OK');
        return;
      }
      const get=/^GP_CONTEXT_V1 GET nonce=([0-9a-f]{32})$/.exec(raw);
      if(get){
        assert(this.options.documentSession,'context query must use native document authority');
        queries.push(get[1]);
        if(!nativeReady)return;
        this.receive('GP_CONTEXT_V1 '+(terminal?'RESET_REQUIRED':'CURRENT')+' nonce='+get[1]+' course='+native.course+' epoch='+native.epoch);
        return;
      }
      const load=/^GP_CONTEXT_V1 LOAD index=([0-9]+) nonce=([0-9a-f]{32}) epoch=([0-9a-f]{32})$/.exec(raw);
      assert(load,'unexpected operation: '+raw);
      assert.equal(load[3],native.epoch);
      loads.push(Number(load[1]));
      if(outcome==='refuse'){
        this.receive('GP_CONTEXT_V1 REFUSED nonce='+load[2]);return;
      }
      const chosen=choices.find(c=>c.index===Number(load[1]));
      this.receive('GP_CONTEXT_V1 SWITCHING nonce='+load[2]);
      if(outcome!=='stale'){
        native={course:outcome==='wrong'?'wrong-course':chosen.course,
          epoch:(++serial).toString(16).padStart(32,'0')};
      }
    }
  }
  const store=tab.store || new Map();
  const context={
    name:tab.name || '',
    sessionStorage:{getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,String(v)),removeItem:k=>store.delete(k)},
    navigator:{locks:{request:(key,options,callback)=>{callback({});return Promise.resolve();}}},
    WebeeBlocksActivities:activities, WebeeBlocksGrandPrixProgression:progression,
    WebeeBlocksWwiBackend:Backend,
    WebeeBlocksActivityContract:{execute(){},preflightWorkspace(){},preflightAst(){},applyFieldBounds(){}},
    WebeeBlocksRuntimeOutcome:{classify(){}, async evaluateMission(){return {status:'achieved',state:'MISSION RÉUSSIE',detail:'Mission accomplie'};}, async readMissionFailure(){return {status:'not-achieved',state:'MISSION NON RÉUSSIE',detail:'Mission non accomplie — Sortie de piste'};}}, Blockly:{inject(){}},
    document:{currentScript:{dataset:{classroomContexts:JSON.stringify(catalog),classroomSession:'a'.repeat(32)},getAttribute(){return null;}}},
    crypto:webcrypto, Uint8Array, TextEncoder, setTimeout, clearTimeout,
    setRuntimeStatus(state){states.push(state);}, setRuntimeFailure(){}, setDebugControls(){}, receiveMessage(value){context.runtimeBackend.handleMessage(value);},
  };
  context.window=context;
  vm.runInNewContext(source,context);
  return {context, lifecycle:context.WebeeBlocksClassroomContexts, Wire, loads, wires, states, discovers,store,
    resets,queries, ready(v){nativeReady=v;}, changeEpoch(){native.epoch='b'.repeat(32);},
    outcome(v){outcome=v;}, retireBeforeReady(){earlyRetirement=true;}};
}

// Exercise the real project UI bootstrap with no native admission. This is
// the consumer-level refutation from V5 F1; native file gestures are covered
// separately by the integrated browser witness.
async function proveIndependentDocument() {
  const productionUi=fs.readFileSync('plugins/robot_windows/blockly_v2/project_ui.js','utf8').replace(/\r\n/g,'\n');
  const importSeam="await import(new URL('../blockly/webeeblocks/project_file_wwi_transport.js?rev=20261226-deferred-discovery',\n      WEBEEBLOCKS_MAIN_SCRIPT_URL).href);";
  assert.equal(productionUi.split(importSeam).length,2);
  const ui=productionUi.replace(importSeam,'await Promise.resolve();');
  const storageKey='classroom-test';
  const draftKey=storageKey+'-draft';
  const profile={id:'progression-grand-prix-route-v2',brief:{visible:true,title:'Vol libre'},world:'test'};
  async function scenario({key=true,refused=false,available=true,prior=null,admit=false,terminal=false,nativeBroker=false,brokerBusy=true,retireBeforeReset=false,statusContrast=false,dependencyContrast=false}={}) {
    const store=new Map(prior?[[draftKey,JSON.stringify(prior)]]:[]);
    const controls={},listeners={},effects=[];
    let bytes='initial',target=null,clean=bytes,readOnly=true,manager,change,toolbox=null;
    let draftFails=statusContrast, saveFails=false, draftReads=0;
    // The dependency contrast models a recovered name without a live capability.
    let unconfirmedName=null;
    const diagnostics=[];
    const requests=[],closeListeners=[];
    const wire={transportClosed:false,preserveDocument:true,documentSession:{recovered:()=>nativeBroker},
      addCloseListener(fn){closeListeners.push(fn);},receive(){},
      send(message){
        const id=/^WEBEEBLOCKS_FILE_BROKER_V1 REQUEST (\d+) CAPABILITIES$/.exec(message)?.[1];
        assert(id,'no file effect during broker discovery');requests.push(message);
        const value=terminal&&brokerBusy?'ERR BUSY':'CAPABILITIES {"protocol":1,"operationsReady":true,"sameFileSave":true,"canonicalExtension":".wbb"}';
        Promise.resolve().then(()=>wire.receive('WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE '+id+' '+value));
      }};
    const backend={ready:true,capabilities:{},robotWindow:wire};
    const admitted={choice:free,wire,backend,identity:{kind:terminal?'RESET_REQUIRED':'CURRENT',course:free.course}};
    const classroom={storageKey,recoveryKey:key?'authenticated-tab':undefined,choice:null,identity:null,
      requestedChoice:free,profile:()=>profile,canChoose:()=>admit&&!terminal,
      bootPromise:{then(resolve,reject){
        return admit?resolve(admitted):reject(Object.assign(Error('no native admission'),
          {code:refused?'DOCUMENT_IN_USE':'TRANSPORT_CLOSED'}));
      }},activate(value){assert.equal(value,admitted);context.runtimeBackend=backend;
        this.identity=admitted.identity;this.wire=wire;context.runtimeTerminal=terminal;},
      change(){assert.fail('document activity triggered LOAD');}};
    const transport={nativeFileSystemAccess:available}; // production browser transport has no mode before admission
    const document={body:{dataset:{}},getElementById:id=>['activityVariant','projectRecoveryDialog'].includes(id)?null:
      (controls[id]||(controls[id]={dataset:{},handlers:{},addEventListener(n,f){this.handlers[n]=f;}}))};
    const ws={updateToolbox(v){toolbox=v;},setIsReadOnly(v){readOnly=v;},isReadOnly:()=>readOnly,addChangeListener(f){change=f;}};
    const w={WebeeBlocksClassroomContexts:classroom,
      sessionStorage:{getItem(k){if(k===draftKey)draftReads++;return store.get(k)??null;},setItem(k,v){
        if(k===draftKey&&draftFails)throw Object.assign(Error('quota exceeded'),{name:'QuotaExceededError'});
        store.set(k,String(v));
      }},
      addEventListener:(n,f)=>{listeners[n]=f;},removeEventListener:(n,f)=>{if(listeners[n]===f)delete listeners[n];},
      WebeeBlocksProjectFileWwiTransport:FileTransport,dispatchEvent(e){
        if(e.type==='webeeblocks-project-file-diagnostic')diagnostics.push(e.detail.operation);
      },confirm:()=>true};
    const context={window:w,document,workspace:ws,runtimeProfile:profile,runtimeBackend:null,
      runtimeProjectPending:false,runtimeRunning:false,runtimeOutcomePending:false,
      runtimeTerminal:false,runtimeSafetyUnknown:!admit,buildToolbox(p){return p.id;},updateRuntimeActions(){},setRuntimeStatus(s){effects.push(s);},
      Blockly:{},WebeeBlocksActivityProfiles:{},WebeeBlocksActivities:{DOCUMENT:{activities:[profile]},PROJECT_DOCUMENT:{},BLOCK_CATALOG:{}},
      profileFieldOptions:{setProfile(){},applyWorkspace(){}},WebeeBlocksSemanticAst:{},
      WebeeBlocksActivityContract:{applyFieldBounds(){}},
      WebeeBlocksProjectFiles:{encodeProject:()=>bytes,createBrowserTransport:()=>transport,
        createStarterText:()=> 'new',normalizeName:n=>n,
        classifyFailure:ProjectFiles.classifyFailure,isCancellation:ProjectFiles.isCancellation,createManager(options){
          manager={nativeFileSystemAccess:options.transport.nativeFileSystemAccess,
            hasCurrentTarget:()=>target!==null,currentName:()=>target||unconfirmedName||'',isApplying:()=>false,isDirty:()=>bytes!==clean,
            sessionDraft:()=>({bytes,clean,name:target||unconfirmedName}),restoreSessionDraft(d,p,reuse){
              assert.equal(reuse,nativeBroker);bytes=d.bytes;clean=d.clean;
              if(dependencyContrast)unconfirmedName=d.name;else target=d.name;},
            async openTemplateText(n,v){effects.push('new');bytes=v;target=null;clean=v;},
            async openIntoCurrentActivity(){effects.push('open');bytes='opened';clean=bytes;target='pupil.wbb';return {name:target};},
            async saveAs(){effects.push('save-as');target='pupil.wbb';clean=bytes;return {name:target};},
            async save(){effects.push('save');
              if(saveFails)throw Object.assign(Error('uncertain save'),{abortError:Error('abort uncertain')});
              clean=bytes;return {name:target};}};
          return manager;}},
      CustomEvent:function(type,options){this.type=type;this.detail=options?.detail;},console:{error(){},warn(){}}};
    vm.runInNewContext(ui,context);
    listeners.load();
    const flush=async()=>{for(let i=0;i<50;i++)await Promise.resolve();};
    await flush();
    assert(manager,'UI manager not initialized');
    const editable=key&&(!refused||prior!==null||admit);
    assert.equal(!!classroom.editorReady,editable);
    assert.equal(readOnly,!editable);
    if(!prior&&!admit)assert.equal(toolbox,editable?profile.id:null,'initial toolbox must follow document authority');
    if(editable&&available)assert.equal(document.body.dataset.projectFileMode,'browser-native');
    assert.equal(controls.projectNew.disabled,!editable);
    const filesReady=available||(nativeBroker&&!brokerBusy);
    assert.equal(controls.projectOpen.disabled,!(editable&&filesReady));
    assert.equal(controls.projectSaveAs.disabled,!(editable&&filesReady));
    assert.equal(controls.projectActivity.disabled,!admit||terminal);
    assert.equal(store.has(draftKey),editable||prior!==null,'foreign/refused opening must not create a recovery draft');
    assert.equal(context.runtimeBackend,admit?backend:null);
    assert.deepEqual(effects,admit?[terminal?'TERMINÉ':'PRÊT']:[],'no automatic file write or simulation admission');
    if(!editable) {
      assert(!listeners.beforeunload);
      if(prior)assert.deepEqual(JSON.parse(store.get(draftKey)),prior);
      return;
    }
    assert(listeners.beforeunload);
    if(prior)assert.equal(bytes,prior.bytes);
    const click=async id=>{controls[id].handlers.click();await flush();assert(!context.runtimeProjectPending);};
    if(dependencyContrast) {
      // A08/A17: native contrast 52288734439. The previous draft is a
      // dependency only for preserving an unconfirmed broker reference.
      assert(controls.projectSave.disabled && !manager.hasCurrentTarget());
      draftReads=0;bytes='first edit';change({isUiEvent:false});
      assert.equal(draftReads,prior?1:0);
      assert.equal(JSON.parse(store.get(draftKey)).bytes,bytes);
      if(prior) {
        const d=JSON.parse(store.get(draftKey));
        assert.equal(d.name,prior.name);assert.equal(d.reference,prior.reference);
        assert.equal(d.brokerEpoch,prior.brokerEpoch);
      }
      const malformed='{neutral';store.set(draftKey,malformed);
      draftReads=0;bytes='second edit';change({isUiEvent:false});
      assert.equal(draftReads,prior?1:0);
      if(prior) {
        assert.equal(store.get(draftKey),malformed,'unknown provenance must not be discarded');
        assert.equal(controls.projectFileState.dataset.error,'true');
        assert.equal(diagnostics.at(-1),'session-draft');
      } else {
        assert.equal(JSON.parse(store.get(draftKey)).bytes,bytes);
        assert.equal(controls.projectFileState.dataset.error,'false');
        assert.deepEqual(diagnostics,['classroom-recovery']);
      }
      assert(controls.projectSave.disabled && !manager.hasCurrentTarget());
      assert.deepEqual(effects,[],'no automatic file effects');
      return;
    }
    if(statusContrast) {
      const file=controls.projectFileState;
      const warning=/Récupération automatique indisponible/;
      const critical=/l’état du projet doit être vérifié/;
      const nominal=/Programme récupéré : pupil\.wbb/;
      const checkStatus=(message,unprotected,error)=>{
        assert.match(file.textContent,message);
        assert.equal(warning.test(file.textContent),unprotected);
        assert.equal(file.dataset.error,error?'true':'false');
      };
      // The actual browser reproduced a stale warning after a successful
      // draft write. Test both independent facts and every recovery edge.
      checkStatus(nominal,true,true);
      draftFails=false;bytes='edit 1';change({isUiEvent:false});
      assert.equal(JSON.parse(store.get(draftKey)).bytes,bytes);
      checkStatus(nominal,false,false);
      draftFails=true;bytes='edit 2';change({isUiEvent:false});
      assert.notEqual(JSON.parse(store.get(draftKey)).bytes,bytes);
      checkStatus(nominal,true,true);
      saveFails=true;await click('projectSave');
      checkStatus(critical,true,true);
      assert(!/enregistrez votre programme/.test(file.textContent),'uncertain Save must not advise another Save');
      assert(!controls.projectSave.disabled);
      assert(manager.isDirty());
      draftFails=false;bytes='edit 3';change({isUiEvent:false});
      assert.equal(JSON.parse(store.get(draftKey)).bytes,bytes);
      checkStatus(critical,false,true);
      assert.deepEqual(diagnostics,['classroom-recovery','session-draft','session-draft','session-draft','save','session-draft']);
      assert.deepEqual(effects,['save'],'no automatic file effects');
      saveFails=false;await click('projectSave');
      checkStatus(/Projet : pupil\.wbb/,false,false);
      assert.deepEqual(effects,['save','save']);
      assert(!manager.isDirty());
      return JSON.parse(store.get(draftKey));
    }
    if(admit&&!terminal) {
      // A context operation is not a document bootstrap. Native admission
      // alone cannot enable the chooser before the editor is initialized.
      classroom.editorReady=false;
      listeners['webeeblocks-runtime-v2-outcome-settled']();
      assert(controls.projectActivity.disabled);
      await click('projectActivity');
      assert.deepEqual(effects,['PRÊT']);
      classroom.editorReady=true;
      listeners['webeeblocks-runtime-v2-outcome-settled']();
      assert(!controls.projectActivity.disabled);
    }
    if(!prior&&!admit) {
      assert(controls.projectSave.disabled,'no invented target');
      await click('projectNew');
      bytes='edited';change({isUiEvent:false});
      assert.equal(JSON.parse(store.get(draftKey)).bytes,'edited');
      const event={preventDefault(){this.cancelled=true;}};
      listeners.beforeunload(event);assert(event.cancelled,'dirty offline document must be protected');
      if(available) {
        await click('projectOpen');assert.equal(bytes,'opened');
        await click('projectSaveAs');await click('projectSave');
        assert.deepEqual(effects,['new','open','save-as','save']);
        assert(!controls.projectSave.disabled);
      } else {
        assert.equal(document.body.dataset.projectFileMode,'unavailable');
        assert.deepEqual(effects,['new'],'no invented file transport');
      }
    }
    assert.equal(context.runtimeBackend,admit?backend:null);
    if(nativeBroker) {
      // The real transport returns BUSY while the native terminal is fenced.
      // The actual project UI must finish its document bootstrap regardless.
      assert.equal(requests.length,1);
      if(!brokerBusy) {
        assert.equal(document.body.dataset.projectFileMode,'wwi','successful terminal keeps file access');
        assert(!listeners['webeeblocks-runtime-v2-reset']);
        return JSON.parse(store.get(draftKey));
      }
      assert.equal(document.body.dataset.projectFileMode,'unavailable');
      assert(!controls.projectNew.disabled && controls.projectSaveAs.disabled);
      assert.equal(bytes,prior.bytes);
      assert.equal(target,prior.name);
      assert(listeners['webeeblocks-runtime-v2-reset']);
      if(retireBeforeReset) {
        wire.transportClosed=true;closeListeners.forEach(fn=>fn());
        assert(!listeners['webeeblocks-runtime-v2-reset']);
        assert(controls.projectOpen.disabled && controls.projectSaveAs.disabled);
        assert.equal(requests.length,1);
        return JSON.parse(store.get(draftKey));
      }
      terminal=false;admitted.identity.kind='CURRENT';context.runtimeTerminal=false;
      listeners['webeeblocks-runtime-v2-reset']();await flush();
      assert.equal(requests.length,2,'discovery follows a confirmed RESET, no replay of file effects');
      assert.equal(document.body.dataset.projectFileMode,'wwi');
      assert(!controls.projectOpen.disabled && !controls.projectSaveAs.disabled);
      assert.equal(bytes,prior.bytes);assert.equal(target,prior.name);
      assert(!listeners['webeeblocks-runtime-v2-reset'],'no retained discovery listener after success');
    }
    return JSON.parse(store.get(draftKey));
  }
  const offline=await scenario();
  await scenario({prior:offline,admit:true}); // later authentic admission restores the same document
  await scenario({prior:offline,admit:true,terminal:true}); // terminal file work remains available
  await scenario({prior:{...offline,name:'pupil.wbb'},admit:true,terminal:true,available:false,nativeBroker:true});
  await scenario({prior:{...offline,name:'pupil.wbb'},admit:true,terminal:true,available:false,nativeBroker:true,brokerBusy:false});
  await scenario({prior:{...offline,name:'pupil.wbb'},admit:true,terminal:true,available:false,nativeBroker:true,retireBeforeReset:true});
  await scenario({key:false,refused:true,prior:offline}); // copied draft is not exposed
  await scenario({refused:true}); // definitive native refusal, no new draft
  await scenario({refused:true,prior:offline}); // existing genuine work remains editable
  await scenario({available:false}); // no invented filesystem support (Qt broker absent)
  await scenario({prior:{...offline,name:'pupil.wbb'},statusContrast:true});
  await scenario({dependencyContrast:true});
  await scenario({dependencyContrast:true,prior:{...offline,name:'neutral.wbb',reference:'neutral-ref',brokerEpoch:'a'.repeat(32)}});
  console.log('PASS classroom initial document: independent of native admission, authentic recovery, foreign refusal and file capability');
}

async function proveClassroomContext() {
  await proveIndependentDocument();
  assert.throws(()=>fixture([choices[0],choices[0],free]),/Catalogue de contextes/);
  assert.throws(()=>fixture([choices[0]]),/Catalogue de contextes/);
  assert.throws(()=>fixture([choices[0],{...free,index:34}]),/Catalogue de contextes/);
  const f=fixture(), c=f.lifecycle;
  assert.equal(c.choice,null);
  assert.equal(c.canChoose(),false);
  const start=await c.boot(f.Wire);c.activate(start);c.choice=start.choice;
  assert.equal(c.identity.course,free.course);assert.equal(c.choice.activity,0);assert.equal(c.canChoose(),true);
  // The physical RESET ACK precedes the fresh evaluator READY challenge.
  // The actual backend must not resolve the reset in that interval.
  const beforeQueries=f.queries.length;
  let resetSettled=false;
  const reset=c.backend.resetSimulation().then(()=>{resetSettled=true;});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(f.resets.length,1);
  assert.equal(resetSettled,false,'classroom RESET resolved before native context readiness');
  assert.equal(f.queries.length,beforeQueries+1,'read-only context confirmation not started');
  f.ready(true);
  await reset;
  assert.equal(resetSettled,true);
  assert.equal(f.resets.length,1,'no RESET replay');
  assert.equal(c.identity.epoch,start.identity.epoch);
  const bad=fixture();const badStart=await bad.lifecycle.boot(bad.Wire);bad.lifecycle.activate(badStart);bad.lifecycle.choice=badStart.choice;
  const invalidReset=bad.lifecycle.backend.resetSimulation();
  await new Promise(resolve=>setImmediate(resolve));
  bad.changeEpoch();bad.ready(true);
  await assert.rejects(invalidReset,/Identité.*non confirmée/);
  assert.equal(bad.resets.length,1);
  assert.equal(c.profile(c.choice).brief.title,'Vol libre');
  assert.equal(c.profile(c.choice).id,'progression-grand-prix-route-v2');
  assert.equal((await f.context.WebeeBlocksRuntimeOutcome.evaluateMission()).state,'TERMINÉ');
  assert.match((await f.context.WebeeBlocksRuntimeOutcome.readMissionFailure()).detail,/Limite du terrain/);
  // sessionStorage is copied by window.open; an expired Web Lock alone must
  // not grant that copy the original native recovery credential.
  const name=f.context.name, key=c.recoveryKey;
  assert(name.startsWith(c.storageKey+':'));
  assert(!Array.from(f.store.values()).some(value=>value.includes(key) || value.includes(name.split(':').at(-1))),
    'clonable storage contains a native recovery credential or its seed');
  const genuine=fixture(choices,free.course,{store:new Map(f.store),name});
  await genuine.lifecycle.boot(genuine.Wire);
  assert.equal(genuine.lifecycle.recoveryKey,key,'real tab reload must retain its recovery key');
  // F2: a native terminal attestation is not a fresh READY. The
  // authenticated recovered document can use the existing explicit RESET
  // exactly once; a native world transition cannot use this exception.
  const terminal=fixture(choices,free.course,{store:new Map(f.store),name,terminal:true});
  const term=await terminal.lifecycle.boot(terminal.Wire);
  terminal.lifecycle.activate(term);terminal.lifecycle.choice=term.choice;
  assert.equal(term.identity.kind,'RESET_REQUIRED');
  assert.equal(terminal.context.runtimeTerminal,true);
  assert.equal(terminal.lifecycle.canChoose(),false);
  assert.deepEqual(terminal.resets,[],'no automatic RESET after reload');
  await assert.rejects(terminal.lifecycle.change(terminal.lifecycle.catalog[0]),/occupée/);
  assert.deepEqual(terminal.loads,[]);
  let terminalResetSettled=false;
  const terminalReset=term.backend.resetSimulation().then(()=>{terminalResetSettled=true;});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(terminalResetSettled,false);
  assert.equal(term.identity.kind,'RESET_REQUIRED');
  assert.equal(terminal.lifecycle.canChoose(),false);
  terminal.ready(true);await terminalReset;
  assert.equal(term.identity.kind,'CURRENT');
  assert.equal(terminal.resets.length,1);
  assert.equal(terminal.lifecycle.canChoose(),false,'UI still owns the terminal guard');
  terminal.context.runtimeTerminal=false; // main.js releases only after reset settles
  assert.equal(terminal.lifecycle.canChoose(),true);
  assert.deepEqual(terminal.loads,[]);
  const unsolicited=fixture(choices,free.course,{terminal:true});
  await assert.rejects(unsolicited.lifecycle.boot(unsolicited.Wire),/Identité.*non confirmée/);
  assert.equal(unsolicited.lifecycle.identity,null,'ordinary startup cannot use a terminal attestation');
  // The actual document dies after recording B and before LOAD reaches
  // the native process. The recoverable healthy native context is still A.
  const interruptedStore=new Map(f.store);
  const requestKey=c.storageKey+'-course';
  interruptedStore.set(requestKey,choices[1].course);
  const interrupted=fixture(choices,free.course,{store:interruptedStore,name});
  const retained=await interrupted.lifecycle.boot(interrupted.Wire);
  interrupted.lifecycle.activate(retained);interrupted.lifecycle.choice=retained.choice;
  assert.equal(interrupted.lifecycle.identity.course,free.course);
  assert.equal(interrupted.lifecycle.requestedChoice.course,choices[1].course);
  assert.equal(retained.choice.course,free.course,'actual admission must not pretend to be the requested B');
  assert.equal(interruptedStore.get(requestKey),choices[1].course,'unfulfilled request must survive reload');
  assert.deepEqual(interrupted.loads,[],'recovery must not replay interrupted LOAD');
  assert.equal(interrupted.lifecycle.canChoose(),true,'healthy native context must allow explicit return to Vol libre');
  assert.equal(await interrupted.lifecycle.change(interrupted.lifecycle.choice),null);
  assert.equal(interrupted.lifecycle.requestedChoice,interrupted.lifecycle.choice);
  assert.equal(interruptedStore.get(requestKey),free.course);
  assert.deepEqual(interrupted.loads,[],'acknowledging the actual Vol libre must not LOAD again');
  const otherStore=new Map(f.store);
  otherStore.set(requestKey,choices[1].course);
  const other=fixture(choices,choices[0].course,{store:otherStore,name});
  const otherAdmitted=await other.lifecycle.boot(other.Wire);
  other.lifecycle.activate(otherAdmitted);other.lifecycle.choice=otherAdmitted.choice;
  assert.equal(other.lifecycle.choice.course,choices[0].course);
  assert.equal(other.lifecycle.requestedChoice.course,choices[1].course);
  assert.deepEqual(other.loads,[]);
  const recoveredFree=await other.lifecycle.change(other.lifecycle.catalog[2]);
  assert.equal(recoveredFree.identity.course,free.course);
  assert.notEqual(recoveredFree.identity.epoch,otherAdmitted.identity.epoch);
  assert.deepEqual(other.loads,[35],'explicit free-flight selection must use exactly one ordinary native LOAD');
  const unknown=fixture(choices,'unknown-course',{store:new Map(f.store),name});
  await assert.rejects(unknown.lifecycle.boot(unknown.Wire),/Identité.*non confirmée/);
  assert.equal(unknown.lifecycle.identity,null,'unknown world cannot be admitted by recovery');
  const cloned=fixture(choices,free.course,{store:new Map(f.store),name:''});
  await assert.rejects(cloned.lifecycle.boot(cloned.Wire),e=>e.code==='DOCUMENT_IN_USE');
  assert.equal(cloned.wires.length,0,'copied tab must be refused before native discovery');
  assert.equal(cloned.lifecycle.recoveryKey,undefined);
  assert.deepEqual(cloned.store,f.store,'refusal must not erase the stored work');
  const nameOnly=fixture(choices,choices[0].course,{name});
  await assert.rejects(nameOnly.lifecycle.boot(nameOnly.Wire),e=>e.code==='DOCUMENT_IN_USE');
  assert.notEqual(nameOnly.lifecycle.recoveryKey,key,'browsing-context name alone must not reveal the original key');
  assert.deepEqual(nameOnly.loads,[]);
  const home=c.wire, epoch=c.identity.epoch;
  f.outcome('refuse');
  await assert.rejects(c.change(c.catalog[0]),error=>error.code==='CLASSROOM_CHOICE_REFUSED' && /refusé/.test(error.message));
  assert.equal(c.wire,home);assert.equal(c.identity.epoch,epoch);assert(!home.transportClosed);
  assert.equal(c.requestedChoice,c.choice,'explicit refusal retains admitted request');
  f.context.runtimeRunning=true;
  await assert.rejects(c.change(c.catalog[0]),/occupée/);
  assert.deepEqual(f.loads,[1]);
  f.context.runtimeRunning=false;
  c.pending=true;
  assert.equal(c.canChoose(),false,'pending transition must prevent another selection');
  await assert.rejects(c.change(c.catalog[0]),/occupée/);
  assert.deepEqual(f.loads,[1],'pending transition must not emit another LOAD');
  c.pending=false;
  assert.equal(c.canChoose(),true);
  f.outcome('switch'); f.retireBeforeReady();
  const admitted=await c.change(c.catalog[0]);
  assert(home.transportClosed);
  assert.equal(f.wires.length,3,'only fresh discovery retried after early close');
  assert.equal(f.wires[1].transportClosed,true);
  assert.equal(admitted.identity.course,choices[0].course);
  assert.notEqual(admitted.identity.epoch,epoch);
  assert.equal(admitted.backend.timeoutMs,35000,'runtime command budget unchanged');
  assert.equal(admitted.backend.capabilities.simulationAdmission,true);
  assert.equal(admitted.backend.routeTakeoffTimeoutMs,90000);
  assert.equal(f.context.runtimeBackend,null,'admitted backend still unpublished');
  c.activate(admitted);c.choice=c.catalog[0]; // UI commits after document transaction.
  assert.equal(f.context.runtimeBackend,admitted.backend);
  assert.equal((await f.context.WebeeBlocksRuntimeOutcome.evaluateMission()).state,'MISSION RÉUSSIE');
  assert.equal(await c.change(c.catalog[0]),null);
  assert.deepEqual(f.loads,[1,1]);
  assert.equal(c.canChoose(),true);
  const returned=await c.change(c.catalog[2]);c.activate(returned);c.choice=returned.choice;
  assert.equal(c.identity.course,free.course);assert.notEqual(c.identity.epoch,epoch);
  assert.deepEqual(f.loads,[1,1,35]);
  f.outcome('wrong');
  await assert.rejects(c.change(c.catalog[1]),/Identité.*non confirmée/);
  assert.equal(f.context.runtimeBackend,null);
  assert.equal(c.identity,null);
  assert.equal(c.requestedChoice,c.catalog[1],'unconfirmed request remains distinguishable from prior choice');
  assert.equal(c.choice,c.catalog[2]);
  c.abort();
  assert.equal(c.canChoose(),false);
  assert.equal(f.context.runtimeSafetyUnknown,true);
  assert.deepEqual(f.loads,[1,1,35,4],'no retry of native loading effect');

  const stale=fixture();
  const staleStart=await stale.lifecycle.boot(stale.Wire);stale.lifecycle.activate(staleStart);stale.lifecycle.choice=staleStart.choice;stale.outcome('stale');
  await assert.rejects(stale.lifecycle.change(stale.lifecycle.catalog[0]),/Identité.*non confirmée/);
  assert.equal(stale.lifecycle.identity,null);
  assert.deepEqual(stale.loads,[1]);
  stale.lifecycle.abort();
  const reloaded=fixture(choices,choices[0].course);
  await assert.rejects(reloaded.lifecycle.boot(reloaded.Wire),error=>error.code==='DOCUMENT_IN_USE');
  assert.equal(reloaded.lifecycle.wire,null);assert.equal(reloaded.lifecycle.identity,null);
  assert.equal(reloaded.lifecycle.canChoose(),false);assert.equal(reloaded.wires[0].transportClosed,true);
  assert.equal(reloaded.wires.length,1);assert.equal(reloaded.discovers.length,0);
  assert.deepEqual(reloaded.loads,[],'new page never requests a world load or claims the old document');
  // Exercise the real document codec: a prior key never becomes a DATA
  // credential; only a fresh challenge and tagged HELLO complete recovery.
  const recoveryKey='c'.repeat(64), old='1'.repeat(32), fresh='2'.repeat(32), prefix='WEBEEBLOCKS_DOCUMENT_V1 ';
  const session=Backend.createDocumentSession(recoveryKey,true), sent=[];
  const discover=session.encode('WEBEEBLOCKS_RUNTIME_V2 HELLO'), token=discover.split(' ').pop();
  session.decode(prefix+'REFUSED '+old+' '+token,x=>sent.push(x));
  assert.deepEqual(sent,[prefix+'RECOVER '+old+' '+recoveryKey+' '+token,discover]);
  session.decode(prefix+'CHALLENGE '+fresh+' '+token,x=>sent.push(x));
  assert.equal(sent.at(-1),prefix+'CLAIM '+fresh+' '+token+' '+recoveryKey);
  assert.equal(session.recovered(),false);
  assert.equal(session.decode(prefix+'DATA '+old+' '+token+' WEBEEBLOCKS_RUNTIME_V2 READY HELLO',()=>{}),null);
  assert.equal(session.decode(prefix+'DATA '+fresh+' '+token+' WEBEEBLOCKS_RUNTIME_V2 READY HELLO',()=>{}),'WEBEEBLOCKS_RUNTIME_V2 READY HELLO');
  assert.equal(session.recovered(),true);
  assert.equal(session.encode('STOP'),prefix+'DATA '+fresh+' '+token+' STOP');
  console.log('PASS classroom context consumer: free flight, refusal, busy, fresh admission, early transport retirement, wrong/stale identity and no repeated LOAD');
}

module.exports=proveClassroomContext;
if(require.main===module)proveClassroomContext().catch(error=>{console.error(error);process.exitCode=1;});
