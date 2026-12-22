#!/usr/bin/env python3
from __future__ import annotations
import html, http.server, json, os, pathlib, re, shutil, signal, socketserver, subprocess, sys, threading, time
HERE=pathlib.Path(__file__).resolve().parent; REPO_ROOT=HERE.parents[1]; HARNESS=pathlib.Path('tools/ci/runtime_v2_core_harness.html')
def browser_binary():
    for candidate in (os.environ.get('CHROME_BIN'),'google-chrome','google-chrome-stable','chromium','chromium-browser'):
        if candidate and shutil.which(candidate): return shutil.which(candidate) or candidate
    raise RuntimeError('no Chrome/Chromium binary found; set CHROME_BIN')
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self,fmt,*args): pass
class StepNavigationHandler(QuietHandler):
    def do_GET(self):
        if self.path == '/plugins/' and self.headers.get('Upgrade', '').lower() == 'websocket':
            # Standalone UI smokes observe the real product DOM without a
            # native simulator. Leave their real WWI connection pending until
            # the browser exits, rather than race an unrelated HTTP rejection.
            self.server.smoke_done.wait()
            return
        super().do_GET()

def collect_browser_dom(process, timeout):
    # A timeout may mean a descendant still holds a pipe after the browser
    # itself exited. Only tolerate the host-requested SIGKILL shutdown case.
    kill_requested = False
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        if process.poll() is None:
            process.kill()
            kill_requested = True
        stdout, stderr = process.communicate()
    forced_shutdown = (kill_requested and os.name == 'posix' and
                       process.returncode == -signal.SIGKILL)
    return stdout, stderr, forced_shutdown

def main():
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure'): stream.reconfigure(line_buffering=True)
    os.chdir(REPO_ROOT)
    clock_boundary_test=subprocess.run([sys.executable,'tools/ci/test_grand_prix_simulation_time.py'])
    if clock_boundary_test.returncode:
        return clock_boundary_test.returncode
    print('PASS exact simulation duration at scoring/deadline boundaries (not mission acceptance)')
    scene_test=subprocess.run([sys.executable,'tools/ci/test_runtime_v2_activity_scene.py'],text=True,capture_output=True)
    if scene_test.returncode:
        print('FAIL Runtime v2 physical scene isolation',file=sys.stderr);print(scene_test.stdout,file=sys.stderr);print(scene_test.stderr,file=sys.stderr);return scene_test.returncode
    print(scene_test.stdout.strip())
    # These independent Activity 2 tests exercise the *real C* oracle core
    # and its 3D scene contract. Never treat geometry-only green as native
    # Webots contact, scene selection, or a pupil-program PASS.
    for altitude_proof in (
        'tools/ci/test_progression_altitude_scene.py',
        'tools/ci/test_progression_altitude_native.py',
    ):
        result=subprocess.run([sys.executable, altitude_proof],text=True,capture_output=True)
        if result.returncode:
            print('FAIL Activity 2 independently compiled native-oracle proof: '+altitude_proof,file=sys.stderr)
            print(result.stdout,file=sys.stderr);print(result.stderr,file=sys.stderr)
            return result.returncode
        print('PASS Activity 2 executable proof: '+altitude_proof)
    orientation_scene_test=subprocess.run([sys.executable,'tools/ci/test_progression_orientation_scene.py'],text=True,capture_output=True)
    if orientation_scene_test.returncode:
        print('FAIL Activity 3 3D orientation scene static geometry',file=sys.stderr)
        print(orientation_scene_test.stdout,file=sys.stderr)
        print(orientation_scene_test.stderr,file=sys.stderr)
        return orientation_scene_test.returncode
    print(orientation_scene_test.stdout.strip())
    orientation_oracle_test=subprocess.run([sys.executable,'tools/ci/test_progression_orientation_oracle.py'],text=True,capture_output=True)
    if orientation_oracle_test.returncode:
        print('FAIL Activity 3 3D heading-and-order oracle',file=sys.stderr)
        print(orientation_oracle_test.stdout,file=sys.stderr)
        print(orientation_oracle_test.stderr,file=sys.stderr)
        return orientation_oracle_test.returncode
    print(orientation_oracle_test.stdout.strip())
    # A7 Draft: compile the exact C oracle and falsify lateral H bypass,
    # skipped gate, missing yaw, stale replay and contact independently.
    # This is NOT a native Webots flight or a classroom/hardware PASS.
    for mini_gp_path in (
        'tools/ci/test_progression_mini_grand_prix_scene.py',
        'tools/ci/test_progression_mini_grand_prix_oracle.py',
    ):
        mini_gp_test=subprocess.run([sys.executable,mini_gp_path],text=True,capture_output=True)
        if mini_gp_test.returncode:
            print('FAIL Activity 7 scene or isolated C oracle: '+mini_gp_path,file=sys.stderr)
            print(mini_gp_test.stdout,file=sys.stderr)
            print(mini_gp_test.stderr,file=sys.stderr)
            return mini_gp_test.returncode
        print('PASS Activity 7 isolated proof: '+mini_gp_path)
    up_range_test=subprocess.run([sys.executable,'tools/ci/test_runtime_v2_up_range.py'],text=True,capture_output=True)
    if up_range_test.returncode:
        print('FAIL Runtime v2 upward Multi-ranger wiring contract',file=sys.stderr);print(up_range_test.stdout,file=sys.stderr);print(up_range_test.stderr,file=sys.stderr);return up_range_test.returncode
    print(up_range_test.stdout.strip())
    color_led_visual_test=subprocess.run([sys.executable,'tools/ci/test_color_led_deck_visual.py'],text=True,capture_output=True)
    if color_led_visual_test.returncode:
        print('FAIL Color LED deck visual contract',file=sys.stderr);print(color_led_visual_test.stdout,file=sys.stderr);print(color_led_visual_test.stderr,file=sys.stderr);return color_led_visual_test.returncode
    print(color_led_visual_test.stdout.strip())
    # B4-I0: compile the real Qt-free FileBroker parser and prove that its
    # browser-path protection is detected by an executable adversarial mutant.
    file_broker_test=subprocess.run([sys.executable,'tools/ci/test_runtime_v2_file_broker_native.py'],text=True,capture_output=True)
    if file_broker_test.returncode:
        print('FAIL B4 native project-file broker protocol',file=sys.stderr);print(file_broker_test.stdout,file=sys.stderr);print(file_broker_test.stderr,file=sys.stderr);return file_broker_test.returncode
    print(file_broker_test.stdout.strip())
    expected_starters = {
        '01-sequence.wbb':'progression-sequence-v1',
        '02-altitude.wbb':'progression-altitude-v1',
        '03-orientation.wbb':'progression-orientation-3d-v1',
        '04-observer-decision.wbb':'progression-decision-h-v1',
        '05-reactive.wbb':'progression-reactive-v1',
        '06-multi-perception.wbb':'progression-combined-decisions-v1',
        '07-mini-grand-prix.wbb':'progression-mini-grand-prix-v1',
        '08-autonomous-strategy.wbb':'progression-autonomous-strategy-v1',
    }
    starter_dir=pathlib.Path('activities/progression')
    actual_starters=sorted(path.name for path in starter_dir.glob('*.wbb'))
    if actual_starters != list(expected_starters):
        print('FAIL progression starter order', actual_starters, file=sys.stderr); return 1
    for filename, activity_id in expected_starters.items():
        project=json.loads((starter_dir / filename).read_text(encoding='utf-8'))
        if project.get('activity',{}).get('id') != activity_id:
            print(f'FAIL progression starter mapping {filename}', file=sys.stderr); return 1
    # The retired Activity 2 remains a valid historical .wbb, but must not
    # occupy a second numbered slot in the eight active classroom starters.
    archived=pathlib.Path('activities/historique/02-precise-movement.wbb')
    if not archived.is_file():
        print('FAIL original Activity 2 archive missing', file=sys.stderr); return 1
    archived_project=json.loads(archived.read_text(encoding='utf-8'))
    if (archived_project.get('activity',{}).get('id') != 'progression-precise-movement-v1'
            or archived_project.get('activity',{}).get('semantics') != 'webeeblocks-ast-v1'):
        print('FAIL original Activity 2 archive identity/semantics', file=sys.stderr); return 1
    original3=pathlib.Path('activities/historique/03-repeat.wbb')
    if not original3.is_file():
        print('FAIL historical Activity 3 archive missing', file=sys.stderr); return 1
    original3_project=json.loads(original3.read_text(encoding='utf-8'))
    if (original3_project.get('activity',{}).get('id') != 'progression-repeat-v1'
            or original3_project.get('activity',{}).get('semantics') != 'webeeblocks-ast-v1'):
        print('FAIL archived Activity 3 identity/semantics', file=sys.stderr); return 1
    original4=pathlib.Path('activities/historique/04-simple-decision.wbb')
    if not original4.is_file():
        print('FAIL historical Activity 4 archive missing', file=sys.stderr); return 1
    original4_project=json.loads(original4.read_text(encoding='utf-8'))
    if (original4_project.get('activity',{}).get('id') != 'progression-simple-decision-v1'
            or original4_project.get('activity',{}).get('semantics') != 'webeeblocks-ast-v1'):
        print('FAIL archived Activity 4 identity/semantics', file=sys.stderr); return 1
    print('PASS one-to-one progression starter mapping with archived original Activities 2, 3 and 4')
    toolbox_defaults_test=subprocess.run(['node','plugins/robot_windows/blockly_v2/test_toolbox_defaults.js'],text=True,capture_output=True)
    if toolbox_defaults_test.returncode:
        print('FAIL Runtime v2 Blockly toolbox defaults',file=sys.stderr)
        print(toolbox_defaults_test.stdout,file=sys.stderr)
        print(toolbox_defaults_test.stderr,file=sys.stderr)
        return toolbox_defaults_test.returncode
    print(toolbox_defaults_test.stdout.strip())
    variable_test=subprocess.run(['node','tools/ci/test_runtime_v2_variables.js'],text=True,capture_output=True)
    if variable_test.returncode:
        print('FAIL Runtime v2 variables/memory contract',file=sys.stderr);print(variable_test.stdout,file=sys.stderr);print(variable_test.stderr,file=sys.stderr);return variable_test.returncode
    print(variable_test.stdout.strip())
    # This child owns the long real-Webots progression chain. Inherit stdout/stderr
    # so every completed mission remains visible while the healthy run continues.
    activity_outcome_test=subprocess.run(['node','tools/ci/test_runtime_activity_outcome.js'])
    if activity_outcome_test.returncode:
        print('FAIL Runtime activity mission outcome contract',file=sys.stderr);return activity_outcome_test.returncode
    physical_capability_test=subprocess.run(['node','tools/ci/test_physical_capability_contract.js'],text=True,capture_output=True)
    if physical_capability_test.returncode:
        print('FAIL read-only physical capability contract',file=sys.stderr);print(physical_capability_test.stdout,file=sys.stderr);print(physical_capability_test.stderr,file=sys.stderr);return physical_capability_test.returncode
    print(physical_capability_test.stdout.strip())
    physical_probe_test=subprocess.run([sys.executable,'tools/ci/test_physical_capability_probe.py'],text=True,capture_output=True)
    if physical_probe_test.returncode:
        print('FAIL read-only Crazyradio capability evidence',file=sys.stderr);print(physical_probe_test.stdout,file=sys.stderr);print(physical_probe_test.stderr,file=sys.stderr);return physical_probe_test.returncode
    print(physical_probe_test.stdout.strip())
    physical_supervisor_test=subprocess.run([sys.executable,'tools/ci/test_physical_supervisor_state.py'],text=True,capture_output=True)
    if physical_supervisor_test.returncode:
        print('FAIL connection-epoch physical supervisor freshness',file=sys.stderr);print(physical_supervisor_test.stdout,file=sys.stderr);print(physical_supervisor_test.stderr,file=sys.stderr);return physical_supervisor_test.returncode
    print(physical_supervisor_test.stdout.strip())
    physical_landing_completion_test=subprocess.run([sys.executable,'tools/ci/test_physical_landing_completion.py'],text=True,capture_output=True)
    if physical_landing_completion_test.returncode:
        print('FAIL controlled physical landing completion evidence',file=sys.stderr);print(physical_landing_completion_test.stdout,file=sys.stderr);print(physical_landing_completion_test.stderr,file=sys.stderr);return physical_landing_completion_test.returncode
    print(physical_landing_completion_test.stdout.strip())
    physical_yaw_test=subprocess.run([sys.executable,'tools/ci/test_physical_yaw_observer.py'],text=True,capture_output=True)
    if physical_yaw_test.returncode:
        print('FAIL fresh physical yaw observation',file=sys.stderr);print(physical_yaw_test.stdout,file=sys.stderr);print(physical_yaw_test.stderr,file=sys.stderr);return physical_yaw_test.returncode
    print(physical_yaw_test.stdout.strip())
    physical_range_test=subprocess.run([sys.executable,'tools/ci/test_physical_range_observer.py'],text=True,capture_output=True)
    if physical_range_test.returncode:
        print('FAIL fresh physical directional range observation',file=sys.stderr);print(physical_range_test.stdout,file=sys.stderr);print(physical_range_test.stderr,file=sys.stderr);return physical_range_test.returncode
    print(physical_range_test.stdout.strip())
    physical_watchdog_test=subprocess.run([sys.executable,'tools/ci/test_physical_watchdog_liveness.py'],text=True,capture_output=True)
    if physical_watchdog_test.returncode:
        print('FAIL physical watchdog activation/liveness guard',file=sys.stderr);print(physical_watchdog_test.stdout,file=sys.stderr);print(physical_watchdog_test.stderr,file=sys.stderr);return physical_watchdog_test.returncode
    print(physical_watchdog_test.stdout.strip())
    powered_session_test=subprocess.run([sys.executable,'tools/ci/test_physical_powered_session_authority.py'],text=True,capture_output=True)
    if powered_session_test.returncode:
        print('FAIL trusted physical powered-session/reset authority',file=sys.stderr);print(powered_session_test.stdout,file=sys.stderr);print(powered_session_test.stderr,file=sys.stderr);return powered_session_test.returncode
    print(powered_session_test.stdout.strip())
    physical_host_provenance_test=subprocess.run([sys.executable,'tools/ci/test_physical_host_provenance.py'],text=True,capture_output=True)
    if physical_host_provenance_test.returncode:
        print('FAIL physical-host current-program provenance boundary',file=sys.stderr);print(physical_host_provenance_test.stdout,file=sys.stderr);print(physical_host_provenance_test.stderr,file=sys.stderr);return physical_host_provenance_test.returncode
    print(physical_host_provenance_test.stdout.strip())
    physical_host_activation_test=subprocess.run([sys.executable,'tools/ci/test_physical_host_activation.py'],text=True,capture_output=True)
    if physical_host_activation_test.returncode:
        print('FAIL actual physical-host activation composition',file=sys.stderr);print(physical_host_activation_test.stdout,file=sys.stderr);print(physical_host_activation_test.stderr,file=sys.stderr);return physical_host_activation_test.returncode
    print(physical_host_activation_test.stdout.strip())
    physical_host_pipe_test=subprocess.run([sys.executable,'tools/ci/test_physical_host_stderr_backpressure.py'],text=True,capture_output=True)
    if physical_host_pipe_test.returncode:
        print('FAIL physical host real stderr OS-pipe backpressure',file=sys.stderr);print(physical_host_pipe_test.stdout,file=sys.stderr);print(physical_host_pipe_test.stderr,file=sys.stderr);return physical_host_pipe_test.returncode
    print(physical_host_pipe_test.stdout.strip())
    physical_host_authority_test=subprocess.run([sys.executable,'tools/ci/test_physical_host_authority_path.py'],text=True,capture_output=True)
    if physical_host_authority_test.returncode:
        print('FAIL actual trusted physical-host authority path',file=sys.stderr);print(physical_host_authority_test.stdout,file=sys.stderr);print(physical_host_authority_test.stderr,file=sys.stderr);return physical_host_authority_test.returncode
    print(physical_host_authority_test.stdout.strip())
    physical_http_test=subprocess.run([sys.executable,'tools/ci/test_physical_capability_http_bridge.py'],text=True,capture_output=True)
    if physical_http_test.returncode:
        print('FAIL read-only physical capability HTTP bridge',file=sys.stderr);print(physical_http_test.stdout,file=sys.stderr);print(physical_http_test.stderr,file=sys.stderr);return physical_http_test.returncode
    print(physical_http_test.stdout.strip())
    physical_submission_test=subprocess.run(['node','tools/ci/test_physical_submission_bridge.js'],text=True,capture_output=True)
    if physical_submission_test.returncode:
        print('FAIL session-bound physical submission bridge',file=sys.stderr);print(physical_submission_test.stdout,file=sys.stderr);print(physical_submission_test.stderr,file=sys.stderr);return physical_submission_test.returncode
    print(physical_submission_test.stdout.strip())
    teacher_authorization_test=subprocess.run([sys.executable,'tools/ci/test_teacher_run_authorization.py'],text=True,capture_output=True)
    if teacher_authorization_test.returncode:
        print('FAIL host-only teacher run authorization binding',file=sys.stderr);print(teacher_authorization_test.stdout,file=sys.stderr);print(teacher_authorization_test.stderr,file=sys.stderr);return teacher_authorization_test.returncode
    print(teacher_authorization_test.stdout.strip())
    physical_high_level_semantics_test=subprocess.run([sys.executable,'tools/ci/test_physical_high_level_semantics.py'],text=True,capture_output=True)
    if physical_high_level_semantics_test.returncode:
        print('FAIL physical HighLevelCommander semantic adapter',file=sys.stderr);print(physical_high_level_semantics_test.stdout,file=sys.stderr);print(physical_high_level_semantics_test.stderr,file=sys.stderr);return physical_high_level_semantics_test.returncode
    print(physical_high_level_semantics_test.stdout.strip())
    physical_high_level_timing_test=subprocess.run([sys.executable,'tools/ci/test_physical_high_level_timing.py'],text=True,capture_output=True)
    if physical_high_level_timing_test.returncode:
        print('FAIL physical HighLevelCommander timing policy',file=sys.stderr);print(physical_high_level_timing_test.stdout,file=sys.stderr);print(physical_high_level_timing_test.stderr,file=sys.stderr);return physical_high_level_timing_test.returncode
    print(physical_high_level_timing_test.stdout.strip())
    physical_high_level_ack_test=subprocess.run([sys.executable,'tools/ci/test_physical_high_level_ack.py'],text=True,capture_output=True)
    if physical_high_level_ack_test.returncode:
        print('FAIL pure SETPOINT_HL acknowledgement freshness domain',file=sys.stderr);print(physical_high_level_ack_test.stdout,file=sys.stderr);print(physical_high_level_ack_test.stderr,file=sys.stderr);return physical_high_level_ack_test.returncode
    print(physical_high_level_ack_test.stdout.strip())
    physical_safelink_test=subprocess.run([sys.executable,'tools/ci/test_physical_safelink_precondition.py'],text=True,capture_output=True)
    if physical_safelink_test.returncode:
        print('FAIL live radio SafeLink duplicate-suppression precondition',file=sys.stderr);print(physical_safelink_test.stdout,file=sys.stderr);print(physical_safelink_test.stderr,file=sys.stderr);return physical_safelink_test.returncode
    print(physical_safelink_test.stdout.strip())
    physical_execution_domain_test=subprocess.run([sys.executable,'tools/ci/test_physical_execution_domain.py'],text=True,capture_output=True)
    if physical_execution_domain_test.returncode:
        print('FAIL trusted physical reset/effect exclusion domain',file=sys.stderr);print(physical_execution_domain_test.stdout,file=sys.stderr);print(physical_execution_domain_test.stderr,file=sys.stderr);return physical_execution_domain_test.returncode
    print(physical_execution_domain_test.stdout.strip())
    physical_program_sequence_test=subprocess.run([sys.executable,'tools/ci/test_physical_program_sequence.py'],text=True,capture_output=True)
    if physical_program_sequence_test.returncode:
        print('FAIL exact physical program sequencing',file=sys.stderr);print(physical_program_sequence_test.stdout,file=sys.stderr);print(physical_program_sequence_test.stderr,file=sys.stderr);return physical_program_sequence_test.returncode
    print(physical_program_sequence_test.stdout.strip())
    physical_dynamic_preflight_test=subprocess.run([sys.executable,'tools/ci/test_physical_dynamic_preflight.py'],text=True,capture_output=True)
    if physical_dynamic_preflight_test.returncode:
        print('FAIL conservative dynamic physical pre-takeoff envelope',file=sys.stderr);print(physical_dynamic_preflight_test.stdout,file=sys.stderr);print(physical_dynamic_preflight_test.stderr,file=sys.stderr);return physical_dynamic_preflight_test.returncode
    print(physical_dynamic_preflight_test.stdout.strip())
    physical_shared_interpreter_test=subprocess.run([sys.executable,'tools/ci/test_physical_shared_interpreter.py'],text=True,capture_output=True)
    if physical_shared_interpreter_test.returncode:
        print('FAIL trusted shared Runtime interpreter physical core',file=sys.stderr);print(physical_shared_interpreter_test.stdout,file=sys.stderr);print(physical_shared_interpreter_test.stderr,file=sys.stderr);return physical_shared_interpreter_test.returncode
    print(physical_shared_interpreter_test.stdout.strip())
    dynamic_backend_test=subprocess.run([sys.executable,'tools/ci/test_physical_dynamic_backend.py'],text=True,capture_output=True)
    if dynamic_backend_test.returncode:
        print('FAIL trusted dynamic physical backend composition',file=sys.stderr);print(dynamic_backend_test.stdout,file=sys.stderr);print(dynamic_backend_test.stderr,file=sys.stderr);return dynamic_backend_test.returncode
    print(dynamic_backend_test.stdout.strip())
    dynamic_run_test=subprocess.run([sys.executable,'tools/ci/test_dynamic_physical_run.py'],text=True,capture_output=True)
    if dynamic_run_test.returncode:
        print('FAIL one-shot bound dynamic physical run owner',file=sys.stderr);print(dynamic_run_test.stdout,file=sys.stderr);print(dynamic_run_test.stderr,file=sys.stderr);return dynamic_run_test.returncode
    print(dynamic_run_test.stdout.strip())
    dynamic_landing_test=subprocess.run([sys.executable,'tools/ci/test_dynamic_controlled_landing_transport.py'],text=True,capture_output=True)
    if dynamic_landing_test.returncode:
        print('FAIL dynamic runtime-altitude controlled landing',file=sys.stderr);print(dynamic_landing_test.stdout,file=sys.stderr);print(dynamic_landing_test.stderr,file=sys.stderr);return dynamic_landing_test.returncode
    print(dynamic_landing_test.stdout.strip())
    physical_color_led_transport_test=subprocess.run([sys.executable,'tools/ci/test_physical_color_led_transport.py'],text=True,capture_output=True)
    if physical_color_led_transport_test.returncode:
        print('FAIL trusted one-shot bottom Color LED transport',file=sys.stderr);print(physical_color_led_transport_test.stdout,file=sys.stderr);print(physical_color_led_transport_test.stderr,file=sys.stderr);return physical_color_led_transport_test.returncode
    print(physical_color_led_transport_test.stdout.strip())
    physical_takeoff_command_test=subprocess.run([sys.executable,'tools/ci/test_physical_takeoff_command.py'],text=True,capture_output=True)
    if physical_takeoff_command_test.returncode:
        print('FAIL exact-bound physical takeoff command semantics',file=sys.stderr);print(physical_takeoff_command_test.stdout,file=sys.stderr);print(physical_takeoff_command_test.stderr,file=sys.stderr);return physical_takeoff_command_test.returncode
    print(physical_takeoff_command_test.stdout.strip())
    physical_takeoff_transport_test=subprocess.run([sys.executable,'tools/ci/test_physical_takeoff_transport.py'],text=True,capture_output=True)
    if physical_takeoff_transport_test.returncode:
        print('FAIL causal physical takeoff transport',file=sys.stderr);print(physical_takeoff_transport_test.stdout,file=sys.stderr);print(physical_takeoff_transport_test.stderr,file=sys.stderr);return physical_takeoff_transport_test.returncode
    print(physical_takeoff_transport_test.stdout.strip())
    production_takeoff_run_test=subprocess.run([sys.executable,'tools/ci/test_production_takeoff_run.py'],text=True,capture_output=True)
    if production_takeoff_run_test.returncode:
        print('FAIL production-shaped causal takeoff lifecycle',file=sys.stderr);print(production_takeoff_run_test.stdout,file=sys.stderr);print(production_takeoff_run_test.stderr,file=sys.stderr);return production_takeoff_run_test.returncode
    print(production_takeoff_run_test.stdout.strip())
    physical_setpoint_transport_test=subprocess.run([sys.executable,'tools/ci/test_physical_setpoint_hl_transport.py'],text=True,capture_output=True)
    if physical_setpoint_transport_test.returncode:
        print('FAIL trusted one-shot SETPOINT_HL effect transport',file=sys.stderr);print(physical_setpoint_transport_test.stdout,file=sys.stderr);print(physical_setpoint_transport_test.stderr,file=sys.stderr);return physical_setpoint_transport_test.returncode
    print(physical_setpoint_transport_test.stdout.strip())
    physical_host_inflight_test=subprocess.run([sys.executable,'tools/ci/test_physical_host_inflight_sequence.py'],text=True,capture_output=True)
    if physical_host_inflight_test.returncode:
        print('FAIL actual physical-host exact-program in-flight composition',file=sys.stderr);print(physical_host_inflight_test.stdout,file=sys.stderr);print(physical_host_inflight_test.stderr,file=sys.stderr);return physical_host_inflight_test.returncode
    print(physical_host_inflight_test.stdout.strip())
    physical_host_color_led_test=subprocess.run([sys.executable,'tools/ci/test_physical_host_color_led_sequence.py'],text=True,capture_output=True)
    if physical_host_color_led_test.returncode:
        print('FAIL actual physical-host exact bottom Color LED composition',file=sys.stderr);print(physical_host_color_led_test.stdout,file=sys.stderr);print(physical_host_color_led_test.stderr,file=sys.stderr);return physical_host_color_led_test.returncode
    print(physical_host_color_led_test.stdout.strip())
    browser=browser_binary()
    with socketserver.TCPServer(('127.0.0.1',0),QuietHandler) as server:
        port=server.server_address[1]; threading.Thread(target=server.serve_forever,daemon=True).start(); time.sleep(.05); url=f'http://127.0.0.1:{port}/{HARNESS.as_posix()}'
        process=subprocess.Popen([browser,'--headless=new','--disable-gpu','--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--virtual-time-budget=5000','--dump-dom',url],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        stdout,stderr,forced_shutdown=collect_browser_dom(process,60)
        server.shutdown()
    marker='PASS Runtime v2 modern Blockly reactive semantics -> AST -> fail-closed preflight -> shared interpreter'
    rendered=re.search(r'<pre id="result" data-status="PASS">([^<]+)</pre>',stdout)
    rendered_text=html.unescape(rendered.group(1)).strip() if rendered else None
    if rendered_text!=marker:
        print('FAIL Runtime v2 product core',file=sys.stderr)
        print('browser exit:',process.returncode,file=sys.stderr)
        # The failure text precedes the script body in the DOM. Preserve it
        # separately: dumping only the tail of the HTML lost the causal result.
        diagnostic=re.search(r'<pre id="result"[^>]*>(.*?)</pre>',stdout,re.S)
        print('RUNTIME_V2_CORE_RESULT:', html.unescape(diagnostic.group(1)).strip()[:2000] if diagnostic else '<missing result>',file=sys.stderr)
        print(stderr[-4000:],file=sys.stderr); print(stdout[-8000:],file=sys.stderr); return 1
    if process.returncode != 0 and not forced_shutdown:
        print(f'FAIL Runtime v2 product core: browser exited {process.returncode}',file=sys.stderr); print(stderr[-4000:],file=sys.stderr); return 1
    if forced_shutdown: print('WARN: headless browser required forced shutdown after emitting the exact Runtime v2 PASS DOM marker.',file=sys.stderr)
    print(marker)
    # Real product HTML entry points, including the three Grand Prix windows.
    # Synthetic READY follows the existing RobotWindow/WWI receipt path; it
    # does not claim a native Webots simulation or trusted physical UI gesture.
    with http.server.ThreadingHTTPServer(('127.0.0.1',0),StepNavigationHandler) as server:
        server.smoke_done = threading.Event()
        port=server.server_address[1]; threading.Thread(target=server.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{port}/tools/ci/blockly_step_navigation_harness.html'
        try:
            proc=subprocess.Popen([browser,'--headless=new','--disable-gpu','--no-sandbox',
                '--disable-dev-shm-usage','--disable-background-networking',
                '--virtual-time-budget=22000','--dump-dom',url],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            smoke_stdout,smoke_stderr,smoke_forced_shutdown=collect_browser_dom(proc,90)
        finally:
            server.smoke_done.set()
            server.shutdown()
    smoke_marker='PASS step navigation across four real HTML entry points'
    observed=re.search(r'<pre id="result"([^>]*)>([^<]*)</pre>',smoke_stdout)
    if not observed or 'data-status="PASS"' not in observed.group(1) or html.unescape(observed.group(2)).strip()!=smoke_marker:
        print('FAIL browser step navigation on actual product HTML entry points',file=sys.stderr)
        print('browser exit:',proc.returncode,'html chars:',len(smoke_stdout),file=sys.stderr)
        print('result DOM:',(observed.group(1)+' '+html.unescape(observed.group(2))) if observed else 'MISSING',file=sys.stderr)
        print(smoke_stderr[-2500:],file=sys.stderr);print(smoke_stdout[-4000:],file=sys.stderr)
        return 1
    if proc.returncode != 0 and not smoke_forced_shutdown:
        print('FAIL product HTML browser exit:',proc.returncode,file=sys.stderr)
        print(smoke_stderr[-2500:],file=sys.stderr);return 1
    if smoke_forced_shutdown: print('WARN: headless product HTML browser required forced shutdown after PASS marker.',file=sys.stderr)
    # Exercise the actual Blockly UI and CSS in Chromium at desktop and classroom sizes.
    compact_url_path='tools/ci/blockly_compact_ui_harness.html'
    with http.server.ThreadingHTTPServer(('127.0.0.1',0),StepNavigationHandler) as server:
        server.smoke_done = threading.Event()
        port=server.server_address[1]
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{port}/{compact_url_path}'
        try:
            proc=subprocess.Popen([browser,'--headless=new','--disable-gpu','--no-sandbox',
                '--disable-dev-shm-usage','--disable-background-networking',
                '--virtual-time-budget=45000','--dump-dom',url],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            compact_stdout,compact_stderr,compact_forced_shutdown=collect_browser_dom(proc,60)
        finally:
            server.smoke_done.set()
            server.shutdown()
    expected_compact='PASS compact instructions and punctual observations on two browser viewport sizes'
    compact_match=re.search(r'<pre id="result" data-status="PASS">([^<]+)</pre>',compact_stdout)
    if not compact_match or html.unescape(compact_match.group(1)).strip()!=expected_compact:
        print('FAIL compact Blockly UI browser regression',file=sys.stderr)
        # Preserve the actual error marker even if Chromium's full dump is huge.
        observed=re.search(r'<pre id="result"([^>]*)>([^<]*)</pre>',compact_stdout)
        print('browser exit:',proc.returncode,'html chars:',len(compact_stdout),file=sys.stderr)
        print('result DOM:',(observed.group(1)+' '+html.unescape(observed.group(2))) if observed else 'MISSING',file=sys.stderr)
        print(compact_stderr[-2000:],file=sys.stderr);print(compact_stdout[-6000:],file=sys.stderr)
        return 1
    if proc.returncode != 0 and not compact_forced_shutdown:
        print('FAIL compact Blockly UI browser exit:',proc.returncode,file=sys.stderr)
        print(compact_stderr[-2000:],file=sys.stderr);return 1
    if compact_forced_shutdown: print('WARN: headless compact UI browser required forced shutdown after PASS marker.',file=sys.stderr)
    print(expected_compact)
    print(smoke_marker); return 0
if __name__=='__main__': raise SystemExit(main())