#!/usr/bin/env python3
"""Real R2025a + browser observation of #1312, without executing any flight.
Uses the actual Linux classroom staging, production entry page and controllers;
only a temporary browser stimulus and one missing staged resource are test-only.
Run inside the existing disposable native-pause Chrome/Qt CI environment.
"""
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
from tools.grand_prix.classroom_context import world_name
from tools.grand_prix.launch_linux import prepare_route_native, webots_home
from run_grand_prix_route_pause_product_native import (
    QT_SETTINGS, BROWSER, unused_local_port, install_official_assets_for_native_probe,
)
from pause_trace_journal import trace_server, read_events, require_terminal_event
from grand_prix_u_log_capture import NativeLogCapture, stop_groups, require_no_fatal_exit_statuses, require_no_terminal_crash

OUT = ROOT / 'ci-artifacts/runtime-v2-project-files/classroom-context'
FIXTURE = ROOT / 'tools/ci/fixtures/grand_prix_classroom_context_browser.js'
STAGES = ['NEUTRAL', 'CANCELLED', 'UNAVAILABLE_REFUSED', 'A4_V1', 'DIRTY_REFUSED',
          'A4_V2_DOCUMENT_RETAINED', 'A1', 'A4_V1_RETURN', 'PASS']


def main():
    home = webots_home(None)
    if os.environ.get('GITHUB_ACTIONS') != 'true' or not os.environ.get('DISPLAY'):
        raise RuntimeError('disposable graphical CI required')
    OUT.mkdir(parents=True, exist_ok=True)
    for name in ('webots.log', 'result.json', 'browser-launch.log'):
        (OUT / name).unlink(missing_ok=True)
    server, journal = trace_server(OUT / 'browser-events.jsonl')
    terminal = False
    process = None
    try:
        with tempfile.TemporaryDirectory(prefix='wbb-context-native-') as name:
            folder = Path(name)
            # Reuse the pinned asset acquisition and the ordinary product build.
            install_official_assets_for_native_probe(home, folder, OUT / 'verified-official-assets.json')
            env = prepare_route_native(home)
            env.update(WEBEEBLOCKS_CI_ARTIFACT_DIR=str(OUT),
                       WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE='true',
                       LIBGL_ALWAYS_SOFTWARE='true')
            project = folder / 'project'
            project.mkdir()
            world = prepare_classroom_project(project)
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
            stimulus = FIXTURE.read_text().replace('__TRACE_PORT__', str(server.server_port))
            (html.parent / 'classroom_context_probe.js').write_text(stimulus)
            html.write_text(body.replace('</body>', '<script src="classroom_context_probe.js"></script></body>'))
            for key, part in (('XDG_CONFIG_HOME', 'config'), ('XDG_CACHE_HOME', 'cache'),
                              ('XDG_RUNTIME_DIR', 'runtime')):
                dest = folder / part
                dest.mkdir(mode=0o700)
                env[key] = str(dest)
            subprocess.run(['/usr/bin/python3', '-c', QT_SETTINGS, str(BROWSER)],
                           cwd=ROOT, env=env, check=True, timeout=12)
            capture = NativeLogCapture(OUT / 'webots.log')
            try:
                with capture:
                    process = subprocess.Popen(
                        [str(home / 'webots'), '--stdout', '--stderr', '--minimize',
                         f'--port={unused_local_port()}', '--mode=realtime', str(world)],
                        cwd=project, env=env, stdout=capture, stderr=subprocess.STDOUT,
                        start_new_session=True)
                    deadline = time.monotonic() + 300
                    while time.monotonic() < deadline:
                        if process.poll() is not None:
                            raise RuntimeError('native classroom ended early')
                        events = server.snapshot()
                        if any(e['stage'] == 'FAIL' for e in events):
                            raise RuntimeError('browser qualification failed: ' + str(events[-1]))
                        if events and events[-1]['stage'] == 'PASS':
                            terminal = True
                            break
                        time.sleep(.2)
                    else:
                        raise RuntimeError('native classroom end-to-end timeout')
            finally:
                if process is not None:
                    try:
                        stop_groups([process], via_launcher=terminal)
                        require_no_fatal_exit_statuses([process])
                    finally:
                        capture.finish()
            if not terminal or process is None or process.returncode != 0:
                raise RuntimeError('native classroom terminal/retirement proof missing')
    finally:
        server.seal()
    require_no_terminal_crash(OUT / 'webots.log')
    events, journal_sha = read_events(journal)
    require_terminal_event(events, 'PASS')
    if [e['stage'] for e in events] != STAGES:
        raise RuntimeError('missing or duplicated real browser transitions')
    launches = (OUT / 'browser-launch.log').read_text().splitlines()
    if len(launches) != 1 or 'grand_prix_route_v2' not in launches[0]:
        raise RuntimeError('single automatic Robot Window opening not attested')
    expected = {0: 'home', 1: 'home', 2: 'home', 3: selected_course(4,1).identifier,
                4: selected_course(4,1).identifier, 5: selected_course(4,2).identifier,
                6: selected_course(1,1).identifier, 7: selected_course(4,1).identifier,
                8: selected_course(4,1).identifier}
    for i, identifier in expected.items():
        value = events[i]['value']
        if value['course'] != identifier or value['backendReady'] != (i >= 3):
            raise RuntimeError('wrong native observation ' + str(events[i]))
    if len({events[i]['value']['epoch'] for i in (0, 3, 5, 6, 7)}) != 5:
        raise RuntimeError('world transition reused native incarnation')
    (OUT / 'result.json').write_text(json.dumps({
        'status': 'NATIVE_CLASSROOM_CONTEXT_E2E_PASS_NOT_SCHOOL_ACCEPTANCE',
        'journal_sha256': journal_sha,
        'webots_log_sha256': hashlib.sha256((OUT / 'webots.log').read_bytes()).hexdigest(),
        'browser_launch_count': len(launches),
        'worlds': expected,
    }, indent=2) + '\n')
    print('NATIVE_CLASSROOM_CONTEXT_E2E_PASS_NOT_SCHOOL_ACCEPTANCE', flush=True)


if __name__ == '__main__':
    main()
