"""Actual host composition, existing fake authority/transport fixture, no radio."""
from contextlib import redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import runpy
import socket
import sys
from threading import Thread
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

    caller_host, caller_peer = socket.socketpair()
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
            assert read_line(caller_stream)["ok"] is True
            assert base.ACTIVATION_COMPLETED.wait(2)
            assert len(observed) == 1 and observed[0]._deadline == 210
            if mode == "idle":
                clock.now = 210
            elif mode == "worker":
                assert dynamic_run
                with tempfile.TemporaryDirectory() as tmp:
                    worker = Path(tmp) / "worker.js"
                    marker = Path(tmp) / "started"
                    worker.write_text("require('fs').writeFileSync(__dirname+'/started','yes');for (;;) {}", encoding="utf-8")
                    # Takeoff and the real pre-effect validator have already
                    # completed. Substitute only the in-flight Node worker.
                    with patch.object(shared_interpreter_host, "_WORKER", worker):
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
                        assert any(x.get("worker", {}).get("hostTerminated") is True
                                   for x in causes), causes
            else:
                send_line(caller_peer, {"op": "execute-next-inflight", "requestId": "step"})
                reply = read_line(caller_stream)
                assert reply["ok"] is False, reply
            # Deliberately keep caller socket alive; EOF must not be the trigger.
            thread.join(3)
            assert not thread.is_alive(), "host still active after mission deadline"
            assert "error" not in outcome, repr(outcome)
            assert observed[0].close_reason == "mission deadline reached"
        finally:
            caller_stream.close()
            caller_peer.close()
            teacher_peer.close()
            thread.join(2)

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
          "deadline without EOF -> revoke, one eligible fake LAND, watchdog teardown")


if __name__ == "__main__":
    # Each invocation uses the pre-existing broad fakes in a fresh process.
    exercise(sys.argv[1] == "dynamic", sys.argv[2])
