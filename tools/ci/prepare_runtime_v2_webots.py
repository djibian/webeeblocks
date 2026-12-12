#!/usr/bin/env python3
import json
from pathlib import Path

def instrument_ready_delay(source: str) -> str:
    """Delay before the native startup period check, not before READY alone."""
    ready = '  send_text(PREFIX " READY");\n'
    native_check = r'''#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
  if (wb_gps_get_sampling_period(gps) != step ||
      wb_inertial_unit_get_sampling_period(imu) != step ||
      wb_gyro_get_sampling_period(gyro) != step) {
    fprintf(stderr, "GP_ROUTE_CONTROL_PERIOD_MISMATCH\n");
    wb_robot_cleanup(); return 1;
  }
  printf("GP_ROUTE_CONTROL_TIMING physics_ms=%d control_ms=%d range_ms=%d\n",
         (int)wb_robot_get_basic_time_step(), step, range_step);
  fflush(stdout);
#endif
'''
    delay = r'''  printf(PREFIX " CI READY_DELAY_BEGIN time=%.3f\n", wb_robot_get_time());
  fflush(stdout);
  while (wb_robot_get_time() < 12.0) {
    if (wb_robot_step(step) == -1) {
      wb_robot_cleanup();
      return 1;
    }
  }
  position = wb_gps_get_values(gps);
  rpy = wb_inertial_unit_get_roll_pitch_yaw(imu);
  target_x = position[0];
  target_y = position[1];
  target_z = position[2];
  target_yaw = rpy[2];
  previous_x = position[0];
  previous_y = position[1];
  previous_z = position[2];
  previous_time = wb_robot_get_time();
  printf(PREFIX " CI READY_DELAY_END time=%.3f\n", previous_time);
  fflush(stdout);
'''
    anchor = native_check + ready
    if (source.count(ready) != 1 or source.count(anchor) != 1 or
            source.count('GP_ROUTE_CONTROL_PERIOD_MISMATCH') != 1 or
            source.count('GP_ROUTE_CONTROL_TIMING') != 1 or 'CI READY_DELAY_' in source):
        raise SystemExit('Runtime v2 READY instrumentation point not unique')
    return source.replace(anchor, delay + anchor, 1)


def instrument_turn_start(source: str) -> str:
    """Preserve the exact CI witness before either native TURN entry form."""
    prefix = '''        target_x = x;
        target_y = y;
        target_z = z;
        target_yaw = wrap_angle(yaw + request.value * PI / 180.0);
'''
    command = "        command = CMD_TURN;"
    capture = '''#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        gp_turn_start_yaw = yaw;
#endif
'''
    trace = r'''        printf(PREFIX " CI TURN_START angle_deg=%.9f x=%.9f y=%.9f z=%.9f yaw=%.9f target_yaw=%.9f\n",
               request.value, x, y, z, yaw, target_yaw);
        fflush(stdout);
'''
    forms = (prefix + command, prefix + capture + command)
    if ("CI TURN_START" in source or source.count(command) != 1 or
            sum(source.count(form) for form in forms) != 1):
        raise SystemExit('Runtime v2 TURN start instrumentation point not unique')
    needle = next(form for form in forms if source.count(form) == 1)
    return source.replace(needle, prefix + trace + needle[len(prefix):], 1)


def instrument_heading_starts(source: str) -> str:
    """Insert unchanged CI witnesses at the exact legacy or native heading entries."""
    capture = "        target_yaw = yaw;\n"
    native_capture = "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n        /* Keep the commanded heading; XY/Z start from observation. */\n#else\n        target_yaw = yaw;\n#endif\n"
    direction = '''        if (strcmp(request.direction, "forward") == 0) {
          target_x = x + cos(yaw) * request.value;
          target_y = y + sin(yaw) * request.value;
        } else if (strcmp(request.direction, "back") == 0) {
          target_x = x - cos(yaw) * request.value;
          target_y = y - sin(yaw) * request.value;
        } else if (strcmp(request.direction, "left") == 0) {
          target_x = x - sin(yaw) * request.value;
          target_y = y + cos(yaw) * request.value;
        } else {
          target_x = x + sin(yaw) * request.value;
          target_y = y - cos(yaw) * request.value;
        }
'''
    native_direction = ("#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n" +
                        direction.replace("cos(yaw)", "cos(target_yaw)").replace("sin(yaw)", "sin(target_yaw)") +
                        "#else\n" + direction + "#endif\n")
    move_trace = r'''        printf(PREFIX " CI MOVE_START %s x=%.9f y=%.9f yaw=%.9f sim_time=%.9f speed_limit=%.9f\n",
               request.direction, x, y, yaw, now, move_speed_limit);
        fflush(stdout);
'''
    vertical_trace = r'''        printf(PREFIX " CI VERTICAL_START %s x=%.9f y=%.9f z=%.9f yaw=%.9f target_z=%.9f\n",
               request.direction, x, y, z, yaw, target_z);
        fflush(stdout);
'''
    vertical_prefix = "        target_x = x;\n        target_y = y;\n"
    vertical_suffix = "        target_z = next_target_z;\n"
    vertical_command = "        command = CMD_VERTICAL;"
    wait_trace = r'''        printf(PREFIX " CI WAIT_START seconds=%.9f sim_time=%.9f x=%.9f y=%.9f z=%.9f yaw=%.9f\n",
               request.value, now, x, y, z, yaw);
        fflush(stdout);
'''
    wait_prefix = "        target_x = x;\n        target_y = y;\n        target_z = z;\n"
    wait_suffix = ""
    wait_command = "        command = CMD_WAIT;"
    forms = (
        ("MOVE", capture + direction, native_capture + native_direction,
         capture + move_trace + direction, native_capture + move_trace + native_direction),
        ("VERTICAL", vertical_prefix + capture + vertical_suffix + vertical_command,
         vertical_prefix + native_capture + vertical_suffix + vertical_command,
         vertical_prefix + capture + vertical_suffix + vertical_trace + vertical_command,
         vertical_prefix + native_capture + vertical_suffix + vertical_trace + vertical_command),
        ("WAIT", wait_prefix + capture + wait_suffix + wait_command,
         wait_prefix + native_capture + wait_suffix + wait_command,
         wait_prefix + capture + wait_suffix + wait_trace + wait_command,
         wait_prefix + native_capture + wait_suffix + wait_trace + wait_command),
    )
    for kind, legacy, native, legacy_out, native_out in forms:
        command = f"        command = CMD_{kind};"
        if (f"CI {kind}_START" in source or source.count(command) != 1 or
                source.count(legacy) + source.count(native) != 1):
            raise SystemExit(f"Runtime v2 {kind} start instrumentation point not unique")
        if source.count(legacy) == 1:
            source = source.replace(legacy, legacy_out, 1)
        else:
            source = source.replace(native, native_out, 1)
    return source


def instrument_terminal_quit(source: str) -> str:
    """CI-only orderly retirement after the final acknowledged LAND."""
    edits = (
        ('  int active_id = -1;\n',
         '  int active_id = -1;\n  int ci_last_land_id = -1;\n'),
        ('''          trace_land();
          response_ok(active_id);''',
         '''          trace_land();
          ci_last_land_id = active_id;
          response_ok(active_id);'''),
        ('''      if (strncmp(message, PREFIX " REQUEST ", strlen(PREFIX " REQUEST ")) != 0)
        continue;
''',
         r'''      if (strncmp(message, "WEBEEBLOCKS_CI_RUNTIME_V2 QUIT",
                  strlen("WEBEEBLOCKS_CI_RUNTIME_V2 QUIT")) == 0) {
        if (strcmp(message, "WEBEEBLOCKS_CI_RUNTIME_V2 QUIT 41") != 0) {
          printf(PREFIX " CI QUIT_REJECT malformed\n");
          fflush(stdout);
          continue;
        }
        if (ci_last_land_id != 41 || command != CMD_IDLE || active_id != -1 ||
            airborne || failsafe_latched || !land_has_ground_contact(z, origin_z) ||
            !isfinite(vz) || fabs(vz) >= VZ_TOL) {
          printf(PREFIX " CI QUIT_REJECT not_terminal\n");
          fflush(stdout);
          continue;
        }
        printf(PREFIX " CI QUIT_ACCEPT id=41\n");
        fflush(stdout);
        // LAND already stopped the motors. Deliver the terminal log in an
        // ordinary step before asking Webots to shut down.
        if (wb_robot_step(step) == -1) {
          wb_robot_cleanup();
          return 1;
        }
        wb_supervisor_simulation_quit(0);
        wb_robot_cleanup();
        return 0;
      }
      if (strncmp(message, PREFIX " REQUEST ", strlen(PREFIX " REQUEST ")) != 0)
        continue;
      ci_last_land_id = -1;
'''),
    )
    for before, after in edits:
        if source.count(before) != 1 or after in source:
            raise SystemExit('Runtime v2 terminal instrumentation point not unique')
        source = source.replace(before, after, 1)
    return source


ROOT = Path(__file__).resolve().parents[2]
html_path = ROOT / 'plugins/robot_windows/blockly_v2/blockly_v2.html'
controller_path = ROOT / 'controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c'
fixture = (ROOT / 'tools/ci/fixtures/CrazyflieReactiveV2.xml').read_text(encoding='utf-8')
html = html_path.read_text(encoding='utf-8')

# CI-only discrimination seam: keep the real controller alive but intentionally
# postpone READY long enough for the real Robot Window to prove its pre-READY
# behavior. This mutation happens only in the checked-out CI working tree.
controller = controller_path.read_text(encoding='utf-8')
controller = instrument_ready_delay(controller)
controller = instrument_heading_starts(controller)
move_end_needle = '''          trace_move(active_direction, active_value);
          response_ok(active_id);'''
move_end_replacement = r'''          trace_move(active_direction, active_value);
          printf(PREFIX " CI MOVE_END %s x=%.9f y=%.9f yaw=%.9f sim_time=%.9f speed_limit=%.9f\n",
                 active_direction, x, y, yaw, now, move_speed_limit);
          fflush(stdout);
          response_ok(active_id);'''
if move_end_needle not in controller:
    raise SystemExit('Runtime v2 MOVE end instrumentation point not found')
controller = controller.replace(move_end_needle, move_end_replacement, 1)
vertical_end_needle = '''          trace_vertical(active_direction, active_value);
          response_ok(active_id);'''
vertical_end_replacement = r'''          trace_vertical(active_direction, active_value);
          printf(PREFIX " CI VERTICAL_END %s x=%.9f y=%.9f z=%.9f yaw=%.9f\n",
                 active_direction, x, y, z, yaw);
          fflush(stdout);
          response_ok(active_id);'''
if vertical_end_needle not in controller:
    raise SystemExit('Runtime v2 VERTICAL end instrumentation point not found')
controller = controller.replace(vertical_end_needle, vertical_end_replacement, 1)
controller = instrument_turn_start(controller)
turn_end_needle = '''          trace_turn(active_value);
          response_ok(active_id);'''
turn_end_replacement = r'''          trace_turn(active_value);
          printf(PREFIX " CI TURN_END angle_deg=%.9f x=%.9f y=%.9f z=%.9f yaw=%.9f target_yaw=%.9f\n",
                 active_value, x, y, z, yaw, target_yaw);
          fflush(stdout);
          response_ok(active_id);'''
if turn_end_needle not in controller:
    raise SystemExit('Runtime v2 TURN end instrumentation point not found')
controller = controller.replace(turn_end_needle, turn_end_replacement, 1)
wait_end_needle = '''        trace_wait(active_value, now - action_start);
        response_ok(active_id);'''
wait_end_replacement = r'''        trace_wait(active_value, now - action_start);
        printf(PREFIX " CI WAIT_END seconds=%.9f sim_time=%.9f x=%.9f y=%.9f z=%.9f yaw=%.9f\n",
               active_value, now, x, y, z, yaw);
        fflush(stdout);
        response_ok(active_id);'''
if wait_end_needle not in controller:
    raise SystemExit('Runtime v2 WAIT end instrumentation point not found')
controller = controller.replace(wait_end_needle, wait_end_replacement, 1)
controller = instrument_terminal_quit(controller)
controller_path.write_text(controller, encoding='utf-8')

# The native controller is deliberately held back until 12 simulated seconds,
# which can exceed the production 35-second READY handshake wall budget on
# software-rendered CI. Extend ONLY the CI-instrumented READY waiter, not the
# production file or any WWI command/effect timeout. The real native READY,
# blocked Submit/AST pre-READY, and causal post-READY evidence remain mandatory.
backend_path = ROOT / 'plugins/robot_windows/blockly/webeeblocks/wwi_backend.js'
backend = backend_path.read_text(encoding='utf-8')
ready_timeout_needle = "reject(new Error('Runtime v2 READY timeout'));\n      }, self.timeoutMs);"
if backend.count(ready_timeout_needle) != 1:
    raise SystemExit('Runtime v2 READY timeout instrumentation point not unique')
backend_path.write_text(
    backend.replace(ready_timeout_needle,
                    "reject(new Error('Runtime v2 READY timeout'));\n      }, 90000);", 1),
    encoding='utf-8',
)

script = r'''
<script>
(async function() {
  function sleep(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }
  let seq = 0;
  let chain = Promise.resolve();
  let astEvents = 0;
  const wwiTx = [];
  // NATIVE_PROTOCOL_PROBES_V1: separate test-only raw requests from the
  // production interpreter's unchanged causal request sequence.
  const protocolCases = [
    [2000000001, 'SPIN', 'INVALID_REQUEST'],
    [2000000002, 'TAKEOFF not-a-number', 'INVALID_REQUEST'],
    [2000000003, 'MOVE forward 0.3 extra', 'INVALID_REQUEST'],
    [2000000004, 'LAND extra', 'INVALID_REQUEST'],
    [2000000005, 'SPEED 0.10', 'BUSY']
  ];
  const probeReplies = [];
  let busyIssued = false;
  function report(event, detail) {
    const payload = {seq: seq++, event, detail: detail === undefined ? null : detail, wall_ms: Date.now()};
    chain = chain.then(async () => {
      const response = await fetch('http://127.0.0.1:8765/event', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)
      });
      if (response.status !== 204)
        throw new Error('CI event was not durably accepted: ' + response.status);
    });
    return chain;
  }
  function snapshot() {
    const submit = document.getElementById('submit');
    const state = document.getElementById('runtimeState');
    const detail = document.getElementById('runtimeDetail');
    return {
      readyState: document.readyState,
      hasBlockly: typeof window.Blockly !== 'undefined',
      blocklyVersion: typeof window.Blockly !== 'undefined' ? String(window.Blockly.VERSION || '') : null,
      hasActivities: typeof window.WebeeBlocksActivities !== 'undefined',
      hasProfiles: typeof window.WebeeBlocksActivityProfiles !== 'undefined',
      hasAst: typeof window.WebeeBlocksSemanticAst !== 'undefined',
      hasInterpreter: typeof window.WebeeBlocksInterpreter !== 'undefined',
      hasContract: typeof window.WebeeBlocksActivityContract !== 'undefined',
      hasBackendClass: typeof window.WebeeBlocksWwiBackend !== 'undefined',
      hasWorkspace: !!window.workspace,
      hasRobotWindow: !!window.robotWindow,
      hasBackend: !!window.runtimeBackend,
      backendReady: window.runtimeBackend ? window.runtimeBackend.ready : null,
      backendNextId: window.runtimeBackend ? window.runtimeBackend.nextId : null,
      backendPending: window.runtimeBackend ? Object.keys(window.runtimeBackend.pending || {}).length : null,
      runtimeRunning: !!window.runtimeRunning,
      astEvents: astEvents,
      wwiTxCount: wwiTx.length,
      submitDisabled: submit ? submit.disabled : null,
      state: state ? state.textContent : null,
      detail: detail ? detail.textContent : null
    };
  }
  async function waitFor(predicate, label, timeoutMs) {
    const start = Date.now();
    let nextDiag = start;
    while (Date.now() - start < timeoutMs) {
      if (predicate()) return;
      if (Date.now() >= nextDiag) {
        await report('DIAG', snapshot());
        nextDiag = Date.now() + 2000;
      }
      await sleep(25);
    }
    throw new Error('timeout waiting for ' + label + ': ' + JSON.stringify(snapshot()));
  }
  function normalizeWwiRequest(message) {
    const match = String(message).match(/^WEBEEBLOCKS_RUNTIME_V2 REQUEST (\d+) (.+)$/);
    if (!match)
      throw new Error('unexpected WWI request framing: ' + String(message));
    const id = Number(match[1]);
    const command = match[2];
    if (/^SCENE legacy-v1 [0-9a-f]{64}$/.test(command))
      return {id, command: 'SCENE_LEGACY'};
    if (command.startsWith('TAKEOFF '))
      return {id, command: 'TAKEOFF'};
    if (command === 'RANGE front')
      return {id, command: 'RANGE'};
    if (command.startsWith('MOVE left '))
      return {id, command: 'MOVE_LEFT'};
    if (command.startsWith('MOVE forward '))
      return {id, command: 'MOVE_FORWARD'};
    if (command === 'LAND')
      return {id, command: 'LAND'};
    throw new Error('unexpected WWI request command: ' + command);
  }

  window.addEventListener('error', event => report('WINDOW_ERROR', {
    message: event.message, filename: event.filename, lineno: event.lineno, colno: event.colno
  }));
  window.addEventListener('unhandledrejection', event => report('UNHANDLED_REJECTION', String(event.reason)));
  window.addEventListener('webeeblocks-runtime-v2', event => report('STATE', event.detail));
  window.addEventListener('webeeblocks-runtime-v2-ast', event => {
    astEvents += 1;
    report('AST', event.detail);
  });
  window.addEventListener('webeeblocks-wwi', event => {
    const raw = String(event.detail);
    report('WWI_RX', raw);
    const match = raw.match(/^WEBEEBLOCKS_RUNTIME_V2 RESPONSE (200000000[1-5])(?:\s|$)/);
    if (!match) return;
    const id = Number(match[1]);
    const entry = protocolCases.find(item => item[0] === id);
    const detail = {raw, id, pendingProbe:!!runtimeBackend.pending[id],
      pendingTakeoff:!!runtimeBackend.pending[2], running:!!window.runtimeRunning};
    probeReplies.push(detail);
    report('NATIVE_PROTOCOL_RX', detail);
  });

  try {
    await report('HARNESS_START', snapshot());

    // The CI controller intentionally withholds READY until simulation time 12 s.
    // Observe the actual product UI during that interval, with a valid program
    // already loaded so an old eager runProgram() would generate AST/WWI traffic.
    await waitFor(() => window.workspace && window.runtimeBackend && window.robotWindow,
      'Runtime v2 pre-READY objects', 12000);
    if (String(Blockly.VERSION || '') !== '13.2.1')
      throw new Error('unexpected runtime Blockly.VERSION=' + String(Blockly.VERSION || ''));
    await report('BLOCKLY_VERSION', String(Blockly.VERSION));

    // Observe the exact product WWI commands emitted by the shared interpreter.
    const originalRobotWindowSend = robotWindow.send.bind(robotWindow);
    async function sendQuitProbe(phase, raw) {
      await report('CI_QUIT_TX', {phase, raw});
      originalRobotWindowSend(raw);
    }
    function sendProtocolProbe(entry) {
      const raw = 'WEBEEBLOCKS_RUNTIME_V2 REQUEST ' + entry[0] + ' ' + entry[1];
      if (runtimeBackend.pending[entry[0]] || runtimeBackend.nextId >= entry[0])
        throw new Error('test-only probe ID collides with product request');
      report('NATIVE_PROTOCOL_TX', {raw, id:entry[0]});
      originalRobotWindowSend(raw);
    }
    robotWindow.send = function(message) {
      const text = String(message);
      if (text.startsWith('WEBEEBLOCKS_RUNTIME_V2 REQUEST ')) {
        wwiTx.push(text);
        report('WWI_TX', text);
      }
      const result = originalRobotWindowSend(message);
      // The first real TAKEOFF is request 2. Queue the valid competing
      // command immediately after it on the SAME ordered WWI transport.
      if (/^WEBEEBLOCKS_RUNTIME_V2 REQUEST 2 TAKEOFF /.test(text)) {
        if (busyIssued || !runtimeBackend.pending[2] || !window.runtimeRunning)
          throw new Error('BUSY probe is not bound to active product TAKEOFF');
        busyIssued = true;
        sendProtocolProbe(protocolCases[4]);
      }
      return result;
    };

    workspace.clear();
    const fixtureDom = Blockly.utils.xml.textToDom(__FIXTURE__);
    Blockly.Xml.domToWorkspace(fixtureDom, workspace);
    await report('FIXTURE_IMPORTED', {topBlocks: workspace.getTopBlocks(false).length});
    await sleep(50);

    const submit = document.getElementById('submit');
    const state = document.getElementById('runtimeState');
    const preNextId = runtimeBackend.nextId;
    if (runtimeBackend.ready !== false)
      throw new Error('backend became ready before delayed controller READY: ' + JSON.stringify(snapshot()));
    if (!submit.disabled)
      throw new Error('Submit enabled before controller READY: ' + JSON.stringify(snapshot()));
    if (state.textContent !== 'INITIALISATION')
      throw new Error('UI not INITIALISATION before controller READY: ' + JSON.stringify(snapshot()));
    await report('PRE_READY', snapshot());

    // Exercise both user click semantics and the public run function. Neither may
    // compile an AST nor emit a product request while backend.ready is false.
    submit.click();
    await window.runProgram();
    await sleep(300);
    if (astEvents !== 0)
      throw new Error('AST generated before controller READY');
    if (runtimeBackend.nextId !== preNextId)
      throw new Error('WWI request id consumed before controller READY');
    if (Object.keys(runtimeBackend.pending || {}).length !== 0)
      throw new Error('pending WWI request exists before controller READY');
    if (wwiTx.length !== 0)
      throw new Error('WWI request emitted before controller READY: ' + JSON.stringify(wwiTx));
    if (window.runtimeRunning)
      throw new Error('runtime entered running state before controller READY');
    if (!submit.disabled || state.textContent !== 'INITIALISATION' || runtimeBackend.ready !== false)
      throw new Error('pre-READY guard changed UI/backend state: ' + JSON.stringify(snapshot()));
    await report('PRE_READY_GUARD_OK', snapshot());

    // Twelve seconds of intentionally delayed Webots simulation can take more
    // than 30 wall seconds on a contended Mesa runner. The gate still requires
    // the *real* native READY; absence of READY remains a bounded failure.
    await waitFor(() => runtimeBackend.ready === true, 'controller READY message', 75000);
    await waitFor(() => !submit.disabled && state.textContent === 'PRÊT', 'post-READY UI enable', 2000);
    await report('READY', snapshot());
    await sendQuitProbe('early', 'WEBEEBLOCKS_CI_RUNTIME_V2 QUIT 41');

    // The malformed commands use real native WWI, not mock backend calls.
    // They must not allocate product IDs, ASTs or pending requests.
    const beforeProtocol = snapshot();
    for (const entry of protocolCases.slice(0,4)) sendProtocolProbe(entry);
    await waitFor(() => probeReplies.length >= 4, 'native malformed request refusals', 10000);
    const afterProtocol = snapshot();
    if (JSON.stringify(probeReplies.map(item => item.raw)) !== JSON.stringify(
        protocolCases.slice(0,4).map(entry => 'WEBEEBLOCKS_RUNTIME_V2 RESPONSE ' + entry[0] + ' ERR ' + entry[2])) ||
        probeReplies.some(item => item.pendingProbe || item.pendingTakeoff || item.running) ||
        afterProtocol.backendNextId !== beforeProtocol.backendNextId ||
        afterProtocol.backendPending !== 0 || afterProtocol.astEvents !== beforeProtocol.astEvents ||
        afterProtocol.wwiTxCount !== beforeProtocol.wwiTxCount ||
        !afterProtocol.backendReady || afterProtocol.state !== 'PRÊT')
      throw new Error('native malformed request rejection changed product state');
    await report('NATIVE_PROTOCOL_IDLE_OK', afterProtocol);

    // Discriminating fail-closed proof on the actual WWI backend object. Remove
    // range(front) only from the backend contract and require ActivityContract to
    // reject the valid workspace before the interpreter can emit TAKEOFF or RANGE.
    const originalCapabilities = runtimeBackend.capabilities;
    runtimeBackend.capabilities = Object.freeze({
      actions: originalCapabilities.actions.slice(),
      rangeDirections: [],
      moveDirections: originalCapabilities.moveDirections.slice(),
      verticalDirections: originalCapabilities.verticalDirections.slice()
    });
    const negativeNextId = runtimeBackend.nextId;
    const negativeTxCount = wwiTx.length;
    let negativeRejected = false;
    try {
      await WebeeBlocksActivityContract.execute(
        runtimeProfile,
        workspace,
        WebeeBlocksSemanticAst,
        WebeeBlocksInterpreter,
        runtimeBackend,
        {maxSteps: 1000}
      );
    } catch (error) {
      negativeRejected = true;
      await report('BACKEND_CAPABILITY_REJECTED', error && error.message ? error.message : String(error));
    } finally {
      runtimeBackend.capabilities = originalCapabilities;
    }
    if (!negativeRejected)
      throw new Error('missing range(front) backend capability was accepted');
    if (runtimeBackend.nextId !== negativeNextId)
      throw new Error('fail-closed preflight consumed WWI request id');
    if (wwiTx.length !== negativeTxCount)
      throw new Error('fail-closed preflight emitted WWI request: ' + JSON.stringify(wwiTx.slice(negativeTxCount)));
    if (Object.keys(runtimeBackend.pending || {}).length !== 0)
      throw new Error('fail-closed preflight left pending WWI request');
    await report('BACKEND_CAPABILITY_GUARD_OK', snapshot());

    const ast = WebeeBlocksSemanticAst.compileWorkspace(workspace);
    await report('FIXTURE_AST', ast);
    submit.click();
    await report('SUBMIT', 'clicked');
    await waitFor(() => document.getElementById('runtimeState').textContent === 'TERMINÉ', 'Runtime v2 completion', 70000);

    if (!busyIssued || probeReplies.length !== 5 ||
        probeReplies[4].raw !== 'WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2000000005 ERR BUSY' ||
        probeReplies[4].pendingProbe || !probeReplies[4].pendingTakeoff || !probeReplies[4].running)
      throw new Error('native BUSY did not preserve the active product TAKEOFF');
    await report('NATIVE_PROTOCOL_BUSY_OK', probeReplies[4]);
    const normalized = wwiTx.map(normalizeWwiRequest);
    const expectedCommands = ['SCENE_LEGACY','TAKEOFF','RANGE','MOVE_LEFT','RANGE','MOVE_FORWARD','RANGE','MOVE_LEFT','LAND'];
    const actualCommands = normalized.map(entry => entry.command);
    const actualIds = normalized.map(entry => entry.id);
    if (JSON.stringify(actualCommands) !== JSON.stringify(expectedCommands))
      throw new Error('unexpected WWI request sequence: ' + JSON.stringify(actualCommands));
    if (JSON.stringify(actualIds) !== JSON.stringify([1,2,3,4,5,6,7,8,9]))
      throw new Error('unexpected WWI request ids: ' + JSON.stringify(actualIds));
    await report('WWI_SEQUENCE_OK', normalized);

    const lateralRanges = {};
    for (const direction of ['left', 'right']) {
      const value = await runtimeBackend.readRange(direction);
      if (!Number.isFinite(value) || value < 0 || value > 2.001)
        throw new Error('invalid ' + direction + ' range sample: ' + String(value));
      lateralRanges[direction] = value;
    }
    await report('LATERAL_RANGES_OK', lateralRanges);

    const rearRange = await runtimeBackend.readRange('back');
    if (!Number.isFinite(rearRange) || rearRange < 0 || rearRange > 2.001)
      throw new Error('invalid back range sample: ' + String(rearRange));
    await report('REAR_RANGE_OK', {back:rearRange});

    const upwardRange = await runtimeBackend.readRange('up');
    if (!Number.isFinite(upwardRange) || upwardRange < 1.5 || upwardRange > 2.001)
      throw new Error('invalid upward open-sky range sample: ' + String(upwardRange));
    await report('UP_RANGE_OK', {up:upwardRange});

    await runtimeBackend.resetSimulation();
    const lightTxStart = wwiTx.length;
    workspace.clear();
    const lightTakeoff = workspace.newBlock('webeeblocks_v2_takeoff');
    const lightBlue = workspace.newBlock('webeeblocks_v2_light');
    const lightOff = workspace.newBlock('webeeblocks_v2_light');
    const lightLand = workspace.newBlock('webeeblocks_v2_land');
    const lightNumber=workspace.newBlock('math_number');
    lightNumber.setFieldValue('0.4','NUM');
    lightTakeoff.getInput('HEIGHT').connection.connect(lightNumber.outputConnection);
    lightBlue.setFieldValue('blue', 'COLOR');
    lightOff.setFieldValue('off', 'COLOR');
    lightTakeoff.nextConnection.connect(lightBlue.previousConnection);
    lightBlue.nextConnection.connect(lightOff.previousConnection);
    lightOff.nextConnection.connect(lightLand.previousConnection);
    const lightAst = WebeeBlocksSemanticAst.compileWorkspace(workspace);
    const expectedLightAst = {version:1,semantics:'webeeblocks-ast-v1',program:[
      {kind:'takeoff',height_m:0.4},{kind:'set_light',color:'blue'},{kind:'set_light',color:'off'},{kind:'land'}
    ]};
    if (JSON.stringify(lightAst) !== JSON.stringify(expectedLightAst))
      throw new Error('unexpected Color LED AST: ' + JSON.stringify(lightAst));
    await WebeeBlocksActivityContract.execute(
      runtimeProfile, workspace, WebeeBlocksSemanticAst, WebeeBlocksInterpreter, runtimeBackend, {maxSteps:20}
    );
    const lightRequests = wwiTx.slice(lightTxStart).map(text => text.replace(/^WEBEEBLOCKS_RUNTIME_V2 REQUEST \d+ /, '').replace(/^SCENE legacy-v1 [0-9a-f]{64}$/, 'SCENE legacy-v1'));
    const expectedLightRequests = [
      // RESET revoked the scene identity: require this one acknowledged setup
      // before the unchanged four-command LED program, without filtering traffic.
      'SCENE legacy-v1',
      'TAKEOFF ' + Number(0.4).toPrecision(17),
      'LIGHT blue',
      'LIGHT off',
      'LAND'
    ];
    if (JSON.stringify(lightRequests) !== JSON.stringify(expectedLightRequests))
      throw new Error('unexpected Color LED WWI sequence: ' + JSON.stringify(lightRequests));
    await report('COLOR_LED_OK', {ast:lightAst, requests:lightRequests});

    await runtimeBackend.resetSimulation();
    await runtimeBackend.takeoff(0.35);
    await runtimeBackend.move('back', 0.20);
    await runtimeBackend.move('right', 0.20);
    await runtimeBackend.vertical('up', 0.10);
    await runtimeBackend.vertical('down', 0.10);
    await runtimeBackend.turn(30);
    await runtimeBackend.turn(-30);
    await runtimeBackend.wait(0.5);
    await runtimeBackend.land();
    await report('HORIZONTAL_MOVES_OK', {directions:['back','right']});
    await report('VERTICAL_MOVES_OK', {directions:['up','down'], distance_m:0.10});
    await report('YAW_TURNS_OK', {angles_deg:[30,-30]});
    await report('WAIT_OK', {seconds:0.5});

    await runtimeBackend.resetSimulation();
    let invalidSpeedRejected = false;
    try {
      await runtimeBackend.setSpeed(0.36);
    } catch (error) {
      invalidSpeedRejected = error && error.code === 'INVALID_SPEED';
    }
    if (!invalidSpeedRejected)
      throw new Error('out-of-envelope Webots speed was not rejected fail-closed');
    await report('SPEED_REJECT_OK', {speed_m_s:0.36, code:'INVALID_SPEED'});

    // Keep the speed witness above the 1.10 m FIRST_OBSTACLE so this proof
    // isolates horizontal speed semantics from obstacle/contact variability.
    await runtimeBackend.takeoff(1.30);
    await runtimeBackend.setSpeed(0.10);
    await runtimeBackend.move('forward', 0.30);
    await runtimeBackend.setSpeed(0.35);
    await runtimeBackend.move('back', 0.30);
    await runtimeBackend.land();
    await report('SPEED_SELECTION_OK', {slow_m_s:0.10, fast_m_s:0.35, distance_m:0.30});

    await runtimeBackend.resetSimulation();
    await runtimeBackend.takeoff(1.30);
    await runtimeBackend.move('forward', 0.30);
    await runtimeBackend.land();
    await report('SPEED_RESET_OK', {default_m_s:0.35, distance_m:0.30});

    if (probeReplies.length !== 5)
      throw new Error('unexpected duplicate native protocol reply');
    if (wwiTx[wwiTx.length - 1] !== 'WEBEEBLOCKS_RUNTIME_V2 REQUEST 41 LAND' ||
        runtimeBackend.nextId !== 42 || Object.keys(runtimeBackend.pending).length !== 0 ||
        window.runtimeRunning || !runtimeBackend.ready)
      throw new Error('final LAND is not the completed terminal request');
    await report('DONE', document.getElementById('runtimeDetail').textContent);
    await chain;
    console.log('WEBEEBLOCKS_CI_RUNTIME_V2_DONE');
    await sendQuitProbe('malformed', 'WEBEEBLOCKS_CI_RUNTIME_V2 QUIT 40');
    await sendQuitProbe('final', 'WEBEEBLOCKS_CI_RUNTIME_V2 QUIT 41');
  } catch (error) {
    await report('ERROR', error && error.stack ? error.stack : String(error));
    await report('FINAL_DIAG', snapshot());
    await chain;
    console.error('WEBEEBLOCKS_CI_RUNTIME_V2_ERROR=' + (error && error.stack ? error.stack : String(error)));
  }
})();
</script>
'''.replace('__FIXTURE__', json.dumps(fixture))

html_path.write_text(html + '\n' + script, encoding='utf-8')
print('Prepared Runtime v2 real Robot Window harness with causal pre-READY, backend-capability and WWI-sequence discrimination.')
