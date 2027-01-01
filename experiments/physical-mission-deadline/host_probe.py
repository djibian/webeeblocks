"""Actual host composition, existing fake authority/transport fixture, no radio."""
from contextlib import redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import runpy
import socket
import sys
from threading import Event, Thread, enumerate as live_threads
from types import SimpleNamespace
from time import monotonic, sleep
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/physical"), str(ROOT / "tools/ci")]
import caller_lifetime
from caller_lifetime import CallerLifetime
from test_physical_host_inflight_sequence import (
    base, install_fakes, wait_ast, send_line, read_line, FakePhysicalTransportBase,
)
import test_dynamic_run_activation as dynamic
import dynamic_run_activation
import shared_interpreter_host
import physical_dynamic_preflight
import physical_run_dispatch
from probe import Clock


def exercise(dynamic_run, mode):
    if dynamic_run:
        dynamic.install_dynamic_fakes()
    else:
        install_fakes()
    base.EVENTS.clear()
    base.ACTIVATION_COMPLETED.clear()
    clock = Clock()
    observed = []

    def make_lifetime(reader, *, max_message_bytes):
        value = CallerLifetime(reader, max_message_bytes=max_message_bytes, clock=clock)
        observed.append(value)
        return value

    # Check the proof algorithm itself rather than a replaceable consumer
    # alias, including the parent where consumers independently validate.
    proofs = []
    owner_ready = Event()
    real_activate = physical_run_dispatch.activate_validated_dynamic_run

    def observe_handoff(**kwargs):
        owner = real_activate(**kwargs)
        owner_ready.set()
        return owner

    real_validate_sequence = physical_dynamic_preflight._validate_sequence

    def proof_once(*args, **kwargs):
        if kwargs.get("depth") == 0:
            proofs.append(("transport-send", "epoch-after") in base.EVENTS)
        return real_validate_sequence(*args, **kwargs)

    def expire_during_wait(seconds, guard, epoch, bound, *, assert_run_open):
        assert guard.active
        assert_run_open()
        clock.now = 210
        assert_run_open()   # existing exact-wait boundary observes same lifetime
        raise AssertionError("ordinary wait reopened after deadline")

    ast = json.loads(wait_ast())
    if mode == "landing-veto":
        # Reach the actual composition's terminal dispatch without a wait.
        ast["program"].pop(1)
        # Keep the existing broad transport fakes, but expose a commitment
        # boundary at the same point as the real transport in commit_probe.py.
        # This discriminates a premature controller marker in either adapter.
        def instrument(cls):
            original = cls.send_controlled_landing
            def send(self):
                self._read_current_binding()
                recovering = any(isinstance(e, tuple) and e[0] == "teacher-close"
                                 for e in base.EVENTS)
                if not recovering:
                    clock.now = 210
                    assert observed[0].close_reason == "mission deadline reached"
                effect = SimpleNamespace(
                    mark_emitted=self.execution_domain.assert_ordinary_open,
                    mark_recovery_emitted=lambda: None,
                )
                self._commit_landing(effect)
                assert recovering, "ordinary landing escaped commitment veto"
                return original(self)
            cls.send_controlled_landing = send
        instrument(FakePhysicalTransportBase)
        if dynamic_run:
            instrument(dynamic.FakeDynamicTransport)
    if dynamic_run:
        ast["program"].insert(1, {
            "kind": "set_variable", "variable": {"id": "x", "name": "x"},
            "value": {"kind": "number", "value": 1},
        })
    if mode in ("worker-pipe", "worker-kill-fail"):
        assert dynamic_run
        ast["program"][1:1] = [
            {"kind": "set_variable", "variable": {"id": "x", "name": "x"},
             "value": {"kind": "number", "value": i}} for i in range(60)]


    if mode == "proof-handoff":
        assert dynamic_run
        original_color = dynamic.FakeColorTransport.__init__
        def expire_in_composition(self, **kwargs):
            original_color(self, **kwargs)
            clock.now = 210
        dynamic.FakeColorTransport.__init__ = expire_in_composition

    caller_host, caller_peer = socket.socketpair()
    response_stall = mode.startswith("response-")
    partial_reply = mode == "response-partial"
    if partial_reply:
        caller_host.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1024)
    elif response_stall:
        # Saturate the real kernel buffer in the reverse direction before host
        # startup. The peer remains open and does not drain a single byte.
        caller_host.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        caller_host.setblocking(False)
        filled = 0
        while True:
            try:
                sent = caller_host.send(b"x" * 4096)
            except BlockingIOError:
                break
            assert sent > 0
            filled += sent
            assert filled < 1024 * 1024
        assert filled > 0
        caller_host.setblocking(True)
    teacher_host, teacher_peer = socket.socketpair()
    caller_peer.settimeout(4)
    caller_stream = caller_peer.makefile("r", encoding="utf-8")
    browser_read, browser_write = os.pipe()
    path = ROOT / "tools/physical/serve_physical_host.py"
    argv = [str(path), "--uri", "radio://0/80/2M/E7E7E7E7E7",
            "--caller-fd", str(caller_host.detach()), "--browser-config-fd", str(browser_write),
            "--teacher-fd", str(teacher_host.detach())]
    outcome = {}
    diagnostics = StringIO()

    def run_host():
        old = sys.argv
        sys.argv = argv
        try:
            runpy.run_path(str(path), run_name="__main__")
        except Exception as exc:
            outcome["error"] = exc
        finally:
            sys.argv = old

    thread = Thread(target=run_host, daemon=True)
    with patch.object(caller_lifetime, "CallerLifetime", make_lifetime), \
         patch.object(base.activation, "_execute_exact_wait", expire_during_wait), \
         patch.object(dynamic_run_activation, "_execute_exact_wait", expire_during_wait), \
         patch.object(physical_dynamic_preflight, "_validate_sequence", proof_once), \
         patch.object(physical_run_dispatch, "activate_validated_dynamic_run", observe_handoff), \
         redirect_stderr(diagnostics):
        thread.start()
        try:
            with os.fdopen(browser_read, "r", encoding="utf-8") as stream:
                assert json.loads(stream.readline())["executionAuthority"] is False
            send_line(caller_peer, {
                "op": "validate-run-context", "requestId": "validate",
                "profileId": "reactive-obstacle-v2",
                "astBinding": json.dumps(ast, sort_keys=True, separators=(",", ":")),
                "connectionEpoch": "epoch-before",
            })
            if not response_stall or partial_reply:
                assert read_line(caller_stream)["ok"] is True
            assert base.ACTIVATION_COMPLETED.wait(2)
            assert len(observed) == 1 and observed[0]._deadline == 210
            expected_reason = "mission deadline reached"
            if response_stall:
                assert not any(isinstance(e, tuple) and e[0] == "teacher-close"
                               for e in base.EVENTS), "test must start from established flight"
                if partial_reply:
                    # After a successful validation reply and established flight,
                    # a diagnostic for a malformed ordinary request is larger
                    # than the deliberately constrained kernel send buffer.
                    # Never drain this reply until the host has recovered.
                    send_line(caller_peer, {"op": "execute-next-inflight",
                        "requestId": "q" * 7000, "direction": "forbidden"})
                    limit = monotonic() + 1
                    while not any(t.name == "caller-response" for t in live_threads()) and monotonic() < limit:
                        sleep(.005)
                    assert any(t.name == "caller-response" for t in live_threads())
                    clock.now = 210
                    assert observed[0].close_reason == expected_reason
                elif mode == "response-deadline":
                    clock.now = 210
                    assert observed[0].close_reason == expected_reason
                elif mode == "response-eof":
                    caller_peer.shutdown(socket.SHUT_WR)
                    expected_reason = "caller EOF"
                    assert observed[0]._closed.wait(1)
                elif mode == "response-timeout":
                    expected_reason = "caller response delivery timed out"
                else:
                    raise ValueError(mode)
            elif mode in ("idle", "proof-idle"):
                if mode == "proof-idle":
                    assert owner_ready.wait(1), "ordinary owner was not handed off"
                clock.now = 210
            elif mode == "proof-handoff":
                # Set by the injected color composition below.
                limit = monotonic() + 1
                while clock.now != 210 and monotonic() < limit:
                    sleep(.005)
                assert clock.now == 210
            elif mode in ("worker", "worker-pipe", "worker-kill-fail"):
                assert dynamic_run
                with tempfile.TemporaryDirectory() as tmp:
                    worker = Path(tmp) / "worker.js"
                    marker = Path(tmp) / "started"
                    worker.write_text("require('fs').writeFileSync(__dirname+'/started','yes');for (;;) {}", encoding="utf-8")
                    # Takeoff and the real pre-effect validator have already
                    # completed. Substitute only the in-flight Node worker.
                    processes = []
                    real_popen = shared_interpreter_host.subprocess.Popen
                    def launch(*args, **kwargs):
                        process = real_popen(*args, **kwargs)
                        processes.append((process, process.kill))
                        if mode in ("worker-pipe", "worker-kill-fail"):
                            import fcntl
                            fcntl.fcntl(process.stdin, fcntl.F_SETPIPE_SZ, 4096)
                            assert fcntl.fcntl(process.stdin, fcntl.F_GETPIPE_SZ) == 4096
                        if mode == "worker-kill-fail":
                            def failed_kill():
                                raise OSError("injected kill failure")
                            process.kill = failed_kill
                        return process
                    with patch.object(shared_interpreter_host, "_WORKER", worker), \
                         patch.object(shared_interpreter_host.subprocess, "Popen", launch):
                        try:
                            send_line(caller_peer, {"op": "execute-next-inflight", "requestId": "step"})
                            limit = monotonic() + 1.5
                            while not marker.exists() and monotonic() < limit:
                                sleep(.005)
                            assert marker.exists(), "in-flight worker never entered computation"
                            clock.now = 210
                            reply = read_line(caller_stream)
                            assert reply["ok"] is False, reply
                            causes = reply["diagnostic"]["causes"]
                            assert any("mission deadline reached" in x.get("message", "") for x in causes), causes
                            worker_evidence = next(x["worker"] for x in causes if "worker" in x)
                            assert len(processes) == 1
                            process = processes[0][0]
                            if mode == "worker-kill-fail":
                                assert worker_evidence["hostTerminated"] is False
                                assert worker_evidence["exitCodeAfterTermination"] is None
                                assert "kill: OSError" in worker_evidence["terminationErrors"]
                                assert "wait: TimeoutExpired" in worker_evidence["terminationErrors"]
                                assert "input" in worker_evidence["pendingPipes"]
                                assert process.poll() is None, "test must keep child alive through recovery"
                                assert base.EVENTS.count("watchdog-stop") == 1, base.EVENTS
                            else:
                                assert worker_evidence["hostTerminated"] is True, worker_evidence
                                assert worker_evidence["exitCodeAfterTermination"] is not None
                                assert not worker_evidence["pendingPipes"]
                                assert process.poll() is not None
                        finally:
                            for process, real_kill in processes:
                                if process.poll() is None:
                                    # Harnais de nettoyage seulement: jamais le chemin produit.
                                    real_kill()
                                    process.wait(timeout=2)
            else:
                send_line(caller_peer, {"op": "execute-next-inflight", "requestId": "step"})
                reply = read_line(caller_stream)
                assert reply["ok"] is False, reply
            # Deliberately keep caller socket alive; EOF must not be the trigger.
            thread.join(3)
            assert not thread.is_alive(), "host still active after mission deadline"
            assert "error" not in outcome, repr(outcome)
            assert observed[0].close_reason == expected_reason, observed[0].close_reason
            if response_stall:
                # The actual host closes both directions after recovery. No
                # blocked response writer may remain when the peer is still open.
                limit = monotonic() + 1
                while any(t.name == "caller-response" for t in live_threads()) and monotonic() < limit:
                    sleep(.005)
                assert not any(t.name == "caller-response" for t in live_threads())
                if partial_reply:
                    prefix = caller_stream.read()
                    assert 0 < len(prefix) < 7000 and "\n" not in prefix, len(prefix)
                    assert prefix.startswith('{"error":'), prefix[:100]
        finally:
            caller_stream.close()
            caller_peer.close()
            teacher_peer.close()
            thread.join(2)

    if mode.startswith("proof-"):
        assert dynamic_run and proofs == [False], (
            "expected one pre-effect proof and no airborne proof", proofs)
        print("PASS one pre-effect proof, no airborne traversal", mode)

    if mode == "proof-handoff":
        assert not owner_ready.is_set(), "expired activation transferred ordinary ownership"
    elif mode == "proof-execute":
        assert owner_ready.is_set(), "execution contrast did not reach ordinary owner"

    events = base.EVENTS
    lands = [i for i, e in enumerate(events)
             if isinstance(e, tuple) and e[0] in ("terminal-land", "dynamic-land")]
    revoked = [i for i, e in enumerate(events) if isinstance(e, tuple) and e[0] == "teacher-close"]
    assert events.count(("transport-send", "epoch-after")) == 1, events
    assert len(lands) == len(revoked) == 1, events
    assert events.count("watchdog-stop") == 1, events
    assert revoked[0] < lands[0] < events.index("watchdog-stop"), events
    records = [json.loads(line.removeprefix("HOST_RECOVERY "))
               for line in diagnostics.getvalue().splitlines() if line.startswith("HOST_RECOVERY ")]
    assert len(records) == 1 and records[0]["outcome"].startswith("landed:"), records
    print("PASS whole host", "dynamic" if dynamic_run else "static", mode,
          expected_reason + " -> revoke, one eligible fake LAND, watchdog teardown")


if __name__ == "__main__":
    # Each invocation uses the pre-existing broad fakes in a fresh process.
    exercise(sys.argv[1] == "dynamic", sys.argv[2])
