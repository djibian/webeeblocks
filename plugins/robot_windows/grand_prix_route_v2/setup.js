/* Isolated variable-course UI profile; no variable world/evaluator is activated by this file. */
(function(){
'use strict';
const A=window.WebeeBlocksActivities;
const profile={id:'progression-grand-prix-route-v2',world:'worlds/grand_prix_route_v2.wbt',
 brief:{visible:true,title:'Grand Prix — parcours variables (expérimental)',mission:'Explore un parcours à trois segments de 2, 2,5 ou 3 m, avec deux virages indépendants à gauche ou à droite et des coins physiques en L détectables par les capteurs. Observe la scène et les distances, construis et corrige librement ton programme. Franchis les H ouverts dans le bon sens et reste au-dessus de la limite basse hors des bandes jaunes. Devant le H terminal fermé, pose-toi au centre après un H, à 50 cm à gauche après deux, à 50 cm à droite après trois. Sortie de piste, collision, mauvaise pose ou dépassement de 210 secondes Webots : échec irréversible et atterrissage indépendant. Les variantes et leur qualification restent expérimentales.'},
 pedagogy:{objective:'Combiner perceptions, variables, comptage orienté et boucles conditionnelles dans un parcours autonome.'},
 toolbox:['webeeblocks_v2_takeoff','webeeblocks_v2_move','webeeblocks_v2_vertical','webeeblocks_v2_turn','webeeblocks_v2_speed','webeeblocks_v2_range','controls_if','controls_repeat_ext','procedures_defnoreturn','procedures_callnoreturn','webeeblocks_v2_until','math_number','math_arithmetic','logic_compare','logic_operation','variables_set','variables_get','math_change','webeeblocks_v2_land'],
 parameterBounds:{math_number:{NUM:{min:-1000,max:1000,step:.01}},webeeblocks_v2_turn:{ANGLE:{min:1,max:179,step:1}},webeeblocks_v2_speed:{SPEED:{min:.1,max:.35,step:.05}}},
 fieldOptions:{webeeblocks_v2_move:{DIRECTION:['forward','back','left','right']},webeeblocks_v2_range:{DIRECTION:['front','back','left','right']},math_arithmetic:{OP:['ADD','MINUS','MULTIPLY','DIVIDE']}},
 hardware:['crazyflie-2.1','flow-deck-v2','multi-ranger-deck'],timer:{enabled:true},evaluation:{type:'mission-state-v1',oracle:'grand-prix-route-v2'},
 runtime:{mode:'ast-v1',maxSteps:20000,allowedStatementKinds:['takeoff','move','vertical','turn','set_speed','if','repeat','call','while','set_variable','land'],rangeDirections:['front','back','left','right'],moveDirections:['forward','back','left','right'],verticalDirections:['up','down'],astBounds:{'takeoff.height_m':{min:.3,max:1.0},'move.distance_m':{min:.01,max:1.9},'move.forward.distance_m':{min:.01,max:1.9},'move.lateral.distance_m':{min:.01,max:.6},'vertical.distance_m':{min:.1,max:.5},'set_speed.speed_m_s':{min:.1,max:.35},'repeat.count':{min:1,max:20},'while.max_iterations':{min:1,max:100}}}
};
if(A.BLOCK_CATALOG.controls_whileUntil){profile.toolbox.push('controls_whileUntil');}
if(A.BLOCK_CATALOG.webeeblocks_v2_elapsed){profile.toolbox.push('webeeblocks_v2_elapsed');profile.runtime.elapsedSimulationTime=true;}
// A host-generated Robot Window may select a lesson using its script tag.
// The default page and its existing A8 project identity remain unchanged.
const setupScript = typeof document !== 'undefined' ? document.currentScript : null;
const lesson = setupScript ? setupScript.getAttribute('data-progression-activity') : null;
const progression = window.WebeeBlocksGrandPrixProgression;
const lessons = progression && typeof progression.profileFor === 'function'
  ? Array.from({length: 7}, (_, index) => progression.profileFor(index + 1, profile))
  : [];
let selectedProfile = profile;
if (lesson !== null) {
  if (!/^[1-7]$/.test(lesson) || lessons.length !== 7)
    throw new Error('Profil pédagogique Grand Prix indisponible');
  selectedProfile = lessons[Number(lesson) - 1];
}
// Source contracts are available to portable file validation only. Native
// execution, the toolbox and explicit activity selection keep a singleton.
window.WebeeBlocksActivities={BLOCK_CATALOG:A.BLOCK_CATALOG,DOCUMENT:{version:1,activities:[selectedProfile]},PROJECT_DOCUMENT:{version:1,activities:[...lessons,profile]},getProfile:id=>{const active=window.WebeeBlocksActivities.DOCUMENT.activities[0];if(id!==active.id)throw new Error('unknown variable Grand Prix activity');return JSON.parse(JSON.stringify(active));}};
window.WebeeBlocksInitialActivityId=selectedProfile.id;
// The host supplies only resources successfully prepared in this session.
// This catalog does not authorize execution or establish a selected course.
const rawClassroom = setupScript && setupScript.dataset && setupScript.dataset.classroomContexts;
if (rawClassroom !== null && rawClassroom !== undefined) {
  const counts = [1,1,1,3,5,5,7,12];
  const choices = JSON.parse(rawClassroom);
  const freeId='gp-free-flight-v1';
  const freeProfile=Object.assign({},profile,{brief:{visible:true,title:'Vol libre',mission:'Programme et pilote ton drone sur un terrain libre.'},
    pedagogy:{objective:'Expérimenter les commandes du drone sans mission imposée.'}});
  const seen = new Set(), identifiers = new Set();
  if (!Array.isArray(choices) || !choices.length || choices.some(function(c) {
    if (!c || !Number.isInteger(c.activity) || c.activity < 0 || c.activity > 8 ||
        !Number.isInteger(c.variant) || typeof c.course !== 'string' ||
        !/^[A-Za-z0-9_-]+$/.test(c.course) || seen.has(c.index) || identifiers.has(c.course)) return true;
    if (c.activity===0) {
      if(c.index!==35 || c.variant!==1 || c.course!==freeId)return true;
    } else if (c.variant < 1 || c.variant > counts[c.activity-1] ||
        c.index !== counts.slice(0,c.activity-1).reduce((a,b)=>a+b,0)+c.variant-1 ||
        (c.activity < 8 && lessons.length !== 7) || c.course===freeId) return true;
    seen.add(c.index);identifiers.add(c.course);return false;
  }) || !seen.has(35)) throw new Error('Catalogue de contextes Grand Prix invalide');
  const catalog=Object.freeze(choices.map(c=>Object.freeze(c)));
  const freeChoice=catalog.find(c=>c.activity===0);
  const context={catalog,choice:null,requestedChoice:null,wire:null,identity:null,RobotWindow:null,backend:null};
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  function beforeDeadline(promise,end) {
    return new Promise(function(resolve,reject) {
      const timer=setTimeout(()=>reject(new Error('Délai de reconnexion dépassé')),Math.max(1,end-Date.now()));
      promise.then(value=>{clearTimeout(timer);resolve(value);},error=>{clearTimeout(timer);reject(error);});
    });
  }
  const token=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
  function readReply(wire, nonce, kind, timeout, send) {
    return new Promise(function(resolve,reject) {
      let settled=false, timer=null;
      const previous=wire.receive;
      function finish(error,value) {
        if(settled)return;settled=true;clearTimeout(timer);
        if(wire.receive===receive)wire.receive=previous;
        if(error)reject(error);else resolve(value);
      }
      function receive(value,robot) {
        const match=typeof value==='string' && /^GP_CONTEXT_V1 (CURRENT|RESET_REQUIRED|SWITCHING|REFUSED) nonce=([0-9a-f]{32})(?: course=([A-Za-z0-9_-]+) epoch=([0-9a-f]{32}))?$/.exec(value);
        if(!match){previous.call(wire,value,robot);return;}
        if(match[2]!==nonce || (match[1]!==kind && match[1]!=='REFUSED' &&
            !(kind==='CURRENT' && match[1]==='RESET_REQUIRED')))return;
        if((match[1]==='CURRENT' || match[1]==='RESET_REQUIRED') && (!match[3] || !match[4]))return;
        finish(null,{kind:match[1],course:match[3],epoch:match[4]});
      }
      wire.receive=receive;
      timer=setTimeout(()=>finish(new Error('Réponse de contexte non confirmée')),timeout);
      try{send();}catch(error){finish(error);}
    });
  }
  async function current(wire, course, oldEpoch, end, recovering) {
    while(Date.now()<end && !wire.transportClosed) {
      const nonce=token();
      let reply;
      try {reply=await readReply(wire,nonce,'CURRENT',Math.min(800,Math.max(1,end-Date.now())),()=>
        wire.send('GP_CONTEXT_V1 GET nonce='+nonce));}
      catch(error){if(wire.transportClosed)throw error;continue;}
      // Recovery can observe a different but catalogued READY context:
      // LOAD might not have reached native code before document destruction.
      // Never extend this exception to an ordinary world transition.
      if((reply.kind!=='CURRENT' && !(recovering && reply.kind==='RESET_REQUIRED')) ||
        !catalog.some(c=>c.course===reply.course) ||
        (!recovering && reply.course!==course) || reply.epoch===oldEpoch)
        throw new Error('Identité du nouveau contexte non confirmée');
      return reply;
    }
    throw new Error('Contexte natif indisponible');
  }
  context.profile=function(choice) {
    if(!catalog.includes(choice))throw new Error('Parcours non proposé par cet hôte');
    return choice.activity===0?freeProfile:choice.activity===8?profile:lessons[choice.activity-1];
  };
  context.canChoose=function() {
    return !!(!context.pending && context.wire && !context.wire.transportClosed && context.identity &&
      context.identity.kind==='CURRENT' &&
      !window.runtimeSafetyUnknown && !window.runtimeTerminal && !window.runtimeRunning &&
      !window.runtimeOutcomePending && !window.runtimeResetPending && !window.runtimeStopPending && !window.runtimeScenePending);
  };
  // The host's session identifier namespaces tab storage even if Webots
  // reuses a localhost port on a later launch. The private key itself is
  // generated by the first tab and never included in the staged page.
  const sessionId=setupScript.dataset.classroomSession;
  if(!/^[0-9a-f]{32}$/.test(sessionId||''))throw new Error('Session WebeeBlocks non identifiée');
  context.storageKey='webeeblocks-classroom-'+sessionId;
  const ownerKey=context.storageKey+'-owner';
  const courseKey=context.storageKey+'-course';
  const tabPrefix=context.storageKey+':';
  async function tabDigest(purpose,storedSeed,tabSeed) {
    const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(tabPrefix+purpose+':'+storedSeed+':'+tabSeed));
    return Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('');
  }
  async function tabKey() {
    if(!window.navigator?.locks || !window.sessionStorage || !crypto.subtle)throw new Error('Récupération de session indisponible');
    const prior=window.sessionStorage.getItem(ownerKey);
    const foreign=()=>Object.assign(new Error('Cette page ne possède pas la session WebeeBlocks'),{code:'DOCUMENT_IN_USE'});
    // Neither carrier alone is confidential: window.open can copy storage,
    // and window.name can survive navigation outside this origin. Only the
    // original tab has both independently generated halves after a reload.
    // A binding digest rejects copied storage before reading its document.
    let storedSeed,tabSeed;
    if(prior!==null) {
      const name=window.name;
      if(typeof name!=='string' || !name.startsWith(tabPrefix))throw foreign();
      tabSeed=name.slice(tabPrefix.length);
      let binding;
      try {binding=JSON.parse(prior);}catch(_){throw foreign();}
      storedSeed=binding?.seed;
      if(!/^[0-9a-f]{64}$/.test(tabSeed) || !/^[0-9a-f]{64}$/.test(storedSeed||'') ||
         await tabDigest('binding',storedSeed,tabSeed)!==binding.binding)throw foreign();
    } else {
      if(window.sessionStorage.getItem(courseKey)!==null || window.sessionStorage.getItem(context.storageKey+'-draft')!==null)throw foreign();
      storedSeed=token()+token();tabSeed=token()+token();
    }
    const acquired=await new Promise((resolve,reject)=>{
      window.navigator.locks.request(ownerKey,{ifAvailable:true},lock=>{
        resolve(!!lock);
        if(lock)return new Promise(()=>{}); // released by the browser on document destruction
      }).catch(reject);
    });
    if(!acquired)throw Object.assign(new Error('Cette session est déjà ouverte'),{code:'DOCUMENT_IN_USE'});
    if(prior===null) {
      window.name=tabPrefix+tabSeed;
      window.sessionStorage.setItem(ownerKey,JSON.stringify({seed:storedSeed,binding:await tabDigest('binding',storedSeed,tabSeed)}));
    }
    context.recoveryKey=await tabDigest('native',storedSeed,tabSeed);
    return prior!==null;
  }
  async function admit(course,oldEpoch,end,recovering) {
    while(Date.now()<end) {
      const wire=new context.RobotWindow({preserveDocument:true,
        documentSession:window.WebeeBlocksWwiBackend.createDocumentSession(context.recoveryKey,recovering)});
      const backend=new window.WebeeBlocksWwiBackend(wire,{timeoutMs:35000,
        simulationDebug:true,simulationReset:true,simulationStop:true});
      wire.receive=function(value){backend.handleMessage(value);};
      try {
        await beforeDeadline(backend.waitUntilReady(),end);
        const identity=await current(wire,course,recovering?null:oldEpoch,end,recovering);
        if(wire.transportClosed || !backend.ready)throw new Error('Nouvelle liaison interrompue');
        // Physical RESET ACK precedes independent evaluator READY. Keep the
        // existing UI RESET guard until the same native context re-attests
        // availability. Poll GET only, within the original RESET budget.
        const reset=backend.resetSimulation.bind(backend);
        backend.resetSimulation=async function() {
          const end=Date.now()+backend.timeoutMs;
          const result=await reset();
          const confirmed=await current(wire,identity.course,null,end,false);
          if(confirmed.epoch!==identity.epoch || context.wire!==wire ||
             context.identity!==identity || wire.transportClosed || !backend.ready)
            throw new Error('Identité du contexte après réinitialisation non confirmée');
          identity.kind='CURRENT';
          return result;
        };
        context.wire=wire;context.backend=backend;context.identity=identity;
        return {wire,backend,identity,choice:catalog.find(c=>c.course===identity.course)};
      } catch(error) {
        const recoverable=!recovering && oldEpoch!==null && !backend.connectedOnce &&
          (wire.transportFailureCode==='DOCUMENT_IN_USE' || wire.transportFailureCode==='TRANSPORT_CLOSED');
        const failure=wire.transportFailureCode;
        wire.endSession();
        if(!recoverable) {
          if(failure==='DOCUMENT_IN_USE')
            throw Object.assign(new Error('Cette session est déjà utilisée par un autre document'),{code:failure});
          throw error;
        }
        await sleep(250);
      }
    }
    throw new Error('Nouveau parcours non confirmé');
  }
  context.boot=async function(RobotWindow) {
    context.RobotWindow=RobotWindow;
    const recover=await tabKey();
    const stored=window.sessionStorage.getItem(courseKey);
    const requested=recover?catalog.find(c=>c.course===stored):freeChoice;
    if(!requested)throw new Error('Contexte demandé indisponible');
    context.requestedChoice=requested;
    if(!recover)window.sessionStorage.setItem(courseKey,requested.course);
    return admit(requested.course,null,Date.now()+35000,recover);
  };
  context.change=async function(choice) {
    context.profile(choice);
    if(!context.canChoose())throw new Error('Simulation occupée ou non confirmée : réinitialisez-la si nécessaire');
    if(context.choice===choice) {
      // The pupil explicitly acknowledges the actually recovered context;
      // replace the unfulfilled request without reloading the same world.
      if(context.requestedChoice!==choice) {
        window.sessionStorage.setItem(courseKey,choice.course);
        context.requestedChoice=choice;
      }
      return null;
    }
    const old=context.wire, oldEpoch=context.identity.epoch, nonce=token();
    let reply;
    context.pending=true;
    const priorCourse=window.sessionStorage.getItem(courseKey);
    context.requestedChoice=choice;
    window.sessionStorage.setItem(courseKey,choice.course);
    // An ambiguous LOAD is never retried. Only a genuinely new context with
    // the exact selected course may resolve that ambiguity positively.
    try {reply=await readReply(old,nonce,'SWITCHING',5000,()=>old.send(
      'GP_CONTEXT_V1 LOAD index='+choice.index+' nonce='+nonce+' epoch='+oldEpoch));}
    catch (_) { /* A world load can retire its sender before the ACK arrives. */ }
    if(reply && reply.kind==='REFUSED') {
      if(priorCourse===null)window.sessionStorage.removeItem(courseKey);
      else window.sessionStorage.setItem(courseKey,priorCourse);
      context.requestedChoice=catalog.find(c=>c.course===priorCourse)||null;
      context.pending=false;
      throw Object.assign(new Error('Parcours refusé par le contexte natif'),{code:'CLASSROOM_CHOICE_REFUSED'});
    }
    context.wire=null; context.identity=null; context.backend=null;
    window.robotWindow=null;window.runtimeBackend=null;
    old.endSession();
    window.setRuntimeStatus('INITIALISATION','Chargement du parcours choisi');
    try {return await admit(choice.course,oldEpoch,Date.now()+45000,false);}
    finally {context.pending=false;}
  };
  context.activate=function(admitted) {
    if(!admitted || admitted.wire!==context.wire || admitted.backend!==context.backend ||
       admitted.wire.transportClosed || !admitted.backend.ready || admitted.identity!==context.identity)
      throw new Error('Contexte devenu indisponible avant activation');
    window.robotWindow=admitted.wire;window.runtimeBackend=admitted.backend;
    if(admitted.identity.kind==='RESET_REQUIRED')window.runtimeTerminal=true;
    admitted.wire.receive=window.receiveMessage;
    admitted.wire.addCloseListener(function(){
      if(context.wire!==admitted.wire || context.pending)return;
      context.identity=null;
      window.runtimeSafetyUnknown=true;window.runtimeTerminal=true;
      if(window.runtimeRunning && window.runtimeDebug)window.runtimeDebug.cancel();
      window.setDebugControls(false);
      window.setRuntimeFailure(new Error('Robot Window transport closed'));
    });
  };
  context.abort=function() {
    const wire=context.wire;context.pending=false;context.wire=null;context.identity=null;context.backend=null;
    window.robotWindow=null;window.runtimeBackend=null;
    if(wire)wire.endSession();
    window.runtimeSafetyUnknown=true;window.runtimeTerminal=true;
    window.setRuntimeStatus('ERREUR','Changement de parcours non confirmé. Le document est conservé. Prévenez votre enseignant.');
  };
  window.WebeeBlocksClassroomContexts=context;
}


// Route-only pedagogical native freeze. This script is loaded solely by the
// simulated Grand Prix Robot Window; the real-Crazyflie UI never imports it.
// The native flight controller verifies the same clock nonce/attempt itself.
const routeNativePause=(function(){
  let generation=0,step=0,active=null,pending=null,heartbeat=null,enabled=false;
  function cancelled(){return new Error('PAUSE_NATIVE_CANCELLED');}
  function cancel(){
    ++generation;active=null;enabled=false;
    if(heartbeat!==null){clearInterval(heartbeat);heartbeat=null;}
    if(pending){clearTimeout(pending.timer);pending.reject(cancelled());pending=null;}
  }
  function begin(value){cancel();enabled=value===true;step=0;}
  function send(raw){
    const backend=window.runtimeBackend;
    if(!backend||!backend.ready||!backend.robotWindow||
       typeof backend.robotWindow.send!=='function')
      throw new Error('PAUSE_NATIVE_BACKEND_UNAVAILABLE');
    backend.robotWindow.send('GP_ROUTE_PAUSE_V1 '+raw);
  }
  function requestAck(op,identity,seq){
    const gen=generation;
    return new Promise(function(resolve,reject){
      if(pending){reject(new Error('PAUSE_NATIVE_OVERLAP'));return;}
      const expected=(op==='PAUSE'?'PAUSED':'RESUMED');
      const timer=setTimeout(function(){
        if(pending&&pending.gen===gen){
          pending=null;reject(new Error('PAUSE_NATIVE_ACK_TIMEOUT'));
        }
      },35000);
      pending={gen,expected,identity,seq,resolve,reject,timer};
      try{send(op+' nonce='+identity.nonce+' attempt='+identity.attempt+' seq='+seq);}
      catch(error){clearTimeout(timer);pending=null;reject(error);}
    });
  }
  async function binding(){
    const gen=generation,deadline=Date.now()+35000;
    while(gen===generation&&enabled&&Date.now()<deadline){
      const getter=window.WebeeBlocksRouteClockBinding;
      const info=typeof getter==='function'?getter():null;
      if(info&&/^[0-9a-f]{32}$/.test(info.nonce)&&
         Number.isSafeInteger(info.attempt)&&info.attempt>0)return info;
      await new Promise(function(done){setTimeout(done,40);});
    }
    throw new Error('PAUSE_NATIVE_CLOCK_EPOCH_UNAVAILABLE');
  }
  async function pause(){
    if(!enabled||active)throw new Error('PAUSE_NATIVE_NOT_READY');
    const gen=generation,identity=await binding();
    if(gen!==generation||!enabled)throw cancelled();
    const seq=++step;
    await requestAck('PAUSE',identity,seq);
    if(gen!==generation)throw cancelled();
    active={nonce:identity.nonce,attempt:identity.attempt,seq};
    heartbeat=setInterval(function(){
      if(!active||gen!==generation)return;
      try{send('PING nonce='+active.nonce+' attempt='+active.attempt+
               ' seq='+active.seq);}
      catch(error){ /* Native 15s wall-clock loss aborts safely. */ }
    },1000);
  }
  async function resume(){
    if(!enabled||!active)throw new Error('PAUSE_NATIVE_NOT_PAUSED');
    const identity=active,gen=generation;
    if(heartbeat!==null){clearInterval(heartbeat);heartbeat=null;}
    await requestAck('RESUME',identity,identity.seq);
    if(gen!==generation)throw cancelled();
    active=null;
  }
  function receive(raw){
    const m=/^GP_ROUTE_PAUSE_V1 (PAUSED|RESUMED) nonce=([0-9a-f]{32}) attempt=([1-9][0-9]*) seq=([1-9][0-9]*)$/.exec(raw);
    if(!m||!pending||pending.gen!==generation)return;
    const a=Number(m[3]),s=Number(m[4]);
    if(m[1]!==pending.expected||m[2]!==pending.identity.nonce||
       !Number.isSafeInteger(a)||a!==pending.identity.attempt||
       !Number.isSafeInteger(s)||s!==pending.seq)return;
    const p=pending;pending=null;clearTimeout(p.timer);p.resolve();
  }
  return {begin,cancel,pause,resume,receive};
})();
if(window.WebeeBlocksExecutionObserver &&
   typeof window.WebeeBlocksExecutionObserver.create==='function'){
  const originalCreate=window.WebeeBlocksExecutionObserver.create;
  window.WebeeBlocksExecutionObserver.create=function(workspace,callbacks){
    const previousBegin=callbacks.onBegin,previousFinish=callbacks.onFinish;
    callbacks.onBegin=function(event){
      routeNativePause.begin(event&&event.enabled===true);
      if(typeof previousBegin==='function')previousBegin(event);
    };
    callbacks.onFinish=function(event){
      routeNativePause.cancel();
      if(typeof previousFinish==='function')previousFinish(event);
    };
    async function reportFailure(callback){
      try{return await callback();}
      catch(error){
        // The Runtime execution owner performs STOP and retains its unknown
        // outcome fence. A cancelled/late observer must never send another STOP.
        throw Object.assign(new Error(error && error.message ? error.message : String(error)),
          {code:'NATIVE_DEBUG_UNCONFIRMED',cause:error});
      }
    }
    callbacks.beforePause=function(){return reportFailure(routeNativePause.pause);};
    callbacks.beforeResume=function(){return reportFailure(routeNativePause.resume);};
    return originalCreate(workspace,callbacks);
  };
}

const OriginalBackend=WebeeBlocksWwiBackend;
window.WebeeBlocksWwiBackend=function(robotWindow,options){
 // A stale localhost cache can serve another 200/JS asset in place of
 // activity_contract.js. Runtime READY alone must not enable a pupil flight.
 const contract=window.WebeeBlocksActivityContract;
 if (!contract || typeof contract.execute!=='function' ||
     typeof contract.preflightWorkspace!=='function' ||
     typeof contract.applyFieldBounds!=='function') {
  const error=new Error('Module Blockly activity_contract.js absent ou invalide : vérifier le cache et le paquet Grand Prix.');
  error.code='BLOCKLY_ASSET_MISMATCH';
  throw error;
 }
 const backend=new OriginalBackend(robotWindow,
   // An acknowledged physical TAKEOFF may complete after 35 s wall-clock on
   // slower R2025a hosts. This is NOT the 210 s simulated mission deadline.
   // Only this simulated route opts into the bounded 90 s TAKEOFF response
   // window; STOP/RESET/LAND, admission and real flight remain unchanged.
   Object.assign({},options,{simulationScenes:false,simulationAdmission:true,
     routeTakeoffTimeoutMs:90000}));
 // Only this simulated Grand Prix host recognizes read-only clock notifications.
 // They are never Runtime v2 responses, commands, mission outcomes or flight data.
 if (backend && typeof backend.handleMessage==='function') {
  const receive=backend.handleMessage.bind(backend);
  backend.handleMessage=function(message) {
   if(typeof message==='string' && message.indexOf('GP_ROUTE_PAUSE_V1 ')===0){
    routeNativePause.receive(message);return true;
   }
   if (typeof message==='string' && message.indexOf('GP_ROUTE_FPS_V1 ')===0) {
    window.dispatchEvent(new CustomEvent('webeeblocks-gp-fps-response',{detail:{raw:message}}));
    return true;
   }
   if (typeof message==='string' && message.indexOf('GP_ROUTE_CLOCK_V1 ')===0) {
    window.dispatchEvent(new CustomEvent('webeeblocks-route-native-clock',{detail:{raw:message}}));
    return true;
   }
   return receive(message);
  };
 }
 return backend;
};
// Preserve the session factory on the decorated route constructor.
window.WebeeBlocksWwiBackend.createDocumentSession=OriginalBackend.createDocumentSession;
const originalOutcome=window.WebeeBlocksRuntimeOutcome;
function describeOutcome(outcome) {
  const context=window.WebeeBlocksClassroomContexts;
  if(!outcome || context?.choice?.activity!==0)return outcome;
  if(outcome.status==='achieved')
    return Object.assign({},outcome,{state:'TERMINÉ',detail:'Programme exécuté — drone posé'});
  if(outcome.status==='interrupted')
    return Object.assign({},outcome,{state:'ARRÊTÉ',detail:'Vol interrompu'});
  if(outcome.status==='not-achieved')
    return Object.assign({},outcome,{state:'ARRÊTÉ',detail:outcome.detail.replace('Mission non accomplie','Fin sûre du vol non confirmée').replace('Sortie de piste','Limite du terrain dépassée').replace('Atterrissage non validé : vérifie le centrage et le bon damier','Atterrissage stable non confirmé')});
  return outcome;
}
window.WebeeBlocksRuntimeOutcome=Object.assign({},originalOutcome,{
 async evaluateMission(...args){return describeOutcome(await originalOutcome.evaluateMission(...args));},
 async readMissionFailure(...args){return describeOutcome(await originalOutcome.readMissionFailure(...args));},
 classify(error){
  return error&&error.code==='TIME_LIMIT'?{state:'ARRÊTÉ',detail:window.WebeeBlocksClassroomContexts?.choice?.activity===0?'Vol interrompu — fin du vol non confirmée':'Vol interrompu — résultat de mission non confirmé',machineCode:'TIME_LIMIT'}:originalOutcome.classify(error);
 }
});
// This isolated profile makes a real unexpected GUI error observable on the
// existing debug row. Runtime/mission verdicts and the generic pupil status
// remain unchanged; the deferred write runs after the interpreter's onFinish.
if (typeof window.addEventListener === 'function') {
 window.addEventListener('webeeblocks-runtime-v2-diagnostic', function(event) {
  const detail = event && event.detail;
  if (!detail || detail.studentState !== 'ERREUR') return;
  const code = typeof detail.machineCode === 'string'
    ? detail.machineCode.replace(/\s+/g, ' ').trim().slice(0, 40) : '';
  const message = typeof detail.technicalMessage === 'string'
    ? detail.technicalMessage.replace(/\s+/g, ' ').trim().slice(0, 240) : '';
  const diagnostic = 'Diagnostic : ' + (code ? code + ' — ' : '') +
    (message || 'erreur technique sans message');
  Promise.resolve().then(function() {
   const state = document.getElementById('runtimeState');
   const output = document.getElementById('debugState');
   if (state && state.textContent === 'ERREUR' && output)
    output.textContent = diagnostic;
  });
 });
}

// Read-only Grand Prix route clock. The native ELAPSED command observes Webots
// time since admitted TAKEOFF; it is never an outcome, oracle or deadline source.
(function installRouteClock() {
  if (typeof window.addEventListener !== 'function') return;
  var element = null, interval = null, generation = 0;
  var running = false, pending = false, last = null;
  // Per-run unpredictable nonce: a delayed notification from an earlier
  // STOP/RESET/attempt must never be attached to a new student run.
  var clockNonce = null, clockAttempt = null;
  window.WebeeBlocksRouteClockBinding=function(){
    if(!running||clockAttempt===null||!clockNonce)return null;
    return {nonce:clockNonce,attempt:clockAttempt};
  };
  function newNonce() {
    if (!window.crypto || typeof window.crypto.getRandomValues!=='function') return null;
    var raw=new Uint8Array(16);window.crypto.getRandomValues(raw);
    return Array.from(raw,function(n){return n.toString(16).padStart(2,'0');}).join('');
  }
  function subscribe() {
    if (!running || !clockNonce || clockAttempt!==null) return;
    var backend=window.runtimeBackend;
    if (!backend || !backend.ready || !backend.robotWindow ||
        typeof backend.robotWindow.send!=='function') return;
    try { backend.robotWindow.send('GP_ROUTE_CLOCK_V1 SUBSCRIBE nonce='+clockNonce); }
    catch (error) {
      if (!error || error.code !== 'TRANSPORT_CLOSED') throw error;
      finish(); // The transport owner will publish the terminal Runtime state.
    }
  }
  function mount() {
    if (!element && typeof document !== 'undefined' && document &&
        typeof document.getElementById === 'function' &&
        typeof document.createElement === 'function') {
      var panel = document.getElementById('observationReadouts');
      if (panel) {
        element = document.createElement('div');
        element.id = 'grandPrixElapsedClock';
        element.setAttribute('aria-live', 'off');
        element.style.fontVariantNumeric = 'tabular-nums';
        element.style.whiteSpace = 'nowrap';
        panel.appendChild(element);
      }
    }
    return !!element;
  }
  function format(seconds) {
    var whole = Math.floor(seconds + 1e-9); // Native Webots elapsed; never extrapolate from wall time.
    return String(Math.floor(whole / 60)).padStart(2, '0') + 'min ' +
      String(whole % 60).padStart(2, '0') + 's';
  }
  function face(value) { return format(value === null ? 0 : value) + ' / 03min 30s'; }
  function show(text) {
    if (mount()) element.textContent = text;
  }
  function empty() { show(face(null)); }
  function clear() {
    generation += 1;
    running = false;
    pending = false;
    if (interval !== null) window.clearInterval(interval);
    interval = null;
    clockNonce=null;clockAttempt=null;
  }
  function reset() {
    clear();
    last = null;
    empty();
  }
  function finish() {
    clear();
    show(face(last));
  }
  function sample() {
    // Once native ticks are bound, do not overwrite their per-simulation-second
    // cadence with slower one-second wall-clock observations.
    if (!running || pending || clockAttempt!==null) return;
    var backend = window.runtimeBackend;
    if (!backend || !backend.ready || typeof backend.readElapsedTime !== 'function') {
      if (last !== null) show(face(last));
      return;
    }
    var bound = generation;
    pending = true;
    Promise.resolve().then(function() { return backend.readElapsedTime(); }).then(function(seconds) {
      // An ELAPSED fallback launched before the native ACK may resolve late.
      // Once bound, only the native simulated-second stream owns the display.
      if (bound !== generation || !running || clockAttempt!==null) return;
      if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds < 0 ||
          (last !== null && seconds < last)) {
        show(face(last));
        return;
      }
      last = seconds;
      show(face(seconds));
    }, function() {
      if (bound !== generation || !running || clockAttempt!==null) return;
      // TIME_UNAVAILABLE is expected before TAKEOFF completes and after LAND.
      show(face(last));
    }).finally(function() {
      if (bound === generation) pending = false;
    });
  }
  function start() {
    if (running) return;
    reset();
    running = true;
    clockNonce=newNonce();
    subscribe();
    if (!running) return;
    sample();
    interval = window.setInterval(function() {
      subscribe();
      sample();
    }, 1000); // Bounded fallback while native subscription is unavailable.
  }
  window.addEventListener('webeeblocks-route-native-clock', function(event) {
    var raw=event && event.detail && event.detail.raw;
    if (!running || !clockNonce || typeof raw!=='string') return;
    var ack=/^GP_ROUTE_CLOCK_V1 ACK nonce=([0-9a-f]{32}) attempt=([1-9][0-9]*)$/.exec(raw);
    if (ack) {
      var attempt=Number(ack[2]);
      if (ack[1]===clockNonce && Number.isSafeInteger(attempt))
        clockAttempt=attempt;
      return;
    }
    var tick=/^GP_ROUTE_CLOCK_V1 TICK nonce=([0-9a-f]{32}) attempt=([1-9][0-9]*) seconds=(0|[1-9][0-9]*)$/.exec(raw);
    if (!tick || tick[1]!==clockNonce || clockAttempt===null ||
        Number(tick[2])!==clockAttempt) return;
    var second=Number(tick[3]);
    if (!Number.isSafeInteger(second) || second<0 || second>210 ||
        (last!==null && second<last)) return;
    last=second;
    show(face(second));
  });
  window.addEventListener('webeeblocks-ui-ready', empty);
  window.addEventListener('webeeblocks-runtime-v2', function(event) {
    var state = event && event.detail && event.detail.state;
    if (state === 'EXÉCUTION') start();
    else if (state === 'PRÊT' || state === 'INITIALISATION' || state === 'RÉINITIALISATION') reset();
    else if (state) finish();
  });
})();

})();
