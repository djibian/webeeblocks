#!/usr/bin/env python3
"""Retire the real Runtime v2 native witnesses after their own terminal observations."""
import hashlib
import json
import os
import re
from pathlib import Path
import signal
import subprocess
import sys
import time

from grand_prix_u_log_capture import (
    NativeLogCapture, stop_groups, owned_process_group_state,
    require_no_terminal_crash, require_no_fatal_exit_statuses,
)

ROOT = Path(__file__).resolve().parents[2]
PREFIX = "WEBEEBLOCKS_RUNTIME_V2 "
TX = PREFIX + "REQUEST 41 LAND"
RX = PREFIX + "RESPONSE 41 OK"
OUTCOME_PREFIX = "WEBEEBLOCKS_OUTCOME_PROBE "
EXPECTED_RESET_FATAL = PREFIX + "FATAL unsafe attitude or action timeout"

def terminal(events, native):
    # The HTTP server appends/fsyncs before returning 204. This observation
    # does not claim the browser received that response. No new WWI request.
    if not events or not events.endswith(b"\n"):
        return None
    try:
        rows = [json.loads(line) for line in events.splitlines()]
    except (ValueError, UnicodeError, RecursionError):
        return None
    if any(not isinstance(row, dict) for row in rows):
        return None
    if any(type(row.get("seq")) is not int or row["seq"] != index
           for index, row in enumerate(rows)):
        return None
    if any(r.get("event") in ("ERROR", "WINDOW_ERROR", "UNHANDLED_REJECTION")
           for r in rows):
        return None
    if rows[-1].get("event") != "DONE" or sum(r.get("event") == "DONE" for r in rows) != 1:
        return None
    tx = [(i,r.get("detail")) for i,r in enumerate(rows) if r.get("event") == "WWI_TX"]
    rx = [(i,r.get("detail")) for i,r in enumerate(rows) if r.get("event") == "WWI_RX"]
    reset = [i for i,r in enumerate(rows) if r.get("event") == "SPEED_RESET_OK"]
    if (not tx or not rx or len(reset) != 1 or tx[-1][1] != TX or rx[-1][1] != RX
            or not tx[-1][0] < rx[-1][0] < reset[0] < len(rows)-1):
        return None
    # Only complete native lines are eligible at the trigger.
    lines = native[:native.rfind(b"\n")+1].decode("utf-8", errors="replace").splitlines()
    responses = [line for line in lines if line.startswith(PREFIX + "RESPONSE ")]
    traces = [line for line in lines if line.startswith(PREFIX + "TRACE ")]
    if not responses or responses[-1] != RX or responses.count(RX) != 1:
        return None
    if not traces or traces[-1] != PREFIX + "TRACE LAND stop=1":
        return None
    if lines.index(RX) <= max(i for i,line in enumerate(lines) if line == traces[-1]):
        return None
    if type(rows[-1].get("wall_ms")) is not int:
        return None
    return {"seq": rows[-1]["seq"], "wall_ms": rows[-1]["wall_ms"]}

def reset_replay_terminal(events, native):
    if not events or not events.endswith(b'\n'):
        return None
    try:
        rows = [json.loads(line) for line in events.splitlines()]
    except (ValueError, UnicodeError, RecursionError):
        return None
    if any(type(r) is not dict or type(r.get('seq')) is not int or r['seq'] != i
           for i, r in enumerate(rows)):
        return None
    names = [r.get('event') for r in rows]
    if any(n in ('ERROR', 'WINDOW_ERROR', 'UNHANDLED_REJECTION') for n in names):
        return None
    expected = ['NORMAL_FIRST_DONE','RESET_EVENT','RESET_OK','NORMAL_REPLAY_DONE','RESET_EVENT','RESET_OK','UNSAFE_FIRST_DONE','RESET_EVENT','RESET_OK','UNSAFE_REPLAY_DONE']
    if names[-1:] != ['UNSAFE_REPLAY_DONE'] or [n for n in names if n in expected] != expected:
        return None
    if type(rows[-1].get('wall_ms')) is not int:
        return None
    lines = native[:native.rfind(b'\n')+1].decode('utf-8', errors='replace').splitlines()
    reset_trace = PREFIX + 'TRACE RESET '
    error_response = re.compile(re.escape(PREFIX) + r'RESPONSE [1-9][0-9]* ERR UNSAFE_OR_TIMEOUT')
    fatals = [s for s in lines if s.startswith(PREFIX + 'FATAL')]
    if fatals != [EXPECTED_RESET_FATAL] * 2:
        return None
    # Runtime controller writes both TRACE and RESPONSE to stdout, flushed.
    # The expected FATAL is separately written to stderr; it must exist,
    # but its placement relative to stdout is not used as causal evidence.
    protocol = [s for s in lines if s.startswith((PREFIX+'TRACE ', PREFIX+'RESPONSE '))]
    responses = [s for s in protocol if s.startswith(PREFIX+'RESPONSE ')]
    ids = [re.fullmatch(re.escape(PREFIX)+r'RESPONSE ([1-9][0-9]*) .+', s) for s in responses]
    if not ids or any(x is None for x in ids):
        return None
    numbers = [int(x[1]) for x in ids]
    if numbers != sorted(set(numbers)):
        return None
    marks=[]
    for i, line in enumerate(protocol):
        if line.startswith(reset_trace) or line == PREFIX+'TRACE LAND stop=1':
            if i+1 == len(protocol) or not re.fullmatch(re.escape(PREFIX)+r'RESPONSE [1-9][0-9]* OK',protocol[i+1]):
                return None
            marks.append('RESET' if line.startswith(reset_trace) else 'LAND')
        elif error_response.fullmatch(line):
            marks.append('ERR')
        elif line.startswith(PREFIX+'RESPONSE ') and ' ERR ' in line:
            return None
    if marks != ['LAND','RESET','LAND','RESET','ERR','RESET','ERR'] or not error_response.fullmatch(responses[-1]):
        return None
    return {'seq': rows[-1]['seq'], 'wall_ms': rows[-1]['wall_ms'],
            'last_response': responses[-1]}


def outcome_terminal(events, native):
    if not events or not events.endswith(b'\n'):
        return None
    try:
        rows = [json.loads(line) for line in events.splitlines()]
    except (ValueError, UnicodeError, RecursionError):
        return None
    expected = (
        ('PROBE_READY', {'ready': True}),
        ('ATTEMPT_A_COMPLETED', {'oracle': 'ci-outcome-v1'}),
        ('ATTEMPT_A', {'status': 'achieved'}),
        ('RESET_OK', {'ready': True}),
        ('NO_STALE_AFTER_RESET', {'code': 'OUTCOME_UNAVAILABLE'}),
        ('ATTEMPT_B_COMPLETED', {'oracle': 'ci-outcome-v1'}),
        ('ATTEMPT_B', {'status': 'not-achieved'}),
        ('OUTCOME_PROVIDER_TEST_COMPLETE', {'first': 'achieved', 'second': 'not-achieved'}),
    )
    if len(rows) != len(expected) or any(
            type(row) is not dict or row.get('event') != name or row.get('detail') != detail
            or type(row.get('wall_ms')) is not int
            or ('ready' in detail and row['detail']['ready'] is not True)
            for row, (name, detail) in zip(rows, expected)):
        return None
    lines = native[:native.rfind(b'\n')+1].decode('utf-8', errors='replace').splitlines()
    actual = [(i, line) for i, line in enumerate(lines) if line.startswith(OUTCOME_PREFIX)]
    if [line for _, line in actual] != [OUTCOME_PREFIX + value for value in (
            'observe attempt=1', 'publish attempt=1 status=achieved',
            'observe attempt=2', 'publish attempt=2 status=not-achieved')]:
        return None
    resets = [i for i, line in enumerate(lines) if line.startswith(PREFIX + 'TRACE RESET ')]
    responses = [(i, line) for i, line in enumerate(lines) if line.startswith(PREFIX + 'RESPONSE ')]
    # The outcome fixture performs only one physical runtime command (RESET).
    # Provider observation of attempt 2 can interleave with RESET stdout;
    # publication of its terminal result cannot precede the RESET reply.
    if (len(resets) != 1 or len(responses) != 1 or
            not re.fullmatch(re.escape(PREFIX) + r'RESPONSE [1-9][0-9]* OK', responses[0][1]) or
            not actual[1][0] < resets[0] < responses[0][0] < actual[3][0]):
        return None
    return {'event': expected[-1][0], 'wall_ms': rows[-1]['wall_ms'], 'event_count': len(rows)}


def observability_terminal(events, native, unsafe=False):
    """Diagnostic trigger for the fixed existing observability fixtures only."""
    if not events or not events.endswith(b'\n'):
        return None
    try:
        rows = [json.loads(line) for line in events.splitlines()]
        expected = 'UNSAFE_SCENARIO_DONE' if unsafe else 'STEP_SCENARIO_DONE'
        if (not rows or any(type(r) is not dict or type(r.get('seq')) is not int
                or r['seq'] != i or type(r.get('wall_ms')) is not int
                or not isinstance(r.get('event'), str) for i,r in enumerate(rows))):
            return None
        names = [r['event'] for r in rows]
        if (names[-1] != expected or names.count(expected) != 1
                or any(n in ('ERROR','WINDOW_ERROR','UNHANDLED_REJECTION') for n in names)):
            return None
        detail = rows[-1]['detail']
        snapshot = detail['snapshot'] if unsafe else detail
        if not (snapshot['state'] == ('ARRÊTÉ' if unsafe else 'TERMINÉ')
                and type(snapshot['pending']) is int and snapshot['pending'] == 0
                and snapshot['runtimeRunning'] is False
                and snapshot['nextDisabled'] is True and snapshot['continueDisabled'] is True):
            return None
        lines = native[:native.rfind(b'\n')+1].decode('utf-8', errors='replace').splitlines()
        protocol = [l for l in lines if l.startswith((PREFIX+'TRACE ', PREFIX+'RESPONSE '))]
        fatals = [l for l in lines if l.startswith(PREFIX+'FATAL')]
        if unsafe:
            if (names != ['STATE','STATE','STATE','DIAGNOSTIC','STATE',expected]
                    or [rows[i]['detail']['state'] for i in (0,1,2,4)] !=
                    ['INITIALISATION','PRÊT','EXÉCUTION','ARRÊTÉ']
                    or rows[3]['detail'] != detail['diagnostic']
                    or detail['diagnostic']['machineCode'] != 'UNSAFE_OR_TIMEOUT'
                    or detail['diagnostic']['studentState'] != 'ARRÊTÉ'
                    or snapshot['detail'] != 'L’action n’a pas pu être terminée'
                    or rows[4]['detail']['detail'] != snapshot['detail']
                    or fatals != [EXPECTED_RESET_FATAL] or len(protocol) != 4
                    or not re.fullmatch(re.escape(PREFIX)+r'RESPONSE [1-9][0-9]* SCENE_OK [0-9a-f]{64}',protocol[0])
                    or protocol[1] != PREFIX+'TRACE TAKEOFF height=1.000000000 stop=1'
                    or not re.fullmatch(re.escape(PREFIX)+r'RESPONSE [1-9][0-9]* OK',protocol[2])
                    or not re.fullmatch(re.escape(PREFIX)+r'RESPONSE [1-9][0-9]* ERR UNSAFE_OR_TIMEOUT',protocol[3])):
                return None
            ids = [int(protocol[i].split()[2]) for i in (0,2,3)]
            if ids != sorted(set(ids)):
                return None
        else:
            if (len(rows)<2 or names[-2] != 'STEP_CONTINUE_DONE'
                    or rows[-2]['detail']['snapshot'] != snapshot or fatals):
                return None
            tx = [r['detail'].split() for r in rows if r['event']=='WWI_TX']
            responses = [l.split() for l in protocol if l.startswith(PREFIX+'RESPONSE ')]
            if (len(tx)!=11 or len(responses)!=11
                    or any(len(t)<4 or t[:2]!=[PREFIX.strip(),'REQUEST'] for t in tx)
                    or any(len(rx)<4 for rx in responses)
                    or [t[2] for t in tx]!=[rx[2] for rx in responses]
                    or len(set(t[2] for t in tx))!=11
                    or [t[3] for t in tx]!=['SCENE','RESET','SCENE','TAKEOFF','RANGE','MOVE','RANGE','MOVE','RANGE','MOVE','LAND']):
                return None
            for t,rx in zip(tx,responses):
                if t[3]=='SCENE':
                    if rx[3:]!=['SCENE_OK',t[-1]]: return None
                elif t[3]=='RANGE':
                    if len(rx)!=5 or rx[3]!='VALUE': return None
                elif rx[3:]!=['OK']: return None
            traces = [l for l in protocol if l.startswith(PREFIX+'TRACE ')]
            if (len(traces)!=10 or not traces[0].startswith(PREFIX+'TRACE RESET ')
                    or traces[1]!=PREFIX+'TRACE TAKEOFF height=0.500000000 stop=1'
                    or traces[-1]!=PREFIX+'TRACE LAND stop=1'
                    or not re.fullmatch(re.escape(PREFIX)+r'TRACE LAND_TOUCHDOWN time=[0-9]+\.[0-9]{9}',traces[-2])
                    or [l for l in traces if l.startswith(PREFIX+'TRACE MOVE ')]!=
                       [PREFIX+f'TRACE MOVE {d} distance=0.300000000 stop=1' for d in ('left','forward','left')]):
                return None
            sensors = [r['detail'] for r in rows if r['event']=='DEBUG_SENSOR']
            values = [float(rx[4]) for rx in responses if rx[3]=='VALUE']
            if (len(sensors)!=3 or len(values)!=3 or not all(
                    sensor['sensorDirection']=='front' and type(sensor['sensorValue']) in (int,float)
                    and abs(sensor['sensorValue']-v)<1e-9 for sensor,v in zip(sensors,values))):
                return None
        return {'seq': rows[-1]['seq'], 'wall_ms': rows[-1]['wall_ms'],
                'last_response': [l for l in protocol if l.startswith(PREFIX+'RESPONSE ')][-1]}
    except (ValueError, UnicodeError, RecursionError, TypeError, KeyError, IndexError, AttributeError):
        return None


def observe(profile, events, native):
    check = {'wwi': terminal, 'reset-replay': reset_replay_terminal,
             'outcome-freshness': outcome_terminal,
             'observability-step': observability_terminal,
             'observability-unsafe': lambda e,n: observability_terminal(e,n,unsafe=True)}[profile]
    result = check(events, native)
    if result is None:
        return None
    # Bind the actual byte snapshot that satisfied the selected semantic trigger.
    return {**result, 'journal_sha256': hashlib.sha256(events).hexdigest()}


def profile_settings(profile):
    art, world, rendering = {
        'wwi': ('runtime-v2-webots', 'crazyflie_runtime_v2.wbt', ['--no-rendering']),
        'reset-replay': ('runtime-v2-reset', 'crazyflie_runtime_v2.wbt', []),
        'outcome-freshness': ('runtime-v2-outcome-provider', 'runtime_v2_outcome_probe.wbt', []),
        'observability-step': ('runtime-v2-observability/step', 'crazyflie_runtime_v2.wbt', []),
        'observability-unsafe': ('runtime-v2-observability/unsafe', 'crazyflie_runtime_v2.wbt', []),
    }[profile]
    return (ROOT / 'ci-artifacts' / art,
            ['webots', '--stdout', '--stderr', '--batch', '--mode=realtime',
             *rendering, str(ROOT / 'worlds' / world)])


def read_events(path):
    return path.read_bytes() if path.exists() else b""

def timeout(signum, frame):
    raise TimeoutError("original outer native containment expired")

def require_clean_native(path, profile='wwi'):
    require_no_terminal_crash(path)
    native = path.read_bytes()
    # The final protocol record cannot be truncated behind a complete trigger.
    tail = native.rsplit(b"\n", 1)[-1]
    prefixes = (PREFIX.encode("ascii"),)
    if profile == 'outcome-freshness':
        prefixes += (OUTCOME_PREFIX.encode("ascii"),)
    if tail and (profile == 'reset-replay' or
                 any(tail.startswith(p) or p.startswith(tail) for p in prefixes)):
        raise RuntimeError("incomplete protocol record in closed native output")
    decoded = native.decode("utf-8", errors="replace")
    if any(s in decoded for s in ("XIO:  fatal IO error", "X11 connection broke",
                                  "controller crashed", "Starts the <generic> controller instead.",
                                  "controller exited with status:", "ERROR:")) or (
            profile != 'wwi' and "X connection to " in decoded):
        raise RuntimeError("contradictory retirement output (not a SIGSEGV attribution)")
    if any(PREFIX + "FATAL" in line and not (
            profile in ('reset-replay', 'observability-unsafe') and line == EXPECTED_RESET_FATAL)
           for line in decoded.splitlines()):
        raise RuntimeError("unexpected native runtime FATAL")
    return native


def main(profile='wwi'):
    art, command = profile_settings(profile)
    events, log, seal_path = (art / name for name in (
        'browser-events.jsonl', 'native-retirement.log', 'retirement.json'))
    art.mkdir(parents=True, exist_ok=True)
    if any(p.exists() for p in (events, log, seal_path)):
        raise RuntimeError("stale native evidence")
    if not os.environ.get("DISPLAY"):
        raise RuntimeError("outer Xvfb required")
    signal.signal(signal.SIGTERM, timeout)
    capture = NativeLogCapture(log)
    proc = None
    trigger = None
    evidence = {"strict_retirement": False, "stdout_eof": False}
    started = time.monotonic()
    try:
        try:
            with capture:
                proc = subprocess.Popen(
                    command,
                    stdout=capture, stderr=subprocess.STDOUT,
                    cwd=ROOT, start_new_session=True)
                try:
                    while True:
                        if proc.poll() is not None:
                            raise RuntimeError("launcher exited before terminal observation")
                        # Do not stop on browser errors: preserve the original
                        # observation horizon for a possibly late native ACK.
                        trigger = observe(profile, read_events(events), log.read_bytes())
                        if trigger is not None:
                            evidence["trigger"] = trigger
                            evidence["trigger_elapsed_s"] = time.monotonic() - started
                            break
                        time.sleep(.1)
                finally:
                    evidence["before_term"] = proc.poll()
                    normal = trigger is not None and proc.poll() is None
                    try:
                        stop_groups([proc], via_launcher=normal)
                        require_no_fatal_exit_statuses([proc])
                        evidence["strict_retirement"] = normal and proc.returncode == 0
                    finally:
                        evidence["launcher_exit"] = proc.returncode
                        evidence["group"] = owned_process_group_state(proc.pid)
        finally:
            capture.finish()
            evidence["stdout_eof"] = True
        native = require_clean_native(log, profile)
        if not (evidence["strict_retirement"] and evidence["stdout_eof"]
                and evidence["group"]["status"] == "empty"
                and observe(profile, read_events(events), native) == trigger):
            raise RuntimeError("closed native or terminal event evidence unproven")
        evidence["post_retirement_terminal"] = trigger
        evidence["native_sha256"] = hashlib.sha256(native).hexdigest()
    finally:
        evidence["total_elapsed_s"] = time.monotonic() - started
        seal_path.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
        sys.stdout.buffer.write(log.read_bytes())
        sys.stdout.buffer.flush()
    print("STRICT_WWI_RETIREMENT " + json.dumps(evidence, sort_keys=True), flush=True)

def verify_retirement(root, profile='wwi'):
    """Bind the final archive after the container/event server has stopped."""
    seal = json.loads((root / "retirement.json").read_text())
    native = require_clean_native(root / "native-retirement.log", profile)
    final = observe(profile, (root / "browser-events.jsonl").read_bytes(), native)
    if not ((root / "exit-code.txt").read_text().strip() == "0"
            and seal["strict_retirement"] is True and seal["stdout_eof"] is True
            and type(seal["launcher_exit"]) is int and seal["launcher_exit"] == 0
            and seal["before_term"] is None
            and seal["group"] == {"status": "empty", "members": [], "evidence": "kernel-pgid-esrch"}
            and seal.get("native_sha256") == hashlib.sha256(native).hexdigest()
            and final is not None
            and final == seal["trigger"] == seal["post_retirement_terminal"]):
        raise RuntimeError("final WWI retirement evidence unproven")
    print("PASS strict scoped WWI retirement", seal)


if __name__ == "__main__":
    args = sys.argv[1:]
    profile = 'wwi'
    if args and args[0] in ('--reset-replay', '--outcome-freshness', '--observability-step', '--observability-unsafe'):
        profile = args.pop(0)[2:]
    if not args:
        main(profile)
    elif args == ['--verify']:
        verify_retirement(profile_settings(profile)[0], profile)
    else:
        raise SystemExit("invalid WWI native invocation")
