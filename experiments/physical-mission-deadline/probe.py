"""Offline-only experiment: real host/worker, synthetic clock and backend."""
from contextlib import contextmanager
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from threading import Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/physical"), str(ROOT / "tools/ci")]
from caller_lifetime import CallerLifetime
from test_physical_shared_interpreter import FakeBackend, binding
import shared_interpreter_host as subject
from shared_interpreter_host import BoundSharedInterpreter


class Clock:
    def __init__(self):
        self.now = 0

    def __call__(self):
        return self.now


@contextmanager
def channel():
    host, peer = socket.socketpair()
    reader = host.makefile("r", encoding="utf-8")
    clock = Clock()
    lifetime = CallerLifetime(reader, max_message_bytes=128, clock=clock)
    try:
        yield lifetime, peer, clock
    finally:
        lifetime.stop()
        peer.close()
        lifetime._thread.join(timeout=2)
        reader.close()
        host.close()


def program(count=3):
    return binding({
        "version": 1, "semantics": "webeeblocks-ast-v1",
        "program": [{"kind": "takeoff", "height_m": 0.8},
                    *[{"kind": "wait", "seconds": 0.2} for _ in range(count)],
                    {"kind": "land"}],
    })


class Contrast(unittest.TestCase):
    def assert_revoked(self, lifetime, reason="mission deadline reached"):
        with self.assertRaisesRegex(RuntimeError, reason):
            lifetime.assert_open()

    def test_exact_boundary_no_restart_and_first_reason(self):
        with channel() as (life, peer, clock):
            clock.now = 100  # no deadline before explicit motor-on boundary
            life.assert_open()
            life.begin_mission(210)
            clock.now = 309.999
            life.assert_open()
            with self.assertRaisesRegex(RuntimeError, "cannot be restarted"):
                life.begin_mission(210)
            clock.now = 310
            self.assert_revoked(life)
            peer.shutdown(socket.SHUT_WR)
            life._thread.join(timeout=1)
            self.assertEqual(life.close_reason, "mission deadline reached")

    def test_idle_caller_without_request_exits(self):
        with channel() as (life, peer, clock):
            life.begin_mission(2)
            result = []
            thread = Thread(target=lambda: result.append(list(life)), daemon=True)
            thread.start()
            clock.now = 2
            thread.join(timeout=1)
            self.assertFalse(thread.is_alive())
            self.assertEqual(result, [[]])
            self.assert_revoked(life)

    def test_queued_request_after_deadline_is_not_replayed(self):
        with channel() as (life, peer, clock):
            life.begin_mission(2)
            peer.sendall(b'{"op":"execute-next-inflight"}\n')
            limit = monotonic() + 1
            while life._lines.empty() and monotonic() < limit:
                sleep(.005)
            self.assertFalse(life._lines.empty())
            clock.now = 2
            self.assertEqual(list(life), [])
            self.assert_revoked(life)

    def test_eof_first_and_clock_fault(self):
        with channel() as (life, peer, clock):
            life.begin_mission(2)
            peer.shutdown(socket.SHUT_WR)
            self.assertTrue(life._closed.wait(1))
            clock.now = 3
            self.assert_revoked(life, "caller EOF")
        with channel() as (life, peer, clock):
            life.begin_mission(2)
            clock.now = 1
            life.assert_open()
            clock.now = .5
            self.assert_revoked(life, "mission clock unavailable")
        with channel() as (life, peer, clock):
            with self.assertRaisesRegex(RuntimeError, "invalid mission duration"):
                life.begin_mission(float("nan"))
            self.assert_revoked(life, "invalid mission duration")

    def test_nominal_worker_unchanged_under_deadline(self):
        with channel() as (life, peer, clock):
            life.begin_mission(10)
            backend = FakeBackend()
            result = BoundSharedInterpreter(program(), backend).run(
                assert_run_open=life.assert_open)
            self.assertEqual(backend.trace,
                [("takeoff", .8), *[("wait", .2)] * 3, ("land",)])
            self.assertEqual(result.remaining_budget, 995)
            life.assert_open()

    def test_periodic_calls_do_not_refresh_deadline(self):
        with channel() as (life, peer, clock):
            class AdvancingBackend(FakeBackend):
                def wait(self, seconds):
                    super().wait(seconds)
                    clock.now += 4

            life.begin_mission(10)
            backend = AdvancingBackend()
            interpreter = BoundSharedInterpreter(program(4), backend)
            with self.assertRaisesRegex(RuntimeError, "mission deadline reached") as caught:
                interpreter.run(assert_run_open=life.assert_open)
            # The third callback was in progress at expiry. It returned; the
            # fourth action and ordinary landing cannot be dispatched.
            self.assertEqual(backend.trace,
                [("takeoff", .8), *[("wait", .2)] * 3])
            self.assertTrue(caught.exception.physical_worker["hostTerminated"])
            with self.assertRaisesRegex(RuntimeError, "one-shot"):
                interpreter.run(assert_run_open=life.assert_open)

    def test_expired_before_worker_no_backend_call(self):
        with channel() as (life, peer, clock):
            life.begin_mission(2)
            clock.now = 2
            backend = FakeBackend()
            with patch.object(subject.subprocess, "Popen") as launch:
                with self.assertRaisesRegex(RuntimeError, "mission deadline reached"):
                    BoundSharedInterpreter(program(), backend).run(assert_run_open=life.assert_open)
                launch.assert_not_called()
            self.assertEqual(backend.trace, [])

    def run_noncooperative(self, mode):
        with channel() as (life, peer, clock), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "started"
            worker = root / "worker.js"
            worker.write_text(
                "require('fs').writeFileSync(__dirname+'/started','yes');"
                "for (;;) {}",
                encoding="utf-8",
            )
            life.begin_mission(2)
            processes = []
            def launch(*args, **kwargs):
                proc = real_popen(*args, **kwargs)
                processes.append(proc)
                return proc
            real_popen = subprocess.Popen

            def trigger():
                until = monotonic() + 1.5
                while not marker.exists() and monotonic() < until:
                    sleep(.005)
                if marker.exists():
                    if mode == "deadline":
                        clock.now = 2
                    else:
                        peer.shutdown(socket.SHUT_WR)

            observer = Thread(target=trigger, daemon=True)
            observer.start()
            backend = FakeBackend()
            with patch.object(subject, "_WORKER", worker), \
                 patch.object(subject.subprocess, "Popen", launch):
                with self.assertRaisesRegex(RuntimeError,
                        "mission deadline reached" if mode == "deadline" else "caller EOF") as caught:
                    BoundSharedInterpreter(program(), backend).run(assert_run_open=life.assert_open)
            observer.join(2)
            self.assertTrue(marker.exists(), "worker never entered noncooperative computation")
            self.assertEqual(len(processes), 1)
            self.assertIsNotNone(processes[0].poll(), "worker still alive")
            self.assertTrue(caught.exception.physical_worker["hostTerminated"])
            self.assertEqual(backend.trace, [])

    def test_noncooperative_worker_killed_on_deadline(self):
        self.run_noncooperative("deadline")

    def test_noncooperative_worker_killed_on_eof(self):
        self.run_noncooperative("EOF")

    def test_polling_does_not_extend_original_idle_timeout(self):
        with channel() as (life, peer, clock), tempfile.TemporaryDirectory() as tmp:
            worker = Path(tmp) / "silent.js"
            worker.write_text("setInterval(()=>{},1000);", encoding="utf-8")
            life.begin_mission(2)  # synthetic clock remains strictly before deadline
            backend = FakeBackend()
            with patch.object(subject, "_WORKER", worker), \
                 patch.object(subject, "_PROTOCOL_IDLE_TIMEOUT_SECONDS", .25):
                with self.assertRaisesRegex(subject.SharedInterpreterHostError, "protocol timed out"):
                    BoundSharedInterpreter(program(), backend).run(assert_run_open=life.assert_open)
            self.assertEqual(backend.trace, [])
            life.assert_open()


if __name__ == "__main__":
    unittest.main(verbosity=2)
