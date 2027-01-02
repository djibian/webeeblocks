#!/usr/bin/env python3
"""Machine-only EOF races through host waits and real effect/recovery domains."""
from contextlib import contextmanager, nullcontext, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import socket
import sys
from threading import Event, enumerate as live_threads
from time import monotonic, sleep
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/ci"), str(ROOT / "tools/physical")]
import test_physical_host_inflight_sequence as host_tests
import dynamic_run_activation
import test_dynamic_run_activation as dynamic_tests
import test_physical_setpoint_hl_transport as effect_tests
import test_physical_controlled_landing_transport as landing_tests
import test_physical_abort_landing as recovery_tests
from caller_lifetime import CallerLifetime


def test_host_wait_completion_and_epoch_races():
    for dynamic in (False, True):
        for mode in ("deadline", "first-slice", "after-final-helper-check", "epoch-and-EOF"):
            host_tests.base.EVENTS.clear()
            if dynamic:
                dynamic_tests.install_dynamic_fakes()
            else:
                host_tests.install_fakes()
            signal = Event()
            elapsed = [0.0]

            now = [100.0]

            def wait(seconds, guard, epoch, bound, *, assert_run_open=None):
                def sleeper(delay):
                    elapsed[0] += delay
                    if mode == "deadline":
                        now[0] = 310.0
                        return
                    if mode != "after-final-helper-check":
                        signal.set()
                        assert assert_run_open.__self__._closed.wait(1)
                        if mode == "epoch-and-EOF":
                            host_tests.base.FakeSession.latest.epoch += "-lost"
                host_tests.REAL_EXACT_WAIT(seconds, guard, epoch, bound,
                    clock=lambda: elapsed[0], sleeper=sleeper,
                    assert_run_open=assert_run_open)
                if mode == "after-final-helper-check":
                    # Loss after the pacer returns must still fail its enclosing
                    # current-program assertion before cursor completion.
                    signal.set()
                    assert assert_run_open.__self__._closed.wait(1)

            ast = json.loads(host_tests.wait_ast())
            if dynamic:
                ast["program"].insert(1, {"kind": "set_variable",
                    "variable": {"id": "x", "name": "x"},
                    "value": {"kind": "number", "value": 1}})
            output = StringIO()
            def timed_channel(*a, **kw):
                return CallerLifetime(*a, **kw, clock=lambda: now[0])

            timer = patch("caller_lifetime.CallerLifetime", timed_channel) if mode == "deadline" else nullcontext()
            with timer, \
                 patch.object(host_tests.base.activation, "_execute_exact_wait", wait), \
                 patch.object(dynamic_run_activation, "_execute_exact_wait", wait), \
                 redirect_stderr(output):
                replies = host_tests.run_host_sequence(
                    json.dumps(ast, sort_keys=True, separators=(",", ":")),
                    steps=1, disconnect_when_waiting=None if mode == "deadline" else signal)
            if mode == "deadline":
                assert "mission deadline reached" in output.getvalue(), output.getvalue()
            assert replies[2]["ok"] is False
            records = [json.loads(line.removeprefix("HOST_RECOVERY "))
                for line in output.getvalue().splitlines()
                if line.startswith("HOST_RECOVERY ")]
            assert len(records) == 1
            lands = [event for event in host_tests.base.EVENTS
                if isinstance(event, tuple) and event[0] in ("terminal-land", "dynamic-land")]
            known_epoch = mode != "epoch-and-EOF"
            assert len(lands) == (1 if known_epoch else 0)
            assert records[0]["outcome"].startswith("landed:") == known_epoch
            assert host_tests.base.EVENTS.count(("transport-send", "epoch-after")) == 1
            assert host_tests.base.EVENTS.count("watchdog-stop") == 1
            print("PASS host closure race", "dynamic" if dynamic else "static", mode)


def test_effect_ack_and_completion_loss_never_resend():
    # Run in a fresh process after the host fixture monkeypatches: these are the
    # real authority, effect, acknowledgement and production recovery classes.
    for mode in ("ACK", "missing-ACK", "completion", "epoch-loss"):
        known_completion = mode in ("ACK", "completion")
        cf = effect_tests.FakeCrazyflie(reply_status=0 if known_completion else None)
        fixture = effect_tests.Fixture("EOF-effect-" + mode, cf)
        host, peer = socket.socketpair()
        stream = host.makefile("r", encoding="utf-8")
        lifetime = CallerLifetime(stream, max_message_bytes=8192)

        def lose():
            peer.shutdown(socket.SHUT_WR)
            assert lifetime._closed.wait(1), "real socket EOF not observed"

        try:
            original_binding = fixture.transport._read_current_binding
            def binding():
                lifetime.assert_open()
                current = original_binding()
                lifetime.assert_open()
                return current
            fixture.transport._read_current_binding = binding
            original_send = cf.send_packet
            def send(*args, **kwargs):
                if mode != "completion":
                    lose()
                    if mode == "epoch-loss":
                        fixture.epoch.value += "-lost"
                return original_send(*args, **kwargs)
            cf.send_packet = send
            original_read = fixture.supervisor_reader.read
            def supervisor(**kwargs):
                state = original_read(**kwargs)
                if mode == "completion" and not state.hl_traj_finished:
                    lose()
                return state
            fixture.supervisor_reader.read = supervisor
            result = error = None
            try:
                result = fixture.transport.send_turn(angle_deg=20,
                    timing_policy=effect_tests.timing.HighLevelTimingPolicy(),
                    reply_timeout_seconds=0.03)
            except Exception as exc:
                error = exc
            assert len(cf.send_calls) == 1
            if known_completion:
                assert result.accepted and fixture.domain.phase == effect_tests.execution.FLYING
            else:
                assert error and fixture.domain.phase == effect_tests.execution.RECOVERY_REQUIRED
            try:
                fixture.transport.send_turn(angle_deg=20,
                    timing_policy=effect_tests.timing.HighLevelTimingPolicy())
            except Exception:
                pass
            else:
                raise AssertionError("caller loss permitted another ordinary effect")
            assert len(cf.send_calls) == 1
            cf.send_packet = original_send
            cf.reply_status = 0
            owner = recovery_tests.controller_for(fixture)
            owner.bind_completed_altitude(lambda: 0.8)
            fixture.supervisor_reads.clear()
            landing_tests.queue_pre_land(fixture, completion=effect_tests.state(
                is_flying=False, hl_control_active=False, hl_traj_finished=True))
            with redirect_stderr(StringIO()):
                owner.shutdown()
                owner.shutdown()
            assert not fixture.authorization.active
            assert len(cf.send_calls) == (2 if known_completion else 1)
            assert owner.recovery_outcome.startswith("landed:") == known_completion
            print("PASS real effect/ACK/completion EOF race", mode)
        finally:
            peer.close()
            lifetime.stop()
            lifetime._thread.join(1)
            stream.close()
            host.close()
            fixture.close()



def test_saturated_ordinary_socket_half_close_revokes_real_caller():
    """Kernel-backed saturation discriminator; no radio or timing guarantee.

    A full outgoing socket buffer and an ordinary sendall must not prevent
    the independent local SHUT_WR attempt. The real host CallerLifetime must
    reject the resulting partial/oversized ordinary request as terminal;
    neither a JSON action nor a second authority is accepted.
    """
    from threading import Thread

    # Three adversarial tail shapes, three schedules each. A preceding complete
    # request may have been committed before loss; it gives no post-loss authority.
    for iteration in range(9):
        case = ("oversized", "incomplete", "valid-then-incomplete")[iteration % 3]
        caller, host = socket.socketpair()
        caller.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        sender = None
        signaler = None
        lifetime = None
        stream = None
        try:
            # Saturate the actual kernel socket send buffer without draining
            # the peer. This is not a mock sendall/sleeping fake socket.
            prefix = b'{"op":"prior-valid"}\n' if case == "valid-then-incomplete" else b""
            payload = prefix + b'{"op":' + b"x" * (512 * 1024)
            caller.setblocking(False)
            sent = 0
            while sent < len(payload):
                try:
                    count = caller.send(payload[sent:])
                except BlockingIOError:
                    break
                assert count > 0
                sent += count
            assert 0 < sent < len(payload), "test did not saturate caller kernel send buffer"
            caller.setblocking(True)

            entered = Event()
            send_results = []

            def ordinary_send():
                entered.set()
                try:
                    caller.sendall(payload[sent:])
                except OSError as exc:
                    send_results.append(type(exc).__name__)
                else:
                    send_results.append("sendall-completed")

            sender = Thread(target=ordinary_send, daemon=True)
            sender.start()
            assert entered.wait(1), "ordinary sender did not enter the saturation schedule"
            assert sender.is_alive(), "saturated sender unexpectedly settled before signalling"

            signal_attempted = Event()
            signal_results = []

            def terminal_half_close():
                try:
                    caller.shutdown(socket.SHUT_WR)
                except OSError as exc:
                    signal_results.append(exc)
                finally:
                    signal_attempted.set()

            signaler = Thread(target=terminal_half_close, daemon=True)
            signaler.start()
            assert signal_attempted.wait(2), (
                "kernel half-close blocked behind the saturated ordinary send"
            )
            assert not signal_results, "actual kernel half-close unexpectedly failed"

            # Use the UNCHANGED production host intake, not a fake EOF oracle.
            stream = host.makefile("r", encoding="utf-8")
            lifetime = CallerLifetime(
                stream, max_message_bytes=8192 if case == "oversized" else 1024 * 1024
            )
            assert lifetime._closed.wait(2), "host did not observe terminal caller loss"
            assert lifetime.close_reason == "incomplete or oversized caller message", (
                "host did not reject trailing partial/oversized ordinary IPC: "
                + str(lifetime.close_reason)
            )
            try:
                lifetime.assert_open()
            except RuntimeError:
                pass
            else:
                raise AssertionError("host accepted a revoked ordinary caller")

            sender.join(2)
            signaler.join(2)
            assert not sender.is_alive(), "ordinary sender did not settle after shutdown"
            assert not signaler.is_alive(), "SHUT_WR signal remained in progress"
            assert len(send_results) == 1, "ordinary send outcome was lost"
        finally:
            if lifetime is not None:
                lifetime.stop()
                lifetime._thread.join(1)
            if stream is not None:
                stream.close()
            caller.close()
            host.close()
            if sender is not None:
                sender.join(1)
            if signaler is not None:
                signaler.join(1)
    print("PASS real saturated caller SHUT_WR: oversized/incomplete/valid-prefix terminal revocation")

@contextmanager
def response_channel(clock=monotonic):
    host, peer = socket.socketpair()
    reader = host.makefile("r", encoding="utf-8")
    lifetime = CallerLifetime(reader, max_message_bytes=8192, clock=clock)
    try:
        yield host, peer, lifetime
    finally:
        lifetime.stop()
        host.shutdown(socket.SHUT_RDWR)
        lifetime._thread.join(1)
        reader.close()
        host.close()
        peer.close()
        assert not lifetime._thread.is_alive()
        deadline = monotonic() + 1
        while any(t.name == "caller-response" for t in live_threads()) and monotonic() < deadline:
            sleep(.005)
        assert not any(t.name == "caller-response" for t in live_threads())


def test_mission_lifetime():
    from threading import Thread

    now = 100.0
    with response_channel(lambda: now) as (_, peer, life):
        life.begin_mission()
        now = 309.999
        life.assert_open()
        try:
            life.begin_mission()
        except RuntimeError as exc:
            assert "cannot be restarted" in str(exc)
        else:
            raise AssertionError("mission restarted")
        # No request or EOF is required to stop an idle owner.
        result = []
        waiter = Thread(target=lambda: result.append(list(life)), daemon=True)
        waiter.start()
        now = 310.0
        waiter.join(2)
        assert result == [[]] and life.close_reason == "mission deadline reached"
        peer.shutdown(socket.SHUT_WR)
        life._thread.join(1)
        assert life.close_reason == "mission deadline reached"

    with response_channel(lambda: now) as (_, peer, life):
        life.begin_mission()
        peer.sendall(b'{"op":"execute-next-inflight"}\n')
        limit = monotonic() + 1
        while life._lines.empty() and monotonic() < limit:
            sleep(.005)
        assert not life._lines.empty()
        now += 210
        assert list(life) == [] and life.close_reason == "mission deadline reached"

    for fault in (now - 1, float("nan")):
        with response_channel(lambda: now) as (_, _, life):
            now = 520.0
            life.begin_mission()
            now = fault
            assert life.close_reason == "mission clock unavailable"


def test_nominal_and_terminal_reply():
    with response_channel() as (host, peer, life):
        peer.settimeout(1)
        with peer.makefile("r", encoding="utf-8") as reader:
            for request_id in ("first", "second"):
                payload = (json.dumps({"requestId": request_id, "ok": True,
                                       "executionAuthority": False}) + "\n").encode()
                assert life.deliver_response(host, payload)
                assert reader.readline().encode() == payload
                life.assert_open()
            peer.shutdown(socket.SHUT_WR)
            assert life._closed.wait(1)
            assert life.close_reason == "caller EOF"
            payload = b'{"ok":false,"executionAuthority":false}\n'
            assert life.deliver_response(host, payload)
            assert reader.readline().encode() == payload
            assert life.close_reason == "caller EOF"
    print("PASS serial nominal replies and readable terminal diagnostic; no reopening")


def test_partial_frame_is_not_replayed():
    with response_channel() as (host, peer, life):
        host.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        payload = b'{"ok":false,"diagnostic":"' + b"x" * 60_000 + b'"}\n'
        # A concurrent queued request must lose all ordinary authority as soon
        # as response delivery fails, even though the peer never sends EOF.
        peer.sendall(b'{"op":"execute-next-inflight"}\n')
        deadline = monotonic() + 1
        while life._lines.empty() and monotonic() < deadline:
            sleep(.005)
        assert not life._lines.empty()
        started = monotonic()
        assert not life.deliver_response(host, payload)
        elapsed = monotonic() - started
        assert elapsed < 3, elapsed  # test discriminator, not a physical bound
        assert life.close_reason == "caller response delivery timed out"
        assert list(life) == []
        # The owner may now recover before touching the socket. Only afterwards
        # close both directions; do not flush a buffered writer or resend.
        host.shutdown(socket.SHUT_RDWR)
        peer.settimeout(1)
        received = bytearray()
        while True:
            chunk = peer.recv(8192)
            if not chunk:
                break
            received.extend(chunk)
        assert 0 < len(received) < len(payload), len(received)
        assert payload.startswith(received) and b"\n" not in received
        assert life.close_reason == "caller response delivery timed out"
    print("PASS actual partial frame discarded, queued operation revoked;",
          len(received), "of", len(payload), "bytes accepted")


if __name__ == "__main__":
    # Fixture substitutions are process-global. Keep the real-domain group
    # isolated rather than accidentally validating the host's fake transports.
    if sys.argv[1:] == ["--effects"]:
        test_effect_ack_and_completion_loss_never_resend()
    elif not sys.argv[1:]:
        import subprocess
        for case in ("motion-callback", "motion-epoch", "takeoff", "land-veto", "land-reject", "color"):
            subprocess.run([sys.executable, str(ROOT / "tools/ci/test_physical_commit_veto.py"), case], check=True)
        test_mission_lifetime()
        test_nominal_and_terminal_reply()
        test_partial_frame_is_not_replayed()
        test_saturated_ordinary_socket_half_close_revokes_real_caller()
        test_host_wait_completion_and_epoch_races()
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--effects"], check=True)
    else:
        raise SystemExit("unsupported machine-oracle arguments")
