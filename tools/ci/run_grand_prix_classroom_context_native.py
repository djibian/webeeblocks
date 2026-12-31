#!/usr/bin/env python3
"""Real R2025a + browser observation of #1312, including one real free-flight pupil program.
Uses the actual Linux classroom staging, production entry page and controllers;
only a temporary browser stimulus and one missing staged resource are test-only.
Run inside the existing disposable native-pause Chrome/Qt CI environment.
"""
import argparse
import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools/ci'))
from tools.grand_prix.launch_progression_linux import prepare_classroom_project, selected_course
from tools.grand_prix.classroom_context import FREE_INDEX, perspective_without_window, world_name
from tools.grand_prix.launch_linux import prepare_route_native, webots_home
from run_grand_prix_route_pause_product_native import (
    QT_SETTINGS, BROWSER, unused_local_port, install_official_assets_for_native_probe,
)
from pause_trace_journal import trace_server
from firefox_project_dialog_driver import XDriver, wait_chrome_window, request_webots_gui_close
from tools.ci.classroom_context_evidence import verify_context_journal
from classroom_render_observation import SAMPLE_CROP, ScreenObservation, mapped_view
from grand_prix_u_log_capture import NativeLogCapture, stop_groups, require_no_fatal_exit_statuses, require_no_terminal_crash

OUT = ROOT / 'ci-artifacts/runtime-v2-project-files/classroom-context'
FIXTURE = ROOT / 'tools/ci/fixtures/grand_prix_classroom_context_browser.js'


def process_stat(path):
    # comm can contain spaces and closing parentheses (proc_pid_stat(5)).
    raw = path.read_text(errors='replace')
    comm, fields = raw.split('(', 1)[1].rsplit(')', 1)
    f = fields.split()
    return dict(comm=comm, state=f[0], ppid=int(f[1]), pgid=int(f[2]),
                session=int(f[3]), user_ticks=int(f[11]), system_ticks=int(f[12]),
                threads=int(f[17]), start_ticks=int(f[19]), rss_pages=int(f[21]))


def record_process_census(path, folder, phase, leader=None, event=None):
    """Passive, non-atomic /proc census in the disposable Linux container.

    Include *all* visible processes, not only the launcher PGID: a browser or
    controller could change session or be reparented. Do not retain arguments,
    environment, paths or socket contents. Missing observations are explicit;
    an empty list or a PID alone is not proof of process retirement.
    """
    started = time.monotonic()
    rows, unreadable = [], []
    for proc in sorted(Path('/proc').iterdir(), key=lambda p: p.name):
        if not proc.name.isdecimal():
            continue
        pid = int(proc.name)
        try:
            row = process_stat(proc / 'stat')
        except (OSError, ValueError, IndexError) as error:
            unreadable.append({'pid': pid, 'error': type(error).__name__})
            continue
        row.update(pid=pid, executable=None, private_tree_cwd=None,
                   fd_count=None, socket_fd_count=None)
        try:
            row['executable'] = Path(os.readlink(proc / 'exe')).name
        except OSError:
            pass
        try:
            cwd = Path(os.readlink(proc / 'cwd'))
            row['private_tree_cwd'] = cwd == folder or folder in cwd.parents
        except OSError:
            pass
        try:
            descriptors = list((proc / 'fd').iterdir())
            sockets = sum(os.readlink(fd).startswith('socket:[') for fd in descriptors)
            row.update(fd_count=len(descriptors), socket_fd_count=sockets)
        except OSError:
            # Permission denial or descriptor churn is not a zero count.
            pass
        try:
            if process_stat(proc / 'stat')['start_ticks'] != row['start_ticks']:
                raise ValueError('PID reused during sample')
        except (OSError, ValueError, IndexError) as error:
            unreadable.append({'pid': pid, 'error': type(error).__name__})
            continue
        rows.append(row)
    sample = dict(schema='linux-process-census-v1', phase=phase,
                  host_start_s=started, host_end_s=time.monotonic(),
                  page_bytes=os.sysconf('SC_PAGE_SIZE'),
                  clock_ticks_per_s=os.sysconf('SC_CLK_TCK'), leader_pid=leader,
                  latest_event_seq=event['seq'] if event else None,
                  latest_event_stage=event['stage'] if event else None,
                  processes=rows, unreadable=unreadable)
    with path.open('a', encoding='utf-8') as output:
        output.write(json.dumps(sample, sort_keys=True) + '\n')


def owned_engine_pid(leader):
    # The disposable native launcher starts one private session. Require one
    # actual webots-bin in that session; never choose an unrelated GUI.
    candidates = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            row = process_stat(proc / 'stat')
            exe = Path(os.readlink(proc / 'exe')).name
        except (OSError, ValueError, IndexError):
            continue
        if row['session'] == leader and exe == 'webots-bin':
            candidates.append(int(proc.name))
    if len(candidates) != 1:
        raise RuntimeError(f'unique owned Webots engine unproven: {candidates}')
    return candidates[0]


def start_beforeunload_probe(profile, origin, mode, evidence, env):
    evidence.unlink(missing_ok=True)
    evidence.with_suffix(evidence.suffix+'.armed').unlink(missing_ok=True)
    process = subprocess.Popen(['/opt/webeeblocks-ci/node',
        str(ROOT / 'tools/ci/chrome_beforeunload_probe.js'),
        str(profile), origin, mode, str(evidence)], env=env)
    try:
        wait_probe_event(process, evidence, 'ready')
    except BaseException:
        process.terminate(); process.wait(timeout=5)
        raise
    return process


def probe_rows(evidence):
    return [json.loads(line) for line in evidence.read_text().splitlines()] if evidence.exists() else []


def wait_probe_event(process, evidence, event, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for row in probe_rows(evidence):
            if row['event'] == event:
                return row
        if process.poll() is not None:
            for row in probe_rows(evidence):
                if row['event'] == event:
                    return row
            raise RuntimeError(f'browser dialogue observer exited before {event}')
        time.sleep(.05)
    raise RuntimeError(f'browser dialogue observer timed out before {event}')


def observe_dirty_browser_close(out, event, profile, env):
    """Actual Ctrl+W, native dialog cancellation, exact retained document,
    then a separate actual Ctrl+W and visibly completed consented closure."""
    dirty = event['value'].get('browserClose')
    if (not dirty or dirty.get('name') != 'chrome-initial.wbb' or
            dirty.get('title') != 'WebeeBlocks Dirty Close Probe' or
            dirty.get('stickyActivation') is not True or
            not dirty.get('binding') or not dirty.get('bytes') or
            dirty['bytes'] == dirty.get('clean')):
        raise RuntimeError('exact dirty browser close stimulus absent')
    target = out / dirty['name']
    clean = dirty['clean'].encode('utf-8')
    if target.read_bytes() != clean:
        raise RuntimeError('native target differs before browser close')
    evidence = out / 'browser-close-dialogs.jsonl'
    observer = start_beforeunload_probe(profile, dirty['origin'], 'close', evidence, env)
    driver = None
    try:
        driver = XDriver()
        xid, titles = wait_chrome_window(driver,
            lambda title: dirty['title'] in title, 'dirty close subject',
            time.monotonic() + 5)
        def close_gesture():
            if xid not in driver.windows():
                raise RuntimeError('dirty browser close window missing')
            driver.focus(xid)
            if driver.input_focus() != xid:
                raise RuntimeError('dirty browser close input focus unproven')
            driver.chord(0xffe3, ord('w'))
            driver.x.XSync(driver.display, 0)
        close_gesture()
        retained = wait_probe_event(observer, evidence, 'retained')['value']
        cancelled = (xid in driver.windows() and target.read_bytes() == clean and
            all(retained.get(key) == dirty[key] for key in ('bytes','clean','name','binding')) and
            retained.get('target') is True and retained.get('running') is False and
            retained.get('safetyUnknown') is True)
        if not cancelled:
            raise RuntimeError('cancelled closure did not retain the exact dirty document and target')
        evidence.with_suffix(evidence.suffix+'.armed').touch()
        close_gesture()
        wait_probe_event(observer, evidence, 'accept-sent')
        if observer.wait(timeout=5) != 0:
            raise RuntimeError('native closure consent failed')
        deadline = time.monotonic() + 5
        while xid in driver.windows() and time.monotonic() < deadline:
            time.sleep(.05)
        destroyed = xid not in driver.windows()
        windows = driver.mapped_titles()
    finally:
        if observer.poll() is None:
            observer.terminate(); observer.wait(timeout=5)
        if driver is not None:
            driver.bind(driver.x, 'XCloseDisplay', C.c_int, C.c_void_p)
            driver.x.XCloseDisplay(driver.display)
    unchanged = target.read_bytes() == clean
    result = {'method': 'XTEST Ctrl+W twice, native CDP beforeunload decisions',
              'xid': xid, 'titles': titles, 'cancelled_retained': cancelled,
              'window_destroyed': destroyed, 'windows_after': windows,
              'sticky_activation': True, 'target_unchanged': unchanged,
              'dirty_sha256': hashlib.sha256(dirty['bytes'].encode('utf-8')).hexdigest(),
              'clean_sha256': hashlib.sha256(clean).hexdigest(),
              'dialogs': probe_rows(evidence)}
    (out / 'browser-close.json').write_text(json.dumps(result, indent=2)+'\n')
    if not destroyed or not unchanged:
        raise RuntimeError('consented browser closure or unchanged disk unproven')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--firefox', action='store_true')
    args = parser.parse_args()
    out = OUT.with_name('classroom-context-firefox') if args.firefox else OUT
    browser = ROOT / 'tools/ci/webots_runtime_v2_firefox.sh' if args.firefox else BROWSER
    launch_log = 'firefox-launch.log' if args.firefox else 'browser-launch.log'
    home = webots_home(None)
    if os.environ.get('GITHUB_ACTIONS') != 'true' or not os.environ.get('DISPLAY'):
        raise RuntimeError('disposable graphical CI required')
    out.mkdir(parents=True, exist_ok=True)
    for name in ('webots.log', 'result.json', launch_log, 'first.wbb', 'second.wbb', 'reload.wbb', 'chrome-first-admission.wbb', 'chrome-initial.wbb', 'chrome-recovered.wbb', 'chrome-reload.wbb', 'chrome-reauthorized.wbb', 'chrome-revocation.json', 'chrome-reauthorize-observation.jsonl', 'chrome-save-as-observation.jsonl', 'chrome-reauthorize-pending.png', 'dialog-driver.log', 'webots-settings.conf', 'chrome-file-picker-mode.log', 'gui-close.json', 'browser-close.json', 'pre-close-result.json', 'browser-close-dialogs.jsonl', 'browser-reload-dialogs.jsonl', 'browser-close-dialogs.jsonl.armed', 'browser-reload-dialogs.jsonl.armed'):
        (out / name).unlink(missing_ok=True)
    census = out / 'process-census.jsonl'
    census.unlink(missing_ok=True)
    server, journal = trace_server(out / 'browser-events.jsonl')
    terminal = False
    process = None
    gui_close = None
    browser_close = None
    framebuffer = os.environ.get('WEBEEBLOCKS_CI_FRAMEBUFFER') if args.firefox else None
    rendering = ScreenObservation(framebuffer, out) if framebuffer else None
    render_views, render_due = {}, {}
    launch_at = None
    if rendering:
        for path in out.glob('render-*'):
            path.unlink()
    try:
        with tempfile.TemporaryDirectory(prefix='wbb-context-native-') as name:
            folder = Path(name)
            # Reuse the pinned asset acquisition and the ordinary product build.
            install_official_assets_for_native_probe(home, folder, out / 'verified-official-assets.json')
            env = prepare_route_native(home)
            env.update(WEBEEBLOCKS_CI_ARTIFACT_DIR=str(out),
                       WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE='true',
                       LIBGL_ALWAYS_SOFTWARE='true')
            project = folder / 'project'
            project.mkdir()
            world = prepare_classroom_project(project)
            if rendering:
                # The two arms use identical native scene bytes. The single
                # startup-only perspective difference is opening Robot Window.
                repeat_world = world.parent / world_name(FREE_INDEX)
                if world.read_bytes() != repeat_world.read_bytes():
                    raise RuntimeError('nonidentical free-flight worlds')
                def perspective(path):
                    return path.with_name('.' + path.stem + '.wbproj').read_text()
                comparable_view = perspective_without_window(perspective(world))
                if comparable_view != perspective(repeat_world):
                    raise RuntimeError('nonidentical free-flight perspectives')
                env['WEBEEBLOCKS_GP_STEP_WALL_PROBE'] = '1'
                render_views.update(world_sha256=hashlib.sha256(world.read_bytes()).hexdigest(),
                                    perspective_sha256=hashlib.sha256(comparable_view.encode()).hexdigest(),
                                    display='Xvfb 1280x900x24 software GL, Webots fullscreen',
                                    sample_crop=list(SAMPLE_CROP),
                                    hide_camera_overlays=True,
                                    cpu=os.cpu_count(),
                                    monotonic_clock=time.get_clock_info('monotonic').implementation,
                                    native_probe_clock=time.get_clock_info('perf_counter').implementation)
            # A4 variant 3 is staged at index 5. Remove only this disposable
            # copy AFTER generating the catalogue, never the canonical asset.
            missing = world.parent / world_name(5)
            if selected_course(4, 3).identifier not in missing.read_text():
                raise RuntimeError('unavailable-context stimulus mismatched')
            missing.unlink()
            html = project / 'plugins/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html'
            body = html.read_text()
            if body.count('</body>') != 1:
                raise RuntimeError('unexpected production entry page')
            stimulus = (FIXTURE.read_text().replace('__TRACE_PORT__', str(server.server_port))
                .replace('__QT_FILES__', 'yes' if args.firefox else 'no')
                .replace('__CHROME_FILES__', 'no' if args.firefox else 'yes')
                .replace('__CHROME_REVOCATION__', 'no' if args.firefox else 'yes')
                .replace('__FIRST_ADMISSION__', 'no' if args.firefox else 'yes'))
            (html.parent / 'classroom_context_probe.js').write_text(stimulus)
            html.write_text(body.replace('</body>', '<script src="classroom_context_probe.js"></script></body>'))
            for key, part in (('XDG_CONFIG_HOME', 'config'), ('XDG_CACHE_HOME', 'cache'),
                              ('XDG_RUNTIME_DIR', 'runtime')):
                dest = folder / part
                dest.mkdir(mode=0o700)
                env[key] = str(dest)
            if args.firefox:
                env['WEBEEBLOCKS_FIREFOX_PROFILE'] = str(folder / 'firefox-profile')
                # The integrated GUI (unlike the old --batch Firefox
                # witness) also needs the existing native startup QSettings
                # values. These are QSettings' actual INI serialization of
                # General/theme, General/telemetry and RobotWindow/*.
                env.pop('XDG_CONFIG_HOME', None)
                settings = Path.home() / '.config/Cyberbotics/Webots-R2025a.conf'
                settings.parent.mkdir(parents=True, exist_ok=True)
                values = (f'[%General]\ntelemetry=false\ntheme=webots_night.qss\n\n'
                          f'[RobotWindow]\nbrowser={browser}\nnewBrowserWindow=false\n')
                if rendering:
                    # R2025a's WbRenderingDevice::areOverlaysEnabled uses
                    # this native preference. The first fullscreen launch
                    # showed a camera overlay despite the staged perspective;
                    # close it in both arms without disabling the camera.
                    values += '\n[View3d]\nhideAllCameraOverlays=true\n'
                settings.write_text(values, encoding='utf-8')
                (out / 'webots-settings.conf').write_text(values, encoding='utf-8')
            else:
                env['WEBEEBLOCKS_CI_CHROME_FILE_PICKER'] = '1'
                debug_profile = folder / 'chrome-profile'
                debug_profile.mkdir(mode=0o700)
                env['WEBEEBLOCKS_CI_CHROME_DEBUG_PROFILE'] = str(debug_profile)
                subprocess.run(['/opt/webeeblocks-ci/node', '-e',
                                "if(typeof WebSocket!=='function')process.exit(1)"],
                               env=env, check=True, timeout=5)
                subprocess.run(['/usr/bin/python3', '-c', QT_SETTINGS, str(browser)],
                               cwd=ROOT, env=env, check=True, timeout=12)
            capture = NativeLogCapture(out / 'webots.log')
            driver = None
            first_driver = None
            reload_observer = None
            reload_evidence = out / 'browser-reload-dialogs.jsonl'
            offline_driver = None
            reauthorize_driver = None
            revocation_done = False
            reauthorize_origin = None
            reauthorize_observed = False
            ipc_trace = None
            ipc_log = None
            driver_log = None

            def start_picker_trace(phase):
                nonlocal ipc_trace, ipc_log
                if ipc_trace is not None:
                    raise RuntimeError('previous picker trace not retired')
                trace_out = out / (phase + '-ipc')
                trace_out.mkdir()
                ipc_log = (trace_out / 'ipc-driver.log').open('wb')
                ipc_trace = subprocess.Popen(['/opt/webeeblocks-ci/node',
                    str(ROOT / 'tools/ci/trace_documentary_activation_ipc.js'),
                    str(debug_profile), str(trace_out)], env=env, stdin=subprocess.PIPE,
                    stdout=ipc_log, stderr=subprocess.STDOUT)
                deadline = time.monotonic() + 15
                while not (trace_out / 'ipc-trace-ready').exists():
                    if ipc_trace.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError('experimental picker IPC trace unavailable')
                    time.sleep(.025)

            def finish_picker_trace():
                nonlocal ipc_trace, ipc_log
                if ipc_trace is None:
                    return
                try:
                    if ipc_trace.poll() is None:
                        ipc_trace.stdin.write(b'stop\n')
                        ipc_trace.stdin.flush()
                        ipc_trace.wait(timeout=30)
                    if ipc_trace.returncode != 0:
                        print('CHROME_PICKER_IPC_UNKNOWN tracer exit', ipc_trace.returncode, flush=True)
                except (OSError, subprocess.SubprocessError) as error:
                    print('CHROME_PICKER_IPC_UNKNOWN ' + str(error), flush=True)
                finally:
                    if ipc_trace.poll() is None:
                        ipc_trace.kill()
                        ipc_trace.wait(timeout=5)
                    try:
                        ipc_trace.stdin.close()
                    except OSError:
                        pass
                    ipc_log.close()
                    ipc_trace = None
                    ipc_log = None

            def observe_chrome_file_action(origin, mode):
                path = out / f'chrome-{mode}-observation.jsonl'
                label = 'CHROME_' + mode.upper().replace('-', '_') + '_OBSERVATION'
                try:
                    response = subprocess.run(['/opt/webeeblocks-ci/node',
                        str(ROOT / 'tools/ci/chrome_beforeunload_probe.js'),
                        str(debug_profile), origin, mode, str(path)],
                        env=env, capture_output=True, text=True, timeout=12)
                    if response.returncode != 0:
                        raise RuntimeError('private read failed: ' + response.stderr[:500])
                except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                    # Missing evidence is unknown, never evidence of no click.
                    print(label + '_UNKNOWN ' + str(error), flush=True)
                    try:
                        path.write_text(json.dumps({'event': 'unknown'}) + '\n', encoding='utf-8')
                    except OSError as write_error:
                        print(label + '_WRITE_FAILED ' + str(write_error), flush=True)

            def observe_reauthorization():
                nonlocal reauthorize_observed
                if reauthorize_origin is None or reauthorize_observed:
                    return
                reauthorize_observed = True
                observe_chrome_file_action(reauthorize_origin, 'reauthorize')

            def observe_incomplete_save_as():
                if args.firefox:
                    return
                # Success records already carry the observation before the
                # next navigation. Only read an incomplete attempt on exit.
                try:
                    stages = {e['stage']: e.get('value') for e in server.snapshot()}
                except (OSError, RuntimeError, ValueError) as error:
                    print('CHROME_SAVE_AS_OBSERVATION_UNKNOWN ' + str(error), flush=True)
                    return
                for ready_stage, saved_stage in (
                        ('CHROME_PICKER_READY', 'CHROME_FILE_INITIAL'),
                        ('FIRST_ADMISSION_PICKER_READY', 'FIRST_ADMISSION_FILE_SAVED')):
                    if ready_stage in stages and saved_stage not in stages:
                        value = stages[ready_stage]
                        origin = value.get('origin') if isinstance(value, dict) else None
                        if isinstance(origin, str):
                            observe_chrome_file_action(origin, 'save-as')
                        else:
                            print('CHROME_SAVE_AS_OBSERVATION_UNKNOWN invalid origin', flush=True)
                        return
            try:
                driver_log = (out / 'dialog-driver.log').open('wb')
                def start_driver(mode, timeout):
                    return subprocess.Popen([sys.executable, str(ROOT / 'tools/ci/firefox_project_dialog_driver.py'),
                        mode, '--root', str(out), '--timeout', str(timeout)],
                        env=env, stdout=driver_log, stderr=subprocess.STDOUT)
                if args.firefox:
                    driver = start_driver('--classroom-context', 280)
                record_process_census(census, folder, 'before-launch')
                next_census = 0.0
                with capture:
                    launch_at = time.monotonic_ns()
                    process = subprocess.Popen(
                        [str(home / 'webots'), '--stdout', '--stderr',
                         '--fullscreen' if rendering else '--minimize',
                         f'--port={unused_local_port()}', '--mode=realtime', str(world)],
                        cwd=project, env=env, stdout=capture, stderr=subprocess.STDOUT,
                        start_new_session=True)
                    deadline = time.monotonic() + 300
                    while time.monotonic() < deadline:
                        exit_code = process.poll()
                        if exit_code is not None and (gui_close is None or exit_code != 0):
                            raise RuntimeError(f'native classroom ended early or abnormally: {exit_code}')
                        if first_driver is not None and first_driver.poll() not in (None, 0):
                            raise RuntimeError('first document dialog driver failed')
                        if driver is not None and driver.poll() not in (None, 0):
                            raise RuntimeError('native project dialog driver failed')
                        if offline_driver is not None and offline_driver.poll() not in (None, 0):
                            raise RuntimeError('native offline Open driver failed')
                        if reauthorize_driver is not None and reauthorize_driver.poll() not in (None, 0):
                            raise RuntimeError('native reauthorization driver failed')
                        events = server.snapshot()
                        if any(e['stage'] == 'FAIL' for e in events):
                            raise RuntimeError('browser qualification failed: ' + str(events[-1]))
                        if rendering:
                            stages = {e['stage'] for e in events}
                            if rendering.thread is None and 'FREE_READY' in stages:
                                rendering.start()
                                render_views['launch_host_ns'] = launch_at
                            for arm, stage, stem in (
                                ('direct', 'UNAVAILABLE_REFUSED', world.stem),
                                ('load', 'FREE_REPEAT_READY', Path(world_name(FREE_INDEX)).stem),
                            ):
                                if stage in stages and arm not in render_views:
                                    render_views[arm] = mapped_view(stem)
                                    rendering.picture(arm + '-start')
                                    render_due[arm] = time.monotonic() + 2
                                if arm in render_due and time.monotonic() >= render_due[arm]:
                                    render_views[arm + '_during'] = mapped_view(stem)
                                    rendering.picture(arm + '-during')
                                    del render_due[arm]
                            if 'FREE_REPEAT_COMPLETED' in stages and not rendering.stop.is_set():
                                rendering.finish()
                        if args.firefox and gui_close is None and any(e['stage'] == 'NATIVE_CLOSE_READY' for e in events):
                            if driver is None or driver.poll() != 0:
                                raise RuntimeError('Qt file dialogs did not finish before GUI closure')
                            gui_close = request_webots_gui_close(owned_engine_pid(process.pid), Path(world_name(FREE_INDEX)).stem)
                            (out / 'gui-close.json').write_text(json.dumps(gui_close, indent=2)+'\n')
                        if not args.firefox and first_driver is None and any(
                                e['stage'] == 'FIRST_ADMISSION_PICKER_READY' for e in events):
                            start_picker_trace('first-admission')
                            first_driver = start_driver('--chrome-first-admission', 50)
                        if not args.firefox and ipc_trace is not None and first_driver is not None and driver is None and any(
                                e['stage'] == 'FIRST_ADMISSION_FILE_SAVED' for e in events):
                            finish_picker_trace()
                        if not args.firefox and driver is None and any(e['stage'] == 'CHROME_PICKER_READY' for e in events):
                            if first_driver is None or first_driver.wait(timeout=5) != 0:
                                raise RuntimeError('first document picker did not retire')
                            picker = next(e['value'] for e in events if e['stage'] == 'CHROME_PICKER_READY')
                            reload_observer = start_beforeunload_probe(debug_profile, picker['origin'],
                                'reload', reload_evidence, env)
                            start_picker_trace('session-target')
                            driver = start_driver('--chrome-session-target', 50)
                        if not args.firefox and ipc_trace is not None and driver is not None and reauthorize_driver is None and any(
                                e['stage'] == 'CHROME_FILE_INITIAL' for e in events):
                            finish_picker_trace()
                        if reload_observer is not None and any(e['stage'] == 'RELOAD_DIRTY' for e in events):
                            reload_evidence.with_suffix(reload_evidence.suffix+'.armed').touch()
                            if reload_observer.poll() not in (None, 0):
                                raise RuntimeError('native reload consent observer failed')
                        if not args.firefox and not (out / 'chrome-recovered.wbb').exists():
                            restored = next((e for e in events if e['stage'] == 'RELOAD_RECOVERED'), None)
                            if restored is not None:
                                # Preserve the actual host file after the first explicit Save,
                                # before the later offline Save to the same target. Never
                                # reconstruct a missing file from browser journal bytes.
                                data = (out / 'chrome-reload.wbb').read_bytes()
                                if data != restored['value']['bytes'].encode('utf-8'):
                                    raise RuntimeError('missed actual Chrome post-reload Save')
                                (out / 'chrome-recovered.wbb').write_bytes(data)
                        if not args.firefox and not revocation_done:
                            pending = next((e['value'] for e in events if e['stage'] == 'CHROME_REVOKE_READY'), None)
                            if pending is not None:
                                target = (out / 'chrome-reload.wbb').resolve()
                                if driver is None or driver.poll() != 0 or target.read_bytes() != pending['clean'].encode('utf-8'):
                                    raise RuntimeError('actual native file before revocation not established')
                                response = subprocess.run(['/opt/webeeblocks-ci/node',
                                    str(ROOT / 'tools/ci/revoke_chrome_file_grant.js'),
                                    str(debug_profile), pending['origin'], str(target)],
                                    env=env, capture_output=True, text=True, timeout=25)
                                if response.returncode != 0:
                                    raise RuntimeError('native Chrome settings revocation failed: ' + response.stderr)
                                (out / 'chrome-revocation.json').write_text(response.stdout, encoding='utf-8')
                                revocation_done = True
                        if not args.firefox and reauthorize_driver is None and any(
                                e['stage'] == 'CHROME_REAUTHORIZE_READY' for e in events):
                            refused = next((e['value'] for e in events if e['stage'] == 'CHROME_REVOKED_SAVE_REFUSED'), None)
                            if not revocation_done or refused is None or (out / 'chrome-reload.wbb').read_bytes() != refused['clean'].encode('utf-8'):
                                raise RuntimeError('native file changed after revoked Save')
                            reauthorize_origin = next(e['value']['origin'] for e in events
                                if e['stage'] == 'CHROME_REVOKE_READY')
                            # Start tracing before native input; never send a CDP
                            # command during the click-to-picker path.
                            start_picker_trace('reauthorization')
                            reauthorize_driver = start_driver('--chrome-reauthorize', 50)
                        if not args.firefox and offline_driver is None and any(e['stage'] == 'CHROME_OFFLINE_OPEN_READY' for e in events):
                            if driver is None or driver.poll() != 0 or reauthorize_driver is None or reauthorize_driver.wait(timeout=5) != 0:
                                raise RuntimeError('Chrome Save pickers did not retire before Open')
                            # The reauthorization outcome is already settled.
                            # Retire the trace before the next native gesture.
                            finish_picker_trace()
                            offline_driver = start_driver('--chrome-offline-open', 50)
                        if time.monotonic() >= next_census:
                            record_process_census(census, folder, 'running', process.pid,
                                                  events[-1] if events else None)
                            next_census = time.monotonic() + 1.0
                        if events and events[-1]['stage'] == 'PASS':
                            if args.firefox:
                                if gui_close is None or process.wait(timeout=10) != 0:
                                    raise RuntimeError('normal Webots GUI exit unproven')
                                gui_close['launcher_exit_code_before_cleanup'] = process.returncode
                                (out / 'gui-close.json').write_text(json.dumps(gui_close, indent=2)+'\n')
                            else:
                                # Keep the prior complete journal and its file
                                # oracles. Only then attempt an ordinary browser
                                # close, followed by the established launcher retirement.
                                if reload_observer is None or reload_observer.wait(timeout=5) != 0 or not any(
                                        row['event'] == 'decision' and row.get('accept') is True for row in probe_rows(reload_evidence)):
                                    raise RuntimeError('intentional dirty reload consent unproven')
                                observe_reauthorization()
                                browser_close = observe_dirty_browser_close(out, events[-1], debug_profile, env)
                                # The separate Firefox witness proves ordinary Webots GUI close.
                                # Use the established launcher retirement here, not a second GUI-close
                                # stimulus after the Chrome window already disappeared.
                            terminal = True
                            break
                        time.sleep(.2)
                    else:
                        raise RuntimeError('native classroom end-to-end timeout')
                marker = 'FIREFOX_CLASSROOM_DIALOG_PLAN_COMPLETE' if args.firefox else 'CHROME_CLASSROOM_DIALOG_PLAN_COMPLETE'
                if driver is None or driver.wait(timeout=5) != 0 or marker not in (out / 'dialog-driver.log').read_text():
                    raise RuntimeError('native project dialog plan not completed')
                if not args.firefox and (first_driver is None or first_driver.wait(timeout=5) != 0 or
                        'CHROME_FIRST_ADMISSION_PLAN_COMPLETE' not in (out / 'dialog-driver.log').read_text()):
                    raise RuntimeError('native first document picker plan not completed')
                if not args.firefox and (not revocation_done or reauthorize_driver is None or reauthorize_driver.wait(timeout=5) != 0 or
                        'CHROME_REAUTHORIZE_PLAN_COMPLETE' not in (out / 'dialog-driver.log').read_text()):
                    raise RuntimeError('native Chrome revocation and reauthorization plan not completed')
                if not args.firefox and (offline_driver is None or offline_driver.wait(timeout=5) != 0 or
                        'CHROME_OFFLINE_OPEN_PLAN_COMPLETE' not in (out / 'dialog-driver.log').read_text()):
                    raise RuntimeError('native offline Open dialog plan not completed')
            finally:
                # The failed driver/browser outcome already exists; observe
                # before terminating the private browser, without retrying it.
                if not terminal:
                    observe_incomplete_save_as()
                observe_reauthorization()
                finish_picker_trace()
                try:
                    try:
                        if rendering and not rendering.stop.is_set():
                            rendering.finish()
                    finally:
                        if rendering:
                            (out / 'render-observation.json').write_text(json.dumps(render_views, indent=2)+'\n')
                finally:
                    try:
                        for child in (first_driver, driver, reauthorize_driver, offline_driver, reload_observer):
                            if child is None or child.poll() is not None:
                                continue
                            child.terminate()
                            try: child.wait(timeout=5)
                            except subprocess.TimeoutExpired:
                                child.kill(); child.wait()
                    finally:
                        if driver_log is not None: driver_log.close()
                        if process is not None:
                            try:
                                stop_groups([process], via_launcher=terminal and not args.firefox and gui_close is None)
                                require_no_fatal_exit_statuses([process])
                            finally:
                                capture.finish()
                                record_process_census(census, folder, 'after-retirement', process.pid)
            if not terminal or process is None or process.returncode != 0:
                raise RuntimeError('native classroom terminal/retirement proof missing')
    finally:
        server.seal()
    require_no_terminal_crash(out / 'webots.log')
    evidence = verify_context_journal(journal, a1=selected_course(1,1).identifier,
        a4v1=selected_course(4,1).identifier, a4v2=selected_course(4,2).identifier,
        qt_files=out if args.firefox else None, chrome_files=None if args.firefox else out,
        chrome_revocation=not args.firefox, first_admission=not args.firefox)
    if rendering and (not all(k in render_views for k in ('direct', 'direct_during', 'load', 'load_during')) or
                      not (out / 'render-frames.jsonl').is_file()):
        raise RuntimeError('incomplete graphical observation')
    launches = (out / launch_log).read_text().splitlines()
    if len(launches) != 1 or 'grand_prix_route_v2' not in launches[0]:
        raise RuntimeError('single automatic Robot Window opening not attested')
    status = ('FIREFOX_NATIVE_CLASSROOM_CONTEXT_QT_FILES_PASS_NOT_SCHOOL_ACCEPTANCE' if args.firefox
              else 'NATIVE_CLASSROOM_CONTEXT_E2E_PASS_NOT_SCHOOL_ACCEPTANCE')
    result_path = out / 'result.json'
    result_path.write_text(json.dumps({
        'status': status,
        **evidence,
        'webots_log_sha256': hashlib.sha256((out / 'webots.log').read_bytes()).hexdigest(),
        'browser_launch_count': len(launches),
        **({'native_gui_close': gui_close} if args.firefox else {'native_browser_close': browser_close}),
    }, indent=2) + '\n')
    print(status, flush=True)


if __name__ == '__main__':
    main()
