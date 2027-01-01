#!/usr/bin/env python3
"""Host-owned wrapper around the existing Runtime v2 JavaScript interpreter.

The exact canonical AST binding is the only semantic input. ``run()`` accepts no
caller-selected direction, value, branch, iteration or action parameter. A child
Node process loads the repository's existing ``interpreter.js`` and can request
only the fixed backend methods below over a private stdio protocol.

``validate_bound_shared_program()`` reuses that same product interpreter's
``validateProgram()`` contract in a validation-only worker mode. It performs no
backend call and therefore lets the trusted physical host reject deterministic
shared-language invalidity before any causal physical effect without growing a
second evaluator in Python.

This adapter is deliberately not physical composition by itself: it owns no
Crazyflie session, observer or effect-transport authority. A later trusted host
must bind ``readRange`` to the fresh range observer and bind each action method to
its already-authorized consumer while re-establishing current-program provenance.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
from math import isfinite
from pathlib import Path
import os
from queue import Empty, Full, Queue
import subprocess
from threading import Event, Lock, Thread
from time import monotonic
from types import MethodType
from typing import Protocol, TextIO

from caller_lifetime import CallerLifetime
from physical_dynamic_preflight import (
    ReachablePhysicalEnvelope,
    require_bound_dynamic_program,
    validate_bound_dynamic_program,
)

_WORKER = Path(__file__).with_name("shared_interpreter_worker.js")
_MAX_PROTOCOL_BYTES = 1024 * 1024
_PROTOCOL_IDLE_TIMEOUT_SECONDS = 2.0  # Ground validation and standalone runs.
_PIPE_DELIVERY_TIMEOUT_SECONDS = 2.0  # IPC, not ordinary calculation.
_PROCESS_EXIT_TIMEOUT_SECONDS = 2.0  # After receipt of a terminal result.
_POLL_SECONDS = 0.05
_MOVE_DIRECTIONS = frozenset({"forward", "back", "left", "right"})
_VERTICAL_DIRECTIONS = frozenset({"up", "down"})
_RANGE_DIRECTIONS = frozenset({"front", "back", "left", "right", "up"})
_LIGHT_COLORS = frozenset({"off", "red", "green", "blue", "yellow", "white"})
_METHOD_ARITY = {
    "takeoff": 1,
    "land": 0,
    "move": 2,
    "vertical": 2,
    "turn": 1,
    "wait": 1,
    "setSpeed": 1,
    "setLight": 1,
    "readRange": 1,
}


class SharedInterpreterHostError(RuntimeError):
    """Fail-closed error for the host-owned shared interpreter adapter."""


def _diagnostic_site(value: object) -> dict[str, object]:
    # Diagnostic data is never used to select an action or prove authority.
    if (
        not isinstance(value, dict)
        or set(value) != {"path", "kind", "role"}
        or not isinstance(value["path"], list)
        or len(value["path"]) > 64
        or any(
            not ((type(part) is int and 0 <= part <= 100000)
                 or (isinstance(part, str) and len(part) <= 40))
            for part in value["path"]
        )
        or not isinstance(value["kind"], str)
        or len(value["kind"]) > 40
        or value["role"] not in ("statement", "expression")
    ):
        raise SharedInterpreterHostError("shared interpreter diagnostic site is malformed")
    return value


class PhysicalInterpreterBackend(Protocol):
    def takeoff(self, height_m: float): ...
    def land(self): ...
    def move(self, direction: str, distance_m: float): ...
    def vertical(self, direction: str, distance_m: float): ...
    def turn(self, angle_deg: float): ...
    def wait(self, seconds: float): ...
    def setSpeed(self, speed_m_s: float): ...
    def setLight(self, color: str): ...
    def readRange(self, direction: str) -> float: ...


@dataclass(frozen=True, slots=True)
class SharedInterpreterResult:
    remaining_budget: int | None
    variables: dict[str, object]


class _StderrTail:
    """Drain child stderr without blocking it or retaining unbounded output."""
    def __init__(self, stream):
        self._lock = Lock()
        self._tail = ""
        self._truncated = False
        def drain():
            try:
                while True:
                    chunk = stream.read(1024)
                    if not chunk:
                        return
                    with self._lock:
                        self._truncated |= len(self._tail) + len(chunk) > 4096
                        self._tail = (self._tail + chunk)[-4096:]
            except Exception as exc:
                with self._lock:
                    self._tail = (self._tail + " [stderr read failed: " + type(exc).__name__ + "]")[-4096:]
            finally:
                stream.close()
        self._thread = Thread(target=drain, daemon=True, name="shared-interpreter-stderr")
        self._thread.start()

    def snapshot(self):
        with self._lock:
            return {"stderrTail": self._tail, "stderrTruncated": self._truncated}


def _worker_failure(detail, prefix="shared interpreter failed closed"):
    if (isinstance(detail, dict) and set(detail) == {"name", "message", "site"}
        and isinstance(detail["name"], str) and len(detail["name"]) <= 80
        and isinstance(detail["message"], str) and len(detail["message"]) <= 400):
        error = SharedInterpreterHostError(prefix + ": " + detail["name"] + ": " + detail["message"])
        if detail["site"] is not None:
            error.physical_call = _diagnostic_site(detail["site"])
        return error
    return SharedInterpreterHostError(prefix)


class _LinePump:
    """Bounded UTF-8 frames, with partial delivery distinct from silence."""

    def __init__(self, stream: TextIO, check_open) -> None:
        self._check_open = check_open
        self._queue: Queue[str] = Queue(maxsize=1)
        self._ended = Event()
        self._error = None
        self._partial_since = None
        self._frame_lock = Lock()

        def pump() -> None:
            pending = bytearray()
            try:
                # Read available bytes, not readline(): a stuck partial
                # frame must remain visible even during unbounded-by-idle
                # mission computation. The pump alone owns this stream.
                while True:
                    chunk = stream.buffer.read1(4096)
                    if not chunk:
                        if pending:
                            raise SharedInterpreterHostError("shared interpreter output frame truncated")
                        return
                    with self._frame_lock:
                        for index, part in enumerate(chunk.split(b"\n")):
                            if index:
                                # Finish the preceding frame including its delimiter.
                                if (self._partial_since is not None
                                        and monotonic() - self._partial_since >= _PIPE_DELIVERY_TIMEOUT_SECONDS):
                                    raise SharedInterpreterHostError("shared interpreter output delivery timed out")
                                pending.append(10)
                                if len(pending) > _MAX_PROTOCOL_BYTES:
                                    raise SharedInterpreterHostError("shared interpreter protocol message is too large")
                                try:
                                    self._queue.put_nowait(pending.decode("utf-8"))
                                except Full as exc:
                                    raise SharedInterpreterHostError(
                                        "shared interpreter produced overlapping frames"
                                    ) from exc
                                pending.clear()
                                self._partial_since = None
                            if part:
                                if self._partial_since is None:
                                    self._partial_since = monotonic()
                                pending.extend(part)
                                # Leave room for newline; size is in bytes.
                                if len(pending) >= _MAX_PROTOCOL_BYTES:
                                    raise SharedInterpreterHostError("shared interpreter protocol message is too large")
            except Exception as exc:
                self._error = exc
            finally:
                self._ended.set()
                stream.close()
        self._thread = Thread(target=pump, name="shared-interpreter-stdout", daemon=True)
        self._thread.start()

    def _assert_delivery(self):
        if self._error is not None:
            raise SharedInterpreterHostError("shared interpreter output failed") from self._error
        with self._frame_lock:
            if (self._partial_since is not None
                    and monotonic() - self._partial_since >= _PIPE_DELIVERY_TIMEOUT_SECONDS):
                raise SharedInterpreterHostError("shared interpreter output delivery timed out")

    def read(self, *, mission_lifetime=None) -> str:
        # Only the exact armed trusted mission may wait through pure
        # computation silence. The same irreversible veto is polled here.
        check_open = (mission_lifetime.assert_mission_open if mission_lifetime is not None
                      else self._check_open)
        deadline = (None if mission_lifetime is not None
                    else monotonic() + _PROTOCOL_IDLE_TIMEOUT_SECONDS)
        while True:
            check_open()
            self._assert_delivery()
            if self._ended.is_set() and self._queue.empty():
                raise SharedInterpreterHostError("shared interpreter exited before completion")
            remaining = _POLL_SECONDS if deadline is None else deadline - monotonic()
            if remaining <= 0:
                raise SharedInterpreterHostError("shared interpreter protocol timed out")
            try:
                item = self._queue.get(timeout=min(_POLL_SECONDS, remaining))
            except Empty:
                continue
            check_open()
            self._assert_delivery()
            return item


class _WorkerIO:
    """Single child/IPC lifecycle; the main thread alone dispatches backend calls."""

    def __init__(self, process, check_open):
        self.process = process
        self.check_open = check_open
        self.pump = self.stderr = self.writer = None
        self.mission_lifetime = None

    def start(self):
        if any(s is None for s in (self.process.stdin, self.process.stdout, self.process.stderr)):
            raise SharedInterpreterHostError("shared interpreter pipe is unavailable")
        self.pump = _LinePump(self.process.stdout, self.check_open)
        self.stderr = _StderrTail(self.process.stderr)

    def write(self, message):
        self.check_open()
        encoded = json.dumps(message, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
        if len(encoded) > _MAX_PROTOCOL_BYTES:
            raise SharedInterpreterHostError("shared interpreter protocol message is too large")
        payload = encoded + b"\n"
        completed = Event()
        error = None
        # The writer alone owns this duplicate raw fd. The unused parent
        # TextIO stdin never holds a writer lock or buffered pending bytes.
        try:
            fd = os.dup(self.process.stdin.fileno())
        except OSError as exc:
            raise SharedInterpreterHostError("shared interpreter input failed") from exc

        def send():
            nonlocal error
            try:
                remaining = memoryview(payload)
                while remaining:
                    written = os.write(fd, remaining)
                    if written <= 0:
                        raise OSError("zero-byte worker pipe write")
                    remaining = remaining[written:]
            except Exception as exc:
                error = exc
            finally:
                try:
                    os.close(fd)
                except OSError as exc:
                    error = error or exc
                completed.set()

        self.writer = Thread(target=send, name="shared-interpreter-stdin", daemon=True)
        try:
            self.writer.start()
        except RuntimeError as exc:
            os.close(fd)
            self.writer = None
            raise SharedInterpreterHostError("shared interpreter input writer unavailable") from exc
        deadline = monotonic() + _PIPE_DELIVERY_TIMEOUT_SECONDS
        while True:
            self.check_open()
            timeout = deadline - monotonic()
            if timeout <= 0:
                raise SharedInterpreterHostError("shared interpreter input delivery timed out")
            if completed.wait(min(_POLL_SECONDS, timeout)):
                self.check_open()
                if error is not None:
                    raise SharedInterpreterHostError("shared interpreter input failed") from error
                return

    def read(self):
        line = self.pump.read(mission_lifetime=self.mission_lifetime)
        if len(line.encode("utf-8")) > _MAX_PROTOCOL_BYTES:
            raise SharedInterpreterHostError("shared interpreter protocol message is too large")
        try:
            message = json.loads(line)
        except (TypeError, ValueError) as exc:
            raise SharedInterpreterHostError("shared interpreter protocol is malformed") from exc
        if not isinstance(message, dict):
            raise SharedInterpreterHostError("shared interpreter protocol is malformed")
        return message

    def wait_exit(self):
        deadline = monotonic() + _PROCESS_EXIT_TIMEOUT_SECONDS
        while True:
            self.check_open()
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise SharedInterpreterHostError("shared interpreter did not terminate")
            try:
                return self.process.wait(timeout=min(_POLL_SECONDS, remaining))
            except subprocess.TimeoutExpired:
                continue

    def finish(self):
        # Kill first, before any stream close, and reap once. A failed kill or
        # reap never licenses another dispatch or prevents surrounding recovery.
        process = self.process
        errors = []
        before = after = None
        kill_requested = False
        try:
            before = process.poll()
        except OSError as exc:
            errors.append("poll: " + type(exc).__name__)
        if before is None:
            try:
                process.kill()
                kill_requested = True
            except OSError as exc:
                errors.append("kill: " + type(exc).__name__)
            try:
                after = process.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired) as exc:
                errors.append("wait: " + type(exc).__name__)
        else:
            after = before  # already observed/reaped; no second wait

        # The stdin wrapper itself was never written. Reader threads close
        # their own streams; never close a potentially locked stream from here.
        for stream in (process.stdin, process.stdout if self.pump is None else None,
                       process.stderr if self.stderr is None else None):
            if stream is not None:
                try:
                    stream.close()
                except OSError as exc:
                    errors.append("close: " + type(exc).__name__)
        threads = {"input": self.writer,
                   "stdout": self.pump._thread if self.pump else None,
                   "stderr": self.stderr._thread if self.stderr else None}
        limit = monotonic() + 0.2
        for thread in threads.values():
            if thread is not None:
                thread.join(timeout=max(0.0, limit - monotonic()))
        pending = [name for name, thread in threads.items() if thread is not None and thread.is_alive()]
        if self.pump is not None and self.pump._error is not None:
            errors.append("stdout: " + type(self.pump._error).__name__)
        diagnostic = self.stderr.snapshot() if self.stderr is not None else {
            "stderrTail": "", "stderrTruncated": False}
        return dict(diagnostic, exitCodeBeforeTermination=before,
                    exitCodeAfterTermination=after,
                    hostTerminated=kill_requested and after is not None,
                    killRequested=kill_requested, terminationErrors=errors,
                    pendingPipes=pending)


@contextmanager
def _worker_session(check_open, startup_error):
    check_open()
    try:
        process = subprocess.Popen(
            ["node", str(_WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1,
        )
    except (OSError, ValueError) as exc:
        raise SharedInterpreterHostError(startup_error) from exc
    io = _WorkerIO(process, check_open)
    error = None
    try:
        io.start()
        yield io
    except BaseException as exc:
        error = exc
        raise
    finally:
        evidence = io.finish()
        if error is not None:
            error.physical_worker = evidence
        elif (evidence["exitCodeAfterTermination"] is None or evidence["terminationErrors"]
                or evidence["pendingPipes"] or not io.pump._queue.empty()):
            error = SharedInterpreterHostError("shared interpreter cleanup uncertain")
            error.physical_worker = evidence
            raise error


class PreparedSharedProgram:
    """One validated, parked process; no backend or radio ownership.

    The ground activation owner must either transfer this exact proof/worker
    to its one-shot run or close it on every failure. No restart in flight.
    """

    def __init__(self, ast_binding: str, *, assert_run_open=None, mission_lifetime=None, profile_id=None):
        if assert_run_open is not None and not callable(assert_run_open):
            raise SharedInterpreterHostError("ordinary-run assertion is unavailable")
        if mission_lifetime is not None and (
            type(mission_lifetime) is not CallerLifetime
            or type(assert_run_open) is not MethodType
            or assert_run_open != mission_lifetime.assert_open
        ):
            raise SharedInterpreterHostError("exact host mission lifetime is required")
        if profile_id is not None and (not isinstance(profile_id, str) or not profile_id):
            raise SharedInterpreterHostError("exact prepared profile identity is required")
        self._profile_id = profile_id
        self._mission_lifetime = mission_lifetime
        self._assert_run_open = assert_run_open
        self._check_open = assert_run_open if assert_run_open is not None else lambda: None
        self._check_open()
        self._safety = validate_bound_dynamic_program(ast_binding)
        if not _WORKER.is_file():
            raise SharedInterpreterHostError("shared interpreter worker is unavailable")
        self._session = _worker_session(self._check_open, "could not prepare shared interpreter")
        self._io = self._session.__enter__()
        self._closed = self._used = False
        try:
            op = ("prepare-supervised-program" if self._mission_lifetime is not None
                  else "prepare-bound-program")
            startup = {"op": op, "astBinding": ast_binding}
            if mission_lifetime is not None and profile_id is not None:
                startup["profileId"] = profile_id
            self._io.write(startup)
            message = self._io.read()
            if message != {"type": "validated", "ok": True}:
                raise _worker_failure(message.get("error"),
                                      "shared interpreter preparation failed closed")
            self.assert_ready()
        except BaseException as exc:
            self.close(exc)
            raise

    @property
    def profile_id(self):
        return self._profile_id

    @property
    def safety_evidence(self):
        return self._safety

    def assert_ready(self):
        self._check_open()
        if (self._closed or self._used or self._io.process.poll() is not None
                or self._io.pump._ended.is_set() or self._io.pump._error is not None
                or self._io.pump._partial_since is not None
                or not self._io.pump._queue.empty()):
            raise SharedInterpreterHostError("prepared shared interpreter is not parked")

    @contextmanager
    def execute(self, ast_binding, safety, assert_run_open):
        try:
            if (safety is not self._safety or ast_binding != safety.ast_binding
                    or assert_run_open is not self._assert_run_open):
                raise SharedInterpreterHostError("prepared shared interpreter binding changed")
            self.assert_ready()
            if self._mission_lifetime is not None:
                self._mission_lifetime.assert_mission_open()
                self._io.mission_lifetime = self._mission_lifetime
            self._used = True
            self._io.write({"op": "execute-prepared-program"})
            yield self._io
        except BaseException as exc:
            self.close(exc)
            raise
        else:
            self.close()

    def close(self, error=None):
        if not self._closed:
            self._closed = True
            self._session.__exit__(type(error) if error is not None else None,
                                   error, error.__traceback__ if error is not None else None)


@contextmanager
def _standalone_execution(ast_binding, check_open):
    with _worker_session(check_open, "could not start shared interpreter") as io:
        io.write({"op": "run-bound-program", "astBinding": ast_binding})
        yield io


def _finite_number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SharedInterpreterHostError(label + " must be finite")
    parsed = float(value)
    if not isfinite(parsed):
        raise SharedInterpreterHostError(label + " must be finite")
    return parsed


def _exact_string(value: object, allowed: frozenset[str], label: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise SharedInterpreterHostError(label + " is unsupported")
    return value


class BoundSharedInterpreter:
    """One exact-AST interpreter execution with no caller-selected semantics."""

    def __init__(
        self, ast_binding: str, backend: PhysicalInterpreterBackend, *,
        safety_evidence: ReachablePhysicalEnvelope | None = None,
    ) -> None:
        self._safety = require_bound_dynamic_program(ast_binding, safety_evidence)
        self._ast_binding = ast_binding
        self._backend = backend
        self._used = False

    @property
    def safety_evidence(self) -> ReachablePhysicalEnvelope:
        return self._safety

    def _validated_args(self, method: str, args: list[object]) -> list[object]:
        expected = _METHOD_ARITY.get(method)
        if expected is None or len(args) != expected:
            raise SharedInterpreterHostError(
                "shared interpreter requested unsupported backend call"
            )
        if method == "land":
            return []
        if method == "takeoff":
            return [_finite_number(args[0], "takeoff height")]
        if method == "move":
            return [
                _exact_string(args[0], _MOVE_DIRECTIONS, "move direction"),
                _finite_number(args[1], "move distance"),
            ]
        if method == "vertical":
            return [
                _exact_string(args[0], _VERTICAL_DIRECTIONS, "vertical direction"),
                _finite_number(args[1], "vertical distance"),
            ]
        if method == "turn":
            return [_finite_number(args[0], "turn angle")]
        if method == "wait":
            return [_finite_number(args[0], "wait duration")]
        if method == "setSpeed":
            return [_finite_number(args[0], "horizontal speed")]
        if method == "setLight":
            return [_exact_string(args[0], _LIGHT_COLORS, "light color")]
        if method == "readRange":
            return [_exact_string(args[0], _RANGE_DIRECTIONS, "range direction")]
        raise SharedInterpreterHostError(
            "shared interpreter requested unsupported backend call"
        )

    def _dispatch(self, method: str, args: list[object]):
        validated = self._validated_args(method, args)
        target = getattr(self._backend, method, None)
        if not callable(target):
            raise SharedInterpreterHostError(
                "trusted physical backend method is unavailable"
            )
        try:
            value = target(*validated)
        except Exception as exc:
            raise SharedInterpreterHostError(
                "trusted physical backend call failed"
            ) from exc
        if method != "readRange":
            # Action/no-effect consumer return objects stay inside the Python TCB.
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SharedInterpreterHostError(
                "physical range result must be finite non-authority data"
            )
        parsed = float(value)
        if not isfinite(parsed):
            raise SharedInterpreterHostError(
                "physical range result must be finite non-authority data"
            )
        return parsed

    def run(self, *, assert_run_open=None, prepared: PreparedSharedProgram | None = None) -> SharedInterpreterResult:
        # Host-local veto only. No caller/worker semantic option or flight
        # authority; recovery remains owned by the surrounding host.
        if assert_run_open is not None and not callable(assert_run_open):
            raise SharedInterpreterHostError("ordinary-run assertion is unavailable")
        check_open = assert_run_open if assert_run_open is not None else lambda: None
        if self._used:
            raise SharedInterpreterHostError("bound shared interpreter is one-shot")
        self._used = True
        check_open()
        if prepared is None:
            if not _WORKER.is_file():
                raise SharedInterpreterHostError("shared interpreter worker is unavailable")
            execution = _standalone_execution(self._ast_binding, check_open)
        else:
            if type(prepared) is not PreparedSharedProgram:
                raise SharedInterpreterHostError("exact prepared interpreter is required")
            execution = prepared.execute(self._ast_binding, self._safety, assert_run_open)
        expected_call_id = 1
        with execution as io:
            while True:
                message = io.read()
                message_type = message.get("type")
                if message_type == "call":
                    if set(message) != {"type", "id", "method", "args", "site"}:
                        raise SharedInterpreterHostError(
                            "shared interpreter call is malformed"
                        )
                    call_id = message["id"]
                    method = message["method"]
                    args = message["args"]
                    site = _diagnostic_site(message["site"])
                    if (
                        not isinstance(call_id, int)
                        or isinstance(call_id, bool)
                        or call_id != expected_call_id
                        or not isinstance(method, str)
                        or not isinstance(args, list)
                    ):
                        raise SharedInterpreterHostError(
                            "shared interpreter call is malformed"
                        )
                    expected_call_id += 1
                    check_open()
                    try:
                        value = self._dispatch(method, args)
                    except SharedInterpreterHostError as exc:
                        exc.physical_call = {"id": call_id, "method": method, **site}
                        # No failure reply is needed: the host is abandoning
                        # this one-shot child. Preserve the causal diagnostic
                        # and terminate directly, without another pipe write.
                        raise
                    check_open()
                    io.write(
                        {
                            "type": "return",
                            "id": call_id,
                            "ok": True,
                            "value": value,
                        },
                    )
                    continue

                if message_type != "done":
                    raise SharedInterpreterHostError(
                        "shared interpreter protocol is malformed"
                    )
                if message.get("ok") is False and set(message) == {"type", "ok", "error"}:
                    raise _worker_failure(message["error"])
                if (
                    message.get("ok") is not True
                    or set(message) != {"type", "ok", "result"}
                ):
                    raise SharedInterpreterHostError(
                        "shared interpreter failed closed"
                    )
                result = message["result"]
                if (
                    not isinstance(result, dict)
                    or set(result) != {"remainingBudget", "variables"}
                ):
                    raise SharedInterpreterHostError(
                        "shared interpreter result is malformed"
                    )
                remaining = result["remainingBudget"]
                variables = result["variables"]
                # A supervised result has no residual counter. Conversely,
                # a bounded result cannot opt out by returning null.
                if io.mission_lifetime is not None:
                    valid_remaining = remaining is None
                else:
                    valid_remaining = type(remaining) is int and remaining >= 0
                if not valid_remaining or not isinstance(variables, dict):
                    raise SharedInterpreterHostError(
                        "shared interpreter result is malformed"
                    )
                exit_code = io.wait_exit()
                if exit_code != 0:
                    raise SharedInterpreterHostError(
                        "shared interpreter exited unsuccessfully"
                    )
                check_open()
                return SharedInterpreterResult(remaining, dict(variables))


def validate_bound_shared_program(ast_binding: str) -> ReachablePhysicalEnvelope:
    """Validate one exact bound AST through the shared product interpreter only.

    The conservative physical envelope is reconstructed first, then the existing
    JavaScript ``Interpreter.validateProgram()`` contract runs in a backend-free
    worker mode. No range value is read, no branch is evaluated and no physical
    consumer can be called. The returned envelope is therefore pre-effect safety
    evidence bound to the same exact canonical AST.
    """

    safety = validate_bound_dynamic_program(ast_binding)
    if not _WORKER.is_file():
        raise SharedInterpreterHostError("shared interpreter worker is unavailable")
    with _worker_session(lambda: None, "could not start shared interpreter validation") as io:
        io.write({"op": "validate-bound-program", "astBinding": ast_binding})
        message = io.read()
        if message != {"type": "validated", "ok": True}:
            raise _worker_failure(message.get("error"),
                                  "shared interpreter language validation failed closed")
        if io.wait_exit() != 0:
            raise SharedInterpreterHostError("shared interpreter validation exited unsuccessfully")
        return safety
