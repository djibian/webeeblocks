'use strict';
const assert = require('assert');
const childProcess = require('child_process');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const Outcome = require('../../plugins/robot_windows/blockly/webeeblocks/runtime_outcome.js');
const WwiBackend = require('../../plugins/robot_windows/blockly/webeeblocks/wwi_backend.js');
const mainSource = fs.readFileSync(path.resolve(__dirname, '../../plugins/robot_windows/blockly_v2/main.js'), 'utf8');

function harness(options = {}) {
  const elements = {};
  const events = [];
  const sent = [];
  let response = options.response || 'STATE not-achieved';
  const oracle = options.route ? 'grand-prix-route-v2' : 'progression-precise-movement-v1';
  const element = id => elements[id] || (elements[id] = {
    disabled:false, hidden:false, checked:false, textContent:'',
    setAttribute(){}, addEventListener(){}
  });
  const backend = new WwiBackend({send(message) {
    sent.push(message);
    const match = message.match(/^WEBEEBLOCKS_RUNTIME_V2 REQUEST (\d+) (\S+)(?: (.*))?$/);
    assert.ok(match);
    const id = match[1];
    const command = match[2];
    let payload;
    if (command === 'OUTCOME') {
      assert.strictEqual(match[3], oracle);
      payload = response;
    } else if (command === 'FAILURE') {
      assert.strictEqual(match[3], oracle);
      response = options.failureResult || 'ERR OUTCOME_UNAVAILABLE';
      payload = 'OK';
    } else if (command === 'COMPLETE') {
      assert.strictEqual(match[3], oracle);
      if (options.completeResult)
        response = options.completeResult;
      payload = 'OK';
    } else if (options.flightTimeout && (command === 'TAKEOFF' || command === 'MOVE' || command === 'VERTICAL' || command === 'ELAPSED' || command === 'RANGE')) {
      if (command === options.flightTimeout) {
        if (options.flightFault === 'send') throw new Error('injected transport exception');
        if (!options.flightFault) return; // missing native reply
        payload = options.flightFault;
      } else payload = 'OK';
    } else if (command === 'STOP' && (options.stopRequested || options.flightTimeout)) {
      if (options.stopMissing) return;
      payload = options.stopFault || 'OK';
    } else if (command === 'RESET') {
      response = 'ERR OUTCOME_UNAVAILABLE';
      payload = 'OK';
    } else {
      throw new Error('failure recovery must not emit ' + command);
    }
    if (!options.pending)
      Promise.resolve().then(() => backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE ' + id + ' ' + payload));
  }}, {
    simulationReset:options.physical !== true,
    simulationStop:true,
    timeoutMs:options.flightTimeout ? 20 : 1000,
    outcomeSettleMs:0,
    outcomePollMs:0
  });
  backend.ready = true;
  const context = {
    console:{log(){},error(){}},
    Blockly:{Theme:{defineTheme(){return{};}},Themes:{Classic:{}},
      serialization:{workspaces:{save(){return {blocks:{}};}}}},
    document:{currentScript:{src:'https://example.invalid/main.js'},getElementById:element,body:{dataset:{}}},
    window:{dispatchEvent(event){events.push(event);},addEventListener(){}},
    CustomEvent:function(type, init){this.type=type;this.detail=init && init.detail;},
    WebeeBlocksRuntimeOutcome:Outcome,
    WebeeBlocksActivityContract:{async execute(profile, workspace, compiler, interpreter, target, hooks) {
      hooks.onAst({version:1, program:[]});
      if (options.flightTimeout) {
        await hooks.hooks.beforeStep({role:'statement', node:{kind:'takeoff'}});
        await target.takeoff(0.5);
        if (options.flightTimeout === 'VERTICAL') await target.vertical('up', 0.3);
        else if (options.flightTimeout === 'ELAPSED') await target.readElapsedTime();
        else if (options.flightTimeout === 'RANGE') await target.readRange('front');
        else await target.move('forward', 0.3);
        throw new Error('missing reply unexpectedly resolved');
      }
      // Exercise the production STOP path, not an impossible bare intent flag.
      if (options.stopRequested) void context.stopSimulation();
      throw Object.assign(new Error('original execution failure'), {code:options.code || 'UNSAFE_OR_TIMEOUT'});
    }},
    WebeeBlocksSemanticAst:{}, WebeeBlocksInterpreter:{}, URL, setTimeout, clearTimeout, Promise
  };
  vm.createContext(context);
  vm.runInContext(mainSource, context, {filename:'blockly_v2/main.js'});
  context.runtimeProfile = {runtime:{}, evaluation:{type:options.legacy ? 'training-objective' : 'mission-state-v1', oracle}};
  context.workspace = {};
  context.runtimeBackend = backend;
  context.updateRuntimeActions();
  return {context, backend, element, sent, events};
}

// B4-I0: the product Makefile forcibly preincludes this C boundary.
// Interposition must affect only the three C symbols, never C++ or wb_robot_step.
function proveNativeCInterpositionBoundary() {
  const header = path.resolve(__dirname, '../../controllers/crazyflie_runtime_v2/file_broker_interpose.h');
  const tokens = 'wb_robot_wwi_receive_text wb_robot_wwi_send wb_robot_cleanup wb_robot_step';
  const cases = [
    {compiler:process.env.CC || 'cc', language:'c', standard:'c11',
      expected:'webeeblocks_file_broker_receive_text webeeblocks_file_broker_send webeeblocks_file_broker_robot_cleanup wb_robot_step'},
    {compiler:process.env.CXX || 'c++', language:'c++', standard:'c++17', expected:tokens}
  ];
  for (const item of cases) {
    const result = childProcess.spawnSync(item.compiler,
      ['-std=' + item.standard, '-E', '-P', '-x', item.language, '-include', header, '-'],
      {input:tokens + '\n', encoding:'utf8'});
    assert.strictEqual(result.status, 0,
      item.language + ' interposition preprocess failed: ' + String(result.stderr || result.error));
    assert.strictEqual(result.stdout.trim(), item.expected,
      item.language + ' unexpectedly changed the C/WWI interposition boundary');
  }
  const makefile = fs.readFileSync(path.resolve(__dirname,
    '../../controllers/crazyflie_runtime_v2/Makefile'), 'utf8');
  assert.match(makefile, /-include file_broker_interpose\.h/,
    'production native C builds must still use the tested interception header');
}

function proveNativeBrokerRetention() {
  const script = path.resolve(__dirname, 'test_runtime_mission_broker.py');
  const result = childProcess.spawnSync(process.env.PYTHON || 'python3', [script], {
    cwd:path.resolve(__dirname, '../..'), encoding:'utf8'
  });
  if (result.stdout) process.stdout.write(result.stdout);
  if (result.stderr) process.stderr.write(result.stderr);
  assert.strictEqual(result.status, 0,
    'native broker regression must preserve exact current terminal mission evidence and scope failure probes');
}

async function proveFlightTimeoutRecovery() {
  for (const flightTimeout of ['TAKEOFF', 'MOVE']) {
    for (const stopMissing of [false, true]) {
      const h = harness({route:true, flightTimeout, stopMissing});
      await h.context.runProgram();
      const commands = h.sent.map(message => message.split(' ')[3]);
      assert.deepStrictEqual(commands, flightTimeout === 'TAKEOFF' ? ['TAKEOFF', 'STOP'] : ['TAKEOFF', 'MOVE', 'STOP']);
      assert.strictEqual(h.element('runtimeState').textContent, 'ERREUR');
      assert.strictEqual(h.context.runtimeTerminal, true);
      assert.strictEqual(h.context.runtimeSafetyUnknown, stopMissing);
      assert.strictEqual(h.element('submit').disabled, true);
      assert.strictEqual(h.element('resetSimulation').disabled, stopMissing);
      assert.strictEqual(h.events.find(e => e.type === 'webeeblocks-runtime-v2-diagnostic').detail.machineCode,
        stopMissing ? null : 'FLIGHT_REQUEST_TIMEOUT');
      await h.context.resetSimulation();
      if (stopMissing) {
        assert.deepStrictEqual(h.sent.map(message => message.split(' ')[3]), commands);
      } else {
        assert.strictEqual(h.sent.at(-1).split(' ')[3], 'RESET');
        assert.strictEqual(h.element('runtimeState').textContent, 'PRÊT');
        assert.strictEqual(h.context.runtimeTerminal, false);
      }
    }
  }
  // Do not opt a physical backend into simulation recovery.
  const physical = harness({physical:true, flightTimeout:'TAKEOFF'});
  await physical.context.runProgram();
  assert.deepStrictEqual(physical.sent.map(message => message.split(' ')[3]), ['TAKEOFF']);
  assert.strictEqual(physical.events.find(e => e.type === 'webeeblocks-runtime-v2-diagnostic').detail.machineCode, null);
}

async function proveUnconfirmedFlightRecovery() {
  for (const flightTimeout of ['TAKEOFF', 'MOVE', 'ELAPSED', 'RANGE']) {
    const faults = flightTimeout === 'ELAPSED' ?
      ['OK', 'VALUE -1', 'VALUE Infinity', 'STATE achieved', 'send'] :
      flightTimeout === 'RANGE' ? ['VALUE -0.1', 'VALUE 2.002'] :
      ['VALUE 0', 'STATE achieved', 'send'];
    for (const flightFault of faults) {
      for (const stopFault of [undefined, 'VALUE 0']) {
        const h = harness({route:true, flightTimeout, flightFault, stopFault});
        await h.context.runProgram();
        const commands = h.sent.map(message => message.split(' ')[3]);
        assert.deepStrictEqual(commands, flightTimeout === 'TAKEOFF' ? ['TAKEOFF', 'STOP'] : ['TAKEOFF', flightTimeout, 'STOP']);
        assert.strictEqual(h.element('runtimeState').textContent, 'ERREUR');
        assert.strictEqual(h.context.runtimeTerminal, true);
        assert.strictEqual(h.context.runtimeSafetyUnknown, !!stopFault);
        assert.strictEqual(h.element('submit').disabled, true);
        assert.strictEqual(h.element('resetSimulation').disabled, !!stopFault);
        assert.strictEqual(h.events.find(e => e.type === 'webeeblocks-runtime-v2-diagnostic').detail.machineCode,
          stopFault ? 'INVALID_RESPONSE' : 'FLIGHT_REQUEST_UNCONFIRMED');
        await h.context.resetSimulation();
        if (stopFault) assert.deepStrictEqual(h.sent.map(message => message.split(' ')[3]), commands);
        else {
          assert.strictEqual(h.sent.at(-1).split(' ')[3], 'RESET');
          assert.strictEqual(h.element('runtimeState').textContent, 'PRÊT');
        }
      }
    }
  }
  // Explicit native refusal remains a refusal, not an unknown transport result.
  for (const [action, good, wrong] of [
    [b=>b.takeoff(0.5), 'OK', 'VALUE 0'],
    [b=>b.move('forward',0.3), 'OK', 'STATE achieved'],
    [b=>b.vertical('up',0.2), 'OK', 'VALUE 0'],
    [b=>b.turn(90), 'OK', 'VALUE 0'],
    [b=>b.wait(1), 'OK', 'VALUE 0'],
    [b=>b.setSpeed(0.2), 'OK', 'VALUE 0'],
    [b=>b.setLight('red'), 'OK', 'VALUE 0'],
    [b=>b.land(), 'OK', 'VALUE 0'],
    [b=>b.readRange('front'), 'VALUE 0.8', 'OK'],
    [b=>b.readRange('front'), 'VALUE 0.8', 'VALUE NaN'],
    [b=>b.readRange('front'), 'VALUE 0', 'VALUE -0.1'],
    [b=>b.readRange('front'), 'VALUE 2.001', 'VALUE 2.002'],
    [b=>b.readElapsedTime(), 'VALUE 1', 'STATE achieved'],
    [b=>b.readElapsedTime(), 'VALUE 1', 'VALUE Infinity'],
    [b=>b.readElapsedTime(), 'VALUE 1', 'VALUE -1']
  ]) {
    for (const reply of [good, wrong, 'ERR UNSAFE_OR_TIMEOUT']) {
      let b;
      b = new WwiBackend({send(message) {
        const id = message.split(' ')[2];
        Promise.resolve().then(() => b.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE ' + id + ' ' + reply));
      }}, {simulationStop:true, simulationReset:true, timeoutMs:1000});
      if (reply === good) await action(b);
      else await assert.rejects(action(b), e=>e.code === (reply === wrong ?
        'FLIGHT_REQUEST_UNCONFIRMED' : 'UNSAFE_OR_TIMEOUT'));
    }
  }
  // Keep the original transport exception as evidence, and do not rewrite
  // the error on backends outside the simulation recovery contract.
  const transportError = new Error('injected transport exception');
  for (const simulationReset of [true, false]) {
    const b = new WwiBackend({send() { throw transportError; }},
      {simulationStop:true, simulationReset});
    await assert.rejects(b.move('forward',0.3), e=>simulationReset ?
      e.code === 'FLIGHT_REQUEST_UNCONFIRMED' && e.cause === transportError : e === transportError);
  }
  const physical = harness({physical:true, flightTimeout:'TAKEOFF', flightFault:'send'});
  await physical.context.runProgram();
  assert.deepStrictEqual(physical.sent.map(message => message.split(' ')[3]), ['TAKEOFF']);
  assert.strictEqual(physical.events.find(e => e.type === 'webeeblocks-runtime-v2-diagnostic').detail.machineCode, null);
}

async function proveVerticalLimitRecovery() {
  for (const stop of ['OK', 'VALUE 0', 'missing', 'ERR LANDING_UNCONFIRMED']) {
    const h = harness({route:true, flightTimeout:'VERTICAL', flightFault:'ERR VERTICAL_LIMIT',
      stopMissing:stop === 'missing', stopFault:stop});
    await h.context.runProgram();
    const commands = h.sent.map(message => message.split(' ')[3]);
    assert.deepStrictEqual(commands, ['TAKEOFF', 'VERTICAL', 'STOP']);
    assert.strictEqual(h.context.runtimeTerminal, true);
    assert.strictEqual(h.context.runtimeSafetyUnknown, stop !== 'OK');
    assert.strictEqual(h.element('submit').disabled, true);
    assert.strictEqual(h.element('resetSimulation').disabled, stop !== 'OK');
    if (stop === 'OK') assert.strictEqual(h.events.find(e => e.type === 'webeeblocks-runtime-v2-diagnostic').detail.machineCode, 'VERTICAL_LIMIT');
    await h.context.resetSimulation();
    if (stop !== 'OK') assert.deepStrictEqual(h.sent.map(message => message.split(' ')[3]), commands);
    else {
      assert.deepStrictEqual(h.sent.map(message => message.split(' ')[3]), ['TAKEOFF', 'VERTICAL', 'STOP', 'RESET']);
      assert.strictEqual(h.element('runtimeState').textContent, 'PRÊT');
      assert.strictEqual(h.context.runtimeTerminal, false);
      assert(h.events.some(e => e.type === 'webeeblocks-runtime-v2-reset' && e.detail.workspacePreserved === true));
    }
  }
  const physical = harness({physical:true, flightTimeout:'VERTICAL', flightFault:'ERR VERTICAL_LIMIT'});
  await physical.context.runProgram();
  assert.deepStrictEqual(physical.sent.map(message => message.split(' ')[3]), ['TAKEOFF', 'VERTICAL']);
  assert.strictEqual(physical.events.find(e => e.type === 'webeeblocks-runtime-v2-diagnostic').detail.machineCode, 'VERTICAL_LIMIT');
  const beforeTakeoff = harness({route:true, code:'VERTICAL_LIMIT'});
  await beforeTakeoff.context.runProgram();
  assert.deepStrictEqual(beforeTakeoff.sent, []);
}

async function proveMissionFailure() {
  await proveFlightTimeoutRecovery();
  await proveVerticalLimitRecovery();
  await proveUnconfirmedFlightRecovery();
  proveNativeCInterpositionBoundary();
  proveNativeBrokerRetention();

  const collision = harness();
  await collision.context.runProgram();
  assert.strictEqual(collision.element('runtimeState').textContent, 'MISSION NON RÉUSSIE',
    'production runProgram must present the exact-attempt collision negative after fail-safe');
  assert.strictEqual(collision.element('runtimeDetail').textContent, 'Mission non accomplie');
  assert.strictEqual(collision.context.runtimeTerminal, true);
  assert.strictEqual(collision.element('submit').disabled, true);
  assert.strictEqual(collision.element('resetSimulation').disabled, false);
  assert.strictEqual(collision.sent.length, 1);
  assert.match(collision.sent[0], / OUTCOME progression-precise-movement-v1$/,
    'prefer an already latched exact-oracle collision outcome without any synthetic boundary');
  const diagnostic = collision.events.find(event => event.type === 'webeeblocks-runtime-v2-diagnostic');
  assert.strictEqual(diagnostic.detail.machineCode, 'UNSAFE_OR_TIMEOUT');
  assert.strictEqual(diagnostic.detail.technicalMessage, 'original execution failure');
  assert.strictEqual(diagnostic.detail.studentState, 'MISSION NON RÉUSSIE');

  await collision.context.resetSimulation();
  assert.strictEqual(collision.element('runtimeState').textContent, 'PRÊT');
  await collision.context.runProgram();
  assert.strictEqual(collision.element('runtimeState').textContent, 'ARRÊTÉ',
    'a previous negative must not survive a reset when the new attempt has no world failure');
  assert.strictEqual(collision.sent.length, 5);
  assert.match(collision.sent[1], / RESET$/);
  assert.match(collision.sent[2], / OUTCOME progression-precise-movement-v1$/);
  assert.match(collision.sent[3], / FAILURE progression-precise-movement-v1$/);
  assert.match(collision.sent[4], / OUTCOME progression-precise-movement-v1$/);
  assert.ok(!collision.sent.some(message => / COMPLETE progression-precise-movement-v1$/.test(message)),
    'execution failure must never manufacture a mission completion boundary');

  for (const initial of ['ERR OUTCOME_UNAVAILABLE', 'ERR OUTCOME_MISMATCH']) {
    const unproven = harness({response:initial});
    await unproven.context.runProgram();
    assert.strictEqual(unproven.element('runtimeState').textContent, 'ARRÊTÉ', initial);
    assert.strictEqual(unproven.element('runtimeDetail').textContent, 'L’action n’a pas pu être terminée', initial);
    assert.strictEqual(unproven.sent.length, 3, initial);
    assert.match(unproven.sent[0], / OUTCOME progression-precise-movement-v1$/);
    assert.match(unproven.sent[1], / FAILURE progression-precise-movement-v1$/,
      'missing/mismatched evidence may only name the selected oracle through the non-completion failure probe');
    assert.match(unproven.sent[2], / OUTCOME progression-precise-movement-v1$/);
    assert.ok(!unproven.sent.some(message => / COMPLETE progression-precise-movement-v1$/.test(message)), initial);
    assert.strictEqual(unproven.events.find(event => event.type === 'webeeblocks-runtime-v2-diagnostic').detail.machineCode,
      'UNSAFE_OR_TIMEOUT', 'unproven mission failure must preserve the original execution diagnostic');
  }

  for (const initial of ['ERR OUTCOME_UNAVAILABLE', 'ERR OUTCOME_MISMATCH']) {
    const probed = harness({response:initial, failureResult:'STATE not-achieved'});
    await probed.context.runProgram();
    assert.strictEqual(probed.element('runtimeState').textContent, 'MISSION NON RÉUSSIE', initial);
    assert.strictEqual(probed.element('runtimeDetail').textContent, 'Mission non accomplie', initial);
    assert.strictEqual(probed.sent.length, 3, initial);
    assert.match(probed.sent[1], / FAILURE progression-precise-movement-v1$/);
    assert.ok(!probed.sent.some(message => / COMPLETE progression-precise-movement-v1$/.test(message)), initial);
    assert.strictEqual(probed.events.find(event => event.type === 'webeeblocks-runtime-v2-diagnostic').detail.machineCode,
      'UNSAFE_OR_TIMEOUT', 'causal world failure must preserve the original execution diagnostic');
  }

  for (const response of [
    'ERR STALE_OUTCOME', 'ERR INVALID_OUTCOME',
    'STATE achieved', 'STATE interrupted', 'STATE mystery'
  ]) {
    const unproven = harness({response});
    await unproven.context.runProgram();
    assert.strictEqual(unproven.element('runtimeState').textContent, 'ARRÊTÉ', response);
    assert.strictEqual(unproven.element('runtimeDetail').textContent, 'L’action n’a pas pu être terminée', response);
    assert.strictEqual(unproven.context.runtimeTerminal, true);
    assert.strictEqual(unproven.sent.length, 1, 'stale, malformed or non-negative evidence must fail closed without a failure probe');
    assert.strictEqual(unproven.events.find(event => event.type === 'webeeblocks-runtime-v2-diagnostic').detail.machineCode,
      'UNSAFE_OR_TIMEOUT', 'preserve the original error rather than replace it with an evidence-read error');
  }

  // Only Grand Prix route may reclassify its early native TIME_LIMIT into
  // a mission failure, and only with exact-attempt/exact-oracle evidence.
  const routeLatched = harness({route:true, code:'TIME_LIMIT'});
  await routeLatched.context.runProgram();
  assert.strictEqual(routeLatched.element('runtimeState').textContent, 'MISSION NON RÉUSSIE');
  assert.strictEqual(routeLatched.element('runtimeDetail').textContent,
    'Mission non accomplie | Sécurité : atterrissage imposé');
  assert.strictEqual(routeLatched.sent.length, 1);
  assert.match(routeLatched.sent[0], / OUTCOME grand-prix-route-v2$/);
  assert.strictEqual(routeLatched.events.find(e => e.type === 'webeeblocks-runtime-v2-diagnostic').detail.machineCode,
    'TIME_LIMIT');

  for (const [reason, label] of [
    ['envelope-contact', 'Collision avec un obstacle'],
    ['course-boundary', 'Sortie de piste'],
    ['altitude', 'Altitude interdite'],
    ['low-outside-zone', 'Vol bas hors des zones autorisées'],
    ['wrong-landing', 'Atterrissage non validé : vérifie le centrage et le bon damier'],
    ['time-limit', 'Durée maximale de 210 secondes dépassée']
  ]) {
    const causal = harness({route:true, code:'TIME_LIMIT',
      response:'STATE not-achieved reason=' + reason});
    await causal.context.runProgram();
    assert.strictEqual(causal.element('runtimeState').textContent, 'MISSION NON RÉUSSIE');
    assert.strictEqual(causal.element('runtimeDetail').textContent,
      'Mission non accomplie — ' + label + ' | Sécurité : atterrissage imposé');
  }
  const ambiguous = harness({route:true, code:'TIME_LIMIT',
    response:'STATE not-achieved reason=invalid-route-observation'});
  await ambiguous.context.runProgram();
  assert.strictEqual(ambiguous.element('runtimeDetail').textContent,
    'Mission non accomplie | Sécurité : atterrissage imposé');

  const routeUnproven = harness({route:true, code:'TIME_LIMIT',
    response:'ERR OUTCOME_UNAVAILABLE'});
  await routeUnproven.context.runProgram();
  assert.strictEqual(routeUnproven.element('runtimeState').textContent, 'ERREUR');
  assert.strictEqual(routeUnproven.sent.length, 3);
  assert.match(routeUnproven.sent[1], / FAILURE grand-prix-route-v2$/);
  assert.ok(!routeUnproven.sent.some(m => / COMPLETE grand-prix-route-v2$/.test(m)));

  assert.match(routeUnproven.element('runtimeDetail').textContent,/sans résultat de mission confirmé.*enseignant/);
  assert.doesNotMatch(routeUnproven.element('runtimeDetail').textContent,/210 secondes|atterrissage imposé/);
  // Exact technical codes are actionable without asserting a mission failure
  // or a completed STOP. Unknown codes keep the generic teacher guidance.
  for (const [code, expected] of [
    ['ADMISSION_UNAVAILABLE', /départ n’a pas pu être autorisé/],
    ['SCENE_UNAVAILABLE', /scène demandée n’est pas disponible/],
    ['SCENE_BUSY', /changement de scène n’a pas pu être effectué/],
    ['TIME_UNAVAILABLE', /temps de simulation n’a pas pu être confirmé/],
    ['OUTCOME_UNAVAILABLE', /résultat de la mission n’a pas pu être confirmé/],
    ['OUTCOME_MISMATCH', /résultat reçu ne correspond pas/],
    ['__proto__', /erreur technique/],
    ['constructor', /erreur technique/],
    ['PRIVATE_UNKNOWN_CODE', /erreur technique/]
  ]) {
    const technical = harness({code});
    await technical.context.runProgram();
    assert.strictEqual(technical.element('runtimeState').textContent, 'ERREUR');
    assert.match(technical.element('runtimeDetail').textContent,expected);
    assert.match(technical.element('runtimeDetail').textContent,/enseignant/);
    assert.ok(!technical.element('runtimeDetail').textContent.includes(code));
    assert.strictEqual(technical.sent.length,0,'technical refusal must not fabricate mission evidence');
    assert.strictEqual(technical.events.find(e=>e.type==='webeeblocks-runtime-v2-diagnostic').detail.machineCode,code);
    assert.strictEqual(Outcome.isRetryable({code}),false);
    assert.strictEqual(Outcome.requiresSafeStop({code}),false);
  }

  const unrelatedTimeout = harness({code:'TIME_LIMIT'});
  await unrelatedTimeout.context.runProgram();
  assert.strictEqual(unrelatedTimeout.sent.length, 0);
  assert.strictEqual(unrelatedTimeout.element('runtimeState').textContent, 'ERREUR');

  for (const options of [
    {legacy:true}, {physical:true}, {code:'USER_STOPPED'},
    {code:'PROGRAM_INVALID'}, {code:'UNEXPECTED_TRANSPORT_FAILURE'}
  ]) {
    const excluded = harness(options);
    await excluded.context.runProgram();
    assert.strictEqual(excluded.sent.length, 0, 'no failure-outcome query outside a non-voluntary simulation fail-safe');
    assert.strictEqual(excluded.element('runtimeState').textContent,
      Outcome.classify({code:options.code || 'UNSAFE_OR_TIMEOUT'}).state);
  }

  const stopped = harness({stopRequested:true});
  await stopped.context.runProgram();
  assert.strictEqual(stopped.sent.length, 1, 'voluntary STOP must not query or complete a mission');
  assert.match(stopped.sent[0], / STOP$/);
  assert.strictEqual(stopped.element('runtimeState').textContent, 'ARRÊTÉ');
  assert.strictEqual(stopped.context.runtimeTerminal, true);
  assert.strictEqual(stopped.element('submit').disabled, true);
  assert.strictEqual(stopped.element('resetSimulation').disabled, false,
    'RESET reopens only after the acknowledged voluntary STOP');

  const pending = harness({pending:true});
  const running = pending.context.runProgram();
  for (let index = 0; index < 10 && pending.sent.length === 0; ++index) await Promise.resolve();
  assert.strictEqual(pending.sent.length, 1);
  assert.strictEqual(pending.element('resetSimulation').disabled, true,
    'Reset must not become available while the failure outcome is pending');
  assert.strictEqual(pending.element('runtimeState').textContent, 'EXÉCUTION',
    'awaiting an exact mission-failure witness must not falsely claim airborne flight');
  const requestId = pending.sent[0].split(' ')[2];
  pending.backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE ' + requestId + ' STATE not-achieved');
  await running;
  assert.strictEqual(pending.element('runtimeState').textContent, 'MISSION NON RÉUSSIE');
  assert.strictEqual(pending.element('resetSimulation').disabled, false);
  console.log('PASS production mission failure UI: exact latched negative fast path, non-completion failure probe, fail-closed missing/mismatch/stale/invalid/non-negative evidence, user-stop and physical boundaries, Reset freshness');
}

module.exports = proveMissionFailure;
if (require.main === module) proveMissionFailure().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
