'use strict';
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const WwiBackend = require('../../plugins/robot_windows/blockly/webeeblocks/wwi_backend.js');
const WwiProjectFileTransport = require('../../plugins/robot_windows/blockly/webeeblocks/project_file_wwi_transport.js');

async function testBackendReadyHandshake() {
  const sent = [];
  const backend = new WwiBackend({send: message => sent.push(String(message))}, {timeoutMs: 1000});

  const first = backend.waitUntilReady();
  const second = backend.waitUntilReady();
  assert.deepStrictEqual(sent, ['WEBEEBLOCKS_RUNTIME_V2 HELLO'],
    'concurrent readiness waiters must share one non-effect liveness probe');
  assert.strictEqual(backend.readyWaiters.length, 2);

  assert.strictEqual(backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY HELLO'), true);
  await Promise.all([first, second]);
  assert.strictEqual(backend.ready, true);
  assert.strictEqual(backend.readyWaiters.length, 0);

  const sentBeforeReadyNoop = sent.length;
  await backend.waitUntilReady();
  assert.strictEqual(sent.length, sentBeforeReadyNoop,
    'already-ready backend must not emit a new liveness probe');
}

async function testHelloReplyDoesNotForgeRestart() {
  const prefix = 'WEBEEBLOCKS_RUNTIME_V2 ';
  for (const replyBeforeAck of [true, false]) {
    const sent = [];
    const backend = new WwiBackend({send:m=>sent.push(m)}, {
      simulationScenes:true, simulationReset:true, timeoutMs:1000
    });
    backend.handleMessage(prefix + 'READY HELLO');
    assert.strictEqual(backend.ready, false, 'unsolicited liveness reply created readiness');
    const ready = backend.waitUntilReady();
    backend.handleMessage(prefix + 'READY');
    await ready;
    const epoch = backend.timeObservationEpoch;
    const scene = backend.prepareActivity({id:'progression-sequence-v1', runtime:{scene:'sequence-v1'}});
    const request = sent[1].match(/REQUEST (\d+) SCENE sequence-v1 ([0-9a-f]{64})$/);
    assert(request);
    if (replyBeforeAck) backend.handleMessage(prefix + 'READY HELLO');
    backend.handleMessage(prefix + 'RESPONSE ' + request[1] + ' SCENE_OK ' + request[2]);
    if (!replyBeforeAck) backend.handleMessage(prefix + 'READY HELLO'); // .then still queued
    await scene;
    assert.strictEqual(backend.sceneIdentity, 'sequence-v1');
    assert.strictEqual(backend.timeObservationEpoch, epoch);

    const range = backend.readRange('front');
    backend.handleMessage(prefix + 'READY HELLO');
    backend.handleMessage(prefix + 'RESPONSE 2 VALUE 0.5');
    assert.strictEqual(await range, 0.5, 'liveness cancelled an ordinary pending request');
    const revoked = assert.rejects(backend.readRange('front'), e=>e.code==='RESET_CANCELLED');
    backend.handleMessage(prefix + 'READY'); // genuine process-start signal still revokes
    backend.handleMessage(prefix + 'READY HELLO');
    backend.handleMessage(prefix + 'RESPONSE 3 VALUE 0.5');
    await revoked;
    assert.strictEqual(backend.sceneIdentity, null);
    assert.strictEqual(backend.timeObservationEpoch, epoch + 1);

    const reset = backend.resetSimulation();
    backend.handleMessage(prefix + 'READY HELLO');
    assert.strictEqual(backend.ready, false, 'late liveness reply completed a pending RESET');
    backend.handleMessage(prefix + 'RESPONSE 4 OK');
    await reset;
  }
}

async function testBackendResetContract() {
  const sent = [];
  const backend = new WwiBackend({send: message => sent.push(String(message))}, {
    timeoutMs: 1000,
    simulationDebug: true,
    simulationReset: true
  });

  backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY');
  assert.strictEqual(backend.ready, true);
  assert.strictEqual(backend.capabilities.simulationReset, true);

  const oldRequest = backend.move('forward', 0.2).then(
    () => { throw new Error('old request unexpectedly resolved'); },
    error => error
  );
  assert.match(sent[0], / REQUEST 1 MOVE forward /);
  assert.strictEqual(Object.keys(backend.pending).length, 1);

  const reset = backend.resetSimulation();
  const cancelled = await oldRequest;
  assert.strictEqual(cancelled.code, 'RESET_CANCELLED');
  assert.strictEqual(backend.ready, false);
  assert.strictEqual(Object.keys(backend.pending).length, 1);
  assert.match(sent[1], / REQUEST 2 RESET$/);

  // A response from the pre-reset generation must be harmless.
  backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 1 OK');
  assert.strictEqual(Object.keys(backend.pending).length, 1);
  assert.strictEqual(backend.ready, false);

  backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2 OK');
  await reset;
  assert.strictEqual(backend.ready, true);
  assert.strictEqual(Object.keys(backend.pending).length, 0);

  // A bounded native reset failure must leave the browser backend retryable.
  const timedOutReset = backend.resetSimulation().then(
    () => { throw new Error('timed-out reset unexpectedly resolved'); },
    error => error
  );
  assert.match(sent[2], / REQUEST 3 RESET$/);
  backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 3 ERR RESET_TIMEOUT');
  const resetError = await timedOutReset;
  assert.strictEqual(resetError.code, 'RESET_TIMEOUT');
  assert.strictEqual(backend.ready, true);
  assert.strictEqual(Object.keys(backend.pending).length, 0);

  const retryReset = backend.resetSimulation();
  assert.match(sent[3], / REQUEST 4 RESET$/);
  backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 4 OK');
  await retryReset;
  assert.strictEqual(backend.ready, true);
  assert.strictEqual(Object.keys(backend.pending).length, 0);

  const physical = new WwiBackend({send: () => {}}, {timeoutMs: 1000});
  assert.notStrictEqual(physical.capabilities.simulationReset, true);
  await assert.rejects(() => physical.resetSimulation(), /simulation reset unavailable/);
}

async function testRecoveryRequiresExactAck() {
  const prefix = 'WEBEEBLOCKS_RUNTIME_V2 ';
  for (const wrong of ['VALUE 0', 'STATE achieved', 'STATE interrupted']) {
    const sent = [];
    const backend = new WwiBackend({send:m=>sent.push(m)}, {
      timeoutMs:1000, simulationStop:true, simulationReset:true
    });
    backend.handleMessage(prefix + 'READY');
    const stop = assert.rejects(backend.stopSimulation(), e=>e.code==='INVALID_RESPONSE');
    backend.handleMessage(prefix + 'RESPONSE 1 ' + wrong);
    await stop;
    assert.strictEqual(backend.simulationStopped, true);
    await assert.rejects(backend.move('forward', .2), e=>e.code==='USER_STOPPED');
    const reset = assert.rejects(backend.resetSimulation(), e=>e.code==='INVALID_RESPONSE');
    backend.handleMessage(prefix + 'RESPONSE 2 ' + wrong);
    await reset;
    assert.strictEqual(backend.simulationStopped, true);
    assert.strictEqual(Object.keys(backend.pending).length, 0);
    backend.handleMessage(prefix + 'RESPONSE 2 OK'); // retired request cannot reopen execution
    await assert.rejects(backend.move('forward', .2), e=>e.code==='USER_STOPPED');
    const retry = backend.resetSimulation(); // explicit new request, never automatic
    backend.handleMessage(prefix + 'RESPONSE 3 OK');
    await retry;
    assert.strictEqual(backend.simulationStopped, false);
    assert.strictEqual(backend.ready, true);
    assert.deepStrictEqual(sent, ['REQUEST 1 STOP','REQUEST 2 RESET','REQUEST 3 RESET'].map(m=>prefix+m));
  }
}

async function testProjectFileOperationsOutliveReadinessTimeout() {
  const sent = [];
  const transport = new WwiProjectFileTransport(
    {send: message => sent.push(String(message))},
    {timeoutMs: 5}
  );

  function requestId() {
    const match = sent.at(-1).match(/^WEBEEBLOCKS_FILE_BROKER_V1 REQUEST (\d+) /);
    assert(match, sent.at(-1));
    return Number(match[1]);
  }

  let pending = transport.waitUntilReady();
  let id = requestId();
  transport.handleMessage(
    `WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} CAPABILITIES {"protocol":1,"provider":"qt6-native-dialog","operationsReady":true,"sameFileSave":true,"canonicalExtension":".wbb"}`
  );
  await pending;

  pending = transport.open();
  await Promise.resolve();
  id = requestId();
  await new Promise(resolve => setTimeout(resolve, 20));
  assert(transport.pending[id], 'Open expired on the readiness timeout');
  transport.handleMessage(
    `WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} OPEN OK delayed_open ${WwiProjectFileTransport.encodeText('delayed.wbb')} ${WwiProjectFileTransport.encodeText('{"ok":1}')}`
  );
  const opened = await pending;
  assert.strictEqual(opened.handle.reference, 'delayed_open');

  pending = transport.saveAs('delayed.wbb', '{"ok":2}');
  await Promise.resolve();
  id = requestId();
  await new Promise(resolve => setTimeout(resolve, 20));
  assert(transport.pending[id], 'Save As expired on the readiness timeout');
  transport.handleMessage(
    `WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} SAVE_AS OK delayed_save ${WwiProjectFileTransport.encodeText('delayed.wbb')}`
  );
  const saved = await pending;
  assert.strictEqual(saved.handle.reference, 'delayed_save');

  pending = transport.save(saved.handle, saved.name, '{"ok":3}');
  await Promise.resolve();
  id = requestId();
  await new Promise(resolve => setTimeout(resolve, 20));
  assert(transport.pending[id], 'same-file Save expired after its disk effect could have committed');
  transport.handleMessage(
    `WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE ${id} SAVE OK delayed_save ${WwiProjectFileTransport.encodeText('delayed.wbb')}`
  );
  const resaved = await pending;
  assert.strictEqual(resaved.handle.reference, 'delayed_save');

  const unavailable = new WwiProjectFileTransport({send: () => {}}, {timeoutMs: 5});
  await assert.rejects(
    unavailable.waitUntilReady(),
    error => error && error.code === 'TIMEOUT'
  );
  assert.strictEqual(Object.keys(unavailable.pending).length, 0, 'readiness timeout stayed pending');
}

async function testProjectOpenKeepsResetRequirementAndLocksDuringReset() {
  const source = fs.readFileSync(path.join(__dirname, '../../plugins/robot_windows/blockly_v2/project_ui.js'), 'utf8');
  let loadHandler = null;
  let runtimeStatusHandler = null;
  let openHandler = null;
  let statusCalls = 0;
  let actionUpdates = 0;
  let openCalls = 0;

  function button(id) {
    return {
      id,
      disabled: false,
      addEventListener(type, handler) {
        if (id === 'projectOpen' && type === 'click') openHandler = handler;
      }
    };
  }

  const elements = {
    projectActivity: button('projectActivity'),
    // The public A4 adds a disabled/hidden variant action. The RESET
    // harness must model the real DOM even while exercising another profile.
    activityVariant: button('activityVariant'),
    projectOpen: button('projectOpen'),
    projectSave: button('projectSave'),
    projectSaveAs: button('projectSaveAs'),
    projectFileState: {textContent: '', dataset: {}},
    activityTitle: {textContent: ''},
    activityGoal: {textContent: ''},
    runtimeDetail: {textContent: ''},
    blocklyDiv: {inert: false}
  };
  const manager = {
    nativeFileSystemAccess: true,
    hasCurrentTarget: () => false,
    currentName: () => null,
    open: async () => { assert.fail('portable Open must never invoke legacy open'); },
    openIntoCurrentActivity: async () => { openCalls += 1; return {name: 'opened.wbb'}; },
    saveAs: async () => ({name: 'saved.wbb'}),
    save: async () => ({name: 'saved.wbb'})
  };
  const context = {
    console,
    setTimeout,
    clearTimeout,
    CustomEvent: function CustomEvent(type, options) { this.type = type; this.detail = options && options.detail; },
    window: {
      addEventListener(type, handler) {
        if (type === 'load') loadHandler = handler;
        if (type === 'webeeblocks-runtime-v2') runtimeStatusHandler = handler;
      },
      dispatchEvent() {}
    },
    document: {
      body: {dataset: {}},
      getElementById(id) { return elements[id]; }
    },
    workspace: {updateToolbox() {}},
    runtimeProfile: {id: 'reactive-obstacle-v2', brief: {visible: false}},
    runtimeTerminal: true,
    runtimeSafetyUnknown: false,
    robotWindow: {send() {}, receive() {}},
    runtimeBackend: {ready: true, waitUntilReady: async () => {}},
    runtimeProjectPending: false,
    Blockly: {},
    WebeeBlocksActivityProfiles: {},
    WebeeBlocksActivities: {DOCUMENT: {}, BLOCK_CATALOG: {}},
    WebeeBlocksSemanticAst: {},
    WebeeBlocksActivityContract: {applyFieldBounds() {}},
    WebeeBlocksProjectFiles: {
      createBrowserTransport: () => ({nativeFileSystemAccess: true, mode: 'browser-native'}),
      createManager: () => manager,
      normalizeName: name => name
    },
    buildToolbox: () => ({}),
    setRuntimeStatus() { statusCalls += 1; },
    updateRuntimeActions() { actionUpdates += 1; }
  };
  context.window.window = context.window;

  vm.runInNewContext(source, context, {filename: 'project_ui.js'});
  assert.strictEqual(typeof loadHandler, 'function');
  assert.strictEqual(typeof runtimeStatusHandler, 'function');
  loadHandler();
  // Project-file transport selection is asynchronous now that Firefox may
  // negotiate the local WWI broker. Let the established browser-native path
  // finish initialization before exercising the reset interlock.
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.strictEqual(typeof openHandler, 'function');

  runtimeStatusHandler({detail: {state: 'RÉINITIALISATION'}});
  assert.strictEqual(elements.blocklyDiv.inert, true, 'Blockly surface must be inert while reset stabilizes');
  assert.strictEqual(elements.projectOpen.disabled, true, 'Open must be disabled while reset stabilizes');
  openHandler();
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.strictEqual(openCalls, 0, 'late Open event must be rejected while reset is locked');

  runtimeStatusHandler({detail: {state: 'PRÊT'}});
  assert.strictEqual(elements.blocklyDiv.inert, false, 'Blockly surface must unlock after reset leaves pending state');
  assert.strictEqual(elements.projectOpen.disabled, false, 'Open must unlock after reset leaves pending state');

  openHandler();
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.strictEqual(openCalls, 1, 'Open must work again after reset lock is released');
  assert.strictEqual(context.runtimeTerminal, true, 'opening a project must not clear terminal/reset-required state');
  assert.strictEqual(statusCalls, 0, 'opening while terminal must not publish PRÊT');
  assert.ok(actionUpdates >= 1, 'opening while terminal must refresh action gating');
  assert.match(elements.runtimeDetail.textContent, /réinitialisez la simulation/);

  // The actual product main.js supplies this interlock. Opening a document
  // is allowed, but must not replace the warning with an invitation to RESET.
  context.runtimeSafetyUnknown = true;
  const warning = 'L’arrêt du drone n’est pas confirmé : la réinitialisation est bloquée.';
  elements.runtimeDetail.textContent = warning;
  openHandler();
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.strictEqual(openCalls, 2, 'unknown STOP must not prevent document recovery');
  assert.strictEqual(context.runtimeSafetyUnknown, true);
  assert.strictEqual(context.runtimeTerminal, true);
  assert.strictEqual(statusCalls, 0, 'Open must not publish READY after unknown STOP');
  assert.strictEqual(elements.runtimeDetail.textContent, warning);
  context.runtimeSafetyUnknown = false; // Independent pending-Open schedule below.

  // Exercise the same pending state already consumed by main.js and FPS.
  // Simulate an occupied transaction at the UI boundary: no private idle
  // copy may permit a late callback or unlock the editing surface.
  context.runtimeProjectPending = true;
  runtimeStatusHandler({detail:{state:'PRÊT'}});
  assert.strictEqual(elements.blocklyDiv.inert,true);
  for (const id of ['projectActivity','projectOpen','projectSave','projectSaveAs'])
    assert.strictEqual(elements[id].disabled,true,id+' ignored the shared transaction fence');
  openHandler();
  await new Promise(resolve => setTimeout(resolve,0));
  assert.strictEqual(openCalls,2,'shared pending state allowed another Open');
  assert.strictEqual(context.runtimeProjectPending,true,'rejected Open released an occupied fence');
  context.runtimeProjectPending = false;
  runtimeStatusHandler({detail:{state:'PRÊT'}});
  assert.strictEqual(elements.blocklyDiv.inert,false);
  assert.strictEqual(elements.projectOpen.disabled,false);

  let finishOpen;
  manager.openIntoCurrentActivity = async () => { openCalls += 1; await new Promise(resolve => {finishOpen=resolve;}); return {name:'opened.wbb'}; };
  openHandler();
  await new Promise(resolve => setTimeout(resolve,0));
  assert.strictEqual(context.runtimeProjectPending,true,'project preparation did not hold execution gating');
  runtimeStatusHandler({detail:{state:'PRÊT'}}); // unsolicited ready status, project not applied yet
  assert.strictEqual(elements.blocklyDiv.inert,true,'ready status unlocked edits before project application');
  assert.strictEqual(elements.projectOpen.disabled,true,'ready status unlocked another Open before project application');
  openHandler(); // Bypass the disabled button: the operation guard must reject reentry.
  await new Promise(resolve => setTimeout(resolve,0));
  assert.strictEqual(openCalls,3,'concurrent Open reached the manager');
  assert.strictEqual(context.runtimeProjectPending,true,'reentry released the active fence');
  finishOpen();
  await new Promise(resolve => setTimeout(resolve,0));
  assert.strictEqual(context.runtimeProjectPending,false,'completed project operation kept execution locked');
  assert.strictEqual(elements.blocklyDiv.inert,false);
}

function testStartupHandshakeSourceContract() {
  const brokerSource = fs.readFileSync(
    path.join(__dirname, '../../controllers/crazyflie_runtime_v2/file_broker_runtime.cpp'), 'utf8');
  assert.match(brokerSource, /WEBEEBLOCKS_RUNTIME_V2 HELLO/);
  assert.match(brokerSource, /WEBEEBLOCKS_RUNTIME_V2 READY/);
  assert.match(brokerSource, /if \(isRuntimeHello\(message\)\) \{[\s\S]*sendBrokerText\(kRuntimeHelloReady\);[\s\S]*continue;/,
    'controller receive seam must answer HELLO without forging a startup READY or forwarding an action');

  const projectSource = fs.readFileSync(
    path.join(__dirname, '../../plugins/robot_windows/blockly_v2/project_ui.js'), 'utf8');
  const runtimeReadyIndex = projectSource.indexOf('await runtimeBackend.waitUntilReady();');
  const brokerCreateIndex = projectSource.indexOf('new window.WebeeBlocksProjectFileWwiTransport');
  assert(runtimeReadyIndex >= 0, 'Firefox project path must wait for Runtime readiness');
  assert(brokerCreateIndex >= 0, 'Firefox project path must still construct the WWI file broker transport');
  assert(runtimeReadyIndex < brokerCreateIndex,
    'short file-broker readiness timeout must not start before the controller receive loop is live');
}

function testNativeAirborneIdleSafetyContract() {
  const source = fs.readFileSync(
    path.join(__dirname, '../../controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c'), 'utf8');
  // Do not accept a dead-code guard after the pre-existing active-command path.
  const guardStart = source.indexOf('if (command == CMD_IDLE && airborne &&');
  const timeoutStart = source.indexOf('if (command == CMD_RESET && now - action_start > RESET_TIMEOUT)', guardStart);
  assert(guardStart >= 0 && timeoutStart > guardStart, 'native safety region missing');
  const safetyRegion = source.slice(guardStart, timeoutStart);
  const legacy = projectNativeCompositionBlock(safetyRegion, false);
  const gp = projectNativeCompositionBlock(safetyRegion, true);
  const activeStart = legacy.indexOf('if (command != CMD_IDLE && command != CMD_RESET &&');
  assert(activeStart > 0,
    'airborne idle unsafe attitude must latch fail-safe before motor PID dispatch');
  const guard = legacy.slice(0, activeStart);
  const gpActiveStart = gp.indexOf('if (command != CMD_RESET &&');
  assert(gpActiveStart > 0, 'Grand Prix active safety guard missing');
  assert.strictEqual(gp.slice(0, gpActiveStart), guard);
  assert.match(gp.slice(gpActiveStart), /if \(command != CMD_RESET &&\s*\(\(!gp_control_sample && \(airborne \|\| command != CMD_IDLE\)\) \|\|\s*\(command != CMD_IDLE && \(fabs\(actual\.roll\) > 1\.2 \|\| fabs\(actual\.pitch\) > 1\.2 \|\| now - action_start > ACTION_TIMEOUT\)\)\)\) \{\s*response_error\(active_id, "UNSAFE_OR_TIMEOUT"\);/);
  const requestStart = source.indexOf('request_t request = parse_request(message);');
  const stopStart = source.indexOf('if (request.kind == REQUEST_STOP) {', requestStart);
  assert(requestStart >= 0 && stopStart > requestStart, 'native request admission region missing');
  const requests = source.slice(requestStart, stopStart);
  const legacyRequests = projectNativeCompositionBlock(requests, false);
  const gpRequests = projectNativeCompositionBlock(requests, true);
  assert.doesNotMatch(legacyRequests, /gp_control_sample/);
  assert.match(gpRequests, /if \(!gp_control_sample\) \{\s*response_error\(request\.id, "UNSAFE_OR_TIMEOUT"\);\s*continue;\s*\}\s*$/);
  assert.match(guard, /fabs\(actual\.roll\) > 1\.2 \|\| fabs\(actual\.pitch\) > 1\.2/);
  for (const effect of ['stop_motors(m1, m2, m3, m4);',
    'airborne = 0;', 'simulation_clock_revoke(&program_clock);',
    'failsafe_latched = 1;', 'active_id = -1;', 'continue;']) {
    assert(guard.includes(effect), 'airborne idle guard missing effect: ' + effect);
  }
  assert.doesNotMatch(guard, /response_(?:ok|error|value)\(/,
    'no pending request exists while airborne idle: never forge a WWI reply');
  const fixture = fs.readFileSync(
    path.join(__dirname, 'fixtures/airborne_idle_failsafe_driver.c'), 'utf8');
  assert.match(fixture, /wb_supervisor_field_set_sf_rotation\(rotation, tilt\)/);
  assert.match(fixture, /strcmp\(detail, "RESET_REQUIRED"\)/);
  assert.match(fixture, /motors_stopped\(\)/);
  const runner = fs.readFileSync(
    path.join(__dirname, 'run_progression_sequence_mission.py'), 'utf8');
  assert.match(runner, /--case airborne-idle/);
  assert.match(runner, /--out \/workspace\/ci-artifacts\/progression-sequence-mission\/airborne-idle-failsafe/);
}

function testNativeCompletedIdStopContract() {
  const source = fs.readFileSync(path.join(__dirname, '../..', 'controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c'), 'utf8');
  // RESET already releases its id. Every completed motion must likewise
  // invalidate the one-shot pending id before a later STOP can arrive.
  const completed = [...source.matchAll(/response_ok\(active_id\);\s*command = CMD_IDLE;\s*active_id = -1;\s*\/\/ Completed request must not be canceled again by a later STOP\./g)];
  assert.strictEqual(completed.length, 6, 'all six completed motion types must revoke stale IDs');
  const changed = source.replace('active_id = -1;  // Completed request must not be canceled again by a later STOP.',
                                 '/* hypothetical stale completed id */');
  assert.strictEqual([...changed.matchAll(/response_ok\(active_id\);\s*command = CMD_IDLE;\s*active_id = -1;\s*\/\/ Completed request must not be canceled again by a later STOP\./g)].length, 5,
                     'the missing-clearing mutant must be detected');
  const runner = fs.readFileSync(path.join(__dirname, 'run_progression_sequence_mission.py'), 'utf8');
  assert.match(runner, /--case idle-stop/, 'native Webots STOP/ACK regression must remain wired to progression');
}

function projectNativeCompositionBlock(loop, grandPrix, route = false) {
  // Resolve the actual flat C guards before checking the reachable native body.
  // Unknown/nested directives cannot silently turn dead code into evidence.
  assert(!route || grandPrix, 'route composition requires Grand Prix');
  const lines = [];
  let branch = null;
  let seenElse = false;
  for (const line of loop.split('\n')) {
    const directive = line.trim();
    if (directive === '#ifdef WEBEEBLOCKS_GP_U_COMPOSITION' ||
        directive === '#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION') {
      assert(branch === null, 'nested native composition guard');
      branch = directive === '#ifdef WEBEEBLOCKS_GP_U_COMPOSITION' ? grandPrix : route;
      seenElse = false;
    } else if (directive === '#else') {
      assert(branch !== null && !seenElse, 'unmatched native #else');
      branch = !branch;
      seenElse = true;
    } else if (directive === '#endif') {
      assert(branch !== null, 'unmatched native #endif');
      branch = null;
    } else {
      assert(!directive.startsWith('#'), 'unresolved native directive: ' + directive);
      if (branch === null || branch) lines.push(line);
    }
  }
  assert(branch === null, 'unterminated native composition guard');
  return lines.join('\n');
}

function assertGpResetLoop(gpLoop, route = false) {
  assert.match(gpLoop, /const int pose_ready = gp_ground_sample && fabs\(x - origin_x\) < POSITION_TOL/);
  assert.match(gpLoop, /if \(!pose_ready\)\s*\+\+reset_pose_bad_samples;/);
  assert.match(gpLoop, /if \(!motion_ready\)\s*\+\+reset_motion_bad_samples;/);
  assert.match(gpLoop, /if \(pose_ready && motion_ready && gp_ground_sample && now > action_start\) \{\s*\+\+reset_both_ready_samples;/);
  assert.match(gpLoop, /if \(now - stable_since > reset_max_stable\)/);
  if (route) {
    assert.match(gpLoop, /if \(now - stable_since >= STOP_WINDOW\) \{\s*trace_reset\([^;]+\);\s*response_ok\(active_id\);\s*gp_ground_since = -1\.0;\s*land_touchdown = 0; \/\* Qualified RESET only\. \*\/\s*gp_u_reset_complete\(\);/);
    assert.strictEqual(gpLoop.split('land_touchdown = 0;').length, 2);
  } else {
    assert.match(gpLoop, /if \(now - stable_since >= STOP_WINDOW\) \{\s*trace_reset\([^;]+\);\s*response_ok\(active_id\);\s*gp_ground_since = -1\.0;\s*gp_u_reset_complete\(\);/);
    assert.doesNotMatch(gpLoop, /land_touchdown = 0;/);
  }
  assert.doesNotMatch(gpLoop, /if \(now - stable_since >= RESET_WINDOW\)/);
}

function testNativeCompositionProfiles() {
  const gp = '#ifdef WEBEEBLOCKS_GP_U_COMPOSITION';
  const route = '#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION';
  const body = [gp, 'gp', '#else', 'legacy', '#endif',
    route, 'route', '#else', 'nonroute', '#endif'].join('\n');
  assert.strictEqual(projectNativeCompositionBlock(body, false), 'legacy\nnonroute');
  assert.strictEqual(projectNativeCompositionBlock(body, true), 'gp\nnonroute');
  assert.strictEqual(projectNativeCompositionBlock(body, true, true), 'gp\nroute');
  assert.throws(() => projectNativeCompositionBlock(body, false, true));
  for (const mutation of [
    body.replace(route, '#ifdef UNKNOWN_ROUTE'),
    '#define WEBEEBLOCKS_GP_ROUTE_COMPOSITION 1\n' + body,
    '#undef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n' + body,
    body.replace(route, route + '\n' + gp + '\n#endif'),
    body.replace(route, route + '\n#else\n#else'),
    body + '\n#endif',
    body.slice(0, -'#endif'.length),
  ]) {
    assert.notStrictEqual(mutation, body);
    for (const profile of [[false, false], [true, false], [true, true]]) {
      assert.throws(() => projectNativeCompositionBlock(mutation, ...profile));
    }
  }
}

function testNativeResetTimeoutSourceContract() {
  const source = fs.readFileSync(path.join(__dirname, '../../controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c'), 'utf8');
  assert.match(source, /#define RESET_TIMEOUT [0-9.]+/);
  assert.match(source, /command == CMD_RESET && now - action_start > RESET_TIMEOUT/);
  assert.match(source, /response_error\(active_id, "RESET_TIMEOUT"\)/);
  assert.match(source, /failsafe_latched = 1;/);
  // Scope assertions to the request and the timed stability branch.
  // Dead code or declarations elsewhere cannot masquerade as real samples.
  const resetRequest = source.match(/if \(request.kind == REQUEST_RESET\) \{([\s\S]*?)if \(failsafe_latched\) \{/);
  // Match the timed dispatch, not the earlier nested STOP/RESET check.
  assert.strictEqual([...source.matchAll(/^    if \(command == CMD_RESET\) \{/gm)].length, 1);
  assert.strictEqual([...source.matchAll(/^    if \(command == CMD_TAKEOFF\) \{/gm)].length, 1);
  const resetLoop = source.match(/^    if \(command == CMD_RESET\) \{([\s\S]*?)^    if \(command == CMD_TAKEOFF\) \{/m);
  assert(resetRequest && resetLoop, 'native RESET branches missing');
  const legacyLoop = projectNativeCompositionBlock(resetLoop[1], false);
  const gpLoop = projectNativeCompositionBlock(resetLoop[1], true);
  const routeLoop = projectNativeCompositionBlock(resetLoop[1], true, true);
  for (const name of ['reset_pose_bad_samples', 'reset_motion_bad_samples', 'reset_both_ready_samples']) {
    assert(source.includes('unsigned long ' + name + ' = 0;'));
    assert(resetRequest[1].includes(name + ' = 0;'), 'RESET must clear ' + name);
  }
  assert(resetRequest[1].includes('reset_max_stable = 0.0;'));
  assert.match(legacyLoop, /if \(!pose_ready\)\s*\+\+reset_pose_bad_samples;/);
  assert.match(legacyLoop, /if \(!motion_ready\)\s*\+\+reset_motion_bad_samples;/);
  assert.match(legacyLoop, /if \(pose_ready && motion_ready\) \{\s*\+\+reset_both_ready_samples;/);
  assert.match(legacyLoop, /if \(now - stable_since > reset_max_stable\)/);
  assert.match(legacyLoop, /if \(now - stable_since >= RESET_WINDOW\)/);
  assertGpResetLoop(gpLoop);
  assertGpResetLoop(routeLoop, true);
  // A route-only missing diagnostic must not be hidden by a valid U projection.
  const sample = '        ++reset_pose_bad_samples;';
  assert.strictEqual(resetLoop[1].split(sample).length, 2);
  const routeMutant = resetLoop[1].replace(sample,
    '#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n' +
    '        /* hypothetical missing route pose diagnostic */\n#else\n' + sample + '\n#endif');
  assertGpResetLoop(projectNativeCompositionBlock(routeMutant, true));
  assert.throws(() => assertGpResetLoop(projectNativeCompositionBlock(routeMutant, true, true), true));
  const clear = '          land_touchdown = 0; /* Qualified RESET only. */';
  assert.strictEqual(resetLoop[1].split(clear).length, 2);
  assert.throws(() => assertGpResetLoop(routeLoop.replace(clear, ''), true));
  assert.throws(() => assertGpResetLoop(gpLoop.replace('          gp_u_reset_complete();',
    clear + '\n          gp_u_reset_complete();')));
  assert.throws(() => assertGpResetLoop(routeLoop.replace(clear, clear + '\n' + clear), true));
  assert.match(source, /pose_bad=%lu motion_bad=%lu/);
  assert.match(source, /both_ready=%lu max_stable=%\.6f/);
}


async function testTerminalTransportRevocation() {
  const source = fs.readFileSync(path.join(__dirname, '../../plugins/robot_windows/blockly_v2/webots/RobotWindow.js'), 'utf8');
  for (const code of [1000, 1001, 1006, 'restart']) {
    for (const operation of ['OPEN', 'SAVE', 'STOP', 'RESET', 'RESET_ACK', 'CAPABILITIES', 'CAPABILITIES_ACK', 'CLOSING_OPEN']) {
      const sent = [];
      let closes = 0;
      class Socket {
        constructor() { this.readyState = 0; }
        send(message) { sent.push(message); }
        close() { this.readyState = 3; }
      }
      const context = {window:{location:{href:'http://localhost/robot_windows/r/index.html'},close(){closes++;}},
        WebSocket:Socket, getGETQueryValue:()=> 'r', console};
      const RobotWindow = vm.runInNewContext(source.replace(/^import .*$/m, '').replace('export default class', 'class') + '\nRobotWindow;', context);
      const transport = new RobotWindow({preserveDocument:true});
      const backend = new WwiBackend(transport, {simulationStop:true, simulationReset:true, timeoutMs:1000});
      const broker = new WwiProjectFileTransport(transport, {timeoutMs:1000});
      transport.socket.readyState = 1;
      transport.socket.onopen({});
      const ready = backend.waitUntilReady();
      backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY');
      await ready;
      const capabilities = broker.waitUntilReady();
      const capabilityReply = 'WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE 1 CAPABILITIES {"protocol":1,"operationsReady":true,"sameFileSave":true,"canonicalExtension":".wbb"}';
      const discovery = operation === 'CAPABILITIES' || operation === 'CAPABILITIES_ACK';
      if (!discovery) {
        broker.handleMessage(capabilityReply);
        await capabilities;
        assert.strictEqual(broker.capabilities.sameFileSave, true);
      }
      if (operation === 'CLOSING_OPEN') transport.socket.readyState = 2;
      const pending = discovery ? capabilities :
        (operation === 'OPEN' || operation === 'CLOSING_OPEN') ? broker.open() : operation === 'SAVE' ?
        broker._request('SAVE', ['a', 'e30=']) :
        operation === 'STOP' ? backend.stopSimulation() : backend.resetSimulation();
      const rejected = assert.rejects(pending, error=>error.code === 'TRANSPORT_CLOSED');
      await Promise.resolve();
      if (operation === 'RESET_ACK') backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 1 OK');
      if (operation === 'CAPABILITIES_ACK') broker.handleMessage(capabilityReply);
      if (operation === 'CLOSING_OPEN') await rejected; // Refuse even before onclose.
      if (code === 'restart') {
        backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY HELLO');
        assert.strictEqual(transport.transportClosed, false);
        backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY');
        backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE 1 OK');
      } else {
        transport.socket.readyState = 3;
        transport.socket.onclose({code});
      }
      await rejected;
      assert.strictEqual(closes, 0);
      assert.strictEqual(backend.ready, false);
      assert.strictEqual(Object.keys(broker.pending).length, 0);
      assert.strictEqual(broker.capabilities, null);
      assert.strictEqual(broker.readyPromise, null);
      broker.handleMessage(capabilityReply);
      assert.strictEqual(broker.capabilities, null);
      assert.strictEqual(Object.keys(backend.pending).length, 0);
      backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY');
      assert.strictEqual(backend.ready, false);
      const count = sent.length;
      await assert.rejects(backend.resetSimulation(), error=>error.code === 'TRANSPORT_CLOSED');
      await assert.rejects(backend.waitUntilReady(), error=>error.code === 'TRANSPORT_CLOSED');
      await assert.rejects(broker.open(), error=>error.code === 'TRANSPORT_CLOSED');
      await assert.rejects(broker.waitUntilReady(), error=>error.code === 'TRANSPORT_CLOSED');
      assert.throws(()=>transport.send('late'));
      assert.strictEqual(transport.pendingMsgs.length, 0);
      assert.strictEqual(sent.length, count);
    }
  }
}

// An unresolved Promise alone does not keep Node alive. Only full completion passes.
process.exitCode = 1;
(async () => {
  await testTerminalTransportRevocation();
  await testBackendReadyHandshake();
  await testHelloReplyDoesNotForgeRestart();
  await testBackendResetContract();
  await testRecoveryRequiresExactAck();
  await testProjectFileOperationsOutliveReadinessTimeout();
  await testProjectOpenKeepsResetRequirementAndLocksDuringReset();
  testStartupHandshakeSourceContract();
  testNativeCompositionProfiles();
  testNativeResetTimeoutSourceContract();
  testNativeAirborneIdleSafetyContract();
  testNativeCompletedIdStopContract();
  console.log('PASS: startup readiness is actively recoverable, file-broker readiness starts only after Runtime readiness, reset cancels stale requests, project-file effects stay attached while readiness stays bounded, reset stays retryable, Blockly/Open lock while pending, and project reset gating remains simulation-only.');
  process.exitCode = 0;
})().catch(error => {
  console.error(error.stack || error);
  process.exit(1);
});
