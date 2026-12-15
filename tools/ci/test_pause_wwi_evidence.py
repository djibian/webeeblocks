#!/usr/bin/env python3
"""Adversarial verification of the real native PAUSE/WWI sidecar gate.

Synthetic data exercises the *collector*, never substitutes for Webots R2025a
in the separate mandatory native runtime job.
"""
import copy
import json
import os
import re
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from run_webots_pause_wwi_probe import (
    active_process_group_members, enable_native_subreaper, stop_native_process_group,
)

from pause_wwi_evidence import verify_native_pause_evidence
from run_grand_prix_route_pause_product_native import (
    native_reset_log_pending, verify_native_stop_postconditions,
    verify_native_land_ack_before_reset, require_native_pause_attempt,
)


SCHEMA = "webeeblocks-webots-pause-controller-sidecar-v1"
STAGES = [
    "CONTROLLER_ENTRY", "SUPERVISOR_CONSTRUCTED", "BEFORE_STEP_32",
    "AFTER_STEP_32", "SIMULATED_TIME_AFTER_STEP_32", "NATIVE_PASS",
    "PYTHON_ATEXIT",
]
BROWSER = (
    "BROWSER_LAUNCHED args=http://localhost:1234/robot_windows/"
    "ci_webots_pause_wwi/ci_webots_pause_wwi.html\\?name=Webots"
)
STDOUT = "\n".join("GP_PAUSE_WWI_" + line for line in [
    "CONTROLLER_START", "READY_SENT", "BEGIN_RECEIVED",
    "PAUSE_REQUESTED", "PAUSE_ATTESTED", "RESUME_RECEIVED",
    "STALE_RESUME_REJECTED count=1",
    "CLOCK_PRE_RESUME frozen_ms=128 now_ms=128 wall_seconds=1.576",
    "MODE_REALTIME_REQUESTED", "MODE_REALTIME_CALL_RETURNED",
    "STEP_ZERO_AFTER_RESUME_REQUESTED", "STEP_ZERO_AFTER_RESUME_RETURNED",
    "MODE_REALTIME_ATTESTED", "STEP_32_AFTER_RESUME_REQUESTED",
]) + "\nINFO: ci_webots_pause_wwi: Terminating.\n"
PROOF = {
    "schema": "webeeblocks-webots-pause-wwi-v1",
    "simulated_frozen_ms": 128, "frozen_delta_ms": 0,
    "pause_wall_seconds": 1.576, "resumed_simulated_ms": 32,
    "resume_via_robot_window_wwi": True, "wrong_token_rejected": 1,
    "steps_while_paused": 0, "simulation": "isolated-r2025a-only",
}


def trace():
    records = [
        {"schema": SCHEMA, "stage": stage,
         "wall_monotonic_seconds": 10.0 + index * 0.17}
        for index, stage in enumerate(STAGES)
    ]
    records[2].update(frozen_simulated_ms=128, mode=1)
    records[3].update(return_code=0)
    records[4].update(delta_ms=32, mode=1)
    records[5].update(delta_ms=32, proof=copy.deepcopy(PROOF))
    return records


def write_sidecar(path, records):
    path.write_text(
        "".join(json.dumps(record, sort_keys=True) + "\n"
                for record in records), encoding="utf-8")


def check_case(label, path, records=None, console=STDOUT,
               browser=BROWSER, code=0, accepted=False, raw=None):
    if raw is not None:
        path.write_bytes(raw)
    else:
        write_sidecar(path, trace() if records is None else records)
    try:
        proof = verify_native_pause_evidence(path, console, browser, code)
    except (ValueError, OSError, UnicodeError, TypeError, KeyError) as error:
        if accepted:
            raise AssertionError("valid evidence rejected: " + label) from error
    else:
        if not accepted:
            raise AssertionError("forged/invalid evidence accepted: " + label)
        if proof != PROOF:
            raise AssertionError("not the exact native proof: " + label)


def check_orphaned_launcher_cleanup(detached=False):
    """Reproduce Chrome profile writes AFTER the session leader has exited.

    The writer ignores TERM, so cleanup must reach KILL and must not leave
    active profile writers behind before TemporaryDirectory removes Default.
    """
    orphan_writer = (
        "import os,pathlib,signal,sys,time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "path=pathlib.Path(sys.argv[1])\n"
        "path.parent.mkdir(parents=True, exist_ok=True)\n"
        "path.write_text(str(os.getpid()))\n"
        "while True:\n"
        "    path.with_name('churn').write_text('writing')\n"
        "    path.with_name('churn').unlink()\n"
        "    time.sleep(0.01)\n"
    )
    launcher = (
        "import pathlib,subprocess,sys,time\n"
        f"subprocess.Popen([sys.executable, '-c', {orphan_writer!r}, sys.argv[1]], "
        f"stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session={detached!r})\n"
        "deadline=time.monotonic()+3\n"
        "while not pathlib.Path(sys.argv[1]).exists() and time.monotonic()<deadline:\n"
        "    time.sleep(0.01)\n"
        "sys.exit(0 if pathlib.Path(sys.argv[1]).is_file() else 1)\n"
    )
    enable_native_subreaper()
    with tempfile.TemporaryDirectory(prefix='wb-pause-orphan-') as private:
        marker = Path(private) / 'config' / 'google-chrome' / 'Default' / 'writer'
        proc = subprocess.Popen(
            [sys.executable, '-c', launcher, str(marker)], start_new_session=True)
        try:
            if proc.wait(timeout=5) != 0:
                raise AssertionError('orphan-writer fixture did not start')
            writer_pid = int(marker.read_text())
            if bool(active_process_group_members(proc.pid)) != (not detached):
                raise AssertionError('fixture did not establish the requested process group')
            if os.waitid(os.P_PID, writer_pid,
                         os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None:
                raise AssertionError('fixture missing live adopted profile writer')
            stop_native_process_group(proc)
            if active_process_group_members(proc.pid):
                raise AssertionError('Chrome-like child survived group teardown')
            try:
                os.waitid(os.P_ALL, 0, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            except ChildProcessError:
                pass
            else:
                raise AssertionError('adopted profile writer survived teardown')
        finally:
            stop_native_process_group(proc)
    if Path(private).exists():
        raise AssertionError('private profile was not removed')


def check_reset_log_publication():
    # Model the two independent streams: the browser has an exact RESET ACK
    # before stdout becomes visible. Neither prefix may satisfy the oracle.
    reply = 'WEBEEBLOCKS_RUNTIME_V2 RESPONSE 8 OK'
    trace_line = 'WEBEEBLOCKS_RUNTIME_V2 TRACE RESET x=0.0 y=0.0 z=0.015'
    items = [
        {'stage': 'RESET_NATIVE_REQUEST_SENT',
         'value': {'id': 8, 'pendingBeforeSend': True}},
        {'stage': 'RESET_NATIVE_RESPONSE_RECEIVED',
         'value': {'id': 8, 'pendingAtArrival': True, 'raw': reply}},
        {'stage': 'RESET_CONFIRMED', 'value': {'state': 'PRÊT'}},
        {'stage': 'PASS', 'value': None},
    ]
    trace_line += '\n'
    reply += '\n'
    assert native_reset_log_pending('', items)
    assert native_reset_log_pending(trace_line, items)
    assert not native_reset_log_pending(trace_line + reply, items)
    assert verify_native_stop_postconditions(trace_line + reply, items) is None
    for invalid in ('', trace_line, reply, reply + trace_line,
                    trace_line * 2 + reply, trace_line + reply * 2):
        try:
            verify_native_stop_postconditions(invalid, items)
        except RuntimeError:
            pass
        else:
            raise AssertionError('incomplete or invalid native RESET log accepted')
    for invalid in (reply, reply + trace_line, trace_line * 2):
        assert not native_reset_log_pending(invalid, items)
    forged = copy.deepcopy(items)
    forged[1]['value']['id'] = 9
    try:
        native_reset_log_pending('', forged)
    except RuntimeError:
        pass
    else:
        raise AssertionError('unbound native RESET ACK accepted for log collection')


def check_land_ack_scheduling():
    ack = 'WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2147483646 OK'
    native = ('GP_U_LAND_GROUND_READY t=32.416 window=0.568\n'
              'WEBEEBLOCKS_RUNTIME_V2 TRACE LAND stop=1\n' + ack + '\n'
              'WEBEEBLOCKS_RUNTIME_V2 TRACE RESET x=0 y=0 z=0\n')
    items = [
        {'stage': 'STOP_WHILE_TRULY_PAUSED', 'wall_ms': 100},
        {'stage': 'NATIVE_LAND_ACK_BEFORE_RESET', 'wall_ms': 200,
         'value': {'raw': ack, 'afterStop': True, 'pendingAtArrival': False,
                   'beforeReset': True}},
        {'stage': 'RESET_BEFORE_CLICK', 'wall_ms': 300},
        {'stage': 'RESET_NATIVE_REQUEST_SENT', 'wall_ms': 301},
    ]
    verify_native_land_ack_before_reset(native, items)
    cases = [(native, items[:1]+items[2:]),
             (native, items+[items[1]]),
             (native.replace(ack+'\n', ''), items),
             (native.replace('GP_U_LAND_GROUND_READY', 'UNKNOWN'), items),
             (native.replace('TRACE LAND stop=1', 'TRACE LAND stop=0'), items),
             (native+ack+'\n', items),
             (native.replace(ack+'\n','')+ack+'\n', items)]
    for key, bad in (('raw', ack.replace('OK','ERR TIME_LIMIT')),
                     ('afterStop', False), ('pendingAtArrival', True),
                     ('beforeReset', False)):
        changed = copy.deepcopy(items)
        changed[1]['value'][key] = bad
        cases.append((native, changed))
    for bad_time in (99, 302, True, None):
        changed = copy.deepcopy(items)
        changed[1]['wall_ms'] = bad_time
        cases.append((native, changed))
    for log, events in cases:
        try:
            verify_native_land_ack_before_reset(log, events)
        except RuntimeError:
            pass
        else:
            raise AssertionError('unbound or premature independent LAND accepted')


def check_pause_attempt_binding():
    # Exercise the common admission predicate used by both real PAUSE arms,
    # including the ordinary arm when no negative mission oracle fires.
    native = 'GP_U_ADMISSION attempt=1 start_ms=4320\n'
    ack = re.compile(r'^GP_ROUTE_PAUSE_V1 (PAUSED|RESUMED) nonce=([0-9a-f]{32})'
                     r' attempt=([1-9][0-9]*) seq=([1-9][0-9]*)$')
    nonce = 'a' * 32

    def matches(count, attempt):
        return [ack.fullmatch(f'GP_ROUTE_PAUSE_V1 {stage} nonce={nonce} '
                              f'attempt={attempt} seq={seq}')
                for stage, seq in [('PAUSED', 1), ('RESUMED', 1), ('PAUSED', 2),
                                   ('RESUMED', 2), ('PAUSED', 3)][:count]]

    for count in (5, 3):  # ordinary and real Chrome-loss respectively
        valid = matches(count, 1)
        assert require_native_pause_attempt(native, valid) == 4320
        for log, observed in (
                (native, matches(count, 2)),
                (native.replace('attempt=1', 'attempt=2'), valid),
                (native.replace('attempt=1', 'attempt=2'), matches(count, 2)),
                ('', valid),
                (native * 2, valid),
                (native + 'GP_U_ADMISSION attempt=2 start_ms=4330\n', valid),
                (native.replace('start_ms=4320', 'start_ms=invalid'), valid),
                (native, valid[:-1] + [None]),
                (native, [])):
            try:
                require_native_pause_attempt(log, observed)
            except RuntimeError:
                pass
            else:
                raise AssertionError('unbound PAUSE attempt accepted')


def main():
    check_pause_attempt_binding()
    check_reset_log_publication()
    check_land_ack_scheduling()
    with tempfile.TemporaryDirectory(prefix="wb-pause-verifier-") as tmp:
        path = Path(tmp) / "controller-sidecar.jsonl"
        check_case("valid native fsync proof, stdout PASS absent", path,
                   accepted=True)
        check_case("valid stdout PASS consistent with sidecar", path,
                   console=STDOUT + "GP_PAUSE_WWI_PASS " +
                   json.dumps(PROOF, sort_keys=True) + "\n",
                   accepted=True)
        bad = trace()
        bad[3]["return_code"] = -1
        check_case("negative step(32)", path, records=bad)
        bad = trace()
        bad[4]["delta_ms"] = 0
        check_case("clock did not resume", path, records=bad)
        bad = trace()
        bad[4]["mode"] = 0
        check_case("still PAUSED after resume", path, records=bad)
        bad = trace()
        bad[5]["proof"]["resumed_simulated_ms"] = 64
        check_case("different time in canonical proof", path, records=bad)
        bad = trace()
        bad[5].pop("proof")
        check_case("bare NATIVE_PASS marker", path, records=bad)
        bad = trace()
        bad[5]["proof"]["pause_wall_seconds"] = 0.01
        check_case("not frozen for 1 wall second", path, records=bad)
        bad = trace()
        bad[5]["proof"]["wrong_token_rejected"] = 0
        check_case("wrong-token rejection absent", path, records=bad)
        bad = trace()
        bad[4], bad[3] = bad[3], bad[4]
        check_case("reordered steps", path, records=bad)
        bad = trace()
        bad.append(copy.deepcopy(bad[5]))
        check_case("replayed duplicate PASS", path, records=bad)
        bad = trace()
        bad[5]["stage"] = "ABORT"
        check_case("controller aborted", path, records=bad)
        bad = trace()
        bad[5]["wall_monotonic_seconds"] = 10.1
        check_case("nonmonotonic stage timestamps", path, records=bad)
        check_case("missing prior native pause", path,
                   console=STDOUT.replace("GP_PAUSE_WWI_PAUSE_ATTESTED\n", ""))
        check_case("stale resume was never rejected", path,
                   console=STDOUT.replace("STALE_RESUME_REJECTED count=1",
                                          "STALE_RESUME_REJECTED count=0"))
        check_case("incorrect frozen clock", path,
                   console=STDOUT.replace("now_ms=128", "now_ms=160"))
        check_case("duplicated console PAUSE", path,
                   console=STDOUT + "GP_PAUSE_WWI_PAUSE_ATTESTED\n")
        check_case("contradictory stdout", path,
                   console=STDOUT + "GP_PAUSE_WWI_STEP_32_AFTER_RESUME_RETURNED garbage\n")
        check_case("different stdout PASS", path,
                   console=STDOUT + "GP_PAUSE_WWI_PASS {}\n")
        check_case("native reported error", path,
                   console=STDOUT + "GP_PAUSE_WWI_FAIL unsafe\n")
        check_case("no actual browser", path, browser="CHROME_PATH_UNKNOWN")
        check_case("unreliable Webots exit", path, code=-15)
        check_case("empty sidecar", path, raw=b"")
        check_case("truncated sidecar", path,
                   raw=b'{"stage":"CONTROLLER_ENTRY"}')
        check_case("malformed JSON duplicate keys", path,
                   raw=b'{"stage":"A","stage":"B"}\n' * 7)
    check_orphaned_launcher_cleanup()
    check_orphaned_launcher_cleanup(detached=True)
    print("PASS native PAUSE evidence collector: strict stage/clock/WWI/step(32), independent fsync source, adversarial negative cases")


if __name__ == "__main__":
    main()
