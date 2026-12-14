#!/usr/bin/env python3
"""Single exact .wbb across A/B real Webots R2025a via school Blockly runtime.

The experimental profile is kept out of the student catalogue. Only the
independent C evaluator's achieved terminal verdict proves mission behavior.
An actual browser builds the Blockly workspace, serializes its only project
once, loads those exact same bytes twice, and executes the real interpreter.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import urllib.error

import prepare_classroom_mini_gp_pupil as world
import run_classroom_altitude_scene_ack as ack
from grand_prix_u_log_capture import (
    NativeLogCapture, stop_groups, owned_process_group_state,
    require_no_fatal_exit_statuses, require_no_terminal_crash,
)

ARTIFACT=world.ROOT/'ci-artifacts/progression-mini-gp-blockly'
REQUIRED=(
    'A7_PUPIL_HTML_LOADED',
    'A7_PUPIL_JS_STARTED',
    'A7_PUPIL_WBB_COMPLETE',
    'A7_PUPIL_BLOCKLY_COMPILED',
    'A7_PUPIL_RUNTIME_READY',
    'A7_PUPIL_TEST_COMPLETE',
)

def pupil_completion_observed(events):
    return events.count('A7_PUPIL_TEST_COMPLETE') == 1 and 'A7_PUPIL_ERROR' not in events


def run()->int:
    ARTIFACT.mkdir(parents=True,exist_ok=True)
    log_path=ARTIFACT/'webots.log'
    ack.EVENTS.clear()
    server=None
    process=None
    output=None
    manual_browser=None
    manual_log=None
    browser_origin="webots-auto"
    browser_probe={}
    prepared=False
    probe_complete=False
    retirement={'strict_retirement':False,'stdout_eof':False}
    if not os.environ.get('DISPLAY'):
        raise RuntimeError('outer Xvfb display required')
    try:
        for rel in ('controllers/crazyflie_classroom_v2/crazyflie_classroom_v2',
                    'controllers/progression_mini_grand_prix_v1/progression_mini_grand_prix_v1'):
            exe=world.ROOT/rel
            if not exe.is_file() or not exe.stat().st_size:
                raise FileNotFoundError('missing native product controller '+rel)
        world.prepare()
        prepared=True
        server=ack.http.server.ThreadingHTTPServer(('127.0.0.1',8765),ack.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        env=dict(os.environ)
        env['WEBOTS_WEB_BROWSER']='/workspace/tools/ci/webots_runtime_v2_browser.sh'
        output=NativeLogCapture(log_path)
        output.__enter__()
        process=subprocess.Popen(
            ['webots',
             '--stdout','--stderr','--batch','--mode=realtime',str(world.WORLD)],
            cwd=str(world.ROOT),stdout=output,stderr=subprocess.STDOUT,
            env=env,start_new_session=True)
        started=time.monotonic()
        deadline=started+525
        probed=False
        while time.monotonic()<deadline:
            events=[e.get('event') for e in ack.EVENTS]
            if ('A7_PUPIL_TEST_COMPLETE' in events or
                'A7_PUPIL_ERROR' in events or process.poll() is not None):
                probe_complete=pupil_completion_observed(events) and process.poll() is None
                break
            # A4's identical runner automatically opens its known robot
            # window. Probe both URLs if the newly named A7 window remains
            # absent; this distinguishes absent Webots WWI HTTP service from
            # a missing/incorrectly registered RobotWindow URL.
            elapsed=time.monotonic()-started
            if elapsed>18 and not probed and 'A7_PUPIL_HTML_LOADED' not in events:
                probed=True
                for name in ('mini_gp_pupil_probe','decision_h_pupil_probe'):
                    url=('http://localhost:1234/robot_windows/'+name+'/'+
                         name+'.html?name=Crazyflie%20WebeeBlocks')
                    try:
                        with urllib.request.urlopen(url,timeout=4) as response:
                            status=response.status
                            body=response.read(30000)
                        expected=(b'WB_A7_PUPIL_BOOTSTRAP' if name=='mini_gp_pupil_probe'
                                  else b'WB_A4_PUPIL_BOOTSTRAP')
                        browser_probe[name]={'status':status,'body_length':len(body),
                                             'expected_bootstrap':expected in body}
                    except (OSError,urllib.error.URLError) as err:
                        browser_probe[name]={'error':str(err)}
                (ARTIFACT/'http-probe.json').write_text(
                    json.dumps(browser_probe,indent=2,sort_keys=True)+'\n',
                    encoding='utf-8')
                print('A7_PUPIL_HTTP_PROBE '+json.dumps(browser_probe),flush=True)
                # Only if the real Webots server actually serves the requested
                # HTML, launch the same official browser script explicitly.
                # This is a CI-ONLY fallback, not evidence of normal automatic
                # robot window opening in the product.
                if (browser_probe.get('mini_gp_pupil_probe',{}).get('status')==200 and
                    browser_probe['mini_gp_pupil_probe'].get('expected_bootstrap')):
                    browser_origin='explicit-ci-browser'
                    page=('http://localhost:1234/robot_windows/'
                          'mini_gp_pupil_probe/mini_gp_pupil_probe.html'
                          '?name=Crazyflie%20WebeeBlocks')
                    manual_log=(ARTIFACT/'browser-manual-stderr.log').open(
                        'w',encoding='utf-8')
                    manual_browser=subprocess.Popen(
                        ['xvfb-run','-a','/bin/bash',
                         '/workspace/tools/ci/webots_runtime_v2_browser.sh',page],
                        cwd=str(world.ROOT),env=env,
                        stdout=manual_log,stderr=subprocess.STDOUT,
                        start_new_session=True)
                    print('A7_PUPIL_EXPLICIT_CI_BROWSER_STARTED',flush=True)
            # The browser is mandatory, and native readiness alone is not it.
            if time.monotonic()-started>45 and 'A7_PUPIL_HTML_LOADED' not in events:
                print('A7_PUPIL_FATAL browser bootstrap missing after 45s',
                      file=sys.stderr,flush=True)
                break
            time.sleep(.25)
    finally:
        manual_clean=False
        try:
            if manual_browser is not None:
                try: os.killpg(manual_browser.pid,signal.SIGTERM)
                except ProcessLookupError: pass
                try: manual_browser.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    try: os.killpg(manual_browser.pid,signal.SIGKILL)
                    except ProcessLookupError: pass
                    manual_browser.wait(timeout=4)
            manual_clean=True
        finally:
            try:
                if manual_log is not None:
                    manual_log.close()
            finally:
                try:
                    if process is not None:
                        normal=(manual_clean and probe_complete and process.poll() is None
                                and pupil_completion_observed([e.get('event') for e in ack.EVENTS]))
                        retirement['before_term']=process.poll()
                        retirement_started=time.monotonic()
                        try:
                            stop_groups([process],term_timeout=8,via_launcher=normal)
                            require_no_fatal_exit_statuses([process])
                            retirement['strict_retirement']=normal and process.returncode==0
                        finally:
                            retirement.update(launcher_exit=process.returncode,
                                group=owned_process_group_state(process.pid),
                                retirement_wall_s=time.monotonic()-retirement_started)
                finally:
                    try:
                        if output is not None:
                            output.__exit__(None,None,None)
                            output.finish()
                            retirement['stdout_eof']=True
                    finally:
                        try:
                            if server is not None:
                                server.shutdown()
                                server.server_close()
                            (ARTIFACT/'events.json').write_text(
                                json.dumps(ack.EVENTS,indent=2,sort_keys=True)+'\n',encoding='utf-8')
                        finally:
                            try:
                                (ARTIFACT/'retirement.json').write_text(
                                    json.dumps(retirement,indent=2,sort_keys=True)+'\n',encoding='utf-8')
                            finally:
                                if prepared:
                                    world.cleanup()

    if not (retirement['strict_retirement'] and retirement['stdout_eof']
            and retirement['group']['status']=='empty'):
        raise RuntimeError('normal native retirement unproven')
    require_no_terminal_crash(log_path)
    closed_text=log_path.read_text(encoding='utf-8',errors='replace')
    if 'XIO:  fatal IO error' in closed_text or 'X11 connection broke' in closed_text:
        raise RuntimeError('X11 retirement failure')

    if manual_browser is not None:
        print('A7_PUPIL_MANUAL_BROWSER_EXIT status='+str(manual_browser.returncode),
              flush=True)
    text=log_path.read_text(encoding='utf-8',errors='replace')
    events=[e.get('event') for e in ack.EVENTS]
    missing=[event for event in REQUIRED if events.count(event)!=1]
    ordered=not missing and [events.index(e) for e in REQUIRED]==sorted(
        events.index(e) for e in REQUIRED)
    chunks=[e.get('detail') for e in ack.EVENTS
            if e.get('event')=='A7_PUPIL_WBB_CHUNK']
    project=None
    if chunks and all(isinstance(c,dict) and
                      isinstance(c.get('index'),int) and
                      isinstance(c.get('text'),str) for c in chunks):
        indices=[x['index'] for x in chunks]
        if indices==list(range(len(indices))):
            project=''.join(chunk['text'] for chunk in chunks)
            (ARTIFACT/'pupil-project.wbb').write_text(project,encoding='utf-8')
    completed=next((e.get('detail') for e in ack.EVENTS
                    if e.get('event')=='A7_PUPIL_WBB_COMPLETE'),None)
    project_ok=(project is not None and isinstance(completed,dict) and
                completed.get('chars')==len(project))
    if project_ok:
        try:
            parsed=json.loads(project)
            project_ok=(parsed.get('format')=='webeeblocks-project' and
                        parsed.get('activity',{}).get('id')=='progression-mini-grand-prix-v1')
        except (ValueError,TypeError,AttributeError):
            project_ok=False
    steps=[
        ('A7_PUPIL_PROJECT_REOPENED','l'),
        ('A7_PUPIL_INTERPRETER_LANDED','l'),
        ('A7_PUPIL_NATIVE_ACHIEVED','l'),
        ('A7_PUPIL_NATIVE_RESET',None),
        ('A7_PUPIL_PROJECT_REOPENED','r'),
        ('A7_PUPIL_INTERPRETER_LANDED','r'),
        ('A7_PUPIL_NATIVE_ACHIEVED','r'),
    ]
    observed=[]
    for event,variant in steps:
        candidates=[(i,e) for i,e in enumerate(ack.EVENTS)
                    if e.get('event')==event and
                    (variant is None or
                     isinstance(e.get('detail'),dict) and
                     e['detail'].get('variant')==variant)]
        observed.append(candidates[0][0] if len(candidates)==1 else -1)
    in_order=(all(i>=0 for i in observed) and observed==sorted(observed))
    negative=[e.get('detail') for e in ack.EVENTS
              if e.get('event')=='A7_PUPIL_NEGATIVE_NATIVE_REASON']
    expected_french='Mission non accomplie — Fin de parcours ou zone de pose non validée'
    negative_ui_ok=(len(negative)==1 and isinstance(negative[0],dict) and
      negative[0].get('variant')=='l' and
      negative[0].get('status')=='not-achieved' and
      negative[0].get('reason')=='early-finish' and
      negative[0].get('detail')==expected_french and
      negative[0].get('visible') is True)
    # Only the independent C observer can award a mission. Browser events
    # and successful PID commands are necessary but never sufficient evidence.
    outcomes=re.findall(
        r'WB_MINI_NATIVE_RESULT variant=([LR]) attempt=([0-9]+) '
        r'status=([a-z-]+) crossed=([01]) turned=([01])',text)
    negative_reasons=re.findall(
        r'WB_MINI_NATIVE_RESULT variant=L attempt=3 status=not-achieved '
        r'crossed=0 turned=0 reason=([a-z-]+)',text)
    # Terminal events may be logged on multiple native ticks; every token
    # must agree with the same exact third-attempt irreversible C verdict.
    native_negative_ok=bool(negative_reasons) and set(negative_reasons)=={'early-finish'}
    rays=[float(v) for v in re.findall(
        r'WEBEEBLOCKS_RUNTIME_V2 TRACE RANGE front value=([0-9.]+)',text)]
    moves=re.findall(
        r'WEBEEBLOCKS_RUNTIME_V2 TRACE MOVE forward distance=([0-9.]+) stop=1',text)
    vertical=re.findall(
        r'WEBEEBLOCKS_RUNTIME_V2 TRACE VERTICAL (up|down) distance=([0-9.]+) stop=1',text)
    turns=re.findall(
        r'WEBEEBLOCKS_RUNTIME_V2 TRACE TURN angle_deg=([-0-9.]+) stop=1',text)
    # Only the pinned native browser launch is relevant; never reuse A7 logs.
    browser_log=ARTIFACT/'browser-launch.log'
    browser_text=browser_log.read_text(encoding='utf-8',errors='replace') if browser_log.exists() else ''
    browser_ok=('BROWSER_LAUNCHED args=' in browser_text and
                'mini_gp_pupil_probe.html' in browser_text)
    valid=(not missing and ordered and in_order and
           events.count('A7_PUPIL_ERROR')==0 and
           project_ok and browser_ok and negative_ui_ok and native_negative_ok and
           len(outcomes)>=3 and
           outcomes[:2]==[('L','1','achieved','1','1'),('R','2','achieved','1','1')] and
           all(x==('L','3','not-achieved','0','0') for x in outcomes[2:]) and
           len(rays)==2 and 0.4<=rays[0]<=0.80 and 0.78<=rays[1]<=1.20 and
           rays[1]-rays[0]>=0.20 and
           moves==['0.800000000','0.800000000','0.800000000','0.150000000',
                   '0.800000000','0.800000000','0.300000000',
                   '0.800000000','0.150000000','0.200000000'] and
           vertical==[('up','0.250000000'),('down','0.350000000')]*2 and
           turns==['90.000000000','-90.000000000'] and
           text.count('WEBEEBLOCKS_RUNTIME_V2 TRACE TAKEOFF height=0.500000000 stop=1')==3 and
           text.count('WEBEEBLOCKS_RUNTIME_V2 TRACE LAND stop=1')==3 and
           text.count('WB_MINI_NATIVE_READY variant=L oracle=progression-mini-grand-prix-v1')>=1 and
           text.count('WB_MINI_NATIVE_READY variant=R oracle=progression-mini-grand-prix-v1')>=1 and
           'WB_MINI_NATIVE_FATAL' not in text and
           'WEBEEBLOCKS_RUNTIME_V2 FATAL' not in text)
    summary={'pass':valid,'required_missing':missing,'ordered':ordered,
             'events_ordered':in_order,'native_outcomes':outcomes,
             'negative_ui':negative,'negative_native_reasons':negative_reasons,
             'negative_native_and_ui_attested':negative_ui_ok and native_negative_ok,
             'rays_m':rays,'moves':moves,'vertical':vertical,'turns':turns,
             'motorized_flight':valid,'same_pupil_wbb':project_ok and in_order,
             'browser_start_mode':browser_origin,'http_probe':browser_probe,
             'browser':browser_ok,'one_project':project_ok,
             'project_sha256':hashlib.sha256(project.encode('utf-8')).hexdigest() if project else None,
             'project_bytes':len(project.encode('utf-8')) if project else None,
             'profile':'CI-only not registered in student activities.js'}
    (ARTIFACT/'summary.json').write_text(
        json.dumps(summary,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    if not valid:
        print('FAIL A7 same native .wbb on L/R: '+json.dumps(summary),file=sys.stderr)
        print(text[-13500:],file=sys.stderr)
        return 1
    print('PASS A7 same .wbb on L/R and motorized early-finish negative: native C reason transferred to product French classifier in real Chrome',flush=True)
    return 0

if __name__=='__main__':
    raise SystemExit(run())
