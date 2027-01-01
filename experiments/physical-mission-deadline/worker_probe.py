"""Linux kernel-backed R4 contrasts; fake backend, actual Node child and pipes."""
from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event, Thread
from time import sleep
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/physical"), str(ROOT / "tools/ci")]
import shared_interpreter_host as subject
from shared_interpreter_host import BoundSharedInterpreter, SharedInterpreterHostError
from test_physical_shared_interpreter import FakeBackend, binding
from probe import channel, program


def exact_frame():
    """Valid AST whose encoded startup exactly fills the injected pipe capacity."""
    ast = {"version": 1, "semantics": "webeeblocks-ast-v1", "program": [
        {"kind": "takeoff", "height_m": 0.8},
        {"kind": "set_variable", "variable": {"id": "x", "name": "x"},
         "value": {"kind": "number", "value": 1}},
        {"kind": "land"}]}
    def size():
        return len((json.dumps({"op": "run-bound-program", "astBinding": binding(ast)},
            ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n").encode())
    ast["program"][1]["variable"]["name"] += "x" * (4096 - size())
    assert size() == 4096
    return binding(ast)


@contextmanager
def worker(source, *, shrink=False, fail_wait=False):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "worker.js"
        path.write_text(source, encoding="utf-8")
        processes = []
        real_popen = subprocess.Popen
        def launch(*args, **kwargs):
            p = real_popen(*args, **kwargs)
            real_wait = p.wait
            processes.append((p, real_wait))
            if shrink:
                fcntl.fcntl(p.stdin, fcntl.F_SETPIPE_SZ, 4096)
                assert fcntl.fcntl(p.stdin, fcntl.F_GETPIPE_SZ) == 4096
            if fail_wait:
                def bad_wait(*, timeout=None):
                    raise subprocess.TimeoutExpired(p.args, timeout)
                p.wait = bad_wait
            return p
        with patch.object(subject, "_WORKER", path), patch.object(subject.subprocess, "Popen", launch):
            try:
                yield processes
            finally:
                for p, real_wait in processes:
                    if p.poll() is None:
                        p.kill()
                    real_wait(timeout=2)


def fails(call, pattern):
    try:
        call()
    except RuntimeError as exc:
        assert pattern in str(exc), repr(exc)
        return exc
    raise AssertionError("unexpected worker success")


CALL_WITHOUT_READING = r"""
const fs=require('fs');
fs.writeSync(1,JSON.stringify({type:'call',id:1,method:'takeoff',args:[0.8],
 site:{path:['program',0],kind:'takeoff',role:'statement'}})+'\n');
for(;;){}
"""


def test_full_return_pipe():
    exact = exact_frame()
    # Ensure genuine shared validator accepts the padded program normally.
    assert subject.validate_bound_shared_program(exact).ast_binding == exact
    backend = FakeBackend()
    with channel() as (life, _, clock), worker(CALL_WITHOUT_READING, shrink=True) as children:
        life.begin_mission(210)
        attempted, returned = Event(), Event()
        write = subject.os.write
        def observed_write(fd, data):
            is_return = b'"type":"return"' in bytes(data)
            if is_return:
                attempted.set()
            result = write(fd, data)
            if is_return:
                returned.set()
            return result
        def expire():
            if attempted.wait(1.5):
                # Full kernel pipe; establish an actual outstanding return
                # write before triggering the synthetic mission deadline.
                sleep(.08)
                if not returned.is_set():
                    clock.now = 210
        trigger = Thread(target=expire, daemon=True)
        trigger.start()
        with patch.object(subject.os, "write", observed_write):
            error = fails(lambda: BoundSharedInterpreter(exact, backend).run(
                assert_run_open=life.assert_open), "mission deadline reached")
        trigger.join(2)
        assert attempted.is_set() and not returned.is_set()
        assert backend.trace == [("takeoff", 0.8)]
        assert error.physical_worker["hostTerminated"] and not error.physical_worker["pendingPipes"]
        assert children[0][0].poll() is not None
    print("PASS genuinely saturated return pipe, deadline -> terminate/reap, no further dispatch")


def test_failure_needs_no_reply():
    class FailedBackend(FakeBackend):
        def takeoff(self, height):
            raise ValueError("primary backend cause")
    with worker(CALL_WITHOUT_READING, shrink=True) as children:
        error = fails(lambda: BoundSharedInterpreter(exact_frame(), FailedBackend()).run(),
                      "trusted physical backend call failed")
        assert "primary backend cause" in str(error.__cause__)
        assert error.physical_call["id"] == 1
        assert error.physical_worker["hostTerminated"] and not error.physical_worker["pendingPipes"]
        assert children[0][0].poll() is not None
    print("PASS backend failure preserves original cause and terminates without diagnostic pipe write")


def long_program():
    ast = json.loads(exact_frame())
    ast["program"][1]["variable"]["name"] += "x" * 2048
    return binding(ast)


def test_validation_write_timeout():
    with worker("for(;;){}", shrink=True) as children, patch.object(subject, "_PIPE_DELIVERY_TIMEOUT_SECONDS", .25):
        error = fails(lambda: subject.validate_bound_shared_program(long_program()),
                      "input delivery timed out")
        assert error.physical_worker["hostTerminated"] and not error.physical_worker["pendingPipes"]
        assert children[0][0].poll() is not None
    print("PASS validation-only input timeout, actual child reaped")


def test_stdout_overflow():
    source = "const fs=require('fs');for(let i=0;i<10000;i++)fs.writeSync(1,'{}\\n');"
    real_read = subject._WorkerIO.read
    def await_overflow(io):
        assert io.pump._ended.wait(1)
        assert io.pump._queue.qsize() == 1
        assert "overlapping frames" in str(io.pump._error)
        return real_read(io)
    with worker(source) as children, patch.object(subject._WorkerIO, "read", await_overflow):
        backend = FakeBackend()
        error = fails(lambda: BoundSharedInterpreter(program(), backend).run(), "output failed")
        assert not backend.trace
        assert error.physical_worker["exitCodeAfterTermination"] is not None
        assert children[0][0].poll() is not None
    print("PASS stdout overflow stops at one queued frame, no backend dispatch")


def test_exit_wait_and_failed_reap():
    # A worker returns a plausible terminal message but does not exit.
    source = r"""
const fs=require('fs');fs.readSync(0,Buffer.alloc(65536));
fs.writeSync(1,JSON.stringify({type:'done',ok:true,result:{remainingBudget:999,variables:{}}})+'\n');
for(;;){}
"""
    for fail_wait in (False, True):
        entered = Event()
        wait_exit = subject._WorkerIO.wait_exit
        def observe_wait(io):
            entered.set()
            return wait_exit(io)
        with channel() as (life, _, clock), worker(source, fail_wait=fail_wait) as children:
            life.begin_mission(210)
            def expire():
                if entered.wait(1.5):
                    clock.now = 210
            trigger = Thread(target=expire, daemon=True)
            trigger.start()
            with patch.object(subject._WorkerIO, "wait_exit", observe_wait):
                backend = FakeBackend()
                error = fails(lambda: BoundSharedInterpreter(program(), backend).run(
                    assert_run_open=life.assert_open), "mission deadline reached")
            trigger.join(2)
            assert entered.is_set() and not backend.trace
            assert error.physical_worker["killRequested"]
            assert error.physical_worker["hostTerminated"] is (not fail_wait)
            if fail_wait:
                assert error.physical_worker["exitCodeAfterTermination"] is None
                assert "wait: TimeoutExpired" in error.physical_worker["terminationErrors"]
            else:
                assert error.physical_worker["exitCodeAfterTermination"] is not None
                assert not error.physical_worker["pendingPipes"]
    print("PASS terminal wait observes deadline; failed reap is not reported as termination")


def test_launch_failure():
    backend = FakeBackend()
    with patch.object(subject.subprocess, "Popen", side_effect=OSError("injected launch error")):
        error = fails(lambda: BoundSharedInterpreter(program(), backend).run(), "could not start")
        assert isinstance(error.__cause__, OSError) and not backend.trace
    print("PASS launch failure has no backend effect")


def test_prepared_requires_armed_exact_mission():
    with channel() as (life, _, clock):
        guard = life.assert_open
        fails(lambda: subject.PreparedSharedProgram(program(), assert_run_open=lambda: None,
                                                    mission_lifetime=life),
              "exact host mission lifetime")
        prepared = subject.PreparedSharedProgram(program(), assert_run_open=guard, mission_lifetime=life)
        backend = FakeBackend()
        error = fails(lambda: BoundSharedInterpreter(program(), backend,
                            safety_evidence=prepared.safety_evidence).run(
                                assert_run_open=guard, prepared=prepared),
                      "mission deadline is not armed")
        assert not backend.trace and prepared._io.process.poll() is not None
    print("PASS prepared mission computation requires exact armed lifetime")


PREPARED_FIXTURE = r"""
const fs=require('fs'); const b=Buffer.alloc(65536);
fs.readSync(0,b); fs.writeSync(1,'{"type":"validated","ok":true}\n');
fs.readSync(0,b);
"""


def test_mission_exit_bound_unchanged():
    source = PREPARED_FIXTURE + r"""
fs.writeSync(1,JSON.stringify({type:'done',ok:true,result:{remainingBudget:null,variables:{}}})+'\n');
for(;;){}
"""
    with channel() as (life, _, clock), worker(source) as children, \
         patch.object(subject, "_PROCESS_EXIT_TIMEOUT_SECONDS", .25):
        guard = life.assert_open
        prepared = subject.PreparedSharedProgram(program(), assert_run_open=guard, mission_lifetime=life)
        life.begin_mission(210)
        backend = FakeBackend()
        error = fails(lambda: BoundSharedInterpreter(program(), backend,
                            safety_evidence=prepared.safety_evidence).run(
                                assert_run_open=guard, prepared=prepared),
                      "did not terminate")
        life.assert_open()
        assert not backend.trace and error.physical_worker["hostTerminated"]
        assert children[0][0].poll() is not None
    print("PASS terminal result keeps separate process-exit limit during armed mission")


def test_mission_frame_validation():
    fragments = PREPARED_FIXTURE + r"""
const frame=Buffer.from(JSON.stringify({type:'done',ok:true,result:{remainingBudget:null,variables:{'é':42}}})+'\n');
for(const octet of frame) fs.writeSync(1,Buffer.from([octet]));
"""
    with channel() as (life, _, clock), worker(fragments) as children:
        guard = life.assert_open
        prepared = subject.PreparedSharedProgram(program(), assert_run_open=guard, mission_lifetime=life)
        life.begin_mission(210)
        result = BoundSharedInterpreter(program(), FakeBackend(),
                    safety_evidence=prepared.safety_evidence).run(assert_run_open=guard, prepared=prepared)
        assert result.variables == {"é": 42}
        assert children[0][0].poll() == 0
    for source, cause in (
        ("fs.writeSync(1,'{}');", "frame truncated"),
        ("fs.writeSync(1,Buffer.from([255,10]));", "invalid start byte"),
        ("fs.writeSync(1,'x'.repeat(1048576));for(;;){}", "message is too large"),
    ):
        with channel() as (life, _, clock), worker(PREPARED_FIXTURE + source) as children:
            guard = life.assert_open
            prepared = subject.PreparedSharedProgram(program(), assert_run_open=guard, mission_lifetime=life)
            life.begin_mission(210)
            backend = FakeBackend()
            error = fails(lambda: BoundSharedInterpreter(program(), backend,
                        safety_evidence=prepared.safety_evidence).run(
                            assert_run_open=guard, prepared=prepared),
                      "output failed")
            assert cause in str(error.__cause__), repr(error.__cause__)
            assert not backend.trace and children[0][0].poll() is not None
            life.assert_open()
    print("PASS fragmented UTF-8 frame accepted; truncated/invalid/oversize frame rejected during mission")


def test_budget_result_mode_and_drip():
    wrong_result = r"""fs.writeSync(1,JSON.stringify({type:'done',ok:true,result:{remainingBudget:999,variables:{}}})+'\n');"""
    drip = r"""
fs.writeSync(1,'{');
for(let i=0;i<8;i++){Atomics.wait(new Int32Array(new SharedArrayBuffer(4)),0,0,350);fs.writeSync(1,' ');}
fs.writeSync(1,'}\n');
"""
    for code, pattern in ((wrong_result, "result is malformed"), (drip, "delivery timed out")):
        with channel() as (life, _, clock), worker(PREPARED_FIXTURE + code) as children:
            guard = life.assert_open
            prepared = subject.PreparedSharedProgram(program(), assert_run_open=guard, mission_lifetime=life)
            life.begin_mission(210)
            backend = FakeBackend()
            fails(lambda: BoundSharedInterpreter(program(), backend, safety_evidence=prepared.safety_evidence).run(
                assert_run_open=guard, prepared=prepared), pattern)
            assert not backend.trace and children[0][0].poll() is not None
            life.assert_open()
    with worker("const fs=require('fs'); fs.readSync(0,Buffer.alloc(65536));" +
                wrong_result.replace('999','null')) as children:
        backend = FakeBackend()
        fails(lambda: BoundSharedInterpreter(program(), backend).run(), "result is malformed")
        assert not backend.trace and children[0][0].poll() is not None
    print("PASS terminal result mode exact; partial drip cannot refresh delivery bound")


if __name__ == "__main__":
    test_full_return_pipe()
    test_failure_needs_no_reply()
    test_validation_write_timeout()
    test_stdout_overflow()
    test_exit_wait_and_failed_reap()
    test_launch_failure()
    test_prepared_requires_armed_exact_mission()
    test_mission_exit_bound_unchanged()
    test_mission_frame_validation()
    test_budget_result_mode_and_drip()
