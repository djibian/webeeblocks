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


def reactive_project_ast(distance):
    return {'version': 1, 'semantics': 'webeeblocks-ast-v1', 'program': [
        {'kind': 'takeoff', 'height_m': 0.5},
        {'kind': 'repeat', 'count': 3, 'body': [{'kind': 'if', 'condition': {
            'kind': 'compare', 'op': 'LT', 'left': {'kind': 'range', 'direction': 'front', 'unit': 'm'},
            'right': {'kind': 'number', 'value': 0.5}},
            'then': [{'kind': 'move', 'direction': 'left', 'distance_m': distance}],
            'else': [{'kind': 'move', 'direction': 'forward', 'distance_m': 0.3}]}]},
        {'kind': 'land'}]}


def project_files_terminal(events, native):
    if not events or not events.endswith(b'\n'):
        return None
    try:
        rows = [json.loads(line) for line in events.splitlines()]
    except (ValueError, UnicodeError, RecursionError):
        return None
    names = ('FILE_API_BOUNDARY', 'INITIAL_AST', 'CANCELLATION_STATE_OK', 'SAVE_AS_OK',
             'SAVE_WRITE_ABORT_OK', 'EDIT_NO_WRITE_OK', 'OPEN_ROUNDTRIP_OK', 'PICKER_OPTIONS_OK',
             'SAVE_UPDATE_OK', 'FAIL_CLOSED_OK', 'RUN_DEBUG_NO_WRITE_OK', 'PROJECT_FILES_TEST_COMPLETE')
    if len(rows) != len(names) or any(
            type(row) is not dict or type(row.get('seq')) is not int or row['seq'] != i
            or row.get('event') != names[i] or type(row.get('wall_ms')) is not int
            or type(row.get('detail')) is not dict for i, row in enumerate(rows)):
        return None
    detail = [row['detail'] for row in rows]
    boundary = detail[0]
    if (set(boundary) != {'open', 'save', 'secureContext'}
            or any(type(value) is not bool for value in boundary.values())):
        return None
    # The fixture specifies the original reactive program and changes only the
    # first move distance on the successful update. Compare actual AST values,
    # not Blockly-generated identifiers or serialized project byte counts.
    # JSON comparison preserves the distinction between booleans and numbers.
    def same(a, b):
        return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    initial, updated = reactive_project_ast(0.3), reactive_project_ast(0.7)
    if not all(same(detail[i], initial) for i in (1, 6)) or not all(
            same(detail[i].get('ast'), updated) for i in (8, 9)):
        return None
    if any(type(detail[i].get('writes')) is not int or detail[i]['writes'] != count
           for i, count in ((2, 1), (3, 1), (4, 1), (5, 1), (8, 2), (9, 2), (10, 2))):
        return None
    size = detail[3].get('bytes')
    if (type(size) is not int or size <= 0 or type(detail[4].get('bytes')) is not int
            or detail[4]['bytes'] != size or type(detail[4].get('aborts')) is not int
            or detail[4]['aborts'] != 1):
        return None
    picker = detail[7]
    if (picker.get('save') != ['.wbb'] or picker.get('open') != ['.wbb', '.json']
            or not isinstance(picker.get('suggestedName'), str)
            or not picker['suggestedName'].endswith('.wbb')
            or type(detail[10].get('pauses')) is not int or detail[10]['pauses'] < 2):
        return None
    simple = {'version': 1, 'semantics': 'webeeblocks-ast-v1', 'program': [
        {'kind': 'takeoff', 'height_m': 0.5}, {'kind': 'land'}]}
    if not same(detail[11].get('ast'), simple) or not same(detail[11].get('fileApi'), boundary):
        return None
    # The modeled file API is distinct from the final real debug flight. Bind
    # native TAKEOFF and LAND completion in the same controller stdout stream.
    lines = native[:native.rfind(b'\n')+1].decode('utf-8', errors='replace').splitlines()
    protocol = [s for s in lines if s.startswith((PREFIX + 'TRACE ', PREFIX + 'RESPONSE '))]
    responses = [s for s in protocol if s.startswith(PREFIX + 'RESPONSE ')]
    if (len(responses) != 3 or not re.fullmatch(re.escape(PREFIX) + r'RESPONSE [1-9][0-9]* SCENE_OK [0-9a-f]{64}', responses[0])
            or any(not re.fullmatch(re.escape(PREFIX) + r'RESPONSE [1-9][0-9]* OK', s) for s in responses[1:])):
        return None
    ids = [int(s.split()[2]) for s in responses]
    if ids != sorted(set(ids)):
        return None
    takeoff = PREFIX + 'TRACE TAKEOFF height=0.500000000 stop=1'
    land = PREFIX + 'TRACE LAND stop=1'
    if (len(protocol) != 6 or protocol[0] != responses[0]
            or protocol[1] != takeoff or protocol[2] != responses[1]
            or not re.fullmatch(re.escape(PREFIX) + r'TRACE LAND_TOUCHDOWN time=[0-9]+\.[0-9]{9}', protocol[3])
            or protocol[4] != land or protocol[5] != responses[2]):
        return None
    return {'seq': rows[-1]['seq'], 'wall_ms': rows[-1]['wall_ms'], 'last_response': responses[-1]}


def observability_step(rows, protocol, fatals):
    # The fixture has seven explicit holds. Bind each to its actual pause,
    # resume and command count, not just its duplicated milestone report.
    if fatals:
        return False

    def indexed(name):
        return [(i, r['detail']) for i, r in enumerate(rows) if r['event'] == name]

    def unique(name):
        (entry,) = indexed(name)
        return entry

    pauses, resumes = indexed('DEBUG_PAUSED'), indexed('DEBUG_RESUMED')
    holds = [unique(name) for name in (
        'STEP_TAKEOFF_HELD', 'STEP_REPEAT_HELD', 'STEP_RANGE_HELD',
        'STEP_NUMBER_HELD_AFTER_SENSOR', 'STEP_COMPARE_HELD', 'STEP_IF_HELD',
        'SEMANTIC_DECISION_CHAIN_OK')]
    expected = [('takeoff', 'webeeblocks_v2_takeoff'), ('repeat', 'controls_repeat_ext'),
                ('range', 'webeeblocks_v2_range'), ('number', 'math_number'),
                ('compare', 'logic_compare'), ('if', 'controls_if'),
                ('move', 'webeeblocks_v2_move')]
    tx = indexed('WWI_TX')
    sensors = indexed('DEBUG_SENSOR')
    if len(pauses) != 7 or len(resumes) != 7 or len(tx) != 11 or len(sensors) != 3:
        return False
    for j, ((p, pause), (h, held), (r, resume), (kind, block_type)) in enumerate(
            zip(pauses, holds, resumes, expected)):
        if not (p < h < r < (pauses[j+1][0] if j < 6 else len(rows)-1)
                and pause['kind'] == kind and pause['blockType'] == block_type
                and isinstance(pause['blockId'], str) and pause['blockId']
                and type(pause['txCount']) is int
                and pause['txCount'] == sum(t < p for t, _ in tx)
                and {k: v for k, v in pause.items() if k != 'txCount'} == resume):
            return False
        copy = held['pause'] if j == 3 else held['pauses'][-1] if j == 6 else held
        if copy != pause:
            return False
    if (pauses[1][1]['iteration'] != 0 or 'decision' in pauses[5][1]
            or pauses[6][1]['direction'] != 'left'
            or holds[6][1]['pauses'] != [v for _, v in pauses[2:]]
            or holds[3][1]['sensor'] != sensors[0][1]
            or holds[6][1]['sensor'] != sensors[0][1]):
        return False
    failed, failure = unique('TECHNICAL_FAILURE_OK')
    reset, ready = unique('TECHNICAL_FAILURE_RESET_OK')
    continuation, final = unique('STEP_CONTINUE_DONE')
    if not (failure['state'] == 'ERREUR' and ready['state'] == 'PRÊT'
            and tx[0][0] < failed < tx[1][0] < reset < tx[2][0] < pauses[0][0]
            and resumes[0][0] < tx[3][0] < pauses[1][0]
            and resumes[2][0] < tx[4][0] < sensors[0][0] < pauses[3][0]
            and resumes[6][0] < tx[5][0]
            and tx[7][0] < tx[8][0] < sensors[2][0] < tx[9][0]
            and tx[9][0] < tx[10][0] < continuation):
        return False
    ast = reactive_project_ast(.3)
    asts = indexed('AST')
    if len(asts) != 2 or any(json.dumps(a, sort_keys=True) != json.dumps(ast, sort_keys=True)
                             for a in [asts[0][1], asts[1][1], final['ast']]):
        return False

    # Compare one ordered native stdout protocol, including the trace before
    # its ACK. No cross-stream order assumption for the unsafe FATAL.
    commands = ['SCENE', 'RESET', 'SCENE', 'TAKEOFF', 'RANGE', 'MOVE',
                'RANGE', 'MOVE', 'RANGE', 'MOVE', 'LAND']
    records = iter(protocol)
    last_id = 0
    directions = ('left', 'forward', 'left')
    for j, ((pos, raw), command) in enumerate(zip(tx, commands)):
        parts = raw.split()
        if (len(parts) < 4 or parts[:2] != [PREFIX.strip(), 'REQUEST']
                or re.fullmatch(r'[1-9][0-9]*', parts[2]) is None
                or int(parts[2]) <= last_id or parts[3] != command):
            return False
        last_id = int(parts[2])
        args = parts[4:]
        ack = PREFIX + f'RESPONSE {last_id} '
        if command == 'SCENE':
            if (len(args) != 2 or args[0] != 'legacy-v1'
                    or re.fullmatch(r'[0-9a-f]{64}', args[1]) is None
                    or next(records) != ack + 'SCENE_OK ' + args[1]):
                return False
            continue
        if command == 'RESET':
            if args or not next(records).startswith(PREFIX + 'TRACE RESET '):
                return False
        elif command == 'TAKEOFF':
            if (len(args) != 1 or float(args[0]) != .5
                    or next(records) != PREFIX + 'TRACE TAKEOFF height=0.500000000 stop=1'):
                return False
        elif command == 'RANGE':
            k = (j-4)//2
            sensor_pos, sensor = sensors[k]
            range_pause = pauses[2][1]
            if (args != ['front'] or not pos < sensor_pos < tx[j+1][0]
                    or any(sensor[key] != range_pause[key] for key in ('path','blockId','blockType','direction'))
                    or sensor['sensorDirection'] != 'front'
                    or type(sensor['sensorValue']) not in (int, float)):
                return False
            trace = re.fullmatch(re.escape(PREFIX) + r'TRACE RANGE front value=([0-9.]+)', next(records))
            response = re.fullmatch(re.escape(ack) + r'VALUE ([0-9.]+)', next(records))
            if (not trace or not response
                    or not abs(float(trace[1])-float(response[1])) < 1e-9
                    or not abs(sensor['sensorValue']-float(response[1])) < 1e-9
                    or ('left' if sensor['sensorValue'] < .5 else 'forward') != directions[k]):
                return False
            continue
        elif command == 'MOVE':
            direction = directions[(j-5)//2]
            if (len(args) != 2 or args[0] != direction or float(args[1]) != .3
                    or next(records) != PREFIX + f'TRACE MOVE {direction} distance=0.300000000 stop=1'):
                return False
        elif command == 'LAND':
            if (args or not re.fullmatch(re.escape(PREFIX) + r'TRACE LAND_TOUCHDOWN time=[0-9]+\.[0-9]{9}', next(records))
                    or next(records) != PREFIX + 'TRACE LAND stop=1'):
                return False
        if next(records) != ack + 'OK':
            return False
    return next(records, None) is None


def observability_terminal(events, native, unsafe=False):
    """Terminal causal evidence for the fixed observability fixtures."""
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
            if not observability_step(rows, protocol, fatals):
                return None
        return {'seq': rows[-1]['seq'], 'wall_ms': rows[-1]['wall_ms'],
                'last_response': [l for l in protocol if l.startswith(PREFIX+'RESPONSE ')][-1]}
    except (ValueError, UnicodeError, RecursionError, TypeError, KeyError, IndexError, AttributeError, StopIteration):
        return None


def clean_checkout_terminal(events, native):
    """Prove guarded real packaging startup, not the unrelated WWI mission."""
    if not events or not events.endswith(b'\n'):
        return None
    try:
        lines = events.splitlines(keepends=True)
        rows = [json.loads(line) for line in lines]
        names = [row['event'] for row in rows]
        ordered = ('HARNESS_START', 'BLOCKLY_VERSION', 'FIXTURE_IMPORTED',
                   'PRE_READY', 'PRE_READY_GUARD_OK')
        if (names[0] != ordered[0] or any(names.count(name) != 1 for name in ordered)
                or any(type(row['seq']) is not int or row['seq'] != i
                       or type(row['wall_ms']) is not int
                       for i, row in enumerate(rows))):
            return None
        ix = [names.index(name) for name in ordered]
        if ix != sorted(ix):
            return None
        guard = ix[-1]
        if rows[ix[1]]['detail'] != '13.2.1' or rows[ix[2]]['detail'] != {'topBlocks': 1}:
            return None
        native_protocol = [line for line in native.decode('utf-8', errors='replace').splitlines()
                           if PREFIX in line]
        if not native_protocol or not re.fullmatch(
                re.escape(PREFIX) + r'CI READY_DELAY_BEGIN time=\d+\.\d{3}', native_protocol[0]):
            return None
        # The controller may finish its delay while retirement is in progress.
        # No request, response, action trace or fatal record is admissible.
        if len(native_protocol) > 3 or native_protocol[1:] not in (
                [], [PREFIX+'CI READY_DELAY_END time=12.000'],
                [PREFIX+'CI READY_DELAY_END time=12.000', PREFIX+'READY']):
            return None
        for i, row in enumerate(rows):
            name, detail = row['event'], row['detail']
            if name in ('BLOCKLY_VERSION', 'FIXTURE_IMPORTED'):
                continue
            if name == 'STATE':
                if detail['state'] not in (('INITIALISATION',) if i < guard
                                           else ('INITIALISATION', 'PRÊT')):
                    return None
                if detail['state'] == 'PRÊT' and PREFIX+'READY' not in native_protocol:
                    return None
                continue
            if name == 'WWI_RX' and i > guard:
                # Autonomous READY and HELLO response are not motion requests.
                if (detail not in (PREFIX+'READY', PREFIX+'READY HELLO')
                        or PREFIX+'READY' not in native_protocol):
                    return None
                continue
            if name not in ('HARNESS_START', 'DIAG', 'PRE_READY', 'PRE_READY_GUARD_OK'):
                return None
            if (detail['runtimeRunning'] is not False
                    or any(type(detail[k]) is not int or detail[k] != 0
                           for k in ('astEvents', 'wwiTxCount'))
                    or any(detail[k] is not None and
                           (type(detail[k]) is not int or detail[k] != expected)
                           for k, expected in (('backendPending', 0), ('backendNextId', 1)))):
                return None
            if name in ('PRE_READY', 'PRE_READY_GUARD_OK'):
                if (not all(detail[k] is True for k in ('hasBlockly', 'hasWorkspace',
                          'hasRobotWindow', 'hasBackend', 'submitDisabled'))
                        or detail['blocklyVersion'] != '13.2.1'
                        or detail['state'] != 'INITIALISATION'
                        or detail['backendReady'] is not False
                        or type(detail['backendPending']) is not int
                        or type(detail['backendNextId']) is not int):
                    return None
            elif i < guard and (detail['backendReady'] is not None and detail['backendReady'] is not False
                                or detail['state'] not in (None, 'INITIALISATION')
                                or detail['submitDisabled'] is False):
                return None
            elif i > guard:
                # A late diagnostic may show either unready or READY, never a
                # mixed state, a pending request, or an active execution.
                if (detail['backendReady'] is True and
                    (detail['state'] != 'PRÊT' or detail['submitDisabled'] is not False
                     or PREFIX+'READY' not in native_protocol)):
                    return None
                if detail['backendReady'] is not True and (
                        detail['backendReady'] is not False or detail['state'] != 'INITIALISATION'
                        or detail['submitDisabled'] is not True):
                    return None
        # Hash the canonical guard prefix; benign trailing events may arrive
        # before the HTTP collector drains. Its complete journal is rechecked.
        return {'seq': rows[guard]['seq'], 'wall_ms': rows[guard]['wall_ms'],
                'journal_sha256': hashlib.sha256(b''.join(lines[:guard + 1])).hexdigest()}
    except (ValueError, UnicodeError, RecursionError, TypeError, KeyError, IndexError, AttributeError):
        return None


def observe(profile, events, native):
    check = {'wwi': terminal, 'clean-checkout': clean_checkout_terminal,
             'reset-replay': reset_replay_terminal,
             'outcome-freshness': outcome_terminal, 'project-files': project_files_terminal,
             'observability-step': observability_terminal,
             'observability-unsafe': lambda e,n: observability_terminal(e,n,unsafe=True)}[profile]
    result = check(events, native)
    if result is None or profile == 'clean-checkout':
        return result
    # Bind the actual byte snapshot that satisfied the selected semantic trigger.
    return {**result, 'journal_sha256': hashlib.sha256(events).hexdigest()}


def profile_settings(profile):
    art, world, rendering = {
        'wwi': ('runtime-v2-webots', 'crazyflie_runtime_v2.wbt', ['--no-rendering']),
        'clean-checkout': ('runtime-v2-clean-checkout', 'crazyflie_runtime_v2.wbt', []),
        'reset-replay': ('runtime-v2-reset', 'crazyflie_runtime_v2.wbt', []),
        'outcome-freshness': ('runtime-v2-outcome-provider', 'runtime_v2_outcome_probe.wbt', []),
        'project-files': ('runtime-v2-project-files', 'crazyflie_runtime_v2.wbt', []),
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


def observability_native_command(profile, command):
    raw = os.environ.get("WEBEEBLOCKS_CI_OBSERVABILITY_PROJECT")
    if raw is None:
        return command
    if profile not in ("observability-step", "observability-unsafe") or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("unexpected offline observability project")
    from localize_webots_world import REMOTE_PREFIX, LOCAL_PREFIX
    project = Path(raw)
    source = Path(command[-1])
    world = project / "worlds" / source.name
    original = source.read_text(encoding="utf-8")
    config = "." + source.stem + ".wbproj"
    if (not project.is_absolute() or project.is_symlink() or world.is_symlink() or
            original.count(REMOTE_PREFIX) != 4 or
            world.read_text(encoding="utf-8") != original.replace(REMOTE_PREFIX, LOCAL_PREFIX) or
            (world.parent / config).read_bytes() != (source.parent / config).read_bytes() or
            any(not (project / name).is_symlink() or (project / name).resolve() != (ROOT / name).resolve()
                for name in ("controllers", "plugins"))):
        raise RuntimeError("unattested offline observability project")
    return [*command[:-1], str(world)]


def main(profile='wwi'):
    art, command = profile_settings(profile)
    command = observability_native_command(profile, command)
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
        journal = read_events(events)
        if not (evidence["strict_retirement"] and evidence["stdout_eof"]
                and evidence["group"]["status"] == "empty"
                and observe(profile, journal, native) == trigger):
            raise RuntimeError("closed native or terminal event evidence unproven")
        if profile == "clean-checkout":
            evidence["retired_journal_bytes"] = len(journal)
            evidence["retired_journal_sha256"] = hashlib.sha256(journal).hexdigest()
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
    # The outer aggregate includes setup/server diagnostics outside the native pipe.
    if profile in ('project-files', 'clean-checkout') and 'ERROR:' in (root / 'webots.log').read_text(errors='replace'):
        raise RuntimeError(("project-file" if profile == "project-files" else profile) + " aggregate contains ERROR")
    if profile.startswith('observability-') and 'ERROR:' in (
            root.parent / (root.name + '-webots.log')).read_text(errors='replace'):
        raise RuntimeError("observability aggregate contains ERROR")
    native = require_clean_native(root / "native-retirement.log", profile)
    journal = (root / "browser-events.jsonl").read_bytes()
    final = observe(profile, journal, native)
    if profile == 'clean-checkout':
        # The drained journal may extend, never rewrite, the sealed native-EOF
        # snapshot. The full semantic check above vetoes any late action/error.
        n = seal["retired_journal_bytes"]
        if (type(n) is not int or not 0 < n <= len(journal)
                or journal[n-1:n] != b"\n"
                or seal["retired_journal_sha256"] != hashlib.sha256(journal[:n]).hexdigest()
                or observe(profile, journal[:n], native) != final):
            raise RuntimeError("clean-checkout retired journal prefix unproven")
    if not ((root / "exit-code.txt").read_text().strip() == "0"
            and seal["strict_retirement"] is True and seal["stdout_eof"] is True
            and type(seal["launcher_exit"]) is int and seal["launcher_exit"] == 0
            and seal["before_term"] is None
            and seal["group"] == {"status": "empty", "members": [], "evidence": "kernel-pgid-esrch"}
            and seal.get("native_sha256") == hashlib.sha256(native).hexdigest()
            and final is not None
            and final == seal["trigger"] == seal["post_retirement_terminal"]):
        raise RuntimeError("final WWI retirement evidence unproven")
    if profile == "clean-checkout":
        print("Drained clean-checkout journal SHA256", hashlib.sha256(journal).hexdigest())
    print("PASS strict scoped WWI retirement", seal)


if __name__ == "__main__":
    args = sys.argv[1:]
    profile = 'wwi'
    if args and args[0] in ('--clean-checkout', '--reset-replay', '--outcome-freshness', '--project-files',
                            '--observability-step', '--observability-unsafe'):
        profile = args.pop(0)[2:]
    if not args:
        main(profile)
    elif args == ['--verify']:
        verify_retirement(profile_settings(profile)[0], profile)
    else:
        raise SystemExit("invalid WWI native invocation")
