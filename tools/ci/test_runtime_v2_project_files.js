'use strict';

const assert = require('assert');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ROOT = path.resolve(__dirname, '../..');
const Blockly = require(path.join(ROOT, 'plugins/robot_windows/blockly_v2/node_modules/blockly'));
const Profiles = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/activity_profiles.js'));
const Activities = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/activities.js'));
const SemanticAst = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/semantic_ast.js'));
const ActivityContract = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/activity_contract.js'));
const ProjectFiles = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/project_files.js'));
const WwiProjectFileTransport = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/project_file_wwi_transport.js'));
const WwiBackend = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/wwi_backend.js'));

require(path.join(ROOT,'plugins/robot_windows/blockly_v2/node_modules/blockly/blocks'));
global.Blockly=Blockly;require(path.join(ROOT,'plugins/robot_windows/blockly/webeeblocks/crazyflie_v2.js'));delete global.Blockly;
function setMotionNumber(block,name,value){
  let literal=block.getInputTargetBlock(name);
  if(!literal){literal=block.workspace.newBlock('math_number');block.getInput(name).connection.connect(literal.outputConnection);}
  literal.setFieldValue(String(value),'NUM');
}

function buildWorkspace(distance, height=1, motionShadows=false) {
  const workspace = new Blockly.Workspace();
  const takeoff = workspace.newBlock('webeeblocks_v2_takeoff');
  const move = workspace.newBlock('webeeblocks_v2_move');
  const land = workspace.newBlock('webeeblocks_v2_land');
  setMotionNumber(takeoff,'HEIGHT',height);
  move.setFieldValue('forward', 'DIRECTION');
  setMotionNumber(move,'DISTANCE',distance);
  if(motionShadows){
    takeoff.getInputTargetBlock('HEIGHT').setShadow(true);
    move.getInputTargetBlock('DISTANCE').setShadow(true);
  }
  takeoff.nextConnection.connect(move.previousConnection);
  move.nextConnection.connect(land.previousConnection);
  return workspace;
}

function ast(workspace, profile) {
  ActivityContract.preflightWorkspace(profile, workspace);
  const value = SemanticAst.compileWorkspace(workspace);
  ActivityContract.preflightAst(profile, value);
  return value;
}

function memoryTransport() {
  const state = {writes:[], releases:[], openText:null, currentText:null};
  const handle = {name:'eleve.wbb', token:'same-target'};
  return {
    state,
    nativeFileSystemAccess:true,
    async open() {
      if (state.openText === null) throw new Error('no open fixture');
      return {handle, name:handle.name, text:state.openText, mode:'test'};
    },
    async saveAs(name, text) {
      state.currentText = text;
      state.writes.push({kind:'saveAs',name,text,handle});
      return {handle,name,mode:'test'};
    },
    async save(target, name, text) {
      assert.strictEqual(target, handle, 'Save must reuse chosen file handle');
      state.currentText = text;
      state.writes.push({kind:'save',name,text,handle:target});
      return {handle:target,name,mode:'test'};
    },
    async release(target) { state.releases.push(target); }
  };
}

function managerFor(workspace, profileRef, transport) {
  return ProjectFiles.createManager({
    Blockly,
    profiles:Profiles,
    activitiesDocument:Activities.DOCUMENT,
    blockCatalog:Activities.BLOCK_CATALOG,
    semanticAst:SemanticAst,
    activityContract:ActivityContract,
    workspace,
    getProfile:() => profileRef.value,
    setProfile:profile => { profileRef.value = profile; },
    transport
  });
}

function sceneAck(backend, id) {
  const pending=backend.pending[id];
  assert(pending && /^[0-9a-f]{64}$/.test(pending.sceneNonce),'missing native scene correlation');
  return 'WEBEEBLOCKS_RUNTIME_V2 RESPONSE '+id+' SCENE_OK '+pending.sceneNonce;
}

function activityProfile(id) {
  return Profiles.resolveById(Activities.DOCUMENT, id, Activities.BLOCK_CATALOG);
}

async function proveScenePreparation() {
  const messages = [];
  const backend = new WwiBackend({send: m => messages.push(m)}, {simulationScenes:true,timeoutMs:1000});
  const sequence = Profiles.resolveById(Activities.DOCUMENT, 'progression-sequence-v1', Activities.BLOCK_CATALOG);
  const pending = backend.prepareActivity(sequence);
  assert.match(messages[0], / REQUEST 1 SCENE sequence-v1 [0-9a-f]{64}$/);
  backend.handleMessage(sceneAck(backend,1));
  await pending;
  // Reject missing/unsupported scene metadata even if the numeric ID resembles
  // a known activity; a forged profile cannot silently select legacy content.
  for (const scene of [undefined, '', '../../', 'unknown-v2']) {
    const profile = {id:'progression-sequence-v1', runtime:scene === undefined ? {} : {scene}};
    await assert.rejects(() => backend.prepareActivity(profile),
      error => error && error.code === 'SCENE_UNAVAILABLE');
  }
  assert.strictEqual(messages.length, 1, 'invalid profile triggered native scene import');

  // The new school profile must still receive a nonce-bound native SCENE_OK.
  const stagedAltitude = activityProfile('progression-altitude-v1');
  assert.strictEqual(Profiles.validateProfile(stagedAltitude, Activities.BLOCK_CATALOG), true);
  const preparingAltitude = backend.prepareActivity(stagedAltitude);
  assert.match(messages.at(-1), / REQUEST 2 SCENE altitude-v1 [0-9a-f]{64}$/);
  assert.strictEqual(backend.sceneIdentity, null, 'unsolicited native altitude READY');
  backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2 OK');
  assert.strictEqual(backend.sceneIdentity, null, 'legacy OK unexpectedly authenticated the scene');
  backend.handleMessage(sceneAck(backend, 2));
  await preparingAltitude;
  assert.strictEqual(backend.sceneIdentity, 'altitude-v1');

  // The real Activity 3 pupil profile must be selected exactly once and
  // authenticated by a nonce-bound native scene ACK, never by a legacy OK.
  const pupilOrientation = activityProfile('progression-orientation-3d-v1');
  assert.strictEqual(Profiles.validateProfile(pupilOrientation, Activities.BLOCK_CATALOG), true);
  assert.strictEqual(pupilOrientation.runtime.scene, 'orientation-v1');
  assert.strictEqual(Activities.DOCUMENT.activities.filter(p => p.runtime.scene === 'orientation-v1').length, 1);
  const preparingOrientation = backend.prepareActivity(pupilOrientation);
  assert.match(messages.at(-1), / REQUEST 3 SCENE orientation-v1 [0-9a-f]{64}$/);
  assert.strictEqual(backend.sceneIdentity, null, 'orientation claimed before native ACK');
  backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 3 OK');
  assert.strictEqual(backend.sceneIdentity, null, 'legacy OK authenticated orientation');
  backend.handleMessage(sceneAck(backend, 3));
  await preparingOrientation;
  assert.strictEqual(backend.sceneIdentity, 'orientation-v1');

  // Public Activity 4: switch scene A -> B with the same activity/project ID.
  // An old-style OK reply is never a substitute for nonce-scoped SCENE_OK.
  const pupilDecisionA=activityProfile('progression-decision-h-v1');
  const pupilDecisionB=JSON.parse(JSON.stringify(pupilDecisionA));
  pupilDecisionB.runtime.scene='decision-h-b-v1';
  assert.strictEqual(Profiles.validateProfile(pupilDecisionA,Activities.BLOCK_CATALOG),true);
  assert.strictEqual(Profiles.validateProfile(pupilDecisionB,Activities.BLOCK_CATALOG),true);
  const preparingA4A=backend.prepareActivity(pupilDecisionA);
  assert.match(messages.at(-1),/ REQUEST 4 SCENE decision-h-a-v1 [0-9a-f]{64}$/);
  backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 4 OK');
  assert.strictEqual(backend.sceneIdentity,null,'legacy OK authenticated A4 A');
  backend.handleMessage(sceneAck(backend,4));
  await preparingA4A;
  assert.strictEqual(backend.sceneIdentity,'decision-h-a-v1');
  const preparingA4B=backend.prepareActivity(pupilDecisionB);
  assert.match(messages.at(-1),/ REQUEST 5 SCENE decision-h-b-v1 [0-9a-f]{64}$/);
  backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 5 OK');
  assert.strictEqual(backend.sceneIdentity,null,'legacy OK authenticated A4 B');
  backend.handleMessage(sceneAck(backend,5));
  await preparingA4B;
  assert.strictEqual(backend.sceneIdentity,'decision-h-b-v1');


  const unavailable = new WwiBackend({send: () => {throw new Error('unexpected send');}});
  await assert.rejects(() => unavailable.prepareActivity(sequence), /scenes unavailable/);
  backend.simulationStopped = true;
  await assert.rejects(() => backend.prepareActivity(sequence), e => e.code === 'USER_STOPPED');
  assert.strictEqual(messages.length, 5);

  const sent = [];
  const racing = new WwiBackend({send:m=>sent.push(m)}, {simulationScenes:true,simulationReset:true,timeoutMs:1000});
  const preparing = racing.prepareActivity(sequence);
  await assert.rejects(()=>racing.prepareActivity(activityProfile('reactive-obstacle-v2')), e=>e.code==='SCENE_BUSY');
  assert.strictEqual(sent.length,1,'overlapping selection sent a second scene command');
  racing.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 1 VALUE 1');
  await assert.rejects(preparing,/invalid scene acknowledgement/);
  assert.strictEqual(racing.sceneIdentity,null);
  const old = racing.prepareActivity(sequence);
  const cancelled = assert.rejects(old,e=>e.code==='RESET_CANCELLED');
  racing.handleMessage(sceneAck(racing,2));
  const resetting = racing.resetSimulation(); // ACK received, callback still queued.
  racing.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 3 OK');
  await cancelled; await resetting;
  assert.strictEqual(racing.sceneIdentity,null,'late scene ACK survived RESET');
  const recovered = racing.prepareActivity(sequence);
  racing.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2 OK'); // stale response
  assert.strictEqual(racing.sceneIdentity,null);
  racing.handleMessage(sceneAck(racing,4)); await recovered;
  assert.strictEqual(racing.sceneIdentity,'sequence-v1');

  racing.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY');
  assert.strictEqual(racing.sceneIdentity,null,'native READY retained scene evidence');
  const restarting = racing.prepareActivity(sequence);
  const revoked = assert.rejects(restarting,e=>e.code==='RESET_CANCELLED');
  racing.handleMessage(sceneAck(racing,5));
  racing.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY'); // ACK callback still queued.
  await revoked;
  assert.strictEqual(racing.sceneIdentity,null,'old ACK survived native READY');
  const beforeAck = racing.prepareActivity(sequence);
  const rejected = assert.rejects(beforeAck,e=>e.code==='RESET_CANCELLED');
  racing.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY');
  racing.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 6 OK');
  await rejected;
  assert.strictEqual(racing.sceneIdentity,null);
  const afterRestart = racing.prepareActivity(sequence);
  racing.handleMessage(sceneAck(racing,7));
  await afterRestart;
  assert.strictEqual(racing.sceneIdentity,'sequence-v1');

  const live = buildWorkspace(0.2), ref = {value:Profiles.resolveById(Activities.DOCUMENT, 'reactive-obstacle-v2', Activities.BLOCK_CATALOG)};
  let releasePreparation;
  let rejectPreparation;
  const waiting = new Promise((resolve,reject) => {releasePreparation=resolve;rejectPreparation=reject;});
  let preparationCalls=0;
  const manager = ProjectFiles.createManager({
    Blockly,profiles:Profiles,activitiesDocument:Activities.DOCUMENT,blockCatalog:Activities.BLOCK_CATALOG,
    semanticAst:SemanticAst,activityContract:ActivityContract,workspace:live,
    getProfile:()=>ref.value,setProfile:p=>{ref.value=p;},transport:memoryTransport(),
    prepareProfile:async p=>{assert.strictEqual(p.id,sequence.id);preparationCalls++;await waiting;}
  });
  const before = Blockly.serialization.workspaces.save(live);
  const opening = manager.openTemplateText('activite.wbb',ProjectFiles.createStarterText(sequence.id));
  await Promise.resolve();
  assert.strictEqual(preparationCalls,1);
  assert.deepStrictEqual(Blockly.serialization.workspaces.save(live),before,'workspace mutated before scene ACK');
  rejectPreparation(new Error('partial scene import'));
  await assert.rejects(()=>opening,/partial scene import/);
  assert.deepStrictEqual(Blockly.serialization.workspaces.save(live),before,'failed preparation erased project');
  assert.strictEqual(ref.value.id,'reactive-obstacle-v2');
  live.dispose();
}

async function proveSceneRollback() {
  for (const mode of ['template','open']) for (const restorationFails of [false,true]) {
    const live = buildWorkspace(0.2), original = Profiles.resolveById(Activities.DOCUMENT,'reactive-obstacle-v2',Activities.BLOCK_CATALOG);
    const ref = {value:original}, transport = memoryTransport();
    let selected = original.id, failLoad = false;
    const causal = new Error('live project application failed'), restoration = new Error('legacy scene restoration failed');
    const manager = ProjectFiles.createManager({
      Blockly,profiles:Profiles,activitiesDocument:Activities.DOCUMENT,blockCatalog:Activities.BLOCK_CATALOG,
      semanticAst:SemanticAst,activityContract:ActivityContract,workspace:live,
      getProfile:()=>ref.value,setProfile:p=>{if(failLoad && p.id==='progression-sequence-v1'){failLoad=false;throw causal;}ref.value=p;},transport,
      prepareProfile:async p=>{if(restorationFails && failLoad===false && p.id===original.id)throw restoration;selected=p.id;}
    });
    await manager.saveAs('original.wbb');
    const before = Blockly.serialization.workspaces.save(live);
    const text = ProjectFiles.createStarterText('progression-sequence-v1');
    transport.state.openText = text; failLoad=true;
    await assert.rejects(mode==='open'?manager.open():manager.openTemplateText('activity.wbb',text),error=>error===causal);
    assert.strictEqual(ref.value.id,original.id);
    assert.deepStrictEqual(Blockly.serialization.workspaces.save(live),before);
    assert(manager.hasCurrentTarget(),'failed project application lost original save target');
    if(restorationFails) {
      assert.strictEqual(causal.sceneRestorationError,restoration,'restoration error lost');
      assert.match(ProjectFiles.classifyFailure('open',causal),/avant de poursuivre/);
      assert(ProjectFiles.hasUncertainState(causal));
    }
    else assert.strictEqual(selected,original.id,'workspace restored but scene still selected for rejected project');
    await manager.save(); // original target remains usable
    live.dispose();
  }
}

async function proveUncertainWorkspaceRollback() {
  const live=buildWorkspace(.2), original=activityProfile('reactive-obstacle-v2');
  const transport=memoryTransport(), ref={value:original};
  const primary=Object.freeze(Object.assign(new Error('application rejected'),
    {code:'PROJECT_INVALID',studentDetail:'retry'}));
  const secondary=Error('restore failed');
  let armed=false, applications=0;
  const manager=ProjectFiles.createManager({Blockly,profiles:Profiles,
    activitiesDocument:Activities.DOCUMENT,blockCatalog:Activities.BLOCK_CATALOG,
    semanticAst:SemanticAst,activityContract:ActivityContract,workspace:live,
    getProfile:()=>ref.value,setProfile:p=>{
      if(armed){applications++;throw applications===1?primary:secondary;}
      ref.value=p;
    },transport});
  try {
    await manager.saveAs('original.wbb');
    transport.state.openText=ProjectFiles.createStarterText('progression-sequence-v1');
    armed=true;
    await assert.rejects(manager.open(),error=>error===primary&&
      ProjectFiles.hasUncertainState(error)&&
      /avant de poursuivre/.test(ProjectFiles.classifyFailure('open',error)));
    assert.strictEqual(applications,2,'restore was not attempted');
    assert.strictEqual(manager.currentName(),'original.wbb','failed open replaced original target');
  } finally { live.dispose(); }
}

async function proveSceneReattachment() {
  const starters = fs.readdirSync(path.join(ROOT,'activities/progression')).filter(name=>name.endsWith('.wbb')).sort();
  const sequence = 'progression-sequence-v1';
  const flush = async () => { for(let i=0;i<8;i++) await Promise.resolve(); };
  // One native controller outlives both Robot Window/backend instances.
  function nativeController(initialScene) {
    return {scene:initialScene, requests:[], attach() {
      const controller=this;
      let backend;
      backend=new WwiBackend({send(message) {
        if(message==='WEBEEBLOCKS_RUNTIME_V2 HELLO') {
          backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY'); return;
        }
        const match=message.match(/^WEBEEBLOCKS_RUNTIME_V2 REQUEST (\d+) SCENE (sequence-v1|legacy-v1|altitude-v1|orientation-v1|decision-h-a-v1|decision-h-b-v1|mini-grand-prix-l-v1|mini-grand-prix-r-v1) ([0-9a-f]{64})$/);
        assert(match,'unexpected native scene request: '+message);
        controller.scene=match[2];
        controller.requests.push({backend,id:Number(match[1]),scene:match[2],nonce:match[3]});
      }},{simulationScenes:true,simulationReset:true,simulationStop:true,timeoutMs:1000});
      return backend;
    }, ack(request, payload='OK') {
      request.backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE '+request.id+' '+(payload==='OK'?'SCENE_OK '+request.nonce:payload));
    }};
  }
  for(const starter of starters.slice(1)) for(const mode of ['template','open']) for(const inverse of [false,true]) {
    const text=fs.readFileSync(path.join(ROOT,'activities/progression',inverse?starters[0]:starter),'utf8');
    const destination=JSON.parse(text).activity.id;
    const source=inverse?JSON.parse(fs.readFileSync(path.join(ROOT,'activities/progression',starter),'utf8')).activity.id:sequence;
    const native=nativeController('legacy-v1'), first=native.attach();
    await first.waitUntilReady();
    const selecting=first.prepareActivity(activityProfile(source));
    if(native.requests.length)native.ack(native.requests.at(-1));
    await selecting;
    assert.strictEqual(native.scene,activityProfile(source).runtime.scene,
      'stale runtime scene after historical/new starter selection: '+source);
    const backend=native.attach(); await backend.waitUntilReady();
    assert.strictEqual(backend.sceneIdentity,null,'READY presumed the surviving native scene');
    const workspace=buildWorkspace(0.2), ref={value:Profiles.resolveById(Activities.DOCUMENT,'reactive-obstacle-v2',Activities.BLOCK_CATALOG)};
    const transport=memoryTransport(); transport.state.openText=text;
    let profileChanges=0;
    const manager=ProjectFiles.createManager({Blockly,profiles:Profiles,activitiesDocument:Activities.DOCUMENT,
      blockCatalog:Activities.BLOCK_CATALOG,semanticAst:SemanticAst,activityContract:ActivityContract,workspace,
      getProfile:()=>ref.value,setProfile:p=>{profileChanges++;ref.value=p;},transport,
      prepareProfile:p=>backend.prepareActivity(p)});
    await manager.saveAs('original.wbb');
    const before=Blockly.serialization.workspaces.save(workspace), count=native.requests.length;
    let applied=false;
    const opening=(mode==='open'?manager.open():manager.openTemplateText(starter,text)).then(value=>{applied=true;return value;});
    await flush();
    assert.strictEqual(native.requests.length,count+1,'reattachment skipped native selection for '+destination);
    const request=native.requests.at(-1);
    assert.strictEqual(request.scene,activityProfile(destination).runtime.scene,
      'wrong exact native scene for selected project '+destination);
    assert.strictEqual(backend.sceneIdentity,null,'unacknowledged scene became known');
    assert.strictEqual(profileChanges,0); assert.strictEqual(applied,false);
    assert.deepStrictEqual(Blockly.serialization.workspaces.save(workspace),before);
    assert.strictEqual(manager.currentName(),'original.wbb'); assert(manager.hasCurrentTarget());
    await assert.rejects(backend.prepareActivity(activityProfile(source)),e=>e.code==='SCENE_BUSY');
    backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE '+(request.id+999)+' OK');
    await flush(); assert.strictEqual(applied,false,'wrong request ID applied project');
    assert.strictEqual(native.requests.length,count+1,'concurrent preparation was sent');
    native.ack(request); await opening;
    assert.strictEqual(backend.sceneIdentity,native.scene); assert.strictEqual(ref.value.id,destination);
    assert.strictEqual(manager.hasCurrentTarget(),mode==='open');
    assert.strictEqual(manager.currentName(),mode==='open'?'eleve.wbb':null);
    assert.strictEqual(workspace.getAllBlocks(false).length,0);
    // A duplicate old reply cannot change an already established scene.
    native.ack(request,'ERR SCENE_UNAVAILABLE');
    assert.strictEqual(backend.sceneIdentity,native.scene);
    workspace.dispose();
  }
  for(const payload of ['VALUE 1','STATE achieved','ERR SCENE_UNAVAILABLE']) {
    const native=nativeController('sequence-v1'), backend=native.attach(); await backend.waitUntilReady();
    const selecting=backend.prepareActivity(activityProfile('progression-precise-movement-v1'));
    const rejected=assert.rejects(selecting); native.ack(native.requests.at(-1),payload); await rejected;
    assert.strictEqual(backend.sceneIdentity,null,'wrong ACK established a scene');
  }
  // Real production instances restart numeric IDs. Route OLD replies to the
  // CURRENT receiver, as main.js does, before its own native acknowledgement.
  const lateNative=nativeController('legacy-v1'), oldBackend=lateNative.attach();
  await oldBackend.waitUntilReady();
  const oldSelection=oldBackend.prepareActivity(activityProfile(sequence));
  const oldRequest=lateNative.requests.at(-1);
  const current=lateNative.attach(); await current.waitUntilReady();
  const currentSelection=current.prepareActivity(activityProfile('progression-precise-movement-v1'));
  const currentRequest=lateNative.requests.at(-1);
  assert.strictEqual(oldRequest.id,currentRequest.id);
  assert.notStrictEqual(oldRequest.nonce,currentRequest.nonce);
  current.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE '+oldRequest.id+' OK');
  current.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE '+oldRequest.id+' SCENE_OK '+oldRequest.nonce);
  await flush(); assert.strictEqual(current.sceneIdentity,null,'foreign connection ACK confirmed scene');
  assert(current.pending[currentRequest.id],'foreign ACK consumed the current request');
  lateNative.ack(currentRequest);await currentSelection;
  assert.strictEqual(current.sceneIdentity,'legacy-v1');
  lateNative.ack(oldRequest);await oldSelection;

  const sent=[], delayed=new WwiBackend({send:m=>sent.push(m)},{simulationScenes:true,simulationStop:true,timeoutMs:30});
  await assert.rejects(delayed.prepareActivity(activityProfile(sequence)),/request timeout/);
  assert.strictEqual(delayed.sceneIdentity,null);
  const retry=delayed.prepareActivity(activityProfile('progression-precise-movement-v1'));
  delayed.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 1 OK');
  await flush(); assert.strictEqual(delayed.sceneIdentity,null,'timed-out ACK confirmed later selection');
  delayed.handleMessage(sceneAck(delayed,2)); await retry;
  const preparing=delayed.prepareActivity(activityProfile(sequence));
  const cancelled=assert.rejects(preparing,e=>e.code==='RESET_CANCELLED');
  const stopping=delayed.stopSimulation();
  delayed.handleMessage(sceneAck(delayed,3));
  delayed.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 4 OK');
  await cancelled; await stopping; assert.strictEqual(delayed.sceneIdentity,null);
  console.log('PASS scene reattachment: 28 Start/Open transitions across activities 1-8, ACK-before-application, targets, concurrency, wrong/late replies, timeout and STOP');
}

async function proveProjectStartupRace() {
  for (const hasVariant of [false,true]) for (const phase of ['none','simulation','files','manager']) {
    const listeners = {}, timers = [], elements = {}, diagnostics = [];
    let created = 0, transportCalls = 0, releaseReady, rejectReady;
    const readiness = new Promise((resolve,reject)=>{releaseReady=resolve;rejectReady=reject;});
    const document = {body:{dataset:{}},getElementById:id=>
      id === 'activityVariant' && !hasVariant ? null :
        (elements[id] || (elements[id]={dataset:{},handlers:{},
          addEventListener(name,fn){this.handlers[name]=fn;}}))};
    const context = {
      window:{addEventListener:(name,fn)=>{listeners[name]=fn;},dispatchEvent(event){diagnostics.push(event);}},document,
      workspace:{},runtimeProfile:{id:'reactive-obstacle-v2'},runtimeProjectPending:false,
      WebeeBlocksProjectFiles:{createBrowserTransport:()=>{
          transportCalls++;
          if(phase==='files')throw new Error('file transport unavailable');
          return {nativeFileSystemAccess:true};
        },
        createManager:()=>{
          created++;
          if(phase==='manager')throw new Error('manager unavailable');
          return {nativeFileSystemAccess:true,hasCurrentTarget:()=>false};
        }},
      Blockly:{},WebeeBlocksActivityProfiles:{},WebeeBlocksActivities:{DOCUMENT:{},BLOCK_CATALOG:{}},
      WebeeBlocksSemanticAst:{},WebeeBlocksActivityContract:{},
      CustomEvent:function(type,options){this.type=type;this.detail=options.detail;},console:{error(){},warn(){}},Date,
      setTimeout:fn=>{timers.push(fn);}
    };
    vm.runInNewContext(fs.readFileSync(path.join(ROOT,'plugins/robot_windows/blockly_v2/project_ui.js'),'utf8'),context);
    const flush = async()=>{for(let i=0;i<16;i++)await Promise.resolve();};
    listeners.load(); await flush();
    assert.strictEqual(created,0,'Chrome exposed project loading before Robot Window import');
    context.robotWindow={send(){},receive(){}};
    context.runtimeBackend={waitUntilReady:()=>readiness};
    timers.shift()(); await flush();
    assert.strictEqual(created,0,'Chrome exposed project loading before native READY');
    assert.strictEqual(transportCalls,0,'browser capabilities were inspected before native READY');
    if(phase==='simulation') rejectReady(new Error('native READY failed')); else releaseReady();
    await flush();
    assert.strictEqual(transportCalls,phase==='simulation'?0:1);
    assert.strictEqual(created,['none','manager'].includes(phase)?1:0);
    assert.strictEqual(document.body.dataset.projectFileMode,phase==='none'?'browser-native':'unavailable');
    if(phase!=='none'){
      const message=elements.projectFileState.textContent;
      const expected={simulation:/connexion à la simulation non établie/,
        files:/accès aux fichiers projet impossible/,
        manager:/interface des fichiers projet impossible/}[phase];
      assert.match(message,expected);
      if(phase==='simulation')assert(!/navigateur/.test(message),'READY failure falsely blamed browser');
      assert.strictEqual(elements.projectFileState.dataset.error,'true');
      for(const id of ['projectActivity','projectOpen','projectSave','projectSaveAs'])
        assert.strictEqual(elements[id].disabled,true,'startup failure allowed project action '+id);
      const failures=diagnostics.filter(e=>e.type==='webeeblocks-project-file-diagnostic');
      assert.strictEqual(failures.length,1);
      assert.strictEqual(failures[0].detail.operation,'initialisation-'+phase);
    } else {
      for (const id of ['projectActivity','projectOpen','projectSave','projectSaveAs'])
        assert.strictEqual(typeof elements[id].handlers.click,'function',
          id + ' not bound when optional activityVariant is ' + (hasVariant?'present':'absent'));
      assert.strictEqual(elements.projectOpen.disabled,false);
      assert.strictEqual(elements.projectSaveAs.disabled,false);
      assert.strictEqual(elements.projectSave.disabled,true,'Save without a target must remain disabled');
      if (hasVariant) assert.strictEqual(typeof elements.activityVariant.handlers.click,'function');
      else assert.strictEqual(elements.activityVariant,undefined);
    }
  }
}

// The historical A4/mini-Grand-Prix variant toggle must still work when
// its optional button exists, without changing the current .wbb target.
async function proveHistoricalVariantButton() {
  for (const [id, first, second] of [
    ['progression-decision-h-v1','decision-h-a-v1','decision-h-b-v1'],
    ['progression-mini-grand-prix-v1','mini-grand-prix-l-v1','mini-grand-prix-r-v1']
  ]) {
    const listeners={}, elements={}, prepared=[];
    const currentName='historical-pupil.wbb';
    const manager={nativeFileSystemAccess:true,hasCurrentTarget:()=>true,
      currentName:()=>currentName};
    const document={body:{dataset:{}},getElementById:key=>
      elements[key] || (elements[key]={dataset:{},handlers:{},
        addEventListener(name,fn){this.handlers[name]=fn;}})};
    const context={
      window:{addEventListener:(name,fn)=>{listeners[name]=fn;},dispatchEvent(){}},document,
      workspace:{},Blockly:{},runtimeProfile:{id,world:'test',runtime:{scene:first}},
      runtimeRunning:false,runtimeResetPending:false,runtimeStopPending:false,
      runtimeScenePending:false,runtimeTerminal:false,runtimeSafetyUnknown:false,runtimeProjectPending:false,
      updateRuntimeActions(){},setRuntimeStatus(){},
      robotWindow:{send(){},receive(){}},
      runtimeBackend:{ready:true,capabilities:{simulationScenes:true},
        async waitUntilReady(){},async prepareActivity(profile){prepared.push(profile.runtime.scene);}},
      WebeeBlocksProjectFiles:{createBrowserTransport:()=>({nativeFileSystemAccess:true,mode:'browser-native'}),
        createManager:()=>manager},
      WebeeBlocksActivityProfiles:{validateProfile(profile){
        assert.strictEqual(profile.id,id);
        assert.strictEqual([first,second].includes(profile.runtime.scene),true);
      }},
      WebeeBlocksActivities:{DOCUMENT:{activities:[]},BLOCK_CATALOG:{}},
      WebeeBlocksSemanticAst:{},WebeeBlocksActivityContract:{},
      CustomEvent:function(){},console:{error(){},warn(){}},Date
    };
    vm.runInNewContext(fs.readFileSync(path.join(ROOT,'plugins/robot_windows/blockly_v2/project_ui.js'),'utf8'),context);
    const flush=async()=>{for(let i=0;i<16;i++)await Promise.resolve();};
    listeners.load();await flush();
    assert.strictEqual(typeof elements.activityVariant.handlers.click,'function');
    assert.strictEqual(elements.activityVariant.disabled,false);
    elements.activityVariant.handlers.click();await flush();
    assert.strictEqual(context.runtimeProfile.runtime.scene,second,id+' first toggle');
    elements.activityVariant.handlers.click();await flush();
    assert.strictEqual(context.runtimeProfile.runtime.scene,first,id+' return toggle');
    assert.strictEqual(context.runtimeProfile.id,id);
    assert.strictEqual(manager.currentName(),currentName,'variant changed save target');
    assert.strictEqual(prepared.join(','),[second,first].join(','));
  }
  const gpPage=fs.readFileSync(path.join(ROOT,
    'plugins/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html'),'utf8');
  assert.strictEqual(gpPage.includes('id="activityVariant"'),false);
  // Document buttons must be inert even before project_ui.js has loaded.
  const markup=gpPage.replace(/<!--[\s\S]*?-->/g,'');
  for(const id of ['projectActivity','projectOpen','projectSave','projectSaveAs']) {
    const buttons=[...markup.matchAll(/<button\b[^>]*>/gi)].map(match=>match[0])
      .filter(tag=>tag.includes('id="'+id+'"'));
    assert.strictEqual(buttons.length,1,id+' must have exactly one initial button');
    assert.match(buttons[0],/\sdisabled(?=\s|>)/,id+' must start disabled before file initialization');
  }
  // Key the browser URL to the script itself, not another hand-maintained literal.
  // CRLF checkout conversion does not change the canonical source revision.
  const uiSource=fs.readFileSync(path.join(ROOT,'plugins/robot_windows/blockly_v2/project_ui.js'),'utf8');
  const revision=crypto.createHash('sha256').update(uiSource.replace(/\r\n/g,'\n'),'utf8').digest('hex');
  const urls=[...gpPage.replace(/<!--[\s\S]*?-->/g,'').matchAll(/<script\b[^>]*\ssrc=(["'])([^"']+)\1[^>]*>/gi)]
    .map(match=>match[2]).filter(url=>url.split(/[?#]/,1)[0]==='../blockly_v2/project_ui.js');
  assert.deepStrictEqual(urls,[`../blockly_v2/project_ui.js?rev=${revision}`],
    'project_ui.js URL must match its LF-normalized source SHA-256');
}

// A stale cached project manager must not fall back to scene-changing Open.
async function provePortableUiNeverFallsBack() {
  for (const portable of [false,true]) {
    const listeners={},elements={};
    let oldOpen=0,newOpen=0;
    const manager={nativeFileSystemAccess:true,hasCurrentTarget:()=>false,
      async open(){oldOpen++;throw new Error('legacy Open called');}};
    if(portable) manager.openIntoCurrentActivity=async()=>{
      newOpen++;return {name:'pupil.wbb',sourceActivity:'source',activity:'current'};
    };
    const document={body:{dataset:{}},getElementById:id=>id==='activityVariant'?null:
      (elements[id]||(elements[id]={dataset:{},handlers:{},
        addEventListener(name,fn){this.handlers[name]=fn;}}))};
    const context={
      window:{addEventListener:(name,fn)=>{listeners[name]=fn;},dispatchEvent(){}},
      document,workspace:{},runtimeProfile:{id:'current'},runtimeTerminal:false,runtimeSafetyUnknown:false,
      runtimeProjectPending:false,updateRuntimeActions(){},setRuntimeStatus(){},
      robotWindow:{send(){},receive(){}},runtimeBackend:{ready:true,async waitUntilReady(){}},
      Blockly:{},WebeeBlocksActivityProfiles:{},WebeeBlocksActivities:{DOCUMENT:{},BLOCK_CATALOG:{}},
      WebeeBlocksSemanticAst:{},WebeeBlocksActivityContract:{},
      WebeeBlocksProjectFiles:{createBrowserTransport:()=>({nativeFileSystemAccess:true,mode:'browser-native'}),
        createManager:()=>manager,classifyFailure:ProjectFiles.classifyFailure},
      CustomEvent:function(){},console:{error(){},warn(){}},Date
    };
    vm.runInNewContext(fs.readFileSync(path.join(ROOT,'plugins/robot_windows/blockly_v2/project_ui.js'),'utf8'),context);
    const flush=async()=>{for(let i=0;i<16;i++)await Promise.resolve();};
    listeners.load();await flush();
    elements.projectOpen.handlers.click();await flush();
    assert.strictEqual(oldOpen,0,'stale manager must not select a scene through legacy Open');
    assert.strictEqual(newOpen,portable?1:0);
    assert.strictEqual(elements.projectFileState.dataset.error,portable?'false':'true');
    if(!portable)assert.match(elements.projectFileState.textContent,/prévenez votre enseignant/);
  }
}

async function proveUnsavedReplacementProtection() {
  const listeners={},elements={},releases=[],writes=[];
  const live=new Blockly.Workspace();
  const profile=activityProfile('progression-sequence-v1');
  const oldHandle={name:'ancien.wbb'},newHandle={name:'nouveau.wbb'};
  const cancel=()=>Object.assign(Error('annulé'),{name:'AbortError'});
  let openMode='cancel',saveFailure=false,saveAsFailure=false,confirmCount=0,consent=false,manager,dialog;
  const starter=ProjectFiles.createStarterText(profile.id);
  let windowFocused=true,focusAfterClose=null,focusCalls=0,openFocusCalls=0;
  let simulateOpenFocus=false,openFocusAfter=null,lockDuringOpen=false;
  const transport={nativeFileSystemAccess:true,mode:'browser-native',
    async open(){
      if(simulateOpenFocus)document.activeElement=openFocusAfter||document.body;
      if(lockDuringOpen)context.runtimeOutcomePending=true;
      if(openMode==='cancel')throw cancel();
      return {handle:newHandle,name:newHandle.name,text:openMode==='invalid'?'{broken':starter};},
    async saveAs(name,text){if(saveAsFailure)throw cancel();writes.push({name,text,handle:oldHandle});return {handle:oldHandle,name};},
    async save(handle,name,text){if(saveFailure)throw Object.assign(Error('refus'),{name:'NotAllowedError'});writes.push({handle,name,text});return {handle,name};},
    async release(handle){releases.push(handle);}
  };
  function element(tag){return {tag,attributes:{},dataset:{},style:{},handlers:{},children:[],open:false,textContent:'',
    addEventListener(name,fn){this.handlers[name]=fn;},setAttribute(name,value){this.attributes[name]=value;},appendChild(child){this.children.push(child);},remove(){},
    showModal(){this.open=true;dialog=this;document.activeElement=this;},
    close(){this.open=false;document.activeElement=focusAfterClose||document.body;}};}
  const document={body:element('body'),activeElement:null,hasFocus:()=>windowFocused,createElement:tag=>element(tag),getElementById:key=>
    (key==='activityVariant'?null:elements[key]||(elements[key]=element()))};
  const context={window:{addEventListener:(name,fn)=>{listeners[name]=fn;},dispatchEvent(){},
      confirm(){confirmCount++;return consent;}},document,HTMLDialogElement:function(){},
    workspace:live,runtimeProfile:profile,profileFieldOptions:{setProfile(){},applyWorkspace(){}},buildToolbox(){return {};},
    runtimeRunning:false,runtimeOutcomePending:false,runtimeProjectPending:false,
    runtimeTerminal:false,runtimeSafetyUnknown:false,updateRuntimeActions(){},
    Blockly,WebeeBlocksActivityProfiles:Profiles,
    WebeeBlocksActivities:{...Activities,PROJECT_DOCUMENT:Activities.DOCUMENT},
    WebeeBlocksSemanticAst:SemanticAst,WebeeBlocksActivityContract:ActivityContract,
    WebeeBlocksProjectFiles:{...ProjectFiles,createBrowserTransport:()=>transport,
      createManager(options){manager=ProjectFiles.createManager(options);return manager;}},
    CustomEvent:function(){},console:{error(){},warn(){}},Date};
  const flush=async()=>{for(let i=0;i<60;i++)await Promise.resolve();};
  const click=async key=>{elements[key].handlers.click();await flush();assert.strictEqual(context.runtimeProjectPending,false);};
  const focusedOpen=async({initial=true,after=null,active=true,lock=false,restored=true}={})=>{
    const before=openFocusCalls;
    document.activeElement=initial?elements.projectOpen:document.body;
    simulateOpenFocus=true;openFocusAfter=after;windowFocused=active;lockDuringOpen=lock;
    try {
      await click('projectOpen');
      assert.strictEqual(openFocusCalls,before+(restored?1:0),'Open restores only the originally focused available trigger after focus loss');
      assert.strictEqual(document.activeElement,restored?elements.projectOpen:(after||document.body));
    } finally {
      simulateOpenFocus=false;openFocusAfter=null;windowFocused=true;lockDuringOpen=false;
      context.runtimeOutcomePending=false;listeners['webeeblocks-runtime-v2-outcome-settled']();
    }
  };
  const openChooser=async(focused=true)=>{
    document.activeElement=focused?elements.projectActivity:document.body;
    elements.projectActivity.handlers.click();await flush();
    assert(dialog.open);assert.strictEqual(context.runtimeProjectPending,true);
  };
  const choiceButtons=()=>{
    assert.strictEqual(dialog.tag,'dialog');
    assert.strictEqual(dialog.attributes['aria-labelledby'],dialog.children[0].id);
    const list=dialog.children[2];
    assert.strictEqual(list.tag,'ul');
    assert.strictEqual(list.attributes.role,'list');
    assert(list.children.length>0);
    return list.children.map(item=>{
      assert.strictEqual(item.tag,'li');
      assert.strictEqual(item.children.length,1);
      const b=item.children[0];
      assert.strictEqual(b.tag,'button');
      assert.strictEqual(b.type,'button');
      assert(!('role' in b.attributes),'native button role must not be overridden');
      assert(b.textContent);
      return b;
    });
  };
  const selectCurrent=async()=>{const button=choiceButtons().find(b=>b.textContent===profile.brief.title);assert(button);button.handlers.click();await flush();assert.strictEqual(context.runtimeProjectPending,false);};
  const changeIncomplete=()=>{const t=live.newBlock('webeeblocks_v2_takeoff');setMotionNumber(t,'HEIGHT',.6);t.getInputTargetBlock('HEIGHT').setShadow(true);};
  try {
    vm.runInNewContext(fs.readFileSync(path.join(ROOT,'plugins/robot_windows/blockly_v2/project_ui.js'),'utf8'),context);
    listeners.load();await flush();assert(manager);
    elements.projectActivity.focus=()=>{
      assert.strictEqual(context.runtimeProjectPending,false,'restore only after project transaction');
      assert.strictEqual(elements.projectActivity.disabled,false,'restore only to available trigger');
      assert.strictEqual(elements.blocklyDiv.inert,false,'restore only once editor has unlocked');
      focusCalls++;document.activeElement=elements.projectActivity;
    };
    elements.projectOpen.focus=()=>{
      assert.strictEqual(context.runtimeProjectPending,false,'restore Open only after project transaction');
      assert.strictEqual(elements.projectOpen.disabled,false,'restore Open only to available trigger');
      assert.strictEqual(elements.blocklyDiv.inert,false,'restore Open only once editor has unlocked');
      openFocusCalls++;document.activeElement=elements.projectOpen;
    };
    await click('projectSaveAs');assert.strictEqual(writes.length,1);
    const oldName=manager.currentName();
    changeIncomplete();const dirty=manager.encodeCurrent();
    assert.strictEqual(live.getBlocksByType('webeeblocks_v2_takeoff',false).length,1);
    await focusedOpen();
    assert.strictEqual(confirmCount,0);assert.strictEqual(manager.encodeCurrent(),dirty);
    await focusedOpen({initial:false,restored:false});
    await focusedOpen({active:false,restored:false});
    await focusedOpen({after:element('input'),restored:false});
    await focusedOpen({lock:true,restored:false});
    assert.strictEqual(confirmCount,0);assert.strictEqual(manager.encodeCurrent(),dirty);
    openMode='invalid';await focusedOpen();
    assert.strictEqual(confirmCount,0);assert.strictEqual(manager.encodeCurrent(),dirty);
    assert.strictEqual(releases.at(-1),newHandle);
    openMode='valid';await focusedOpen();
    assert.strictEqual(confirmCount,1,'modified project must be protected before replacement');
    assert.strictEqual(manager.encodeCurrent(),dirty);
    assert.strictEqual(manager.currentName(),oldName);assert.strictEqual(releases.at(-1),newHandle);
    assert(!releases.includes(oldHandle));assert.strictEqual(writes.length,1);
    saveFailure=true;await click('projectSave');saveFailure=false;
    saveAsFailure=true;await click('projectSaveAs');saveAsFailure=false;
    await click('projectOpen');assert.strictEqual(confirmCount,2);
    assert.strictEqual(manager.encodeCurrent(),dirty);assert.strictEqual(writes.length,1);
    const retainedReleases=releases.length;
    await openChooser();choiceButtons();dialog.children.at(-1).handlers.click();await flush();
    assert.strictEqual(confirmCount,2);assert.strictEqual(context.runtimeProjectPending,false);
    assert.strictEqual(focusCalls,1,'return lost focus to original trigger after Cancel');assert.strictEqual(document.activeElement,elements.projectActivity);
    await openChooser();let prevented=false;dialog.handlers.cancel({preventDefault(){prevented=true;}});await flush();
    assert(prevented);assert.strictEqual(confirmCount,2);assert.strictEqual(context.runtimeProjectPending,false);
    assert.strictEqual(focusCalls,2,'return lost focus after native cancel event');assert.strictEqual(document.activeElement,elements.projectActivity);
    focusAfterClose=elements.projectOpen;
    await openChooser();dialog.children.at(-1).handlers.click();await flush();
    assert.strictEqual(document.activeElement,elements.projectOpen);assert.strictEqual(focusCalls,2,'do not steal existing focus');focusAfterClose=null;
    windowFocused=false;
    await openChooser();dialog.children.at(-1).handlers.click();await flush();
    assert.strictEqual(document.activeElement,document.body);assert.strictEqual(focusCalls,2,'do not steal focus from another window');windowFocused=true;
    await openChooser(false);dialog.children.at(-1).handlers.click();await flush();
    assert.strictEqual(document.activeElement,document.body);assert.strictEqual(focusCalls,2,'do not focus a trigger that did not have focus initially');
    await openChooser();context.runtimeOutcomePending=true;dialog.children.at(-1).handlers.click();await flush();
    assert.strictEqual(elements.projectActivity.disabled,true);assert.strictEqual(focusCalls,2,'do not focus a locked trigger');
    context.runtimeOutcomePending=false;listeners['webeeblocks-runtime-v2-outcome-settled']();
    assert.strictEqual(elements.projectActivity.disabled,false);
    assert.strictEqual(confirmCount,2);assert.strictEqual(releases.length,retainedReleases);
    assert.strictEqual(manager.encodeCurrent(),dirty);assert.strictEqual(manager.currentName(),oldName);assert.strictEqual(writes.length,1);
    // Admission may be revoked while the native modal waits for confirmation.
    consent=true;await openChooser();context.runtimeOutcomePending=true;
    await selectCurrent();
    assert.strictEqual(confirmCount,2,'stale selection must not request discard consent');
    assert.strictEqual(manager.encodeCurrent(),dirty);assert.strictEqual(manager.currentName(),oldName);
    assert.strictEqual(releases.length,retainedReleases);assert.strictEqual(writes.length,1);
    assert.strictEqual(elements.projectActivity.disabled,true);assert.strictEqual(focusCalls,2);
    assert.strictEqual(context.runtimeProjectPending,false);
    consent=false;context.runtimeOutcomePending=false;listeners['webeeblocks-runtime-v2-outcome-settled']();
    await openChooser();await selectCurrent();assert.strictEqual(confirmCount,3);
    assert.strictEqual(focusCalls,3,'return lost focus after discard refusal');assert.strictEqual(document.activeElement,elements.projectActivity);
    assert.strictEqual(manager.encodeCurrent(),dirty);assert.strictEqual(manager.currentName(),oldName);
    assert(!releases.includes(oldHandle));
    context.runtimeProfile={...profile,runtime:{...profile.runtime,scene:'synthetic-variant'}};
    assert.strictEqual(manager.encodeCurrent(),dirty);assert.strictEqual(manager.currentName(),oldName);
    assert.strictEqual(confirmCount,3);
    await click('projectSave');assert.strictEqual(writes.length,2);assert.strictEqual(writes[1].handle,oldHandle);
    await focusedOpen();assert.strictEqual(confirmCount,3);
    assert.strictEqual(manager.currentName(),newHandle.name);assert(releases.includes(oldHandle));
    assert.strictEqual(live.getAllBlocks(false).length,0);
    changeIncomplete();consent=true;
    await openChooser();await selectCurrent();assert.strictEqual(confirmCount,4);
    assert.strictEqual(focusCalls,4,'return lost focus after accepted replacement');assert.strictEqual(document.activeElement,elements.projectActivity);
    assert.strictEqual(live.getAllBlocks(false).length,0);assert.strictEqual(manager.hasCurrentTarget(),false);
    assert(releases.includes(newHandle));assert.strictEqual(writes.length,2,'no implicit save');
    await openChooser();await selectCurrent();assert.strictEqual(confirmCount,4);
    assert.strictEqual(focusCalls,5,'return lost focus after clean replacement');assert.strictEqual(document.activeElement,elements.projectActivity);
    const clean=manager.encodeCurrent(), cleanReleases=releases.length;
    focusAfterClose=elements.projectOpen;
    await openChooser();await selectCurrent();assert.strictEqual(confirmCount,4);
    assert.strictEqual(focusCalls,5,'do not steal existing focus after selection');assert.strictEqual(document.activeElement,elements.projectOpen);
    assert.strictEqual(manager.encodeCurrent(),clean);assert.strictEqual(manager.hasCurrentTarget(),false);
    assert.strictEqual(releases.length,cleanReleases);assert.strictEqual(writes.length,2,'no implicit save');
  } finally {live.dispose();}
}

async function proveReplacementBaselineRaces() {
 const profile=activityProfile('progression-sequence-v1');
 const deps={Blockly,profiles:Profiles,activitiesDocument:Activities.DOCUMENT,portableActivitiesDocument:Activities.DOCUMENT,
   blockCatalog:Activities.BLOCK_CATALOG,semanticAst:SemanticAst,activityContract:ActivityContract};
 const starter=ProjectFiles.createStarterText(profile.id),live=new Blockly.Workspace();
 const edit=()=>{const t=live.newBlock('webeeblocks_v2_takeoff');setMotionNumber(t,'HEIGHT',.6);t.getInputTargetBlock('HEIGHT').setShadow(true);};
 function deferred(){let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve};}
 const old={kind:'wwi',reference:'old',name:'ancien.wbb'},next={kind:'wwi',reference:'next',name:'nouveau.wbb'};
 let current=profile,consent=false,prompts=0,opened=old,saveGate=null,releaseGate=null,releaseEntered=null;
 const releases=[],written=[];
 const transport={nativeFileSystemAccess:true,
   async open(){return {handle:opened,name:opened.name,text:starter};},
   async saveAs(name,text){written.push(text);return {handle:old,name};},
   async save(handle,name,text){written.push(text);if(saveGate)await saveGate.promise;return {handle:{...handle},name};},
   async release(handle){releases.push(handle.reference);if(releaseGate){releaseEntered.resolve();await releaseGate.promise;}}
 };
 try {
  const initialCleanBytes=ProjectFiles.encodeProject(profile,live,deps);
  edit();
  const manager=ProjectFiles.createManager({...deps,workspace:live,getProfile:()=>current,setProfile:p=>{current=p;},transport,
    initialCleanBytes,confirmDiscard(){prompts++;return consent;}});
  assert.strictEqual(manager.isDirty(),true);
  assert.strictEqual(prompts,0,'dirty observation must not ask for consent');
  await assert.rejects(manager.openTemplateText('starter.wbb',starter),ProjectFiles.isCancellation);
  assert.strictEqual(prompts,1);assert.strictEqual(live.getBlocksByType('webeeblocks_v2_takeoff',false).length,1);
  await manager.saveAs('ancien.wbb');
  assert.strictEqual(manager.isDirty(),false,'explicit Save As establishes a clean baseline');
  const before=manager.encodeCurrent();saveGate=deferred();
  const saving=manager.save();assert.strictEqual(written.at(-1),before);
  live.clear();
  saveGate.resolve();await saving;saveGate=null;
  assert.notStrictEqual(manager.encodeCurrent(),before);
  assert.strictEqual(manager.isDirty(),true,'an edit during Save must remain dirty');
  await assert.rejects(manager.openTemplateText('starter.wbb',starter),ProjectFiles.isCancellation);
  assert.strictEqual(prompts,2);
  opened={...old};await assert.rejects(manager.openIntoCurrentActivity(),ProjectFiles.isCancellation);
  assert.strictEqual(prompts,3);assert.deepStrictEqual(releases,[]);
  assert.strictEqual(manager.currentName(),'ancien.wbb');
  consent=true;await manager.openIntoCurrentActivity();assert.strictEqual(prompts,4);assert.deepStrictEqual(releases,[]);
  assert.strictEqual(manager.isDirty(),false,'successful Open establishes a clean baseline');
  opened=next;releaseGate=deferred();releaseEntered=deferred();
  const opening=manager.openIntoCurrentActivity();await releaseEntered.promise;
  edit();const edited=manager.encodeCurrent();releaseGate.resolve();await opening;releaseGate=null;
  assert.strictEqual(manager.isDirty(),true,'late edit must remain dirty');
  consent=false;await assert.rejects(manager.openTemplateText('starter.wbb',starter),ProjectFiles.isCancellation);
  assert.strictEqual(prompts,5);assert.strictEqual(manager.encodeCurrent(),edited);
  assert.deepStrictEqual(releases,['old']);assert.strictEqual(manager.currentName(),'nouveau.wbb');
 } finally {live.dispose();}
}

async function proveEmergencyDocumentRecovery() {
  // Match the exact VM import seam independently of Git checkout line endings.
  const uiSource=fs.readFileSync(path.join(ROOT,'plugins/robot_windows/blockly_v2/project_ui.js'),'utf8').replace(/\r\n/g,'\n');
  // Node's VM has no browser module loader. Only the import is substituted;
  // the existing broker selection, close listener and document UI remain real.
  const importSeam="await import(new URL('../blockly/webeeblocks/project_file_wwi_transport.js?rev=20261226-deferred-discovery',\n      WEBEEBLOCKS_MAIN_SCRIPT_URL).href);";
  assert.strictEqual(uiSource.split(importSeam).length,2);
  const source=uiSource.replace(importSeam,'await Promise.resolve();');
  for(const [mode,downloadMode] of ['initial-refusal','broker-loss','browser-native'].flatMap(mode=>
    ['available','missing','refused','unsupported-link'].map(downloadMode=>[mode,downloadMode]))){
    const listeners={},elements={},closeListeners=[];
    const blobs=[],revoked=[],pendingRevocations=[],queuedDialogCloses=[];
    let deferDialogClose=false;
    let urlAttempts=0;
    const live=buildWorkspace(.3,.6,true);
    const profile=activityProfile('progression-sequence-v1');
    const foreign=activityProfile('grand-prix-a6-native-experimental-v1');
    const deps={Blockly,profiles:Profiles,activitiesDocument:Activities.DOCUMENT,
      portableActivitiesDocument:Activities.DOCUMENT,blockCatalog:Activities.BLOCK_CATALOG,
      semanticAst:SemanticAst,activityContract:ActivityContract};
    const currentText=ProjectFiles.encodeProject(profile,live,deps);
    const foreignText=ProjectFiles.encodeProject(foreign,live,deps);
    let encodes=0,managerEncodes=0,managerCreates=0,managerFailure=false;
    const manager={nativeFileSystemAccess:true,hasCurrentTarget:()=>true,
      encodeCurrent(){managerEncodes++;if(managerFailure)throw Error('portable validation failed');return foreignText;}};
    const element=id=>elements[id]||(elements[id]={dataset:{},handlers:{},value:'',open:false,
      addEventListener(name,fn){this.handlers[name]=fn;},select(){this.selected=true;},
      removeAttribute(name){delete this[name];},
      ...(id==='projectRecoveryDownload'&&downloadMode!=='unsupported-link'?{download:'WebeeBlocks-recuperation.wbb'}:{}),
      showModal(){this.open=true;},close(){this.open=false;
        if(deferDialogClose)queuedDialogCloses.push(this.handlers.close);
        else this.handlers.close();}});
    const document={body:{dataset:{}},getElementById:id=>id==='activityVariant'?null:element(id)};
    const robotWindow={preserveDocument:true,transportClosed:false,send(){},receive(){},
      addCloseListener(fn){closeListeners.push(fn);}};
    const window={addEventListener:(name,fn)=>{listeners[name]=fn;},dispatchEvent(){},
      WebeeBlocksProjectFileWwiTransport:function(){return {nativeFileSystemAccess:true,mode:'wwi-native',
        async waitUntilReady(){},handleMessage(){return false;}};}};
    window.Blob=Blob;
    window.setTimeout=(fn,delay)=>{assert(delay>0);pendingRevocations.push(fn);};
    if(downloadMode!=='missing')window.URL={
      createObjectURL(blob){urlAttempts++;if(downloadMode==='refused')throw Error('URL unavailable');
        blobs.push(blob);return 'blob:recovery-'+blobs.length;},
      revokeObjectURL(url){revoked.push(url);}};
    const context={window,document,workspace:live,runtimeProfile:profile,robotWindow,
      runtimeRunning:false,runtimeOutcomePending:false,runtimeProjectPending:false,
      runtimeBackend:{async waitUntilReady(){if(mode==='initial-refusal')throw Error('DOCUMENT_IN_USE');}},
      Blockly,WebeeBlocksActivities:{...Activities,PROJECT_DOCUMENT:Activities.DOCUMENT},
      WebeeBlocksActivityProfiles:Profiles,WebeeBlocksSemanticAst:SemanticAst,WebeeBlocksActivityContract:ActivityContract,
      WebeeBlocksProjectFiles:{...ProjectFiles,
        createBrowserTransport:()=>({nativeFileSystemAccess:mode==='browser-native'}),
        createManager(){managerCreates++;return manager;},
        encodeProject(...args){encodes++;return ProjectFiles.encodeProject(...args);}},
      CustomEvent:function(){},console:{error(){}},Date};
    try {
      vm.runInNewContext(source,context);
      listeners.load();
      for(let i=0;i<32;i++)await Promise.resolve();
      const initialEncodes=encodes;
      const recover=element('projectRecover'),dialog=element('projectRecoveryDialog'),text=element('projectRecoveryText');
      const link=element('projectRecoveryDownload');
      const simulatedDefaultRequests=[];
      const clickLink=(browserBlocked=false)=>{
        let prevented=false;
        link.handlers.click({preventDefault(){prevented=true;}});
        // Model the native default only; this is NOT a real download oracle.
        if(!prevented&&link.href&&!browserBlocked)simulatedDefaultRequests.push(link.href);
        return prevented;
      };
      assert.strictEqual(link.hidden,true);
      assert.strictEqual(clickLink(),true,'closed dialog admitted recovery link');
      assert.strictEqual(urlAttempts,0);
      assert.strictEqual(simulatedDefaultRequests.length,0);
      if(mode==='browser-native'){
        robotWindow.transportClosed=true;
        listeners['webeeblocks-runtime-v2']({detail:{state:'ERREUR'}});
        assert.strictEqual(recover.hidden,true);
        assert.strictEqual(element('projectSaveAs').disabled,false);
        recover.handlers.click();
        assert.strictEqual(dialog.open,false);
        assert.strictEqual(encodes-initialEncodes+managerEncodes,0);
        continue;
      }
      if(mode==='broker-loss'){
        assert.strictEqual(recover.hidden,true);
        assert.strictEqual(managerCreates,1);
        robotWindow.transportClosed=true;
        for(const fn of closeListeners)fn();
      } else assert.strictEqual(managerCreates,0);
      assert.strictEqual(recover.hidden,false);
      assert.strictEqual(element('projectSaveAs').disabled,true);
      // The existing interpreter/outcome and project transaction fences apply.
      context.runtimeOutcomePending=true;
      listeners['webeeblocks-runtime-v2']({detail:{state:'ERREUR'}});
      assert.strictEqual(recover.disabled,true);
      recover.handlers.click();
      assert.strictEqual(dialog.open,false);
      context.runtimeOutcomePending=false;
      context.runtimeProjectPending=true;
      listeners['webeeblocks-runtime-v2-outcome-settled']();
      assert.strictEqual(recover.disabled,true);
      recover.handlers.click();
      assert.strictEqual(dialog.open,false);
      context.runtimeProjectPending=false;
      listeners['webeeblocks-runtime-v2-outcome-settled']();
      assert.strictEqual(recover.disabled,false);
      recover.handlers.click();
      assert.strictEqual(dialog.open,true);
      assert.strictEqual(text.value,mode==='broker-loss'?foreignText:currentText);
      assert.strictEqual(text.selected,true);
      assert.strictEqual(encodes-initialEncodes,mode==='broker-loss'?0:1);
      assert.strictEqual(managerEncodes,mode==='broker-loss'?1:0);
      const exactText=text.value;
      const docBefore=JSON.stringify(Blockly.serialization.workspaces.save(live));
      const countsBefore=[encodes,managerEncodes,managerCreates];
      assert.strictEqual(simulatedDefaultRequests.length,0,'opening dialog requested a download');
      assert.strictEqual(revoked.length,0);
      if(downloadMode==='available'){
        assert.strictEqual(link.hidden,false);
        assert.strictEqual(urlAttempts,1);
        assert.strictEqual(blobs.length,1);
        assert.strictEqual(link.href,'blob:recovery-1');
        assert.deepStrictEqual(Buffer.from(await blobs[0].arrayBuffer()),Buffer.from(exactText,'utf8'));
        assert.strictEqual(clickLink(true),false,'native download default must remain user-controlled');
        assert.strictEqual(simulatedDefaultRequests.length,0,'model of browser blocking');
        assert.strictEqual(text.value,exactText);
        assert.strictEqual(dialog.open,true);
        assert.strictEqual(clickLink(),false,'explicit link incorrectly prevented');
        assert.deepStrictEqual(simulatedDefaultRequests,['blob:recovery-1']);
        assert.strictEqual(urlAttempts,1,'clicks must reuse the dialog URL');
        text.value='';
        assert.strictEqual(clickLink(),true,'empty recovery admitted');
        text.value=exactText;
      }else{
        assert.strictEqual(link.hidden,true);
        assert.strictEqual(link.href,undefined);
        assert.strictEqual(blobs.length,0);
        assert.strictEqual(urlAttempts,downloadMode==='refused'?1:0);
        assert.strictEqual(clickLink(),true);
      }
      assert.deepStrictEqual([encodes,managerEncodes,managerCreates],countsBefore);
      assert.strictEqual(JSON.stringify(Blockly.serialization.workspaces.save(live)),docBefore);
      assert.strictEqual(manager.hasCurrentTarget(),true);
      assert.strictEqual(context.runtimeProjectPending,false);
      assert.strictEqual(text.value,exactText);
      assert.strictEqual(dialog.open,true);
      assert.strictEqual(element('projectSaveAs').disabled,true);
      dialog.close();
      assert.strictEqual(text.value,'');
      assert.strictEqual(link.hidden,true);
      assert.strictEqual(link.href,undefined);
      assert.strictEqual(clickLink(),true);
      assert.strictEqual(revoked.length,0,'synchronous revoke may interrupt browser');
      assert.strictEqual(pendingRevocations.length,downloadMode==='available'?1:0);
      pendingRevocations.splice(0).forEach(fn=>fn());
      assert.deepStrictEqual(revoked,downloadMode==='available'?['blob:recovery-1']:[]);
      // Native close notification is asynchronous: a second opening can precede
      // delivery of the first close. Keep the new text/URL and retire both old URLs.
      if(downloadMode==='available'){
        deferDialogClose=true;
        recover.handlers.click();
        const previousHref=link.href;
        dialog.close();
        assert.strictEqual(queuedDialogCloses.length,1);
        assert.strictEqual(clickLink(),true,'closed dialog accepted retained link');
        recover.handlers.click();
        assert.strictEqual(dialog.open,true);
        const nextHref=link.href;
        assert.notStrictEqual(nextHref,previousHref);
        assert.strictEqual(pendingRevocations.length,1,'previous opening URL not retired');
        queuedDialogCloses.shift()();
        assert.strictEqual(text.value,exactText,'stale close erased reopened recovery');
        assert.strictEqual(link.href,nextHref,'stale close invalidated new recovery URL');
        assert.strictEqual(link.hidden,false);
        assert.strictEqual(clickLink(),false);
        dialog.close();
        queuedDialogCloses.shift()();
        assert.strictEqual(text.value,'');
        assert.strictEqual(link.hidden,true);
        assert.strictEqual(link.href,undefined);
        assert.strictEqual(pendingRevocations.length,2);
        pendingRevocations.splice(0).forEach(fn=>fn());
        assert.deepStrictEqual(revoked,['blob:recovery-1',previousHref,nextHref]);
        assert.strictEqual(JSON.stringify(Blockly.serialization.workspaces.save(live)),docBefore);
        assert.strictEqual(manager.hasCurrentTarget(),true);
        deferDialogClose=false;
      }
      if(mode==='broker-loss'){
        managerFailure=true;
        recover.handlers.click();
        assert.strictEqual(dialog.open,false);
        assert.strictEqual(text.value,'');
        assert.strictEqual(encodes-initialEncodes,0,'portable recovery must not silently retag');
        assert.strictEqual(manager.hasCurrentTarget(),true);
      }
    } finally {live.dispose();}
  }
}

async function proveSaveAsUiDiagnostics() {
  for(const scenario of ['quota','target','unknown','abort-uncertain','abort-empty','picker-cancel']){
    const listeners={},elements={},diagnostics=[];
    const live=buildWorkspace(.2),ref={value:activityProfile('reactive-obstacle-v2')};
    const cancelled=Object.freeze(Object.assign(Error('cancelled'),{name:'AbortError'}));
    let write=0,close=0,abort=0;
    const handle={name:'eleve.wbb',async createWritable(){return {
      async write(){write++;
        if(scenario==='quota')throw Object.assign(Error('quota'),{name:'QuotaExceededError'});
        if(scenario==='target')throw Object.assign(Error('target'),{name:'ProjectFileBrokerError',code:'TARGET_UNAVAILABLE'});
        if(scenario==='abort-uncertain'||scenario==='abort-empty')throw cancelled;
        throw Error('unknown host failure');
      },
      async close(){close++;},
      async abort(){abort++;if(scenario==='abort-uncertain')throw Error('abort failed');
        if(scenario==='abort-empty')throw null;}
    };}};
    const transport=testBrowserTransport({
      async showOpenFilePicker(){return [handle];},
      async showSaveFilePicker(){if(scenario==='picker-cancel')throw cancelled;return handle;}
    });
    const manager=managerFor(live,ref,transport);
    const document={body:{dataset:{}},getElementById:id=>id==='activityVariant'?null:
      (elements[id]||(elements[id]={dataset:{},handlers:{},addEventListener(name,fn){this.handlers[name]=fn;}}))};
    const context={
      window:{addEventListener:(name,fn)=>{listeners[name]=fn;},dispatchEvent(event){diagnostics.push(event);}},
      document,workspace:live,runtimeProfile:ref.value,runtimeTerminal:false,runtimeSafetyUnknown:false,
      runtimeProjectPending:false,updateRuntimeActions(){},setRuntimeStatus(){},
      robotWindow:{send(){},receive(){}},runtimeBackend:{ready:true,async waitUntilReady(){}},
      Blockly,WebeeBlocksActivityProfiles:Profiles,WebeeBlocksActivities:Activities,
      WebeeBlocksSemanticAst:SemanticAst,WebeeBlocksActivityContract:ActivityContract,
      WebeeBlocksProjectFiles:{...ProjectFiles,createBrowserTransport:()=>transport,createManager:()=>manager},
      CustomEvent:function(type,options){this.type=type;this.detail=options.detail;},
      console:{error(){},warn(){}},Date
    };
    try {
      vm.runInNewContext(fs.readFileSync(path.join(ROOT,'plugins/robot_windows/blockly_v2/project_ui.js'),'utf8'),context);
      const flush=async()=>{for(let i=0;i<40;i++)await Promise.resolve();};
      listeners.load();await flush();
      const before=elements.projectFileState.textContent;
      elements.projectSaveAs.handlers.click();
      assert(context.runtimeProjectPending,'Save As was not admitted');
      const deadline=performance.now()+6000;
      while(context.runtimeProjectPending && performance.now()<deadline)
        await new Promise(resolve=>setTimeout(resolve,1));
      assert.strictEqual(context.runtimeProjectPending,false,'file transaction fence not released');
      assert.strictEqual(manager.hasCurrentTarget(),false,'failed Save As installed a target');
      assert.strictEqual(close,0,'failed Save As committed');
      if(scenario==='picker-cancel'){
        assert.strictEqual(write,0);assert.strictEqual(abort,0);
        assert.strictEqual(elements.projectFileState.textContent,before);
        assert.strictEqual(elements.projectFileState.dataset.error,'false');
        assert(!diagnostics.some(e=>e.type==='webeeblocks-project-file-diagnostic'));
      } else {
        assert.strictEqual(write,1);assert.strictEqual(abort,1);
        assert.strictEqual(elements.projectFileState.dataset.error,'true');
        const expected={quota:/stockage est insuffisant/,target:/Enregistrer sous/,
          unknown:/accès au dossier et l’espace disponible/,
          'abort-uncertain':/avant de poursuivre/,'abort-empty':/avant de poursuivre/}[scenario];
        assert.match(elements.projectFileState.textContent,expected);
        assert(diagnostics.some(e=>e.type==='webeeblocks-project-file-diagnostic'&&e.detail.operation==='save-as'));
      }
    } finally {live.dispose();}
  }
}

async function expectRejectedWithoutMutation(manager, transport, text, workspace, profileRef, label) {
  const beforeAst = ast(workspace, profileRef.value);
  const beforeState = Blockly.serialization.workspaces.save(workspace);
  transport.state.openText = text;
  let rejected = false;
  try { await manager.open(); } catch (error) { rejected = true; }
  assert(rejected, label + ' must reject');
  assert.deepStrictEqual(ast(workspace, profileRef.value), beforeAst, label + ' changed AST');
  assert.deepStrictEqual(Blockly.serialization.workspaces.save(workspace), beforeState, label + ' changed workspace');
}

function testBrowserTransport(api) {
  const view = Object.assign(new EventTarget(), {
    crypto, performance, BroadcastChannel, setTimeout, clearTimeout,
    navigator: {userActivation: {isActive: true}}
  }, api);
  const doc = Object.assign(new EventTarget(), {visibilityState:'visible', hasFocus:()=>true});
  return ProjectFiles.createBrowserTransport(view,doc);
}

function validatePickerOptions(options) {
  assert(options && Array.isArray(options.types) && options.types.length > 0, 'picker types missing');
  for (const type of options.types) {
    for (const [mime, extensions] of Object.entries(type.accept || {})) {
      assert(/^[^/]+\/[^/]+$/.test(mime), 'invalid picker MIME type');
      for (const extension of extensions) {
        // Chrome rejects overlong native suffixes before any WebeeBlocks
        // interpretation. Keep this check first so the historical
        // `.webeeblocks.json` regression is causally represented, then still
        // validate the syntax of all suffixes that fit the native limit.
        assert(Array.from(extension).length <= 16, 'picker extension exceeds native limit');
        assert(/^\.[A-Za-z0-9]+$/.test(extension), 'invalid picker extension ' + extension);
      }
    }
  }
}

function fakeNativeBrowser() {
  const state = {options:[], writes:0, bytes:'', nextOpenName:'eleve.wbb'};
  const handle = {
    name:'eleve.wbb',
    async createWritable() {
      return {
        async write(text) { state.bytes = String(text); state.writes += 1; },
        async close() {},
        async abort() { throw new Error('successful write was unexpectedly aborted'); }
      };
    },
    async getFile() { return {name:state.nextOpenName, text:async () => state.bytes}; }
  };
  const browserWindow = {
    async showSaveFilePicker(options) {
      validatePickerOptions(options);
      state.options.push({kind:'save', options});
      return handle;
    },
    async showOpenFilePicker(options) {
      validatePickerOptions(options);
      state.options.push({kind:'open', options});
      return [handle];
    }
  };
  return {state, handle, browserWindow};
}

async function exercisePickerInterruption() {
  for (const method of ['open','saveAs']) {
    for (const interruption of ['keydown','blur','expiry','messageerror',null]) {
      let receiver, deliver, expire, calls=0, closed=0;
      const refusal=new Error('native refusal');
      const picker=()=>{calls++;throw refusal;};
      const view=Object.assign(new EventTarget(), {
        crypto, performance, navigator:{userActivation:{isActive:true}},
        showOpenFilePicker:picker, showSaveFilePicker:picker,
        setTimeout(fn){expire=fn;}, clearTimeout(){},
        BroadcastChannel:class {
          constructor(){receiver=receiver||this;}
          postMessage(data){deliver=()=>receiver.onmessage({data});}
          close(){closed++;}
        }
      });
      const transport=ProjectFiles.createBrowserTransport(view,
        Object.assign(new EventTarget(),{visibilityState:'visible',hasFocus:()=>true}));
      const pending=transport[method]('test','bytes');
      receiver.onmessage({data:'wrong nonce'});
      assert.strictEqual(calls,0);
      if(interruption==='expiry') expire();
      else if(interruption==='messageerror') receiver.onmessageerror(new Event(interruption));
      else if(interruption) view.dispatchEvent(new Event(interruption));
      deliver();deliver();expire();
      await assert.rejects(pending,error=>interruption ?
        error.message.endsWith('interrupted: '+interruption) : error===refusal);
      assert.strictEqual(calls,interruption?0:1);
      assert.strictEqual(closed,2);
    }
  }
}

async function exerciseBrowserBoundary() {
  await exercisePickerInterruption();
  assert.throws(() => validatePickerOptions({
    types:[{accept:{'application/json':['.webeeblocks.json']}}]
  }), /native limit/, 'historical compound suffix must be rejected');

  const fake = fakeNativeBrowser();
  const transport = testBrowserTransport(fake.browserWindow);
  assert.strictEqual(transport.nativeFileSystemAccess, true);
  const saved = await transport.saveAs('eleve.webeeblocks.json', '{"ok":1}');
  assert.strictEqual(saved.name, 'eleve.wbb');
  assert.strictEqual(fake.state.writes, 1);
  const saveOptions = fake.state.options[0].options;
  assert.strictEqual(saveOptions.suggestedName, 'eleve.wbb');
  assert.deepStrictEqual(saveOptions.types[0].accept, {'application/json':['.wbb']});

  for (const name of ['projet.wbb','ancien.webeeblocks.json','legacy.json']) {
    fake.state.nextOpenName = name;
    const opened = await transport.open();
    assert.strictEqual(opened.name, name, 'opened OS filename must be preserved exactly');
  }
  const openOptions = fake.state.options.find(entry => entry.kind === 'open').options;
  assert.deepStrictEqual(openOptions.types[0].accept, {'application/json':['.wbb','.json']});
  await transport.save(fake.handle, 'eleve.wbb', '{"ok":2}');
  assert.strictEqual(fake.state.writes, 2, 'Save must write the selected handle');

  const unavailable = ProjectFiles.createBrowserTransport({}, {});
  assert.strictEqual(unavailable.nativeFileSystemAccess, false);
  await assert.rejects(unavailable.open(), /use Google Chrome/);
  await assert.rejects(unavailable.saveAs('x', '{}'), /use Google Chrome/);
  assert(!ProjectFiles.createBrowserTransport.toString().includes('Blob'), 'Blob fallback must not exist');
  assert(!ProjectFiles.createBrowserTransport.toString().includes("createElement('input')"), 'input upload fallback must not exist');
}

async function exerciseBrowserSessionTarget() {
  // Model only the browser's history/permission boundary. Handles with the
  // same basename intentionally refer to different external files.
  class FileHandle {
    constructor() { this.name='same.wbb'; this.bytes=''; this.writes=0; this.allowed=true; }
    async createWritable() {
      if (!this.allowed) throw Object.assign(new Error('permission withdrawn'),{name:'NotAllowedError'});
      const handle=this;
      let staged;
      return {async write(text){staged=text;},async close(){handle.bytes=staged;handle.writes++;},async abort(){}};
    }
  }
  const first=new FileHandle(), second=new FileHandle();
  let selected=first, replacements=0, pickers=0, failClone=false;
  const history={state:{unrelated:'kept'},replaceState(state){
    if(failClone)throw new Error('structured clone refused');
    this.state=state;replacements++;
  }};
  const browser={history,crypto,FileSystemFileHandle:FileHandle,
    async showOpenFilePicker(){throw new Error('unexpected Open');},
    async showSaveFilePicker(){pickers++;return selected;}};
  const transport=()=>testBrowserTransport(browser);
  const key='classroom-test-target';
  const profile=activityProfile('reactive-obstacle-v2');
  const live=buildWorkspace(.3), revived=new Blockly.Workspace();
  const manager=managerFor(live,{value:profile},transport());
  const restore=(draft,binding=key)=>{
    const restored=managerFor(revived,{value:profile},transport());
    restored.restoreSessionDraft(draft,profile,false,binding);
    return restored;
  };
  try {
    await manager.saveAs('same.wbb');
    const saved=first.bytes, draft=manager.sessionDraft(key);
    assert(draft.browserTarget && !JSON.stringify(draft).includes('handle'));
    assert.equal(history.state.unrelated,'kept');
    assert.equal(replacements,1);
    for(let i=0;i<200;i++)assert.equal(manager.sessionDraft(key).browserTarget,draft.browserTarget);
    assert.equal(replacements,1,'workspace events must not rewrite history');
    const edit=live.getAllBlocks(false).find(b=>b.type==='webeeblocks_v2_move');
    setMotionNumber(edit,'DISTANCE',.4);
    const dirty=JSON.parse(JSON.stringify(manager.sessionDraft(key)));
    const restored=restore(dirty);
    assert(restored.hasCurrentTarget());
    assert.equal(restored.encodeCurrent(),manager.encodeCurrent());
    assert.equal(first.bytes,saved,'reload is not a Save');
    assert.equal(restored.sessionDraft(key).browserTarget,draft.browserTarget);
    assert.equal(replacements,1,'restored target is already bound');
    await restored.save();
    assert.equal(first.bytes,manager.encodeCurrent());
    assert.equal(first.writes,2);assert.equal(pickers,1);
    first.allowed=false;
    await assert.rejects(restored.save(),e=>e.name==='NotAllowedError');
    assert.equal(first.writes,2,'recovering a handle cannot grant write permission');
    assert.equal(restore(dirty,'foreign-session').hasCurrentTarget(),false);
    selected=second;
    await manager.saveAs('same.wbb');
    const newer=manager.sessionDraft(key);
    assert.notEqual(newer.browserTarget,draft.browserTarget);
    assert.equal(restore(dirty).hasCurrentTarget(),false,'stale draft must not adopt a homonymous file');
    assert.equal(restore(newer).hasCurrentTarget(),true);
    assert.equal(restore({...newer,browserTarget:null}).hasCurrentTarget(),false);
    assert.equal(restore({...newer,name:'different.wbb'}).hasCurrentTarget(),false);
    // A clone/storage failure still preserves exact document bytes, not a
    // falsely usable target pointing to the prior history entry.
    first.allowed=true;selected=first;await manager.saveAs('same.wbb');failClone=true;
    const fallback=manager.sessionDraft(key);
    assert.equal(fallback.browserTarget,null);
    const recovered=restore(fallback);
    assert.equal(recovered.hasCurrentTarget(),false);
    assert.equal(recovered.encodeCurrent(),manager.encodeCurrent());
    failClone=false;
    await manager.openTemplateText('new.wbb',ProjectFiles.createStarterText(profile.id));
    assert.equal(manager.sessionDraft(key).browserTarget,null);
    assert.equal(history.state[key],undefined,'Nouveau retires previous capability');
  } finally {live.dispose();revived.dispose();}
}

async function exerciseBrowserWriteAtomicity() {
  // Native File System Access uses a temporary file until close(). A write
  // failure must never close/commit partial bytes over a student's old .wbb.
  for (const operation of ['saveAs', 'save']) {
    for (const failAt of ['write', 'close']) {
      for (const abortFails of [false, true]) {
        const oldBytes = 'previous valid student project';
        let disk = oldBytes;
        let staged = null;
        const events = [];
        const primary = new Error('simulated ' + failAt + ' failure');
        const secondary = new Error('simulated abort failure');
        const handle = {
          name: 'eleve.wbb',
          async createWritable() {
            staged = disk;
            return {
              async write(text) {
                events.push('write');
                staged = String(text).slice(0, 7);
                if (failAt === 'write') throw primary;
              },
              async close() {
                events.push('close');
                if (failAt === 'close') throw primary;
                disk = staged; // Closing after a failed write would corrupt it.
              },
              async abort() {
                events.push('abort');
                if (abortFails) throw secondary;
                staged = null;
              }
            };
          }
        };
        const transport = testBrowserTransport({
          async showSaveFilePicker() { return handle; },
          async showOpenFilePicker() { return [handle]; }
        });
        const saving = operation === 'saveAs'
          ? transport.saveAs('eleve.wbb', 'replacement project')
          : transport.save(handle, 'eleve.wbb', 'replacement project');
        await assert.rejects(saving, error => {
          assert.strictEqual(error, primary, 'abort masked the original write/close failure');
          if (abortFails) assert.strictEqual(error.abortError, secondary);
          return true;
        });
        assert.strictEqual(disk, oldBytes, 'failed write committed partial bytes');
        assert.deepStrictEqual(events, failAt === 'write'
          ? ['write', 'abort'] : ['write', 'close', 'abort'],
          'failed write must abort, never close afterward');
      }
    }
  }

  for (const operation of ['saveAs', 'save']) {
    // A frozen host exception must retain its identity if abort also rejects.
    const primary = Object.freeze(new Error('immutable file write failure'));
    let abortCalled = 0, closeCalled = 0;
    const handle = {
      name: 'eleve.wbb',
      async createWritable() {
        return {
          async write() { throw primary; },
          async close() { closeCalled++; },
          async abort() { abortCalled++; throw new Error('secondary abort failure'); }
        };
      }
    };
    const transport = testBrowserTransport({
      async showSaveFilePicker() { return handle; },
      async showOpenFilePicker() { return [handle]; }
    });
    await assert.rejects(operation === 'saveAs'
      ? transport.saveAs('eleve.wbb', '{}')
      : transport.save(handle, 'eleve.wbb', '{}'), error => error === primary && ProjectFiles.hasUncertainState(error) &&
      /avant de poursuivre/.test(ProjectFiles.classifyFailure('save-as',error)),
    'secondary abort failure must not mask an immutable write failure or its uncertainty');
    assert.strictEqual(abortCalled, 1);
    assert.strictEqual(closeCalled, 0, 'failed immutable write closed the target');
  }

  for (const missingMethod of ['write', 'close', 'abort']) {
    let unexpectedWrites = 0;
    const incompleteHandle = {
      name: 'eleve.wbb',
      async createWritable() {
        const stream = {
          async write() { unexpectedWrites++; },
          async close() { unexpectedWrites++; },
          async abort() { unexpectedWrites++; }
        };
        delete stream[missingMethod];
        return stream;
      }
    };
    const transport = testBrowserTransport({
      async showSaveFilePicker() { return incompleteHandle; },
      async showOpenFilePicker() { return [incompleteHandle]; }
    });
    await assert.rejects(transport.saveAs('eleve.wbb', '{}'),
      /transactional file stream unavailable/, 'incomplete stream must fail closed');
    assert.strictEqual(unexpectedWrites, 0,
      'stream missing ' + missingMethod + ' was allowed to write/close');
  }

  console.log('PASS browser atomic Save/Save As: failed write/close aborts, original error and bytes preserved, no non-transactional fallback');
}

async function exerciseWwiBusyDiscovery() {
  const sent = [];
  let transport;
  const robotWindow = {send(message) {
    sent.push(String(message));
    const id = sent.at(-1).match(/REQUEST (\d+)/)[1];
    if (!sent.at(-1).endsWith(' CAPABILITIES')) return;
    const payload = sent.length <= 2 ? 'ERR BUSY' :
      'CAPABILITIES {"protocol":1,"provider":"qt6-native-dialog","operationsReady":true,"sameFileSave":true,"canonicalExtension":".wbb"}';
    Promise.resolve().then(() => transport.handleMessage(
      `WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} ${payload}`));
  }};
  transport = new WwiProjectFileTransport(robotWindow, {timeoutMs:1000});
  const ready = transport.waitUntilReady();
  assert.strictEqual(transport.waitUntilReady(), ready, 'bootstrap must stay shared while BUSY');
  await ready;
  assert.strictEqual(sent.length, 3, 'retry discovery after each BUSY and stop at rest');
  assert(sent.every(message => message.endsWith(' CAPABILITIES')), 'discovery must not replay file effects');
  assert.strictEqual(transport.waitUntilReady(), ready, 'successful discovery remains cached');

  let failing;
  let failedRequests = 0;
  failing = new WwiProjectFileTransport({send(message) {
    failedRequests++;
    const id = String(message).match(/REQUEST (\d+)/)[1];
    Promise.resolve().then(() => failing.handleMessage(
      `WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} ERR UNAVAILABLE`));
  }}, {timeoutMs:1000});
  await assert.rejects(failing.waitUntilReady(), error => error && error.code === 'UNAVAILABLE');
  assert.strictEqual(failedRequests, 1, 'only BUSY permits a discovery retry');

  // A recovered terminal may keep a known reference while discovery is
  // fenced. Nouveau's best-effort release must not wait for a pupil RESET.
  let deferred, deferredRequests=[];
  deferred = new WwiProjectFileTransport({send(message) {
    deferredRequests.push(message);
    const id=String(message).match(/REQUEST (\d+)/)[1];
    Promise.resolve().then(()=>deferred.handleMessage(
      `WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} ERR BUSY`));
  }}, {timeoutMs:1000});
  await assert.rejects(deferred.release({kind:'wwi',reference:'retained'}),error=>error.code==='BUSY');
  await new Promise(resolve=>setTimeout(resolve,300));
  assert.deepStrictEqual(deferredRequests,['WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 1 CAPABILITIES'],
    'best-effort release must neither wait on repeated BUSY nor enter the provider');

  for (const request of [
    () => transport.open(),
    () => transport.saveAs('probe.wbb', '{}'),
    () => transport.save({kind:'wwi',reference:'existing'}, 'probe.wbb', '{}')
  ]) {
    const before = sent.length;
    const pending = request();
    await Promise.resolve();
    const id = sent.at(-1).match(/REQUEST (\d+)/)[1];
    transport.handleMessage(`WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} ERR BUSY`);
    await assert.rejects(pending, error => error && error.code === 'BUSY');
    await new Promise(resolve => setTimeout(resolve, 300));
    assert.strictEqual(sent.length, before + 1, 'refused file effects must never be replayed');
  }
}

async function exerciseWwiDiscoveryRecovery() {
  const capabilities = 'CAPABILITIES {"protocol":1,"provider":"qt6-native-dialog","operationsReady":true,"sameFileSave":true,"canonicalExtension":".wbb"}';
  const requests = [];
  let available = false;
  let transport;
  transport = new WwiProjectFileTransport({send(message) {
    requests.push(message);
    const match = String(message).match(/^WEBEEBLOCKS_FILE_BROKER_V1 REQUEST (\d+) CAPABILITIES$/);
    assert(match, 'discovery must never replay file operations');
    Promise.resolve().then(() => transport.handleMessage(
      `WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${match[1]} ${available ? capabilities : 'ERR UNAVAILABLE'}`));
  }}, {timeoutMs:1000});

  const first = transport.waitUntilReady();
  assert.strictEqual(transport.waitUntilReady(), first, 'concurrent discovery shares one attempt');
  await assert.rejects(first, error => error && error.code === 'UNAVAILABLE');
  assert.strictEqual(requests.length, 1, 'failure must not trigger automatic retry');

  // A later explicit Open/Save should be able to rediscover a recovered broker.
  available = true;
  const second = transport.waitUntilReady();
  assert.notStrictEqual(second, first, 'a failed discovery must not poison all future operations');
  await second;
  assert.strictEqual(requests.length, 2, 'explicit retry must issue a fresh discovery');
  assert.strictEqual(transport.waitUntilReady(), second, 'successful discovery remains cached');

  // A malformed/insufficient capability advertisement must not be cached as
  // a permanent failure either. The native response is rechecked on request.
  let advertisementCount = 0;
  let incomplete;
  incomplete = new WwiProjectFileTransport({send(message) {
    advertisementCount++;
    const match = String(message).match(/^WEBEEBLOCKS_FILE_BROKER_V1 REQUEST (\d+) CAPABILITIES$/);
    assert(match);
    const payload = advertisementCount === 1 ?
      'CAPABILITIES {"protocol":1,"operationsReady":false}' : capabilities;
    Promise.resolve().then(() => incomplete.handleMessage(
      `WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${match[1]} ${payload}`));
  }}, {timeoutMs:1000});
  await assert.rejects(incomplete.waitUntilReady(), error => error && error.code === 'CAPABILITY_UNAVAILABLE');
  await incomplete.waitUntilReady();
  assert.strictEqual(advertisementCount, 2, 'capability mismatch must be recoverable by explicit discovery');

  // A lost reply may arrive after the timeout: its old ID must not qualify
  // the next attempt or cause any file operation to be retried.
  let afterTimeout;
  const timedRequests = [];
  afterTimeout = new WwiProjectFileTransport({send(message) {
    timedRequests.push(message);
    const match = String(message).match(/^WEBEEBLOCKS_FILE_BROKER_V1 REQUEST (\d+) CAPABILITIES$/);
    assert(match);
    if (timedRequests.length === 2) Promise.resolve().then(() => {
      const oldId = Number(match[1]) - 1;
      afterTimeout.handleMessage(`WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${oldId} ERR UNAVAILABLE`);
      assert(afterTimeout.pending[match[1]], 'stale reply consumed the current discovery');
      afterTimeout.handleMessage(`WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${match[1]} ${capabilities}`);
    });
  }}, {timeoutMs:25});
  await assert.rejects(afterTimeout.waitUntilReady(), error => error && error.code === 'TIMEOUT');
  assert.strictEqual(timedRequests.length, 1, 'timeout must not trigger automatic retry');
  await afterTimeout.waitUntilReady();
  assert.strictEqual(timedRequests.length, 2, 'explicit retry after timeout must reach broker');
  assert(timedRequests.every(message => message.endsWith(' CAPABILITIES')));
}

async function exerciseWwiBoundary() {
  const sent = [];
  const robotWindow = {send(message) { sent.push(String(message)); }};
  const transport = new WwiProjectFileTransport(robotWindow, {timeoutMs:1000});
  assert.strictEqual(transport.nativeFileSystemAccess, true);
  assert.strictEqual(transport.mode, 'wwi-native');

  function requestId() {
    const match = sent.at(-1).match(/^WEBEEBLOCKS_FILE_BROKER_V1 REQUEST (\d+) /);
    assert(match, sent.at(-1));
    return match[1];
  }

  let pending = transport.waitUntilReady();
  let id = requestId();
  assert(transport.handleMessage(`WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} CAPABILITIES {"protocol":1,"provider":"qt6-native-dialog","operationsReady":true,"sameFileSave":true,"canonicalExtension":".wbb"}`));
  await pending;

  const openedText = '{"format":"webeeblocks-project"}\n';
  pending = transport.open();
  await Promise.resolve();
  id = requestId();
  transport.handleMessage(`WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} OPEN OK opaque_open_1 ${WwiProjectFileTransport.encodeText('élève.wbb')} ${WwiProjectFileTransport.encodeText(openedText)}`);
  const opened = await pending;
  assert.deepStrictEqual(opened.handle, {kind:'wwi',reference:'opaque_open_1'});
  assert.strictEqual(opened.name, 'élève.wbb');
  assert.strictEqual(opened.text, openedText);

  pending = transport.saveAs('élève.wbb', '{"ok":2}\n');
  await Promise.resolve();
  id = requestId();
  assert(sent.at(-1).includes(' SAVE_AS '));
  assert(!sent.at(-1).includes('{"ok":2}'), 'WWI request leaked raw project bytes');
  transport.handleMessage(`WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} SAVE_AS OK opaque_saveas_2 ${WwiProjectFileTransport.encodeText('élève.wbb')}`);
  const saved = await pending;
  assert.deepStrictEqual(saved.handle, {kind:'wwi',reference:'opaque_saveas_2'});

  pending = transport.save(saved.handle, saved.name, '{"ok":3}\n');
  await Promise.resolve();
  id = requestId();
  assert(sent.at(-1).includes(' SAVE opaque_saveas_2 '), 'Save did not reuse opaque same-file reference');
  transport.handleMessage(`WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} SAVE OK opaque_saveas_2 ${WwiProjectFileTransport.encodeText('élève.wbb')}`);
  const resaved = await pending;
  assert.deepStrictEqual(resaved.handle, saved.handle);

  pending = transport.open();
  await Promise.resolve();
  id = requestId();
  transport.handleMessage(`WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} OPEN CANCELLED`);
  await assert.rejects(pending, error => error && error.name === 'AbortError');

  await assert.rejects(transport.save({kind:'wwi',reference:'../path'}, 'x.wbb', '{}'), error => error && error.code === 'TARGET_UNAVAILABLE');
  assert.strictEqual(transport.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY'), false, 'broker consumed runtime traffic');
}

// #826: real Blockly 13, .wbb manager and AST roundtrip for the stable
// variable-course activity profile. Host route switching, native Webots and
// OS file dialogs are NOT exercised by this test.
async function provePortableOpenKeepsCurrentActivityAndFlightGate() {
  const source=activityProfile('progression-sequence-v1');
  const current=activityProfile('grand-prix-a6-native-experimental-v1');
  assert.notStrictEqual(source.world,current.world);
  const sourceWorkspace=buildWorkspace(.2,.63,true);
  // A simple shared block sequence remains valid in either environment.
  const encoded=ProjectFiles.encodeProject(source,sourceWorkspace,{Blockly,profiles:Profiles,
    activitiesDocument:Activities.DOCUMENT,blockCatalog:Activities.BLOCK_CATALOG,
    semanticAst:SemanticAst,activityContract:ActivityContract});
  sourceWorkspace.dispose();
  const targetWorkspace=buildWorkspace(.3,.63);
  const profile={value:current};
  const transport=memoryTransport();transport.state.openText=encoded;
  let prepared=0,switched=0;
  const manager=ProjectFiles.createManager({Blockly,profiles:Profiles,
    activitiesDocument:Activities.DOCUMENT,blockCatalog:Activities.BLOCK_CATALOG,
    semanticAst:SemanticAst,activityContract:ActivityContract,workspace:targetWorkspace,
    getProfile:()=>profile.value,setProfile:p=>{switched++;profile.value=p;},
    transport,prepareProfile:async()=>{prepared++;}});
  const result=await manager.openIntoCurrentActivity();
  assert.strictEqual(result.sourceActivity,source.id);
  assert.strictEqual(result.activity,current.id);
  assert.strictEqual(profile.value.id,current.id);
  assert.strictEqual(prepared,0,'portable import tried to switch native scene');
  assert.strictEqual(switched,0,'portable import switched active profile');
  assert.strictEqual(transport.state.writes.length,0,'Open secretly wrote source file');
  assert.strictEqual(ast(targetWorkspace,current).program.length,3);
  await manager.save();
  assert.strictEqual(ProjectFiles.parseProject(transport.state.currentText).activity.id,current.id);
  assert.strictEqual(transport.state.writes.length,1);
  const before=JSON.stringify(Blockly.serialization.workspaces.save(targetWorkspace));
  const badHandle={name:'   '};
  const replacement=buildWorkspace(.4,.63,true);
  const badText=ProjectFiles.encodeProject(source,replacement,{Blockly,profiles:Profiles,
    activitiesDocument:Activities.DOCUMENT,blockCatalog:Activities.BLOCK_CATALOG,
    semanticAst:SemanticAst,activityContract:ActivityContract});
  replacement.dispose();
  transport.open=async()=>({handle:badHandle,name:badHandle.name,text:badText});
  await assert.rejects(manager.openIntoCurrentActivity(), /selected file has no name/);
  assert.strictEqual(JSON.stringify(Blockly.serialization.workspaces.save(targetWorkspace)),before,
    'rejected Open changed live workspace while retaining previous target');
  assert.strictEqual(profile.value,current);
  assert.strictEqual(prepared,0);
  assert.strictEqual(switched,0);
  assert(transport.state.releases.includes(badHandle));
  await manager.save();
  assert.strictEqual(transport.state.writes.length,2);
  assert.strictEqual(JSON.stringify(ProjectFiles.parseProject(transport.state.currentText).workspace),before);
  targetWorkspace.dispose();
}

async function provePortableIncompleteDiagnosticBoundary() {
  const profile = activityProfile('progression-sequence-v1');
  const workspace = buildWorkspace(0.3,0.8,true);
  const transport = memoryTransport();
  let unsupportedSemantics = false;
  const formerDiagnostic = 'Crazyflie program must have exactly one top-level sequence';
  const semanticAst = {compileWorkspace(ws) {
    let program;
    try { program = SemanticAst.compileWorkspace(ws); }
    catch (error) {
      // Simulate editing compiler wording without changing the kind of error.
      error.message = 'La compilation ne trouve pas de programme relié.';
      throw error;
    }
    if (unsupportedSemantics) program.semantics = formerDiagnostic;
    return program;
  }};
  const manager = ProjectFiles.createManager({
    Blockly, profiles: Profiles, activitiesDocument: Activities.DOCUMENT,
    blockCatalog: Activities.BLOCK_CATALOG, semanticAst, activityContract: ActivityContract,
    workspace, getProfile: () => profile,
    setProfile() { assert.fail('portable Open switched activity'); }, transport
  });
  const nominal = manager.encodeCurrent();
  try {
    transport.state.openText = ProjectFiles.createStarterText(profile.id);
    assert.strictEqual((await manager.openIntoCurrentActivity()).ast, null);
    assert.strictEqual(workspace.getAllBlocks(false).length, 0);
    await manager.save();
    const unfinished = transport.state.currentText;
    assert.deepStrictEqual(ProjectFiles.parseProject(unfinished).workspace,
      JSON.parse(JSON.stringify(Blockly.serialization.workspaces.save(workspace))));
    transport.state.openText = unfinished;
    assert.strictEqual((await manager.openIntoCurrentActivity()).ast, null);
    transport.state.openText = nominal;
    unsupportedSemantics = true;
    await assert.rejects(manager.openIntoCurrentActivity(), /unsupported AST semantics/);
    assert.strictEqual(workspace.getAllBlocks(false).length, 0);
    assert.strictEqual(transport.state.writes.length, 1);
    assert.strictEqual(transport.state.currentText, unfinished);
    assert(manager.hasCurrentTarget());
  } finally { workspace.dispose(); }
}

// Compatible vocabulary does not imply compatible numeric motion bounds.
async function provePortableSaveKeepsValidNumericSource() {
  const source=activityProfile('grand-prix-a6-native-experimental-v1');
  const current=activityProfile('progression-sequence-v1');
  const original=buildWorkspace(.3,.90,true);
  const options={Blockly,profiles:Profiles,activitiesDocument:Activities.DOCUMENT,
    blockCatalog:Activities.BLOCK_CATALOG,semanticAst:SemanticAst,activityContract:ActivityContract};
  const sourceAst=ast(original,source);
  assert.throws(()=>ActivityContract.preflightAst(current,sourceAst), /takeoff.height_m outside profile bounds/);
  const encoded=ProjectFiles.encodeProject(source,original,options);
  original.dispose();
  const w=buildWorkspace(.3,.63,true), transport=memoryTransport();
  transport.state.openText=encoded;
  const manager=ProjectFiles.createManager({...options,workspace:w,transport,
    getProfile:()=>current,
    setProfile(){assert.fail('portable operation changed the active profile');},
    prepareProfile(){assert.fail('portable operation selected a native scene');}});
  try {
    await manager.openIntoCurrentActivity();
    assert.deepStrictEqual(SemanticAst.compileWorkspace(w),sourceAst);
    assert.strictEqual(manager.hasPortableImport(),true);
    ActivityContract.applyFieldBounds(current,w,true);
    assert.deepStrictEqual(SemanticAst.compileWorkspace(w),sourceAst,'editor clamp changed portable program');
    let effects=0;
    await assert.rejects(ActivityContract.execute(current,w,SemanticAst,
      {run:async()=>{effects++;}},
      {capabilities:{simulationScenes:true},prepareActivity:async()=>{effects++;}},
      {preserveWorkspace:true}), error =>
        /numeric field outside profile bounds/.test(String(error)) &&
        error.code === 'PROGRAM_INVALID' &&
        /décoller.*0\.9.*Choisissez une valeur de .* à /.test(error.studentDetail));
    assert.strictEqual(effects,0,'invalid import reached native execution');
    assert.deepStrictEqual(SemanticAst.compileWorkspace(w),sourceAst,'launch clamp changed portable program');
    const recovery=manager.encodeCurrent();
    assert.strictEqual(ProjectFiles.parseProject(recovery).activity.id,source.id);
    await manager.save();
    assert.strictEqual(transport.state.currentText,recovery,'recovery must expose the same canonical bytes as Save');
    assert.strictEqual(ProjectFiles.parseProject(transport.state.currentText).activity.id,source.id,
      'Save must not relabel a source-valid height outside current bounds');
    const saved=transport.state.currentText;
    transport.state.openText=saved;
    await manager.openIntoCurrentActivity();
    assert.deepStrictEqual(SemanticAst.compileWorkspace(w),sourceAst);
    await manager.save();
    assert.strictEqual(transport.state.currentText,saved,'portable numeric Save/Open changed the program');
    const height=w.getBlocksByType('webeeblocks_v2_takeoff',false)[0].getInputTargetBlock('HEIGHT');
    height.setFieldValue('1.1','NUM');
    assert.throws(()=>ActivityContract.preflightAst(source,SemanticAst.compileWorkspace(w)), /takeoff.height_m outside profile bounds/);
    await assert.rejects(manager.save(), /takeoff.height_m outside profile bounds/);
    assert.strictEqual(transport.state.currentText,saved,'invalid under both profiles overwrote file');
    assert.strictEqual(transport.state.writes.length,2);
  } finally {w.dispose();}
}

// A historical source uses a finer speed grid than generic Blockly and the
// receiving activity. Restore its value, never round or retag it.
async function provePortableHistoricalSpeedPrecision() {
  const source=activityProfile('grand-prix-a6-native-experimental-v1');
  const current=activityProfile('reactive-obstacle-v2');
  const options={Blockly,profiles:Profiles,activitiesDocument:Activities.DOCUMENT,
    blockCatalog:Activities.BLOCK_CATALOG,semanticAst:SemanticAst,activityContract:ActivityContract};
  const original=buildWorkspace(.3,.9), live=new Blockly.Workspace();
  try {
    const takeoff=original.getBlocksByType('webeeblocks_v2_takeoff',false)[0];
    const move=original.getBlocksByType('webeeblocks_v2_move',false)[0];
    const speed=original.newBlock('webeeblocks_v2_speed');
    takeoff.nextConnection.disconnect();
    takeoff.nextConnection.connect(speed.previousConnection);
    speed.nextConnection.connect(move.previousConnection);
    ActivityContract.applyFieldBounds(source,original);
    speed.setFieldValue('0.23','SPEED');
    const expected=SemanticAst.compileWorkspace(original);
    assert.equal(expected.program[1].speed_m_s,.23);
    const transport=memoryTransport();
    transport.state.openText=ProjectFiles.encodeProject(source,original,options);
    const manager=ProjectFiles.createManager({...options,workspace:live,transport,
      getProfile:()=>current,
      setProfile(){assert.fail('portable Open changed profile');},
      prepareProfile(){assert.fail('portable Open prepared scene');}});
    await manager.openIntoCurrentActivity();
    assert.deepStrictEqual(SemanticAst.compileWorkspace(live),expected);
    await manager.save();
    assert.equal(ProjectFiles.parseProject(transport.state.currentText).activity.id,source.id);
    const saved=transport.state.currentText;
    transport.state.openText=saved;
    await manager.openIntoCurrentActivity();
    await manager.save();
    assert.equal(transport.state.currentText,saved);
    assert.deepStrictEqual(SemanticAst.compileWorkspace(live),expected);
  } finally { original.dispose(); live.dispose(); }
}

async function proveForeignFutureBlockImportsButCannotLaunch() {
  const source=activityProfile('progression-orientation-3d-v1');
  const current=activityProfile('progression-sequence-v1');
  const original=buildWorkspace(.3,.63);
  const takeoff=original.getAllBlocks(false).find(b=>b.type==='webeeblocks_v2_takeoff');
  const move=original.getAllBlocks(false).find(b=>b.type==='webeeblocks_v2_move');
  const land=original.getAllBlocks(false).find(b=>b.type==='webeeblocks_v2_land');
  const repeat=original.newBlock('controls_repeat_ext');
  const n=original.newBlock('math_number');n.setFieldValue('2','NUM');
  repeat.getInput('TIMES').connection.connect(n.outputConnection);
  takeoff.nextConnection.disconnect();
  move.nextConnection.disconnect();
  takeoff.nextConnection.connect(repeat.previousConnection);
  repeat.getInput('DO').connection.connect(move.previousConnection);
  repeat.nextConnection.connect(land.previousConnection);
  const encoded=ProjectFiles.encodeProject(source,original,{Blockly,profiles:Profiles,
    activitiesDocument:Activities.DOCUMENT,blockCatalog:Activities.BLOCK_CATALOG,
    semanticAst:SemanticAst,activityContract:ActivityContract});
  original.dispose();
  const workspace=buildWorkspace(.2,.63,true),profile={value:current},transport=memoryTransport();
  transport.state.openText=encoded;
  let prepared=0,switched=0,failLive=false;
  const contract=Object.assign({},ActivityContract,{
    preflightWorkspace(p,w){
      if (w===workspace&&failLive) {
        failLive=false;
        throw new Error('injected portable live load failure');
      }
      return ActivityContract.preflightWorkspace(p,w);
    }
  });
  const manager=ProjectFiles.createManager({Blockly,profiles:Profiles,
    activitiesDocument:Activities.DOCUMENT,blockCatalog:Activities.BLOCK_CATALOG,
    semanticAst:SemanticAst,activityContract:contract,workspace,
    getProfile:()=>profile.value,setProfile:p=>{switched++;profile.value=p;},transport,
    prepareProfile:async()=>{prepared++;}});
  await manager.openIntoCurrentActivity();
  assert.strictEqual(profile.value.id,current.id);
  assert.strictEqual(prepared,0,'foreign blocks selected a native scene');
  assert(workspace.getAllBlocks(false).some(b=>b.type==='controls_repeat_ext'));
  let nativeCommands=0;
  await assert.rejects(ActivityContract.execute(current,workspace,SemanticAst,
    {run:async()=>{nativeCommands++;}},
    {capabilities:{actions:['takeoff','move','land'],moveDirections:['forward','left'],
      rangeDirections:[],verticalDirections:[]}},{}),
    /forbidden by profile/);
  assert.strictEqual(nativeCommands,0,'foreign future block launched an action');
  await manager.saveAs('future-blocks.wbb');
  assert.strictEqual(ProjectFiles.parseProject(transport.state.currentText).activity.id,
    source.id,'incompatible imported blocks must keep source profile on Save');
  const before=JSON.stringify(Blockly.serialization.workspaces.save(workspace));
  const previousName=manager.currentName();
  const previousText=transport.state.currentText;
  failLive=true;
  await assert.rejects(manager.openIntoCurrentActivity(), /injected portable live load failure/);
  assert.strictEqual(switched,0,'portable rollback reapplied the active profile');
  assert.strictEqual(prepared,0,'portable rollback selected a native scene');
  assert.strictEqual(profile.value,current);
  assert.strictEqual(manager.currentName(),previousName);
  assert.strictEqual(JSON.stringify(Blockly.serialization.workspaces.save(workspace)),before,
    'portable rollback lost foreign workspace state');
  await manager.save();
  assert.strictEqual(transport.state.currentText,previousText,
    'portable rollback lost the source activity Save fallback');
  workspace.dispose();
}

async function proveVariableProfileRealBlocklyRoundTrip() {
  const source = fs.readFileSync(path.join(ROOT,
    'plugins/robot_windows/grand_prix_route_v2/setup.js'), 'utf8');
  const context = {
    WebeeBlocksActivities: {BLOCK_CATALOG:Activities.BLOCK_CATALOG, DOCUMENT:Activities.DOCUMENT},
    WebeeBlocksRuntimeOutcome: {classify:() => null},
    Blockly: {inject:(_element, options) => options},
    WebeeBlocksWwiBackend: function() {}
  };
  context.window = context;
  vm.runInNewContext(source, context);
  const document = context.WebeeBlocksActivities.DOCUMENT;
  const profile = Profiles.resolveById(document, context.WebeeBlocksInitialActivityId,
    Activities.BLOCK_CATALOG);
  assert.strictEqual(profile.id, 'progression-grand-prix-route-v2');
  assert.strictEqual(profile.world, 'worlds/grand_prix_route_v2.wbt');

  const transport = memoryTransport();
  const profileRef = {value:profile};
  const create = workspace => ProjectFiles.createManager({
    Blockly, profiles:Profiles, activitiesDocument:document,
    blockCatalog:Activities.BLOCK_CATALOG,
    semanticAst:SemanticAst, activityContract:ActivityContract,
    workspace, getProfile:()=>profileRef.value,
    setProfile:p=>{profileRef.value=p;}, transport
  });
  const original = buildWorkspace(0.3);
  const initialAst = ast(original, profile);
  const manager = create(original);
  assert.strictEqual(manager.hasCurrentTarget(), false);
  await manager.saveAs('grand-prix-variable');
  await manager.save();
  const bytes = transport.state.currentText;
  const project = ProjectFiles.parseProject(bytes);
  assert.deepStrictEqual(Object.keys(project.activity).sort(), ['id', 'semantics']);
  assert.strictEqual(project.activity.id, profile.id);

  // Recreate the editor with the same logical profile and stored file.
  // Host-course selection is a distinct, not-yet-tested integration boundary.
  const reopenedWorkspace = new Blockly.Workspace();
  const reopened = create(reopenedWorkspace);
  transport.state.openText = bytes;
  await reopened.open();
  assert.strictEqual(reopened.hasCurrentTarget(), true);
  assert.deepStrictEqual(ast(reopenedWorkspace, profileRef.value), initialAst);
  await reopened.save();
  assert.strictEqual(transport.state.currentText, bytes,
    'Save after real Blockly Open changed the same .wbb without an edit');

  // A historical U project is a different profile: reject it atomically,
  // preserving the editable workspace and current Save target.
  const before = Blockly.serialization.workspaces.save(reopenedWorkspace);
  transport.state.openText = ProjectFiles.createStarterText('progression-grand-prix-u-v1');
  await assert.rejects(()=>reopened.open(), /exactly once/);
  assert.deepStrictEqual(Blockly.serialization.workspaces.save(reopenedWorkspace), before);
  assert.strictEqual(reopened.hasCurrentTarget(), true);
  assert.strictEqual(transport.state.currentText, bytes);
  original.dispose();
  reopenedWorkspace.dispose();
}

// A reload can observe the new admitted world before the UI commits the
// context transition. Its last coherent draft must still describe the
// document under the contract of the edit, not that of the new world.
async function proveInterruptedClassroomEditRecovery() {
  const context = {
    WebeeBlocksActivities: {BLOCK_CATALOG:Activities.BLOCK_CATALOG,DOCUMENT:Activities.DOCUMENT},
    WebeeBlocksGrandPrixProgression: require(path.join(ROOT,
      'plugins/robot_windows/blockly/webeeblocks/grand_prix_progression.js')),
    WebeeBlocksRuntimeOutcome: {classify:()=>null},
    Blockly: {inject:(_element,options)=>options},
    WebeeBlocksWwiBackend: function() {}
  };
  context.window=context;
  vm.runInNewContext(fs.readFileSync(path.join(ROOT,
    'plugins/robot_windows/grand_prix_route_v2/setup.js'),'utf8'),context);
  const catalogue=context.WebeeBlocksActivities.PROJECT_DOCUMENT;
  const resolve=n=>Profiles.resolveById(catalogue,'progression-grand-prix-a'+n+'-v1',
    Activities.BLOCK_CATALOG);
  for(const editedActivity of [4,7]) {
    const live=buildWorkspace(.4,.6), recovered=new Blockly.Workspace();
    const transport=memoryTransport();
    // Model the unchanged browser capability, no dependence on basename.
    transport.rememberSessionTarget=(_key,handle)=>handle ? 'binding' : null;
    transport.restoreSessionTarget=(_key,binding)=>binding==='binding' ? transport.state.writes[0].handle : null;
    const create=(workspace,profile)=>{
      const ref={value:profile};
      return ProjectFiles.createManager({
        Blockly,profiles:Profiles,activitiesDocument:catalogue,portableActivitiesDocument:catalogue,
        blockCatalog:Activities.BLOCK_CATALOG,semanticAst:SemanticAst,activityContract:ActivityContract,
        workspace,getProfile:()=>ref.value,setProfile:(p,preserve)=>{
          ref.value=p;ActivityContract.applyFieldBounds(p,workspace,preserve);
        },transport,preserveDocumentProfile:true,confirmDiscard:()=>true
      });
    };
    try {
      const manager=create(live,resolve(1));
      await manager.saveAs('eleve.wbb');
      const baseline=manager.encodeCurrent();
      await manager.changeClassroomActivity(resolve(editedActivity),async()=>transport);
      assert.equal(manager.encodeCurrent(),baseline);
      live.getBlocksByType('webeeblocks_v2_move',false)[0].setFieldValue('left','DIRECTION');
      const bytes=manager.encodeCurrent(), program=SemanticAst.compileWorkspace(live);
      assert.equal(ProjectFiles.parseProject(bytes).activity.id,resolve(editedActivity).id);
      assert(manager.isDirty());
      const draft=JSON.parse(JSON.stringify(manager.sessionDraft('tab')));
      // The native LOAD may already have succeeded; the original page has
      // not committed its post-LOAD manager state. Recreate only the document.
      const restored=create(recovered,resolve(2));
      restored.restoreSessionDraft(draft,resolve(2),false,'tab');
      assert.deepStrictEqual(SemanticAst.compileWorkspace(recovered),program);
      assert.equal(restored.encodeCurrent(),bytes,'reload changed the encodable document');
      assert(restored.isDirty());
      assert.equal(restored.currentName(),'eleve.wbb');
      assert(restored.hasCurrentTarget());
      assert.equal(transport.state.writes.length,1,'reload must not write the file');
      await restored.save();
      assert.equal(transport.state.currentText,bytes);
      assert(!restored.isDirty());
    } finally { live.dispose(); recovered.dispose(); }
  }
}

// The public Activity 3 profile must preserve an authentic Blockly repeat
// and 0.01 m/s speed precision through the production project manager.
async function proveOrientationBlocklyProjectRoundTrip(){
  const profile=activityProfile('progression-orientation-3d-v1');
  const workspace=new Blockly.Workspace();
  const takeoff=workspace.newBlock('webeeblocks_v2_takeoff');
  const speed=workspace.newBlock('webeeblocks_v2_speed');
  const repeat=workspace.newBlock('controls_repeat_ext');
  const count=workspace.newBlock('math_number');
  const first=workspace.newBlock('webeeblocks_v2_move');
  const turn=workspace.newBlock('webeeblocks_v2_turn');
  const rise=workspace.newBlock('webeeblocks_v2_vertical');
  const land=workspace.newBlock('webeeblocks_v2_land');
  setMotionNumber(takeoff,'HEIGHT',0.63);
  setMotionNumber(first,'DISTANCE',0.45);
  setMotionNumber(rise,'DISTANCE',0.16);
  first.setFieldValue('forward','DIRECTION');
  turn.setFieldValue('right','DIRECTION');
  turn.setFieldValue('90','ANGLE');
  rise.setFieldValue('up','DIRECTION');
  count.setFieldValue('2','NUM');
  repeat.getInput('TIMES').connection.connect(count.outputConnection);
  repeat.getInput('DO').connection.connect(first.previousConnection);
  first.nextConnection.connect(turn.previousConnection);
  turn.nextConnection.connect(rise.previousConnection);
  takeoff.nextConnection.connect(speed.previousConnection);
  speed.nextConnection.connect(repeat.previousConnection);
  repeat.nextConnection.connect(land.previousConnection);
  ActivityContract.applyFieldBounds(profile,workspace);
  speed.setFieldValue('0.12','SPEED');
  assert.strictEqual(Number(speed.getFieldValue('SPEED')),0.12);
  const compiled=ast(workspace,profile);
  assert.strictEqual(compiled.program[2].kind,'repeat');
  assert.strictEqual(compiled.program[2].count,2);
  assert.deepStrictEqual(compiled.program[2].body.map(s=>s.kind),
    ['move','turn','vertical']);
  const state={value:profile},transport=memoryTransport();
  const manager=managerFor(workspace,state,transport);
  await assert.rejects(manager.save(),/no current file/);
  await manager.saveAs('orientation-eleve');
  const original=transport.state.currentText;
  const originalProject=ProjectFiles.parseProject(original);
  assert.strictEqual(originalProject.activity.id,profile.id);
  const options={Blockly,profiles:Profiles,activitiesDocument:Activities.DOCUMENT,
    blockCatalog:Activities.BLOCK_CATALOG,semanticAst:SemanticAst,activityContract:ActivityContract};
  for(const invalid of [0.125,0.17]){
    const changed=JSON.parse(original);
    let edits=0;
    function tamper(value){
      if(Array.isArray(value)){value.forEach(tamper);return;}
      if(!value||typeof value!=='object')return;
      if(value.type==='webeeblocks_v2_speed'&&value.fields&&
         Object.prototype.hasOwnProperty.call(value.fields,'SPEED')){
        value.fields.SPEED=invalid;edits++;
      }
      Object.keys(value).forEach(k=>tamper(value[k]));
    }
    tamper(changed.workspace);
    assert.strictEqual(edits,1);
    assert.throws(()=>ProjectFiles.validateProjectText(JSON.stringify(changed),profile,options),
      /Activity 3 serialized speed outside profile bounds or step/);
  }
  speed.setFieldValue('0.10','SPEED');
  transport.state.openText=original;
  await manager.open();
  assert.deepStrictEqual(ast(workspace,state.value),compiled,
    'Activity 3 Blockly repeat/rotation/altitude/speed drifted on Open');
  assert.strictEqual(transport.state.writes.length,1,'Open unexpectedly saved');
  transport.state.openText=ProjectFiles.createStarterText('progression-repeat-v1');
  await manager.open();
  assert.strictEqual(state.value.id,'progression-repeat-v1');
  assert.strictEqual(state.value.runtime.scene,'legacy-v1');
  assert.strictEqual(transport.state.writes.length,1,'old Activity 3 was auto-saved');
  await manager.openTemplateText('03-orientation.wbb',
    ProjectFiles.createStarterText('progression-orientation-3d-v1'));
  assert.strictEqual(state.value.id,profile.id);
  assert.strictEqual(manager.hasCurrentTarget(),false);
  await assert.rejects(manager.save(),/no current file/);
  workspace.dispose();
}

// Real Blockly 13 profile and project-file boundary for the new school A2.
// Native Webots collision/success remains a distinct independent CI witness.
async function proveAltitudeBlocklyProjectRoundTrip(){
  const profile=activityProfile('progression-altitude-v1');
  const w=new Blockly.Workspace();
  const takeoff=w.newBlock('webeeblocks_v2_takeoff');
  const speed=w.newBlock('webeeblocks_v2_speed');
  const forward1=w.newBlock('webeeblocks_v2_move');
  const climb=w.newBlock('webeeblocks_v2_vertical');
  const forward2=w.newBlock('webeeblocks_v2_move');
  const land=w.newBlock('webeeblocks_v2_land');
  setMotionNumber(takeoff,'HEIGHT',0.45);
  speed.setFieldValue('0.14','SPEED');
  forward1.setFieldValue('forward','DIRECTION');
  setMotionNumber(forward1,'DISTANCE',0.32);
  climb.setFieldValue('up','DIRECTION');
  setMotionNumber(climb,'DISTANCE',0.36);
  forward2.setFieldValue('forward','DIRECTION');
  setMotionNumber(forward2,'DISTANCE',1.03);
  const nodes=[takeoff,speed,forward1,climb,forward2,land];
  for(let i=0;i<nodes.length-1;i++)
    nodes[i].nextConnection.connect(nodes[i+1].previousConnection);
  // Numeric inputs of the beginner toolbox are nested SHADOWS, not
  // separately permitted math_number blocks. Preserve this fail-closed rule.
  for(const [parent,input] of [[takeoff,'HEIGHT'],[forward1,'DISTANCE'],
      [climb,'DISTANCE'],[forward2,'DISTANCE']]){
    const number=parent.getInputTargetBlock(input);
    number.setShadow(true);
    assert(number.isShadow());
  }
  // In the real activity chooser, profile-specific FieldNumber constraints are
  // installed before pupils edit speed. The generic block rounds at 0.1 m/s;
  // Activity 2 explicitly permits 0.01 so the witnessed 0.14 is representable.
  ActivityContract.applyFieldBounds(profile,w);
  speed.setFieldValue('0.14','SPEED');
  assert.strictEqual(Number(speed.getFieldValue('SPEED')),0.14);
  const compiled=ast(w,profile);
  assert.deepStrictEqual(compiled.program,[
    {kind:'takeoff',height_m:0.45},{kind:'set_speed',speed_m_s:0.14},
    {kind:'move',direction:'forward',distance_m:0.32},
    {kind:'vertical',direction:'up',distance_m:0.36},
    {kind:'move',direction:'forward',distance_m:1.03},{kind:'land'}
  ]);
  const state={value:profile},transport=memoryTransport(),manager=managerFor(w,state,transport);
  assert.strictEqual(manager.hasCurrentTarget(),false);
  await assert.rejects(manager.save(),/no current file/);
  await manager.saveAs('altitude-eleve');
  assert.strictEqual(manager.hasCurrentTarget(),true);
  const original=transport.state.currentText;
  assert.strictEqual(ProjectFiles.parseProject(original).activity.id,profile.id);
  assert.strictEqual(transport.state.writes.length,1);
  // A saved speed must not be silently rounded or coerced during Open.
  // Keep the file boundary fail-closed for malformed field precision/range.
  const boundary={Blockly,profiles:Profiles,activitiesDocument:Activities.DOCUMENT,
    blockCatalog:Activities.BLOCK_CATALOG,semanticAst:SemanticAst,activityContract:ActivityContract};
  for(const badSpeed of [0.125,0.3]){
    const malformed=JSON.parse(original);
    let changedCount=0;
    function setMalformedSpeed(value){
      if(Array.isArray(value)){value.forEach(setMalformedSpeed);return;}
      if(!value||typeof value!=='object')return;
      if(value.type==='webeeblocks_v2_speed'&&value.fields&&
          Object.prototype.hasOwnProperty.call(value.fields,'SPEED')){
        value.fields.SPEED=badSpeed;changedCount++;
      }
      Object.keys(value).forEach(key=>setMalformedSpeed(value[key]));
    }
    setMalformedSpeed(malformed.workspace);
    assert.strictEqual(changedCount,1,'one serialized speed command must be found');
    assert.throws(()=>ProjectFiles.validateProjectText(JSON.stringify(malformed),profile,boundary),
      /Activity 2 serialized speed outside profile bounds or step/);
  }
  forward2.getInputTargetBlock('DISTANCE').setFieldValue('0.9','NUM');
  transport.state.openText=original;
  await manager.open();
  assert.deepStrictEqual(ast(w,state.value),compiled,'real Blockly A2 Save As/Open AST drift');
  assert.strictEqual(manager.hasCurrentTarget(),true);
  assert.strictEqual(transport.state.writes.length,1,'Open caused hidden Save');
  const newForward=w.getBlocksByType('webeeblocks_v2_move',false).find(
    b=>Math.abs(Number(b.getInputTargetBlock('DISTANCE').getFieldValue('NUM'))-1.03)<1e-8);
  assert(newForward,'A2 second move missing after Open');
  newForward.getInputTargetBlock('DISTANCE').setFieldValue('1.0','NUM');
  const changed=ast(w,state.value);
  await manager.save();
  const saved=transport.state.currentText;
  assert.strictEqual(transport.state.writes.at(-1).kind,'save');
  transport.state.openText=saved;
  await manager.open();
  assert.deepStrictEqual(ast(w,state.value),changed,'real Blockly A2 same-file Save/Open drift');
  // Old pupils' precise-movement project must remain reopenable; no silent
  // remapping to altitude-v1, even after the new starter is displayed.
  transport.state.openText=ProjectFiles.createStarterText('progression-precise-movement-v1');
  await manager.open();
  assert.strictEqual(state.value.id,'progression-precise-movement-v1');
  assert.strictEqual(state.value.runtime.scene,'legacy-v1');
  assert.strictEqual(state.value.evaluation.oracle,'progression-precise-movement-v1');
  assert.strictEqual(manager.hasCurrentTarget(),true);
  assert.strictEqual(transport.state.writes.length,2,'old project Open was auto-saved');
  // New starter is a fresh template without a Save target.
  await manager.openTemplateText('progression-altitude-v1.wbb',
    ProjectFiles.createStarterText('progression-altitude-v1'));
  assert.strictEqual(state.value.id,profile.id);
  assert.strictEqual(manager.hasCurrentTarget(),false);
  await assert.rejects(manager.save(),/no current file/);
  w.dispose();
}


function verifyFirefoxSavedProject(text, expectedAst) {
  const profile = activityProfile('reactive-obstacle-v2');
  const options = {Blockly, profiles: Profiles, activitiesDocument: Activities.DOCUMENT,
    blockCatalog: Activities.BLOCK_CATALOG, semanticAst: SemanticAst, activityContract: ActivityContract};
  const reopened = ProjectFiles.validateProjectText(text, profile, options);
  assert.strictEqual(reopened.profile.id, profile.id);
  assert.deepStrictEqual(reopened.ast, expectedAst, 'persisted Firefox project differs from terminal AST');
}

function proveFirefoxSavedProjectReadback() {
  const profile = activityProfile('reactive-obstacle-v2');
  const options = {Blockly, profiles: Profiles, activitiesDocument: Activities.DOCUMENT,
    blockCatalog: Activities.BLOCK_CATALOG, semanticAst: SemanticAst, activityContract: ActivityContract};
  const workspace = new Blockly.Workspace();
  try {
    const xml = fs.readFileSync(path.join(ROOT, 'tools/ci/fixtures/CrazyflieReactiveV2.xml'), 'utf8');
    Blockly.Xml.domToWorkspace(Blockly.utils.xml.textToDom(xml), workspace);
    const move = workspace.getBlocksByType('webeeblocks_v2_move', false)[0];
    assert.strictEqual(move.getFieldValue('DIRECTION'), 'left');
    setMotionNumber(move, 'DISTANCE', 0.6);
    const expected = ast(workspace, profile);
    const saved = ProjectFiles.encodeProject(profile, workspace, options);
    verifyFirefoxSavedProject(saved, expected);
    // Mutate only saved bytes, leaving the reported live terminal AST unchanged.
    const mutations = [
      ({distance}) => { distance.shadow.fields.NUM = 0.7; },
      ({distance}) => { distance.block = {type: 'math_number', id: 'readback-override', fields: {NUM: 0.7}}; },
      ({repeat}) => { repeat.inputs.TIMES.block.fields.NUM = 2; },
      ({takeoff}) => { takeoff.inputs.HEIGHT.shadow.fields.NUM = 0.7; },
      ({conditional}) => { conditional.inputs.ELSE.block.inputs.DISTANCE.shadow.fields.NUM = 0.9; },
      ({repeat}) => { delete repeat.next; }
    ];
    for (const mutate of mutations) {
      const altered = JSON.parse(saved);
      const takeoff = altered.workspace.blocks.blocks[0];
      const repeat = takeoff.next.block;
      const conditional = repeat.inputs.DO.block;
      const distance = conditional.inputs.DO0.block.inputs.DISTANCE;
      mutate({takeoff, repeat, conditional, distance});
      assert.throws(() => verifyFirefoxSavedProject(JSON.stringify(altered), expected));
    }
  } finally {
    workspace.dispose();
  }
}

// An unresolved Promise alone does not keep Node alive. Require suite completion.
process.exitCode = 1;
(async function() {
  if (process.argv[2] === '--verify-firefox-saved') {
    assert.strictEqual(process.argv.length, 4);
    verifyFirefoxSavedProject(fs.readFileSync(process.argv[3], 'utf8'),
      JSON.parse(fs.readFileSync(0, 'utf8')));
    console.log('PASS actual Firefox saved project reopens to terminal AST');
    process.exitCode = 0;
    return;
  }
  proveFirefoxSavedProjectReadback();
  await proveOrientationBlocklyProjectRoundTrip();
  await proveAltitudeBlocklyProjectRoundTrip();
  await provePortableOpenKeepsCurrentActivityAndFlightGate();
  await provePortableIncompleteDiagnosticBoundary();
  await provePortableSaveKeepsValidNumericSource();
  await provePortableHistoricalSpeedPrecision();
  await proveForeignFutureBlockImportsButCannotLaunch();
  await proveVariableProfileRealBlocklyRoundTrip();
  await proveInterruptedClassroomEditRecovery();
  await exerciseBrowserBoundary();
  await exerciseBrowserSessionTarget();
  await exerciseBrowserWriteAtomicity();
  await exerciseWwiBoundary();
  await exerciseWwiBusyDiscovery();
  await exerciseWwiDiscoveryRecovery();
  assert.strictEqual(ProjectFiles.EXTENSION, '.wbb');
  assert.strictEqual(ProjectFiles.normalizeName('eleve'), 'eleve.wbb');
  assert.strictEqual(ProjectFiles.normalizeName('eleve.webeeblocks.json'), 'eleve.wbb');
  assert.strictEqual(ProjectFiles.normalizeName('eleve.json'), 'eleve.wbb');

  const profileRef = {value:Profiles.resolveById(Activities.DOCUMENT, 'reactive-obstacle-v2', Activities.BLOCK_CATALOG)};
  const liveWorkspace = buildWorkspace(0.3);
  const transport = memoryTransport();
  const manager = managerFor(liveWorkspace, profileRef, transport);

  const initialAst = ast(liveWorkspace, profileRef.value);
  assert.strictEqual(manager.hasCurrentTarget(), false);
  await assert.rejects(manager.save(), /no current file/);
  assert.strictEqual(transport.state.writes.length, 0, 'Save without target reached transport');
  const saved = await manager.saveAs('eleve');
  assert.strictEqual(manager.hasCurrentTarget(), true);
  assert.strictEqual(saved.name, 'eleve.wbb');
  assert.strictEqual(transport.state.writes.length, 1);
  const project = JSON.parse(transport.state.currentText);
  assert.deepStrictEqual(Object.keys(project).sort(), ['activity','format','version','workspace']);
  assert.deepStrictEqual(Object.keys(project.activity).sort(), ['id','semantics']);
  assert.strictEqual(project.format, 'webeeblocks-project');
  assert.strictEqual(project.version, 1);
  assert.strictEqual(project.activity.id, 'reactive-obstacle-v2');
  assert.strictEqual(project.activity.semantics, 'webeeblocks-ast-v1');
  ['identity','attempt','result','score','debug','progress','history'].forEach(word => {
    assert(!transport.state.currentText.toLowerCase().includes('"' + word), 'forbidden project data: ' + word);
  });

  // Editing/compiling is deliberately persistence-inert.
  liveWorkspace.getBlocksByType('webeeblocks_v2_move', false)[0].getInputTargetBlock('DISTANCE').setFieldValue('0.8','NUM');
  ast(liveWorkspace, profileRef.value);
  assert.strictEqual(transport.state.writes.length, 1, 'workspace edit caused implicit persistence write');

  // Re-open the explicit Save As bytes and recover the exact full AST.
  transport.state.openText = transport.state.currentText;
  await manager.open();
  assert.deepStrictEqual(ast(liveWorkspace, profileRef.value), initialAst, 'round-trip AST differs');

  // Explicit Save updates the same chosen target; no hidden version/history file exists.
  liveWorkspace.getBlocksByType('webeeblocks_v2_move', false)[0].getInputTargetBlock('DISTANCE').setFieldValue('0.7','NUM');
  const editedAst = ast(liveWorkspace, profileRef.value);
  const writesBeforeSave = transport.state.writes.length;
  await manager.save();
  assert.strictEqual(transport.state.writes.length, writesBeforeSave + 1, 'explicit Save did not write once');
  assert.strictEqual(transport.state.writes.at(-1).kind, 'save');
  transport.state.openText = transport.state.currentText;
  liveWorkspace.getBlocksByType('webeeblocks_v2_move', false)[0].getInputTargetBlock('DISTANCE').setFieldValue('0.4','NUM');
  await manager.open();
  assert.deepStrictEqual(ast(liveWorkspace, profileRef.value), editedAst, 'Save bytes did not restore edited AST');

  const validText = manager.encodeCurrent();
  await expectRejectedWithoutMutation(manager, transport, '{bad json', liveWorkspace, profileRef, 'malformed JSON');
  const unknownVersion = JSON.parse(validText); unknownVersion.version = 999;
  await expectRejectedWithoutMutation(manager, transport, JSON.stringify(unknownVersion), liveWorkspace, profileRef, 'unknown version');
  const unknownActivity = JSON.parse(validText); unknownActivity.activity.id = 'unknown-profile';
  await expectRejectedWithoutMutation(manager, transport, JSON.stringify(unknownActivity), liveWorkspace, profileRef, 'unknown activity');
  const extraHistory = JSON.parse(validText); extraHistory.history = [{score:1}];
  await expectRejectedWithoutMutation(manager, transport, JSON.stringify(extraHistory), liveWorkspace, profileRef, 'unsupported history field');
  const invalidWorkspace = JSON.parse(validText); invalidWorkspace.workspace = {blocks:{languageVersion:0,blocks:[{type:'does_not_exist'}]}};
  await expectRejectedWithoutMutation(manager, transport, JSON.stringify(invalidWorkspace), liveWorkspace, profileRef, 'invalid workspace');
  const injectedProfile = Profiles.resolveById(Activities.DOCUMENT, 'progression-sequence-v1', Activities.BLOCK_CATALOG);
  const injected = {
    format:'webeeblocks-project',
    version:1,
    activity:{id:injectedProfile.id,semantics:'webeeblocks-ast-v1'},
    workspace:{blocks:{languageVersion:0,blocks:[{type:'webeeblocks_v2_move',fields:{DIRECTION:'right'},inputs:{DISTANCE:{block:{type:'math_number',fields:{NUM:0.3}}}}}]}}
  };
  await expectRejectedWithoutMutation(manager, transport, JSON.stringify(injected), liveWorkspace, profileRef, 'hidden dropdown injection');
  assert.strictEqual(transport.state.writes.length, writesBeforeSave + 1, 'failed opens caused persistence writes');

  // Starting a packaged activity is template import, not Open: the selected
  // starter and any previous project target are released, so Save cannot
  // overwrite either one. The student must explicitly choose Save As.
  transport.state.openText = fs.readFileSync(path.join(ROOT, 'activities/progression/01-sequence.wbb'), 'utf8');
  const releasesBeforeTemplate = transport.state.releases.length;
  const templateResult = await manager.openTemplate();
  assert.strictEqual(templateResult.ast, null, 'empty activity starter unexpectedly compiled as executable AST');
  assert.strictEqual(profileRef.value.id, 'progression-sequence-v1', 'activity starter did not apply its declared profile');
  assert.strictEqual(liveWorkspace.getAllBlocks(false).length, 0, 'activity starter did not restore its workspace');
  assert.strictEqual(manager.hasCurrentTarget(), false, 'activity starter was adopted as the student save target');
  assert.strictEqual(transport.state.releases.length, releasesBeforeTemplate + 1, 'activity starter target was not released');
  await assert.rejects(manager.save(), /no current file/, 'Save after activity start must require Save As');
  const writesBeforeTemplateSaveAs = transport.state.writes.length;
  await manager.saveAs('mon-activite');
  assert.strictEqual(manager.hasCurrentTarget(), true, 'Save As after activity start did not establish a student target');
  assert.strictEqual(transport.state.writes.length, writesBeforeTemplateSaveAs + 1, 'Save As after activity start did not write exactly once');

  // A student must be able to save unfinished work. It is a valid project even
  // though it is not yet a valid executable flight AST.
  const incompleteProfile = {value:Profiles.resolveById(Activities.DOCUMENT, 'reactive-obstacle-v2', Activities.BLOCK_CATALOG)};
  const incomplete = new Blockly.Workspace();
  const takeoffOnly = incomplete.newBlock('webeeblocks_v2_takeoff');
  setMotionNumber(takeoffOnly,'HEIGHT',0.8);
  const incompleteTransport = memoryTransport();
  const incompleteManager = managerFor(incomplete, incompleteProfile, incompleteTransport);
  await incompleteManager.saveAs('en-cours');
  assert.strictEqual(incompleteTransport.state.writes.length, 1, 'incomplete project was not explicitly saved');
  const incompleteBytes = incompleteTransport.state.currentText;
  incomplete.clear();
  incompleteTransport.state.openText = incompleteBytes;
  const reopenedIncomplete = await incompleteManager.open();
  assert.strictEqual(reopenedIncomplete.ast, null, 'incomplete project unexpectedly compiled as executable AST');
  assert.strictEqual(incomplete.getBlocksByType('webeeblocks_v2_takeoff', false).length, 1, 'incomplete workspace was not restored');
  assert.strictEqual(incompleteTransport.state.writes.length, 1, 'opening incomplete project caused a write');

  // An empty TIMES socket is another ordinary unfinished pupil project.
  // Save/Open must preserve it, not coerce the absent value to zero.
  {
    const ws = new Blockly.Workspace();
    const t = ws.newBlock('webeeblocks_v2_takeoff');
    const repeat = ws.newBlock('controls_repeat_ext');
    const land = ws.newBlock('webeeblocks_v2_land');
    setMotionNumber(t,'HEIGHT',0.8);
    t.nextConnection.connect(repeat.previousConnection);
    repeat.nextConnection.connect(land.previousConnection);
    const count = ws.newBlock('math_number');
    count.setFieldValue('3','NUM');
    repeat.getInput('TIMES').connection.connect(count.outputConnection);
    const nominal = ast(ws,incompleteProfile.value);
    count.dispose(false);
    assert.strictEqual(repeat.getInputTargetBlock('TIMES'),null);
    assert.throws(()=>SemanticAst.compileWorkspace(ws),error=>
      error.code==='PROGRAM_INVALID' && /missing value input TIMES/.test(error.message));
    const transport=memoryTransport(), manager=managerFor(ws,incompleteProfile,transport);
    const saved=Blockly.serialization.workspaces.save(ws);
    await manager.saveAs('repetition-en-cours');
    assert.strictEqual(transport.state.writes.length,1);
    ws.clear();
    transport.state.openText=transport.state.currentText;
    const reopened=await manager.open();
    assert.strictEqual(reopened.ast,null);
    assert.deepStrictEqual(Blockly.serialization.workspaces.save(ws),saved);
    assert.strictEqual(transport.state.writes.length,1);
    const restored=ws.getBlocksByType('controls_repeat_ext',false)[0];
    assert(restored.getInput('TIMES') && !restored.getInputTargetBlock('TIMES'));
    // The public Open button uses the portable path, not legacy open().
    // An incomplete foreign program is still a valid project, not a flight.
    const portableWorkspace=new Blockly.Workspace();
    const portableTransport=memoryTransport();
    const current=activityProfile('progression-sequence-v1');
    const source=incompleteProfile.value;
    const portableManager=ProjectFiles.createManager({
      Blockly,profiles:Profiles,activitiesDocument:Activities.DOCUMENT,
      blockCatalog:Activities.BLOCK_CATALOG,semanticAst:SemanticAst,
      activityContract:ActivityContract,workspace:portableWorkspace,
      getProfile:()=>current,
      setProfile(){assert.fail('portable incomplete Open switched activity');},
      prepareProfile(){assert.fail('portable incomplete Open selected scene');},
      transport:portableTransport
    });
    try {
      portableTransport.state.openText=transport.state.currentText;
      const imported=await portableManager.openIntoCurrentActivity();
      assert.strictEqual(imported.ast,null);
      assert.strictEqual(imported.activity,current.id);
      assert.strictEqual(imported.sourceActivity,source.id);
      assert.deepStrictEqual(Blockly.serialization.workspaces.save(portableWorkspace),saved);
      assert.strictEqual(portableTransport.state.writes.length,0);
      let effects=0;
      await assert.rejects(ActivityContract.execute(current,portableWorkspace,SemanticAst,
        {run:async()=>{effects++;}},
        {capabilities:{simulationScenes:true},prepareActivity:async()=>{effects++;}},
        {preserveWorkspace:true}),error=>error.code==='PROGRAM_INVALID');
      assert.strictEqual(effects,0);
      await portableManager.save();
      assert.strictEqual(portableTransport.state.writes.length,1);
      const portableSaved=ProjectFiles.parseProject(portableTransport.state.currentText);
      assert.strictEqual(portableSaved.activity.id,source.id);
      // Persisted JSON has ordinary objects; Blockly's serializer also uses null prototypes.
      assert.deepStrictEqual(portableSaved.workspace,JSON.parse(JSON.stringify(saved)));
      portableWorkspace.clear();
      portableTransport.state.openText=portableTransport.state.currentText;
      assert.strictEqual((await portableManager.openIntoCurrentActivity()).ast,null);
      assert.strictEqual(portableTransport.state.writes.length,1);
      assert.deepStrictEqual(Blockly.serialization.workspaces.save(portableWorkspace),saved);
      const portableRepeat=portableWorkspace.getBlocksByType('controls_repeat_ext',false)[0];
      assert(portableRepeat.getInput('TIMES') && !portableRepeat.getInputTargetBlock('TIMES'));
      const portableFixed=portableWorkspace.newBlock('math_number');
      portableFixed.setFieldValue('3','NUM');
      portableRepeat.getInput('TIMES').connection.connect(portableFixed.outputConnection);
      assert.deepStrictEqual(ast(portableWorkspace,source),nominal);
    } finally {portableWorkspace.dispose();}
    const fixed=ws.newBlock('math_number');
    fixed.setFieldValue('3','NUM');
    restored.getInput('TIMES').connection.connect(fixed.outputConnection);
    assert.deepStrictEqual(ast(ws,incompleteProfile.value),nominal);
    ws.dispose();
  }

  const uiSource = fs.readFileSync(path.join(ROOT, 'plugins/robot_windows/blockly_v2/project_ui.js'), 'utf8');
  assert(uiSource.includes("error.name === 'AbortError'"), 'UI must treat native cancellation neutrally');
  assert(uiSource.includes('!manager.hasCurrentTarget()'), 'UI must disable Save without a current handle');
  assert(uiSource.includes("getElementById('projectActivity')"), 'UI must expose a discoverable activity-start action');
  assert(uiSource.includes('createDirectTransport'), 'UI must select a direct browser-or-WWI transport');
  assert(uiSource.includes('project_file_wwi_transport.js'), 'UI must load local WWI transport for Firefox');
  assert(!uiSource.includes('utilisez Google Chrome'), 'UI must not hard-code Chrome as the only direct-file browser');
  assert(!uiSource.includes('Nouvelle copie'), 'UI must not advertise download copies');
  const orientationStarter=fs.readFileSync(path.join(ROOT,'activities/progression/03-orientation.wbb'),'utf8');
  assert.deepStrictEqual(JSON.parse(orientationStarter),
    JSON.parse(ProjectFiles.createStarterText('progression-orientation-3d-v1')),
    'Activity 3 student starter must be empty and equivalent to embedded template');
  assert.strictEqual(activityProfile('progression-orientation-3d-v1').runtime.scene,'orientation-v1');
  const archivedA3=fs.readFileSync(path.join(ROOT,'activities/historique/03-repeat.wbb'),'utf8');
  assert.deepStrictEqual(JSON.parse(archivedA3),
    JSON.parse(ProjectFiles.createStarterText('progression-repeat-v1')),
    'historical Activity 3 must keep its exact old ID and semantics');
  const altitudeStarter=fs.readFileSync(path.join(ROOT,'activities/progression/02-altitude.wbb'),'utf8');
  assert.deepStrictEqual(JSON.parse(altitudeStarter),
    JSON.parse(ProjectFiles.createStarterText('progression-altitude-v1')),
    'packaged external student starter differs from the canonical embedded .wbb');
  assert.strictEqual(activityProfile('progression-altitude-v1').runtime.scene,'altitude-v1');
  assert.strictEqual(activityProfile('progression-precise-movement-v1').runtime.scene,'legacy-v1');
  const archived=fs.readFileSync(path.join(ROOT,'activities/historique/02-precise-movement.wbb'),'utf8');
  assert.deepStrictEqual(JSON.parse(archived),
    JSON.parse(ProjectFiles.createStarterText('progression-precise-movement-v1')),
    'historical pupil work must retain its original profile/semantics');
  await proveScenePreparation();
  await proveSceneReattachment();
  await proveSceneRollback();
  await proveUncertainWorkspaceRollback();
  await proveProjectStartupRace();
  await proveHistoricalVariantButton();
  await provePortableUiNeverFallsBack();
  await proveUnsavedReplacementProtection();
  await proveReplacementBaselineRaces();
  await proveSaveAsUiDiagnostics();
  await proveEmergencyDocumentRecovery();
  // D4 file diagnostics: exact source failures, not raw parser/host messages.
  const validProject=JSON.parse(ProjectFiles.createStarterText('reactive-obstacle-v2'));
  for(const [text, pattern] of [
    ['{broken',/illisible ou incomplet.*\.wbb/],
    [JSON.stringify({...validProject,version:99}),/version non prise en charge/],
    [JSON.stringify({...validProject,format:'unrelated'}),/projet WebeeBlocks reconnu/],
    [JSON.stringify({...validProject,workspace:null}),/blocs du projet/]
  ]) assert.throws(()=>ProjectFiles.parseProject(text),error=>
    error.code==='PROJECT_INVALID'&&pattern.test(ProjectFiles.classifyFailure('open',error)));
  const msg=(operation,error)=>ProjectFiles.classifyFailure(operation,error);
  assert.match(msg('save',{name:'NotAllowedError'}),/autorisé l’accès/);
  assert.match(msg('save-as',{name:'QuotaExceededError'}),/stockage est insuffisant/);
  assert.match(msg('save-as',Error('unknown')),/accès au dossier et l’espace disponible/);
  assert.match(msg('save-as',{name:'ProjectFileBrokerError',code:'TARGET_UNAVAILABLE'}),/Enregistrer sous/);
  assert.match(msg('open',{code:'PROJECT_INVALID',studentDetail:'retry',sceneRestorationError:Error('unknown')}),/avant de poursuivre/);
  assert.match(msg('save',{name:'ProjectFileBrokerError',code:'TARGET_UNAVAILABLE'}),/Enregistrer sous/);
  assert.match(msg('open',{name:'ProjectFileBrokerError',code:'BUSY'}),/Attendez/);
  assert.match(msg('open',{code:'PROJECT_INVALID',studentDetail:'retry',rollbackError:Error('unknown')}),/avant de poursuivre/);
  assert.doesNotMatch(msg('open',Error('private path /internal/secret')),/private path|\/internal\//);

  console.log('PASS project-files: Chrome+WWI direct .wbb/options/same-handle/templates/state/fail-closed/profile-field-injection/no-fallback/no-autosave/scene-ACK-before-project-mutation');
  process.exitCode = 0;
})().catch(error => { console.error(error); process.exit(1); });
