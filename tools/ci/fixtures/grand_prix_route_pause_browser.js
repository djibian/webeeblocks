/* TEST-ONLY: appended to a temporary byte-identical Grand Prix Route HTML copy.
 * Uses the real Webots RobotWindow, real Blockly interpreter/debug controls,
 * production route backend, native clock and real flight controller.
 * Never loaded from the shipped route UI; never supplies native success.
 */
(function () {
  'use strict';
  // A second real, same-origin Robot Window loads the normal product. Force
  // its Qt fallback before load, but do not run a second copy of this driver.
  if(location.hash==='#qualification-second-document') {
    window.showSaveFilePicker=window.showOpenFilePicker=undefined;
    return;
  }
  const endpoint = 'http://127.0.0.1:__TRACE_PORT__/trace';
  // This build-time replacement applies only to the temporary CI page, never
  // the shipped student UI. The second native run deliberately loses Chrome.
  const nativeWindowLossProbe = '__WINDOW_LOSS_MODE__' === 'true';
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  // Preserve browser observation order at the durable host journal. The host
  // fsyncs each event before answering; independent POSTs can arrive out of
  // order (including PASS before a required predecessor). Native callbacks
  // remain non-blocking; missing observations still fail the host oracle.
  let traceTail = Promise.resolve();
  let traceSequence = 0;
  function record(stage, value) {
    const event = JSON.stringify({schema:'gp-route-native-pause-browser-v1',
      stage, seq:traceSequence++, wall_ms:Math.round(performance.now()), value:value===undefined?null:value});
    traceTail = traceTail.then(()=>fetch(endpoint, {method:'POST',mode:'no-cors',
      headers:{'Content-Type':'text/plain'},body:event,keepalive:true})).catch(()=>{});
  }
  async function until(check, limitMs, failure) {
    const stop=Date.now()+limitMs;
    while(Date.now()<stop) {
      const value=check();
      if(value) return value;
      await delay(100);
    }
    throw Error(failure || 'BROWSER_PROBE_TIMEOUT');
  }
  let pauseCount=0;
  let resumeCount=0;
  let nativePauseCount=0;
  let nativeResumeCount=0;
  let takeoffRequestId=null;
  let resetRequestId=null,resetStarted=false,resetDiagnostic=null;
  let stopIssued=false,landAckCount=0,landAckInvalid=false;
  window.addEventListener('webeeblocks-debug-paused', function() {
    pauseCount++;
    record('UI_PAUSED',pauseCount);
  });
  window.addEventListener('webeeblocks-debug-resumed', function() {
    resumeCount++;
    record('UI_RESUMED',resumeCount);
  });
  function refusedDocumentSnapshot(other) {
    const d=other.document;
    const rw=other.robotWindow;
    return {
      refusal:rw && rw.transportFailureCode,
      closed:!!(rw && rw.transportClosed),
      backendAbsent:other.runtimeBackend===null,
      state:d.getElementById('runtimeState').textContent,
      explicitRefusal:d.getElementById('runtimeDetail').textContent.includes('déjà utilisée par un autre document'),
      runDisabled:d.getElementById('submit').disabled,
      resetDisabled:d.getElementById('resetSimulation').disabled,
      filesUnavailable:d.body.dataset.projectFileMode==='unavailable',
      openDisabled:d.getElementById('projectOpen').disabled,
      saveDisabled:d.getElementById('projectSave').disabled,
      saveAsDisabled:d.getElementById('projectSaveAs').disabled,
      editable:!!other.workspace && !other.workspace.isReadOnly() && !d.getElementById('blocklyDiv').inert,
      filePending:other.runtimeProjectPending===true
    };
  }
  function requireRefusedDocument(snapshot) {
    if(snapshot.refusal!=='DOCUMENT_IN_USE' || snapshot.state!=='ERREUR' ||
       snapshot.filePending!==false ||
       !['closed','backendAbsent','explicitRefusal','runDisabled','resetDisabled',
         'filesUnavailable','openDisabled','saveDisabled','saveAsDisabled','editable']
         .every(key=>snapshot[key]===true))
      throw Error('SECOND_DOCUMENT_NOT_EXCLUSIVELY_REFUSED '+JSON.stringify(snapshot));
  }
  async function recoverRefusedDocument(other, block) {
    const d=other.document;
    const button=d.getElementById('projectRecover');
    const dialog=d.getElementById('projectRecoveryDialog');
    const text=d.getElementById('projectRecoveryText');
    if(button.hidden || button.disabled || dialog.open || text.value!=='' ||
       other.WebeeBlocksProjectManager)
      throw Error('REFUSED_DOCUMENT_RECOVERY_NOT_AVAILABLE');
    const before=JSON.stringify(other.Blockly.serialization.workspaces.save(other.workspace));
    button.click();
    const recovered=text.value;
    if(!dialog.open || !text.readOnly || typeof recovered!=='string' || !recovered)
      throw Error('REFUSED_DOCUMENT_RECOVERY_NOT_PRESENTED');
    const project=other.WebeeBlocksProjectFiles.parseProject(recovered);
    if(project.activity.id!==other.runtimeProfile.id ||
       JSON.stringify(project.workspace)!==before ||
       JSON.stringify(other.Blockly.serialization.workspaces.save(other.workspace))!==before)
      throw Error('REFUSED_DOCUMENT_RECOVERY_CHANGED_WORKSPACE');
    dialog.close();
    await until(()=>text.value==='',2000,'REFUSED_DOCUMENT_RECOVERY_NOT_CLEARED');
    if(other.WebeeBlocksProjectManager || other.runtimeProjectPending ||
       Number(block.getFieldValue('NUM'))!==0.6)
      throw Error('REFUSED_DOCUMENT_RECOVERY_CHANGED_AUTHORITY');
    return {recoveryText:recovered,recoveryBlockId:block.id};
  }
  async function openRefusedDocument(backend, stage) {
    // Same native process and robot, fresh real product document and socket.
    // No replacement controller, backend, transport or ACK.
    const frame=document.createElement('iframe');
    frame.src=location.href.split('#')[0]+'#qualification-second-document';
    frame.style.cssText='position:absolute;left:-10000px;width:900px;height:700px';
    document.body.appendChild(frame);
    await until(()=>{
      const candidate=frame.contentWindow;
      return candidate && candidate.robotWindow && candidate.robotWindow.transportClosed &&
        candidate.workspace && candidate.document.body.dataset.projectFileMode==='unavailable' &&
        candidate.runtimeBackend===null;
    },65000,'REAL_DOCUMENT_REFUSAL_NOT_OBSERVED '+stage);
    const other=frame.contentWindow;
    const snapshot=refusedDocumentSnapshot(other);
    requireRefusedDocument(snapshot);
    const block=other.workspace.newBlock('math_number');
    block.initSvg();block.render();
    block.setFieldValue('0.6','NUM');
    if(Number(block.getFieldValue('NUM'))!==0.6 ||
       !backend.ready || backend.robotWindow.transportClosed)
      throw Error('REFUSED_DOCUMENT_EDIT_OR_FIRST_AUTHORITY_LOST '+stage);
    Object.assign(snapshot,await recoverRefusedDocument(other,block));
    requireRefusedDocument(refusedDocumentSnapshot(other));
    record(stage,snapshot);
    return {other,block};
  }
  async function requireStillRefused(doc, backend, stage) {
    const snapshot=refusedDocumentSnapshot(doc.other);
    requireRefusedDocument(snapshot);
    if(Number(doc.block.getFieldValue('NUM'))!==0.6 ||
       !backend.ready || backend.robotWindow.transportClosed)
      throw Error('EXCLUSIVITY_OR_REFUSED_DOCUMENT_LOST_AFTER_RESET '+stage);
    Object.assign(snapshot,await recoverRefusedDocument(doc.other,doc.block));
    requireRefusedDocument(refusedDocumentSnapshot(doc.other));
    record(stage,snapshot);
  }
  async function experiment() {
    await until(()=>window.runtimeBackend && window.runtimeBackend.ready &&
      window.runtimeDebug && window.workspace &&
      document.getElementById('runtimeState').textContent==='PRÊT',65000,
      'REAL_GRAND_PRIX_BROWSER_NOT_READY');
    record('REAL_UI_READY', {nativePauseGated:window.runtimeDebug.nativePauseGated,
      activity:window.runtimeProfile && window.runtimeProfile.id});
    if(!window.runtimeDebug.nativePauseGated ||
       window.runtimeProfile.id!=='progression-grand-prix-route-v2')
      throw Error('ROUTE_NATIVE_DEBUG_NOT_BOUND');
    const backend=window.runtimeBackend;
    let second=null, pausedDocument=null;
    if(!nativeWindowLossProbe)
      second=await openRefusedDocument(backend,'SECOND_DOCUMENT_REFUSED');
    const realSend=backend.robotWindow.send.bind(backend.robotWindow);
    backend.robotWindow.send=function(message) {
      const m=typeof message==='string' &&
        /^WEBEEBLOCKS_RUNTIME_V2 REQUEST ([1-9][0-9]*) TAKEOFF(?:\s|$)/.exec(message);
      if(m) {
        takeoffRequestId=Number(m[1]);
        record('TAKEOFF_REQUEST_SENT', {id:takeoffRequestId,
          pendingBeforeSend:!!backend.pending[takeoffRequestId]});
      }
      const reset=typeof message==='string' &&
        /^WEBEEBLOCKS_RUNTIME_V2 REQUEST ([1-9][0-9]*) RESET(?:\s|$)/.exec(message);
      if(reset) {
        resetRequestId=Number(reset[1]);
        record('RESET_NATIVE_REQUEST_SENT', {id:resetRequestId,
          pendingBeforeSend:!!backend.pending[resetRequestId]});
      }
      return realSend(message);
    };
    const original=backend.handleMessage.bind(backend);
    backend.handleMessage=function(message) {
      const reply=typeof message==='string' &&
        /^WEBEEBLOCKS_RUNTIME_V2 RESPONSE ([1-9][0-9]*) (OK|ERR\b.*)/.exec(message);
      if(reply && Number(reply[1])===takeoffRequestId) {
        record('TAKEOFF_NATIVE_RESPONSE_RECEIVED', {id:takeoffRequestId,
          raw:message.slice(0,240),pendingAtArrival:!!backend.pending[takeoffRequestId],
          runtimeRunning:window.runtimeRunning===true});
      }
      if(reply && resetRequestId!==null && Number(reply[1])===resetRequestId) {
        record('RESET_NATIVE_RESPONSE_RECEIVED', {id:resetRequestId,
          raw:message.slice(0,240),pendingAtArrival:!!backend.pending[resetRequestId]});
      }
      // Reserved native independent LAND completion. Observe before the
      // ordinary backend processes the unsolicited reply; do not resolve a
      // request, manufacture an ACK or change any product state.
      if(typeof message==='string' &&
         /^WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2147483646(?:\s|$)/.test(message)) {
        landAckCount++;
        const observed={raw:message,afterStop:stopIssued,
          pendingAtArrival:!!backend.pending[2147483646],beforeReset:!resetStarted};
        if(message!=='WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2147483646 OK' ||
           !observed.afterStop || observed.pendingAtArrival || !observed.beforeReset ||
           landAckCount!==1) landAckInvalid=true;
        record('NATIVE_LAND_ACK_BEFORE_RESET',observed);
      }
      if(typeof message==='string' && message.indexOf('GP_ROUTE_PAUSE_V1 ')===0) {
        const m=/^GP_ROUTE_PAUSE_V1 (PAUSED|RESUMED) nonce=([0-9a-f]{32}) attempt=([1-9][0-9]*) seq=([1-9][0-9]*)$/.exec(message);
        if(!m) record('NATIVE_MALFORMED_ACK',message);
        else if(m[1]==='PAUSED') {
          nativePauseCount++;record('NATIVE_PAUSED',message);
        } else {
          nativeResumeCount++;record('NATIVE_RESUMED',message);
        }
      }
      return original(message);
    };
    window.addEventListener('webeeblocks-runtime-v2-diagnostic', function(event) {
      if(!resetStarted)return;
      const detail=event&&event.detail||{};
      resetDiagnostic={studentState:detail.studentState||null,
        machineCode:detail.machineCode||null,
        technicalMessage:detail.technicalMessage||null};
      record('RESET_UI_DIAGNOSTIC',resetDiagnostic);
    });
    function resetSnapshot(button) {
      return {runtimeState:document.getElementById('runtimeState').textContent,
        debugState:document.getElementById('debugState').textContent,
        runtimeRunning:window.runtimeRunning===true,
        runtimeTerminal:window.runtimeTerminal===true,
        runtimeResetPending:window.runtimeResetPending===true,
        runtimeStopPending:window.runtimeStopPending===true,
        runtimeOutcomePending:window.runtimeOutcomePending===true,
        backendReady:backend.ready===true,
        backendSimulationStopped:backend.simulationStopped===true,
        resetDisabled:button.disabled,resetHidden:button.hidden,
        pendingIds:Object.keys(backend.pending||{}),resetRequestId};
    }
    const root=window.workspace;
    root.clear();
    const takeoff=root.newBlock('webeeblocks_v2_takeoff');
    const height=root.newBlock('math_number');
    height.setFieldValue('0.4','NUM');
    takeoff.getInput('HEIGHT').connection.connect(height.outputConnection);
    const speed=root.newBlock('webeeblocks_v2_speed');
    const land=root.newBlock('webeeblocks_v2_land');
    takeoff.nextConnection.connect(speed.previousConnection);
    speed.nextConnection.connect(land.previousConnection);
    for(const block of [takeoff,height,speed,land]) {
      block.initSvg();block.render();
    }
    document.getElementById('stepMode').checked=true;
    record('BLOCKLY_PROGRAM_BUILT', {blocks:root.getAllBlocks(false).map(b=>b.type)});
    document.getElementById('submit').click();
    await until(()=>pauseCount===1 && nativePauseCount===1,75000,
      'FIRST_NATIVE_PAUSE_BEFORE_TAKEOFF_NOT_ACKED');
    if(window.runtimeRunning!==true || window.runtimeDebug.waiter.ready!==true)
      throw Error('FIRST_PAUSE_NOT_GATED');
    record('BEFORE_TAKEOFF_PAUSED');
    await delay(1350); // Wall time passes while physics must remain frozen.
    document.getElementById('stepNext').click();
    await until(()=>nativeResumeCount===1 && resumeCount===1,65000,
      'FIRST_NATIVE_POSITIVE_STEP_RESUME_MISSING');
    record('BEFORE_TAKEOFF_RESUMED');
    // The 35 s UI request budget is separate from the 210 s Webots mission
    // clock. If the interpreter fails, retain a short observation window for
    // any *late* native TAKEOFF ACK before refusing the missing second pause.
    let terminalSince=null;
    await until(()=>{
      if(pauseCount===2 && nativePauseCount===2)return true;
      if(window.runtimeRunning!==true){
        if(terminalSince===null){
          terminalSince=Date.now();
          record('PROGRAM_ENDED_BEFORE_SECOND_PAUSE', {
            runtimeState:document.getElementById('runtimeState').textContent,
            debugState:document.getElementById('debugState').textContent,
            requestId:takeoffRequestId,
            requestPending:takeoffRequestId!==null && !!backend.pending[takeoffRequestId],
            nativePauseCount,nativeResumeCount});
        }
        if(Date.now()-terminalSince>=22000){
          record('TAKEOFF_ACK_DIAGNOSTIC_CLOSED', {
            requestId:takeoffRequestId,
            requestPending:takeoffRequestId!==null && !!backend.pending[takeoffRequestId],
            runtimeState:document.getElementById('runtimeState').textContent});
          throw Error('PROGRAM_ENDED_WITHOUT_SECOND_NATIVE_PAUSE');
        }
      }
      return false;
    },90000,'INFLIGHT_NATIVE_PAUSE_NOT_ACKED');
    if(nativeWindowLossProbe) {
      // Host CI will terminate the *actual* Chrome process after this fsynced
      // event. No synthetic STOP, RESUME, PING loss or controller hook is sent.
      // The native 15s wall-clock watchdog must unpause and LAND independently.
      record('NATIVE_WINDOW_LOSS_READY', {
        nativePauseCount,nativeResumeCount,
        runtimeRunning:window.runtimeRunning===true,
        paused:window.runtimeDebug.waiter &&
          window.runtimeDebug.waiter.ready===true
      });
      return; // Keep the live native PAUSE and browser heartbeat until killed.
    }
    const elapsedA=await backend.readElapsedTime();
    record('FROZEN_CLOCK_START',elapsedA);
    // DISCOVER from a fresh real Robot Window must be refused by the PAUSE
    // pump itself, not just by the ordinary flight-loop broker.
    pausedDocument=await openRefusedDocument(backend,'PAUSED_DOCUMENT_REFUSED');
    if(pausedDocument.other===second.other ||
       pausedDocument.other.robotWindow===second.other.robotWindow ||
       nativePauseCount!==2 || nativeResumeCount!==1 ||
       window.runtimeRunning!==true || window.runtimeDebug.waiter.ready!==true)
      throw Error('PAUSED_DOCUMENT_NOT_FRESH_OR_PAUSE_LOST');
    await delay(1600);
    const elapsedB=await backend.readElapsedTime();
    record('FROZEN_CLOCK_END',elapsedB);
    if(!Number.isFinite(elapsedA)||elapsedA<0||
       elapsedB!==elapsedA) throw Error('NATIVE_CLOCK_MOVED_WHILE_PAUSED');
    if(window.runtimeDebug.waiter.ready!==true)
      throw Error('UI_PAUSE_NOT_READY');
    document.getElementById('stepNext').click();
    await until(()=>nativeResumeCount===2 && resumeCount===2,65000,
      'SECOND_NATIVE_RESUME_AFTER_POSITIVE_STEP_MISSING');
    record('INFLIGHT_RESUMED');
    await until(()=>pauseCount===3 && nativePauseCount===3,120000,
      'SECOND_INFLIGHT_PAUSE_NOT_ACKED');
    record('STOP_WHILE_TRULY_PAUSED');
    stopIssued=true;
    document.getElementById('submit').click(); // Real STOP, not synthetic RESUME.
    await until(()=>window.runtimeRunning===false,120000,
      'STOP_DID_NOT_RELEASE_INTERPRETER');
    record('STOP_RELEASED',{runtimeState:document.getElementById('runtimeState').textContent,
      resumeCount, nativeResumeCount});
    if(nativeResumeCount!==2)throw Error('STOP_WRONGLY_RESUMED_BLOCKLY');
    // Strict UI RESET: never bypass the normal landing precondition.
    const resetButton=document.getElementById('resetSimulation');
    // STOP on the paused, airborne 0.4 m witness does not certify ground.
    // Wait for the real independent LAND ACK and the ordinary UI gate in
    // the existing bounded STOP recovery window. No retry or synthetic RESET.
    await until(()=>{
      if(landAckInvalid) throw Error('INVALID_NATIVE_LAND_ACK_BEFORE_RESET');
      return landAckCount===1 && !resetButton.disabled && !resetButton.hidden;
    },120000,'NATIVE_LAND_OR_RESET_GATE_NOT_CONFIRMED_AFTER_STOP');
    record('RESET_BEFORE_CLICK',resetSnapshot(resetButton));
    if(resetButton.disabled||resetButton.hidden)
      throw Error('RESET_BECAME_UNAVAILABLE_BEFORE_CLICK');
    let resetObserved=false,resetBackendError=null;
    const realReset=backend.resetSimulation.bind(backend);
    backend.resetSimulation=function() {
      record('RESET_BACKEND_INVOKED',resetSnapshot(resetButton));
      let task;
      try {task=realReset();}
      catch(error) {
        resetBackendError={code:error&&error.code||null,message:String(error)};
        record('RESET_BACKEND_SYNC_ERROR',resetBackendError);
        throw error;
      }
      return task.then(function(value) {
        record('RESET_BACKEND_RESOLVED',resetSnapshot(resetButton));return value;
      },function(error) {
        resetBackendError={code:error&&error.code||null,
          message:error&&error.message||String(error)};
        record('RESET_BACKEND_REJECTED',resetBackendError);
        throw error;
      });
    };
    window.addEventListener('webeeblocks-runtime-v2-reset',()=>{resetObserved=true;},{once:true});
    resetStarted=true;
    resetButton.click();
    record('RESET_CLICKED',resetSnapshot(resetButton));
    await until(()=>{
      if(resetObserved)return true;
      if(resetBackendError||resetDiagnostic) {
        record('RESET_REFUTED', {backendError:resetBackendError,
          uiDiagnostic:resetDiagnostic,state:resetSnapshot(resetButton)});
        throw Error('NATIVE_STRICT_RESET_REJECTED');
      }
      return false;
    },180000,'NATIVE_STRICT_RESET_NOT_CONFIRMED');
    record('RESET_CONFIRMED',{state:document.getElementById('runtimeState').textContent,
      nativeResumeCount});
    if(document.getElementById('runtimeState').textContent!=='PRÊT')
      throw Error('RESET_NOT_READY');
    if(second) {
      // Neither refused document acquired authority or lost its own edit.
      await requireStillRefused(second,backend,'SECOND_DOCUMENT_STILL_REFUSED');
      await requireStillRefused(pausedDocument,backend,'PAUSED_DOCUMENT_STILL_REFUSED');
    }
    record('PASS');
  }
  experiment().catch(function(error) {
    record('FAIL',{message:String(error),stack:String(error.stack||'').slice(0,1600)});
  });
})();
