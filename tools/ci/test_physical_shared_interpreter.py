#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PHYSICAL = ROOT / "tools" / "physical"
if str(PHYSICAL) not in sys.path:
    sys.path.insert(0, str(PHYSICAL))

import takeoff_command
from physical_dynamic_preflight import DynamicPhysicalPreflightError
import shared_interpreter_host as subject
from shared_interpreter_host import BoundSharedInterpreter, SharedInterpreterHostError


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def binding(ast: dict[str, object]) -> str:
    return takeoff_command._canonical_json(ast)


VARIABLE = {"id": "distance", "name": "distance-é"}


def representative_ast() -> dict[str, object]:
    return {
        "version": 1,
        "semantics": "webeeblocks-ast-v1",
        "program": [
            {"kind": "takeoff", "height_m": 0.8},
            {
                "kind": "set_variable",
                "variable": VARIABLE,
                "value": {"kind": "range", "direction": "front", "unit": "m"},
            },
            {
                "kind": "repeat",
                "count": 2,
                "body": [
                    {
                        "kind": "if",
                        "condition": {
                            "kind": "logic",
                            "op": "AND",
                            "left": {
                                "kind": "compare",
                                "op": "LT",
                                "left": {"kind": "variable_get", "variable": VARIABLE},
                                "right": {"kind": "number", "value": 1},
                            },
                            "right": {
                                "kind": "compare",
                                "op": "LT",
                                "left": {
                                    "kind": "range",
                                    "direction": "right",
                                    "unit": "m",
                                },
                                "right": {"kind": "number", "value": 0.5},
                            },
                        },
                        "then": [
                            {"kind": "move", "direction": "left", "distance_m": 0.2}
                        ],
                        "else": [{"kind": "turn", "angle_deg": 45}],
                    }
                ],
            },
            {
                "kind": "if",
                "condition": {
                    "kind": "logic",
                    "op": "OR",
                    "left": {
                        "kind": "compare",
                        "op": "EQ",
                        "left": {"kind": "number", "value": 1},
                        "right": {"kind": "number", "value": 1},
                    },
                    "right": {
                        "kind": "compare",
                        "op": "GT",
                        "left": {"kind": "range", "direction": "up", "unit": "m"},
                        "right": {"kind": "number", "value": 0},
                    },
                },
                "then": [{"kind": "set_light", "color": "green"}],
                "else": [],
            },
            {"kind": "land"},
        ],
    }


class FakeBackend:
    def __init__(self) -> None:
        self.trace: list[tuple[object, ...]] = []
        self.ranges = {"front": [0.8], "right": [0.3, 0.7], "up": [0.2]}

    def takeoff(self, height_m):
        self.trace.append(("takeoff", height_m))
        return {"authority": "must-not-cross"}

    def land(self):
        self.trace.append(("land",))
        return {"authority": "must-not-cross"}

    def move(self, direction, distance_m):
        self.trace.append(("move", direction, distance_m))
        return {"authority": "must-not-cross"}

    def vertical(self, direction, distance_m):
        self.trace.append(("vertical", direction, distance_m))
        return {"authority": "must-not-cross"}

    def turn(self, angle_deg):
        self.trace.append(("turn", angle_deg))
        return {"authority": "must-not-cross"}

    def wait(self, seconds):
        self.trace.append(("wait", seconds))
        return {"authority": "must-not-cross"}

    def setSpeed(self, speed_m_s):
        self.trace.append(("setSpeed", speed_m_s))
        return {"authority": "must-not-cross"}

    def setLight(self, color):
        self.trace.append(("setLight", color))
        return {"authority": "must-not-cross"}

    def readRange(self, direction):
        self.trace.append(("readRange", direction))
        return self.ranges[direction].pop(0)


def test_real_shared_interpreter_owns_control_flow_and_sensor_demand() -> None:
    backend = FakeBackend()
    exact = binding(representative_ast())
    host = BoundSharedInterpreter(exact, backend)
    require(host.safety_evidence.ast_binding == exact, "exact AST safety binding changed")
    result = host.run()
    require(
        backend.trace
        == [
            ("takeoff", 0.8),
            ("readRange", "front"),
            ("readRange", "right"),
            ("move", "left", 0.2),
            ("readRange", "right"),
            ("turn", 45.0),
            ("setLight", "green"),
            ("land",),
        ],
        f"shared interpreter emitted unexpected trace: {backend.trace!r}",
    )
    require(
        ("readRange", "up") not in backend.trace,
        "OR short-circuit manufactured a phantom sensor read",
    )
    require(
        result.variables == {"distance-é": 0.8},
        "shared interpreter variable environment or UTF-8 protocol changed",
    )
    try:
        host.run()
    except SharedInterpreterHostError as exc:
        require("one-shot" in str(exc), "interpreter reuse failed for wrong reason")
    else:
        raise AssertionError("bound shared interpreter reuse must fail closed")


def test_validation_only_preflight_reuses_shared_language_contract_before_effect() -> None:
    exact = binding(representative_ast())
    safety = subject.validate_bound_shared_program(exact)
    require(safety.ast_binding == exact, "validation-only preflight changed exact AST identity")

    read_before_assignment = representative_ast()
    read_before_assignment["program"][1] = {
        "kind": "set_variable",
        "variable": VARIABLE,
        "value": {"kind": "variable_get", "variable": VARIABLE},
    }
    unsupported_arithmetic = representative_ast()
    unsupported_arithmetic["program"][1] = {
        "kind": "set_variable",
        "variable": VARIABLE,
        "value": {
            "kind": "arithmetic",
            "op": "POWER",
            "left": {"kind": "number", "value": 2},
            "right": {"kind": "number", "value": 3},
        },
    }

    for invalid, label in (
        (read_before_assignment, "read-before-assignment"),
        (unsupported_arithmetic, "unsupported arithmetic"),
    ):
        try:
            subject.validate_bound_shared_program(binding(invalid))
        except SharedInterpreterHostError as exc:
            require(
                "language validation failed closed" in str(exc),
                label + " failed for wrong reason",
            )
        else:
            raise AssertionError(label + " reached a causal-effect-capable phase")


def test_backend_capabilities_are_validated_before_causal_effect() -> None:
    ast = {
        "version": 1,
        "semantics": "webeeblocks-ast-v1",
        "program": [
            {"kind": "takeoff", "height_m": 0.5},
            {
                "kind": "set_variable",
                "variable": VARIABLE,
                "value": {"kind": "elapsed_time", "unit": "s"},
            },
            {"kind": "land"},
        ],
    }
    exact = binding(ast)
    backend = FakeBackend()
    for validate in (
        lambda: subject.validate_bound_shared_program(exact),
        lambda: BoundSharedInterpreter(exact, backend).run(),
    ):
        try:
            validate()
        except SharedInterpreterHostError as exc:
            require(
                "elapsed simulation time unavailable on this backend" in str(exc),
                "backend capability rejection failed for wrong reason",
            )
        else:
            raise AssertionError("unsupported elapsed time passed backend capability validation")
    require(backend.trace == [], "unsupported capability emitted a backend call")


def test_dynamic_safety_and_language_validation_precede_backend_use() -> None:
    unsafe = {
        "version": 1,
        "semantics": "webeeblocks-ast-v1",
        "program": [
            {"kind": "takeoff", "height_m": 1.4},
            {
                "kind": "if",
                "condition": {"kind": "range", "direction": "front", "unit": "m"},
                "then": [{"kind": "vertical", "direction": "up", "distance_m": 0.2}],
                "else": [],
            },
            {"kind": "land"},
        ],
    }
    backend = FakeBackend()
    try:
        BoundSharedInterpreter(binding(unsafe), backend)
    except DynamicPhysicalPreflightError as exc:
        require("nominal-altitude" in str(exc), "unsafe path failed for wrong reason")
    else:
        raise AssertionError("reachable unsafe altitude must fail before interpreter start")
    require(backend.trace == [], "unsafe preflight emitted a backend call")

    invalid = representative_ast()
    invalid["program"][1] = {
        "kind": "set_variable",
        "variable": VARIABLE,
        "value": {"kind": "variable_get", "variable": VARIABLE},
    }
    backend = FakeBackend()
    try:
        BoundSharedInterpreter(binding(invalid), backend).run()
    except SharedInterpreterHostError as exc:
        require("failed closed" in str(exc), "JS validation failed for wrong reason")
    else:
        raise AssertionError("shared interpreter must reject read-before-assignment")
    require(backend.trace == [], "language validation must precede backend use")


def test_range_data_and_backend_failure_fail_closed() -> None:
    exact = binding(representative_ast())

    class BadRange(FakeBackend):
        def readRange(self, direction):
            self.trace.append(("readRange", direction))
            return float("nan")

    backend = BadRange()
    try:
        BoundSharedInterpreter(exact, backend).run()
    except SharedInterpreterHostError as exc:
        require("range result" in str(exc), "non-finite range failed for wrong reason")
    else:
        raise AssertionError("non-finite range must fail closed")
    require(
        backend.trace[:2] == [("takeoff", 0.8), ("readRange", "front")],
        "failure escaped exact interpreter demand",
    )


def _run_with_fake_worker(source: str, backend: FakeBackend, timeout: float = 0.5) -> str:
    original_worker = subject._WORKER
    original_timeout = subject._PROTOCOL_IDLE_TIMEOUT_SECONDS
    with tempfile.TemporaryDirectory() as temp:
        worker = Path(temp) / "worker.js"
        worker.write_text(source, encoding="utf-8")
        subject._WORKER = worker
        subject._PROTOCOL_IDLE_TIMEOUT_SECONDS = timeout
        try:
            BoundSharedInterpreter(binding(representative_ast()), backend).run()
        except SharedInterpreterHostError as exc:
            return str(exc)
        finally:
            subject._WORKER = original_worker
            subject._PROTOCOL_IDLE_TIMEOUT_SECONDS = original_timeout
    raise AssertionError("fake worker unexpectedly completed")


def test_private_protocol_rejects_substitution_and_silence() -> None:
    backend = FakeBackend()
    message = _run_with_fake_worker(
        """
'use strict';
const fs=require('fs');
const b=Buffer.alloc(65536); fs.readSync(0,b,0,b.length,null);
process.stdout.write(JSON.stringify({type:'call',id:1,method:'readRange',args:['down'],site:{path:['program',1,'value'],kind:'range',role:'expression'}})+'\\n');
setInterval(()=>{},1000);
""",
        backend,
    )
    require("range direction is unsupported" in message, "down substitution wrong failure")
    require(backend.trace == [], "rejected worker substitution reached backend")

    backend = FakeBackend()
    message = _run_with_fake_worker(
        """
'use strict';
const fs=require('fs');
const b=Buffer.alloc(65536); fs.readSync(0,b,0,b.length,null);
setInterval(()=>{},1000);
""",
        backend,
        timeout=0.2,
    )
    require("timed out" in message, "silent worker did not fail on protocol timeout")
    require(backend.trace == [], "silent worker reached backend")


def test_surface_contains_no_second_language_engine_or_caller_semantics() -> None:
    host_source = (PHYSICAL / "shared_interpreter_host.py").read_text(encoding="utf-8")
    worker_source = (PHYSICAL / "shared_interpreter_worker.js").read_text(encoding="utf-8")
    interpreter_source = (
        ROOT / "plugins/robot_windows/blockly/webeeblocks/interpreter.js"
    ).read_text(encoding="utf-8")
    require("interpreter.js" in worker_source, "worker does not load product interpreter")
    require("Interpreter.validateExecutionBudget(ast)" in worker_source, "worker bypasses shared validation")
    require("validate-bound-program" in host_source + worker_source, "pre-effect validation mode is unavailable")
    require("Interpreter.run(ast, backend," in worker_source, "worker bypasses shared run()")
    for forbidden in ("case 'if'", "case 'repeat'", "statement.kind", "expression.kind"):
        require(forbidden not in worker_source, f"worker duplicates evaluator: {forbidden}")
    for forbidden in ("cflib", "send_packet", "setpoint", "commander"):
        require(forbidden not in host_source.lower(), f"adapter leaked physical authority: {forbidden}")
    for forbidden in ("--ast", "--direction", "--value", "--branch", "--iteration"):
        require(forbidden not in host_source + worker_source, f"caller semantic option: {forbidden}")
    require("module.exports = factory(true)" in interpreter_source, "shared interpreter lost CommonJS")
    require("Interpreter.runSupervised(ast, backend, options)" in worker_source, "supervised worker bypasses shared runtime")
    require("requireMethod(backend,'readRange')" in interpreter_source, "range path changed")


def test_backend_failure_preserves_cause_and_exact_ast_location() -> None:
    from physical_diagnostics import failure_evidence

    class BrokenRange(FakeBackend):
        def readRange(self, direction):
            raise ValueError("range.front raw_mm=8190 firmware_timestamp_ms=314")

    try:
        BoundSharedInterpreter(binding(representative_ast()), BrokenRange()).run()
    except SharedInterpreterHostError as exc:
        evidence = failure_evidence(exc)
        require(evidence["causes"][-1]["type"] == "ValueError", "root exception was masked")
        require("raw_mm=8190" in evidence["causes"][-1]["message"], "sensor fact was masked")
        call = evidence["causes"][0]["call"]
        require(call["method"] == "readRange" and call["id"] == 2, "call correlation was lost")
        require(call["path"] == ["program", 1, "value"], "AST location was lost")
        require(call["role"] == "expression" and call["kind"] == "range", "node identity was lost")
    else:
        raise AssertionError("injected range failure was accepted")


def test_fatal_worker_stderr_and_validation_causes_survive():
    from physical_diagnostics import failure_evidence
    original = subject._WORKER
    with tempfile.TemporaryDirectory() as temp:
        worker = Path(temp) / "fatal.js"
        worker.write_text("process.stderr.write('FATAL sentinel internal loader error'); process.exit(23);", encoding="utf-8")
        subject._WORKER = worker
        try:
            for validate_only in (False, True):
                try:
                    if validate_only:
                        subject.validate_bound_shared_program(binding(representative_ast()))
                    else:
                        BoundSharedInterpreter(binding(representative_ast()), FakeBackend()).run()
                except SharedInterpreterHostError as exc:
                    detail = failure_evidence(exc)["causes"][0]["worker"]
                    require("FATAL sentinel" in detail["stderrTail"], "fatal Node diagnostic discarded")
                    require(not detail["stderrTruncated"], "small fatal stderr incorrectly truncated")
                else:
                    raise AssertionError("fatal worker accepted")
        finally:
            subject._WORKER = original
    ast = representative_ast()
    ast["program"][1]["value"] = {"kind": "arithmetic", "op": "POWER",
                                      "left": {"kind": "number", "value": 1},
                                      "right": {"kind": "number", "value": 2}}
    try:
        subject.validate_bound_shared_program(binding(ast))
    except SharedInterpreterHostError as exc:
        require("unsupported arithmetic operation POWER" in str(exc), "validation cause was masked")
    else:
        raise AssertionError("invalid expression accepted")


def test_large_worker_stderr_is_drained_and_bounded():
    from physical_diagnostics import failure_evidence
    original = subject._WORKER
    with tempfile.TemporaryDirectory() as temp:
        worker = Path(temp) / "noisy.js"
        worker.write_text("process.stderr.write('x'.repeat(200000)+'FATAL tail'); process.exitCode=19;", encoding="utf-8")
        subject._WORKER = worker
        try:
            try:
                BoundSharedInterpreter(binding(representative_ast()), FakeBackend()).run()
            except SharedInterpreterHostError as exc:
                detail = failure_evidence(exc)["causes"][0]["worker"]
                require(detail["stderrTruncated"] and len(detail["stderrTail"]) <= 4096, "unbounded stderr capture")
                require("FATAL tail" in detail["stderrTail"], "stderr pipe stalled before fatal tail")
            else:
                raise AssertionError("noisy failed worker accepted")
        finally:
            subject._WORKER = original


def test_bounded_diagnostics_advertise_truncation():
    from physical_diagnostics import failure_evidence
    error = ValueError("x" * 500)
    for _ in range(15):
        outer = RuntimeError("wrapper")
        outer.__cause__ = error
        error = outer
    require(failure_evidence(error)["causeChainTruncated"], "cause limit was silent")
    require(failure_evidence(ValueError("x" * 500))["causes"][0]["messageTruncated"], "message limit was silent")


def test_shared_budget_counts_expressions_branches_and_terminal_land():
    import subprocess
    script = r"""
const assert = require('assert');
const interpreter = require('./plugins/robot_windows/blockly/webeeblocks/interpreter.js');
const ast = program => ({version:1, semantics:'webeeblocks-ast-v1', program});
const takeoff = {kind:'takeoff',height_m:0.5}, land = {kind:'land'};
const wait = {kind:'wait',seconds:0.1};
assert.equal(interpreter.validateExecutionBudget(ast([takeoff,...Array(998).fill(wait),land])),1000);
assert.throws(()=>interpreter.validateExecutionBudget(ast([takeoff,...Array(999).fill(wait),land])),/budget/);
const choice = {kind:'if',condition:{kind:'compare',op:'LT',left:{kind:'number',value:0},right:{kind:'number',value:1}},then:[wait],else:[]};
assert.equal(interpreter.validateExecutionBudget(ast([takeoff,choice,land])),7);
choice.else=Array(995).fill(wait);
assert.throws(()=>interpreter.validateExecutionBudget(ast([takeoff,choice,land])),/budget/);
"""
    subprocess.run(["node", "-e", script], cwd=ROOT, check=True)


def test_runtime_budget_is_rejected_before_takeoff():
    body = [{"kind": "wait", "seconds": 0.1}]
    for _ in range(3):
        body = [{"kind": "repeat", "count": 20, "body": body}]
    ast = {"version": 1, "semantics": "webeeblocks-ast-v1", "program": [
        {"kind": "takeoff", "height_m": 0.5}, *body, {"kind": "land"}]}
    try:
        subject.validate_bound_shared_program(binding(ast))
    except subject.SharedInterpreterHostError:
        pass
    else:
        raise AssertionError("guaranteed runtime-budget failure admitted before takeoff")


def test_exact_hover_companion_ast_is_executed_by_shared_interpreter() -> None:
    """An unchanged qualification AST must reach the real shared language engine.

    The native Blockly .wbb -> AST equality is checked independently by
    test_physical_hover_project.js. This is an offline fake-backend trace, not
    a Webots flight or a real-device availability/landing qualification.
    """
    import hashlib
    import json

    companion = ROOT / "tools" / "physical" / "hover_range_comparison_ast.json"
    ast = json.loads(companion.read_text(encoding="utf-8"))
    exact = binding(ast)
    require(
        hashlib.sha256(exact.encode("utf-8")).hexdigest()
        == "97bc1460a74f331804e3ea288ee452d52e7a5573920a1bbcc4e225bf941c4aa5",
        "qualification companion AST changed from the selected #157 candidate",
    )

    backend = FakeBackend()
    result = BoundSharedInterpreter(exact, backend).run()
    require(
        backend.trace == [
            ("takeoff", 0.5),
            ("wait", 1),
            ("readRange", "front"),
            ("land",),
        ],
        f"exact hover interpreter effects or sensor count changed: {backend.trace!r}",
    )
    require(
        result.variables == {"distance": 0.8},
        f"exact hover sensor assignment was not interpreted: {result.variables!r}",
    )

    class UnavailableFront(FakeBackend):
        def readRange(self, direction):
            self.trace.append(("readRange", direction))
            return float("nan")

    unavailable = UnavailableFront()
    try:
        BoundSharedInterpreter(exact, unavailable).run()
    except SharedInterpreterHostError as exc:
        require("range result" in str(exc),
                "unavailable front sample failed for an unrelated reason")
    else:
        raise AssertionError("unavailable front sample was accepted")
    require(
        unavailable.trace == [
            ("takeoff", 0.5),
            ("wait", 1),
            ("readRange", "front"),
        ],
        "shared interpreter continued to ordinary landing after invalid sensor data",
    )


def test_prepared_worker_exact_one_shot_and_abandonment():
    from unittest.mock import patch
    exact = binding(representative_ast())
    backend = FakeBackend()
    prepared = subject.PreparedSharedProgram(exact)
    try:
        # Same actual child, already validated but no semantic or physical
        # invocation until the single continuation. No Popen allowed now.
        prepared.assert_ready()
        require(not backend.trace, "prepared interpreter executed early")
        with patch.object(subject.subprocess, "Popen", side_effect=AssertionError("airborne launch")):
            result = BoundSharedInterpreter(
                exact, backend, safety_evidence=prepared.safety_evidence
            ).run(prepared=prepared)
        require(result.variables == {"distance-é": 0.8}, "prepared execution changed semantics")
        require(backend.trace[0] == ("takeoff", 0.8) and backend.trace[-1] == ("land",),
                "prepared execution lost causal trace")
        require(prepared._io.process.poll() == 0, "prepared child not reaped")
        try:
            prepared.assert_ready()
        except SharedInterpreterHostError:
            pass
        else:
            raise AssertionError("completed worker was reusable")
    finally:
        prepared.close()

    for mismatch in ("proof", "guard", "closed"):
        prepared = subject.PreparedSharedProgram(exact)
        backend = FakeBackend()
        try:
            safety = prepared.safety_evidence
            if mismatch == "proof":
                safety = subject.validate_bound_dynamic_program(exact)
            if mismatch == "closed":
                prepared.close()
            try:
                BoundSharedInterpreter(exact, backend, safety_evidence=safety).run(
                    prepared=prepared, assert_run_open=(lambda: None) if mismatch == "guard" else None)
            except SharedInterpreterHostError:
                pass
            else:
                raise AssertionError("prepared worker accepted " + mismatch)
            require(not backend.trace, "prepared binding mismatch dispatched backend")
        finally:
            prepared.close()
        require(prepared._io.process.poll() is not None, "abandoned worker not reaped")

    # A late ground Popen return after caller cancellation may not authorize
    # reset/takeoff; the child is reaped before preparation can succeed.
    cancelled = False
    children = []
    real_popen = subject.subprocess.Popen
    def guard():
        if cancelled:
            raise RuntimeError("cancelled during ground launch")
    def late_launch(*args, **kwargs):
        nonlocal cancelled
        process = real_popen(*args, **kwargs)
        children.append(process)
        cancelled = True
        return process
    with patch.object(subject.subprocess, "Popen", late_launch):
        try:
            subject.PreparedSharedProgram(exact, assert_run_open=guard)
        except RuntimeError as exc:
            require("cancelled during ground launch" in str(exc), "wrong launch cancellation")
        else:
            raise AssertionError("cancelled ground preparation accepted")
    require(len(children) == 1 and children[0].poll() is not None,
            "late ground child not reaped")


def test_prepared_worker_rejects_rebinding_message():
    exact = binding(representative_ast())
    # Real wire protocol without a trusted backend; wrong continuation must
    # produce an explicit failure, never an RPC.
    for op in ("prepare-bound-program", "prepare-supervised-program"):
        with subject._worker_session(lambda: None, "could not launch test") as io:
            io.write({"op": op, "astBinding": exact})
            require(io.read() == {"type": "validated", "ok": True}, "ground validation failed")
            io.write({"op": "execute-prepared-program", "astBinding": exact})
            message = io.read()
            require(message.get("type") == "done" and message.get("ok") is False,
                    "worker accepted a second AST or emitted RPC")
            require(io.wait_exit() != 0, "invalid continuation exited successfully")


def test_computed_horizontal_requires_exact_supervised_profile():
    exact = binding({
        "version": 1, "semantics": "webeeblocks-ast-v1",
        "program": [{"kind": "takeoff", "height_m": 0.8},
                    {"kind": "move", "direction": "left", "distance_m":
                     {"kind": "number", "value": 0.3}},
                    {"kind": "land"}],
    })
    for startup in (
        {"op": "run-bound-program", "astBinding": exact},
        {"op": "validate-bound-program", "astBinding": exact},
        {"op": "prepare-bound-program", "astBinding": exact},
        {"op": "prepare-supervised-program", "astBinding": exact},
        {"op": "prepare-supervised-program", "astBinding": exact, "profileId": "reactive-obstacle-v2"},
        {"op": "prepare-supervised-program", "astBinding": exact,
         "profileId": "progression-grand-prix-a4-v1", "motionBounds": {}},
    ):
        with subject._worker_session(lambda: None, "could not launch test") as io:
            io.write(startup)
            message = io.read()
            require(message.get("type") == "done" and message.get("ok") is False,
                    "unbound computed motion reached validation or backend")
            require(io.wait_exit() != 0, "unbound computed motion exited successfully")

    with subject._worker_session(lambda: None, "could not launch test") as io:
        io.write({"op": "prepare-supervised-program", "astBinding": exact,
                  "profileId": "progression-grand-prix-a4-v1"})
        require(io.read() == {"type": "validated", "ok": True}, "canonical profile refused")
        io.write({"op": "execute-prepared-program", "profileId": "progression-grand-prix-a8-v1"})
        message = io.read()
        require(message.get("type") == "done" and message.get("ok") is False,
                "worker accepted profile substitution")
        require(io.wait_exit() != 0, "profile substitution exited successfully")


def test_call_without_expression_still_requires_exact_supervised_profile():
    exact = binding({
        "version": 1, "semantics": "webeeblocks-ast-v1",
        "program": [{"kind": "takeoff", "height_m": 0.8},
                    {"kind": "call", "name": "empty", "body": []},
                    {"kind": "land"}],
    })
    for startup in (
        {"op": "run-bound-program", "astBinding": exact},
        {"op": "validate-bound-program", "astBinding": exact},
        {"op": "prepare-bound-program", "astBinding": exact},
        {"op": "prepare-supervised-program", "astBinding": exact},
        {"op": "prepare-supervised-program", "astBinding": exact,
         "profileId": "progression-grand-prix-a6-v1"},
        {"op": "prepare-supervised-program", "astBinding": exact,
         "profileId": "unknown"},
    ):
        with subject._worker_session(lambda: None, "could not launch test") as io:
            io.write(startup)
            message = io.read()
            require(message.get("type") == "done" and message.get("ok") is False,
                    "unbound procedure reached validation or backend")
            require(io.wait_exit() != 0, "unbound procedure exited successfully")
    for profile in ("progression-grand-prix-a7-v1", "progression-grand-prix-route-v2"):
        with subject._worker_session(lambda: None, "could not launch test") as io:
            io.write({"op": "prepare-supervised-program", "astBinding": exact, "profileId": profile})
            require(io.read() == {"type": "validated", "ok": True}, "canonical procedure profile refused")
            io.write({"op": "execute-prepared-program", "profileId": "progression-grand-prix-a6-v1"})
            message = io.read()
            require(message.get("type") == "done" and message.get("ok") is False,
                    "procedure continuation accepted profile substitution")
            require(io.wait_exit() != 0, "procedure substitution exited successfully")


def main() -> int:
    test_prepared_worker_exact_one_shot_and_abandonment()
    test_prepared_worker_rejects_rebinding_message()
    test_computed_horizontal_requires_exact_supervised_profile()
    test_call_without_expression_still_requires_exact_supervised_profile()
    test_exact_hover_companion_ast_is_executed_by_shared_interpreter()
    test_runtime_budget_is_rejected_before_takeoff()
    test_shared_budget_counts_expressions_branches_and_terminal_land()
    test_fatal_worker_stderr_and_validation_causes_survive()
    test_bounded_diagnostics_advertise_truncation()
    test_large_worker_stderr_is_drained_and_bounded()
    test_real_shared_interpreter_owns_control_flow_and_sensor_demand()
    test_validation_only_preflight_reuses_shared_language_contract_before_effect()
    test_backend_capabilities_are_validated_before_causal_effect()
    test_dynamic_safety_and_language_validation_precede_backend_use()
    test_range_data_and_backend_failure_fail_closed()
    test_backend_failure_preserves_cause_and_exact_ast_location()
    test_private_protocol_rejects_substitution_and_silence()
    test_surface_contains_no_second_language_engine_or_caller_semantics()
    print(
        "PASS exact teacher-bound AST executes through the existing shared Runtime interpreter "
        "with backend-free pre-effect language validation, host-owned control flow/sensor demand "
        "and a fail-closed private backend protocol"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
