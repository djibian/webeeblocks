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
    profile_id = "reactive-obstacle-v2"
    motion_case = mode.removeprefix("motion-") if mode.startswith("motion-") else None
    procedure_case = mode.removeprefix("procedure-") if mode.startswith("procedure-") else None
    motion_ground_error = None
    motion_run_error = None
    expected_moves = [("dynamic-move", "left", 0.3, "epoch-after")]
    expected_ranges = 1
    expected_vertical = []
    expected_variables = {}
    ground_no_worker = False
    if motion_case is not None or procedure_case is not None:
        assert dynamic_run
        from high_level_semantics import body_relative_move
        # The transport fixture has no numeric guard of its own. Preserve
        # the real semantic guard before counting a fake horizontal effect.
        original_move = dynamic.FakeDynamicTransport.send_horizontal_move
        def guarded_move(self, **kwargs):
            body_relative_move(kwargs["direction"], kwargs["distance_m"], 0.0)
            return original_move(self, **kwargs)
        dynamic.FakeDynamicTransport.send_horizontal_move = guarded_move
        profile_id = "progression-grand-prix-a4-v1"
        operand = {"kind": "arithmetic", "op": "MINUS",
                   "left": {"kind": "range", "direction": "front", "unit": "m"},
                   "right": {"kind": "number", "value": 0.2}}
        direction = "left"
        if procedure_case is not None:
            profile_id = "progression-grand-prix-a7-v1"
            dynamic.RANGE_VALUE = 0.5
        elif motion_case == "profile-max":
            dynamic.RANGE_VALUE = 1.0
            motion_run_error = "out-of-bounds distance_m"
        elif motion_case == "profile-epsilon":
            dynamic.RANGE_VALUE = 0.8000000002
            motion_run_error = "out-of-bounds distance_m"
        elif motion_case in ("profile-rounding", "profile-within"):
            dynamic.RANGE_VALUE = 0.8 if motion_case == "profile-rounding" else 0.80000000005
            expected_moves = [("dynamic-move", "left", dynamic.RANGE_VALUE - 0.2, "epoch-after")]
        elif motion_case == "forward-rounding":
            direction = "forward"
            dynamic.RANGE_VALUE = 2.1
            expected_moves = [("dynamic-move", "forward", dynamic.RANGE_VALUE - 0.2, "epoch-after")]
        elif motion_case == "physical-min-rounding":
            dynamic.RANGE_VALUE = 0.3
            motion_run_error = "distance_m out of"
        elif motion_case == "physical-min":
            dynamic.RANGE_VALUE = 0.25
            motion_run_error = "distance_m out of"
        elif motion_case == "zero":
            dynamic.RANGE_VALUE = 0.2
            motion_run_error = "out-of-bounds distance_m"
        elif motion_case == "range-failure":
            dynamic.RANGE_FAIL = True
            motion_run_error = "injected fresh range failure"
        elif motion_case == "string" or motion_case == "bool":
            operand["right"]["value"] = "0.2" if motion_case == "string" else True
            motion_ground_error = "number must be a finite number"
        elif motion_case == "invalid-op":
            operand["op"] = ["MINUS"]
            motion_ground_error = "unsupported arithmetic operation"
        elif motion_case == "invalid-unit":
            operand["left"]["unit"] = "cm"
            motion_ground_error = "unsupported range expression"
        elif motion_case == "forbidden-range":
            operand["left"]["direction"] = "up"
            motion_ground_error = "range capability unavailable in profile"
        elif motion_case == "unassigned":
            operand["right"] = {"kind": "variable_get", "variable": {"id": "x", "name": "x"}}
            motion_ground_error = "variable read before assignment"
        elif motion_case == "wrong-profile":
            profile_id = "progression-grand-prix-a3-v1"
            motion_ground_error = "canonical A4-A8 profile"
        elif motion_case == "unknown-profile":
            profile_id = "unknown"
            motion_ground_error = "canonical A4-A8 profile"
        elif motion_case == "divide-zero":
            operand["op"] = "DIVIDE"
            operand["right"]["value"] = 0
            motion_run_error = "division by zero"
        elif motion_case == "boolean-result":
            operand["kind"] = "compare"
            operand["op"] = "GT"
            motion_run_error = "invalid distance_m"
        elif motion_case in ("finite", "parent"):
            dynamic.RANGE_VALUE = 0.5
            if motion_case == "parent":
                motion_ground_error = "distance_m must be a finite number"
                ground_no_worker = True
        elif motion_case == "range-deadline":
            dynamic.RANGE_VALUE = 0.5
            real_range = dynamic.FakeRangeObserver.read
            def expire_after_sensor(observer):
                observation = real_range(observer)
                clock.now = 210
                return observation
            dynamic.FakeRangeObserver.read = expire_after_sensor
            motion_run_error = "mission deadline reached"
        else:
            raise ValueError(mode)
        ast["program"] = [
            {"kind": "takeoff", "height_m": 0.8},
            {"kind": "move", "direction": direction, "distance_m": operand},
            {"kind": "land"},
        ]
        if procedure_case is not None:
            def call(name, *body):
                return {"kind": "call", "name": name, "body": list(body)}
            variable = {"id": "x", "name": "x"}
            assign = {"kind": "set_variable", "variable": variable, "value": operand}
            move = {"kind": "move", "direction": "left",
                    "distance_m": {"kind": "variable_get", "variable": variable}}
            down = {"kind": "vertical", "direction": "down", "distance_m": 0.2}
            up = {"kind": "vertical", "direction": "up", "distance_m": 0.2}
            traverse = call("traverse", call("inside", move), down, up)
            body = [call("measure", assign), traverse, traverse]
            height = 0.8
            for _ in range(2):
                height -= 0.2
                expected_vertical.append(("dynamic-vertical", "down", 0.2, height, "epoch-after"))
                height += 0.2
                expected_vertical.append(("dynamic-vertical", "up", 0.2, height, "epoch-after"))
            expected_moves *= 2
            expected_variables = {"x": 0.3}
            if procedure_case in ("literal-a7", "literal-a6", "unknown", "bad-name"):
                # No computed movement: canonical profile must still be checked.
                body = [call("literal", {"kind": "move", "direction": "left", "distance_m": 0.3})]
                expected_moves = expected_moves[:1]
                expected_ranges = 0
                expected_vertical = []
                expected_variables = {}
                if procedure_case == "literal-a6":
                    profile_id = "progression-grand-prix-a6-v1"
                    motion_ground_error = "AST statement forbidden by profile: call"
                elif procedure_case == "unknown":
                    profile_id = "unknown"
                    motion_ground_error = "canonical A4-A8 profile"
                elif procedure_case == "bad-name":
                    body[0]["name"] = ""
                    motion_ground_error = "invalid procedure name"
            elif procedure_case == "parent":
                motion_ground_error = "unsupported dynamic physical statement kind: call"
                ground_no_worker = True
            elif procedure_case == "unassigned":
                body = [traverse]
                motion_ground_error = "variable read before assignment"
            elif procedure_case == "envelope":
                body = [call("excursion", {"kind": "vertical", "direction": "up", "distance_m": 0.8})]
                motion_ground_error = "nominal-altitude bounds"
                ground_no_worker = True
            elif procedure_case == "nested-land":
                body = [call("landing", {"kind": "land"})]
                motion_ground_error = "takeoff and land are only allowed at top-level boundaries"
                ground_no_worker = True
            elif procedure_case.startswith("loop-"):
                case = procedure_case[5:]
                expected_vertical = []
                expected_variables = {}
                until = case in ("until", "zero")
                loop = {"kind": "while", "mode": "UNTIL" if until else "WHILE",
                        "max_iterations": 2, "condition": {"kind": "compare", "op": "GT",
                        "left": operand["left"], "right": {"kind": "number", "value": 0.4}},
                        "body": [dict(move, distance_m=0.3)]}
                body = [call("loop", loop)]
                if case in ("while", "until", "limit"):
                    values = iter({"while": [0.5, 0.5, 0.3], "until": [0.3, 0.3, 0.5],
                                   "limit": [0.5, 0.5, 0.5]}[case])
                    real_range = dynamic.FakeRangeObserver.read
                    def scripted_range(observer):
                        dynamic.RANGE_VALUE = next(values)
                        return real_range(observer)
                    dynamic.FakeRangeObserver.read = scripted_range
                    expected_ranges = 3
                    if case == "limit":
                        motion_run_error = "conditional loop iteration limit exceeded"
                elif case == "zero":
                    expected_moves = []
                    body = [loop]
                elif case == "a6":
                    profile_id = "progression-grand-prix-a6-v1"
                    body = [loop]
                    motion_ground_error = "AST statement forbidden by profile: while"
                elif case == "vertical":
                    loop["body"] = [call("compensated", up, up, up, up, down, down, down, down)]
                    motion_ground_error = "nominal-altitude bounds"
                    ground_no_worker = True
                elif case == "failure":
                    dynamic.RANGE_FAIL = True
                    motion_run_error = "injected fresh range failure"
                elif case == "deadline":
                    real_range = dynamic.FakeRangeObserver.read
                    def expire_in_condition(observer):
                        observation = real_range(observer)
                        clock.now = 210
                        return observation
                    dynamic.FakeRangeObserver.read = expire_in_condition
                    motion_run_error = "mission deadline reached"
                else:
                    raise ValueError(mode)
            elif procedure_case == "range-failure":
                dynamic.RANGE_FAIL = True
                motion_run_error = "injected fresh range failure"
            elif procedure_case == "range-deadline":
                real_range = dynamic.FakeRangeObserver.read
                def expire_after_sensor(observer):
                    observation = real_range(observer)
                    clock.now = 210
                    return observation
                dynamic.FakeRangeObserver.read = expire_after_sensor
                motion_run_error = "mission deadline reached"
            elif procedure_case != "finite":
                raise ValueError(mode)
            ast["program"][1:-1] = body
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
    if mode.startswith("compute-"):
        assert dynamic_run
        ast["program"].pop(1)
    if dynamic_run and motion_case is None and procedure_case is None:
        ast["program"].insert(1, {
            "kind": "set_variable", "variable": {"id": "x", "name": "x"},
            "value": {"kind": "number", "value": 1},
        })
    if mode.startswith("budget-") or mode == "proof-budget-finite":
        assert dynamic_run
        from budget_probe import budget_ast, invalid_budget_ast, proof_budget_ast
        if mode == "proof-budget-finite":
            ast = proof_budget_ast()
        else:
            ast = budget_ast() if mode == "budget-finite" else invalid_budget_ast(mode.removeprefix("budget-"))
    if mode == "boundary-finite":
        assert dynamic_run
        ast["program"] = [
            {"kind": "takeoff", "height_m": 0.9},
            {"kind": "repeat", "count": 7, "body": [
                {"kind": "vertical", "direction": "down", "distance_m": 0.1},
            ]},
            {"kind": "land"},
        ]
    if mode in ("worker-pipe", "worker-kill-fail"):
        assert dynamic_run
        ast["program"][1:1] = [
            {"kind": "set_variable", "variable": {"id": "x", "name": "x"},
             "value": {"kind": "number", "value": i}} for i in range(60)]


    composition_entered = Event()
    release_composition = Event()
    composition_airborne = []
    if mode in ("composition-epoch", "composition-epoch-change"):
        assert dynamic_run
        color_ready = Event()
        original_color = dynamic.FakeColorTransport.__init__
        original_epoch = base.FakeSession.read_connection_epoch

        def observe_color(self, **kwargs):
            original_color(self, **kwargs)
            color_ready.set()

        def hold_composition_epoch(self):
            caller = sys._getframe(1).f_code.co_name
            if (color_ready.is_set() and not composition_airborne
                    and caller in ("_activate_prepared_dynamic_run", "prepare_inflight")):
                composition_airborne.append(("transport-send", "epoch-after") in base.EVENTS)
                composition_entered.set()
                if mode == "composition-epoch-change":
                    return "foreign-epoch"
                assert release_composition.wait(3), "test must release epoch read"
            return original_epoch(self)

        dynamic.FakeColorTransport.__init__ = observe_color
        base.FakeSession.read_connection_epoch = hold_composition_epoch

    if mode == "proof-handoff":
        # The owner is now composed on the ground. Keep the same expired
        # handoff oracle, injecting after causal takeoff instead of color.
        assert dynamic_run
        original_takeoff = base.FakeTransportBase.send_from_authorized_ast
        def expire_before_handoff(self):
            result = original_takeoff(self)
            clock.now = 210
            return result
        base.FakeTransportBase.send_from_authorized_ast = expire_before_handoff

    close_entered = Event()
    release_close = Event()
    close_airborne = []
    if mode in ("teacher-close-eof", "teacher-close-failure"):
        original_close = base.FakeTeacherChannel.close
        def close(self):
            close_airborne.append(("transport-send", "epoch-after") in base.EVENTS)
            close_entered.set()
            if mode == "teacher-close-failure":
                raise RuntimeError("injected teacher channel close failure")
            assert release_close.wait(3), "test must release teacher close"
            return original_close(self)
        base.FakeTeacherChannel.close = close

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

    # Instrument the actual process launch before staging. For worker stalls,
    # preload a test-only hook into the real worker; it validates the exact
    # program and reports readiness, then refuses to read any further input.
    worker_stall = mode in ("worker", "worker-pipe", "worker-kill-fail")
    temp = tempfile.TemporaryDirectory()
    marker = Path(temp.name) / "started"
    preload = Path(temp.name) / "stall.js"
    preload.write_text(
        "const fs=require('fs');const orig=process.stdout.write.bind(process.stdout);"
        "process.stdout.write=(chunk,...rest)=>{"
        "if(JSON.parse(String(chunk)).type==='validated'){"
        "fs.writeSync(1,chunk);fs.writeFileSync(" + json.dumps(str(marker)) +
        ",'yes');for(;;){}}return orig(chunk,...rest);};", encoding="utf-8")
    if mode.startswith("compute-"):
        interpreter_path = ROOT / "plugins/robot_windows/blockly/webeeblocks/interpreter.js"
        inject = (
            "const fs=require('fs');const I=require(" + json.dumps(str(interpreter_path)) +
            ");const key=I.runSupervised?'runSupervised':'run';const orig=I[key];I[key]=(ast,backend,options)=>{"
            "const before=options.hooks.beforeStep;options.hooks.beforeStep=async c=>{"
            "if(c.node.kind==='set_variable'&&c.role==='statement'){"
            "fs.writeFileSync(" + json.dumps(str(marker)) + ",'yes');"
        )
        if mode == "compute-finite":
            inject += "const t=Date.now();while(Date.now()-t<2400){}"
        elif mode == "compute-partial":
            inject += "fs.writeSync(1,'{');for(;;){}"
        else:
            inject += "for(;;){}"
        inject += "}return before(c);};return orig(ast,backend,options);};"
        preload.write_text(inject, encoding="utf-8")

    processes = []
    launches = []
    continuation_read = Event()
    real_read = shared_interpreter_host._WorkerIO.read
    results = []
    real_run = shared_interpreter_host.BoundSharedInterpreter.run

    def observe_run(interpreter, **kwargs):
        result = real_run(interpreter, **kwargs)
        results.append(result)
        return result

    def observe_read(io):
        if worker_stall and ("transport-send", "epoch-after") in base.EVENTS:
            continuation_read.set()
        return real_read(io)

    real_popen = shared_interpreter_host.subprocess.Popen
    ground_launch_entered = Event()
    release_ground_launch = Event()

    def launch(args, **kwargs):
        launches.append(("transport-send", "epoch-after") in base.EVENTS)
        if mode == "prepared-ground-eof":
            ground_launch_entered.set()
            assert release_ground_launch.wait(2), "test must release delayed ground launch"
        if worker_stall or mode.startswith("compute-"):
            args = [args[0], "-r", str(preload), *args[1:]]
        process = real_popen(args, **kwargs)
        processes.append((process, process.kill))
        return process

    if mode in ("prepared-refusal", "prepared-dead"):
        real_decision = base.FakeTeacherChannel.receive_authorization_for_binding
        def decision(self, authorizer, binding):
            assert len(processes) == 1
            if mode == "prepared-refusal":
                raise RuntimeError("injected teacher refusal")
            receipt = real_decision(self, authorizer, binding)
            process, kill = processes[0]
            kill()
            process.wait(timeout=2)
            return receipt
        base.FakeTeacherChannel.receive_authorization_for_binding = decision

    if mode == "prepared-dead-after-takeoff":
        original_takeoff = base.FakeTransportBase.send_from_authorized_ast
        def die_after_takeoff(self):
            result = original_takeoff(self)
            process, kill = processes[0]
            kill()
            process.wait(timeout=2)
            return result
        base.FakeTransportBase.send_from_authorized_ast = die_after_takeoff

    thread = Thread(target=run_host, daemon=True)
    with patch.object(caller_lifetime, "CallerLifetime", make_lifetime), \
         patch.object(base.activation, "_execute_exact_wait", expire_during_wait), \
         patch.object(dynamic_run_activation, "_execute_exact_wait", expire_during_wait), \
         patch.object(physical_dynamic_preflight, "_validate_sequence", proof_once), \
         patch.object(physical_run_dispatch, "activate_validated_dynamic_run", observe_handoff), \
         patch.object(shared_interpreter_host.subprocess, "Popen", launch), \
         patch.object(shared_interpreter_host._WorkerIO, "read", observe_read), \
         patch.object(shared_interpreter_host.BoundSharedInterpreter, "run", observe_run), \
         redirect_stderr(diagnostics):
        thread.start()
        try:
            with os.fdopen(browser_read, "r", encoding="utf-8") as stream:
                assert json.loads(stream.readline())["executionAuthority"] is False
            send_line(caller_peer, {
                "op": "validate-run-context", "requestId": "validate",
                "profileId": profile_id,
                "astBinding": json.dumps(ast, sort_keys=True, separators=(",", ":")),
                "connectionEpoch": "epoch-before",
            })
            if not response_stall or partial_reply:
                assert read_line(caller_stream)["ok"] is True
            if mode == "teacher-close-eof":
                assert close_entered.wait(1), "teacher close not reached"
                caller_peer.shutdown(socket.SHUT_WR)
                assert observed[0]._closed.wait(1)
                assert observed[0].close_reason == "caller EOF"
                release_close.set()
                thread.join(3)
                assert not thread.is_alive() and "error" not in outcome, outcome
                assert len(processes) == 1 and processes[0][0].poll() is not None
                assert close_airborne == [False], ("teacher close retained flying owner", close_airborne)
                assert not owner_ready.is_set() and not base.ACTIVATION_COMPLETED.is_set()
                assert not any(isinstance(e, tuple) and e[0] in
                               ("transport-send", "terminal-land", "dynamic-land")
                               for e in base.EVENTS)
                assert sum(isinstance(e, tuple) and e[0] == "teacher-close" for e in base.EVENTS) == 1
                assert base.EVENTS.count("watchdog-stop") == 1
                temp.cleanup()
                print("PASS one teacher close on ground; retained close + EOF prevents departure")
                return

            if mode == "prepared-ground-eof":
                assert dynamic_run and ground_launch_entered.wait(1)
                caller_peer.shutdown(socket.SHUT_WR)
                assert observed[0]._closed.wait(1)
                assert observed[0].close_reason == "caller EOF"
                release_ground_launch.set()
                thread.join(3)
                assert not thread.is_alive() and "error" not in outcome, outcome
                assert len(processes) == 1 and processes[0][0].poll() is not None
                assert not owner_ready.is_set() and not base.ACTIVATION_COMPLETED.is_set()
                assert "power-cycle" not in base.EVENTS
                assert not any(isinstance(e, tuple) and e[0] in
                               ("transport-send", "terminal-land", "dynamic-land")
                               for e in base.EVENTS)
                temp.cleanup()
                print("PASS cancelled delayed ground launch: reaped, no reset, takeoff or owner")
                return

            if mode == "composition-epoch":
                assert composition_entered.wait(1), "final composition epoch read not reached"
                caller_peer.shutdown(socket.SHUT_WR)
                assert observed[0]._closed.wait(1)
                assert observed[0].close_reason == "caller EOF"
                # Release even on the parent contrast; it must not be left
                # with a retained fake active session.
                release_composition.set()
                thread.join(3)
                assert not thread.is_alive() and "error" not in outcome, outcome
                assert len(processes) == 1 and processes[0][0].poll() is not None
                assert composition_airborne == [False], (
                    "composition epoch read still holds flying owner", composition_airborne)
                assert not owner_ready.is_set() and not base.ACTIVATION_COMPLETED.is_set()
                assert not any(isinstance(e, tuple) and e[0] in
                               ("transport-send", "terminal-land", "dynamic-land")
                               for e in base.EVENTS)
                assert sum(isinstance(e, tuple) and e[0] == "teacher-close" for e in base.EVENTS) == 1
                assert base.EVENTS.count("watchdog-stop") == 1
                temp.cleanup()
                print("PASS retained composition epoch read on ground, EOF -> no departure, receipt and watchdog closed")
                return

            if mode == "prepared-dead-after-takeoff":
                send_line(caller_peer, {"op": "execute-next-inflight", "requestId": "step"})
                reply = read_line(caller_stream)
                assert reply["ok"] is False
                caller_peer.shutdown(socket.SHUT_WR)
                thread.join(3)
                assert not thread.is_alive() and "error" not in outcome, outcome
                assert len(processes) == 1 and processes[0][0].poll() is not None
                assert not owner_ready.is_set() and base.ACTIVATION_COMPLETED.is_set()
                events = base.EVENTS
                assert events.count(("transport-send", "epoch-after")) == 1
                revoked = [i for i,e in enumerate(events) if isinstance(e, tuple) and e[0] == "teacher-close"]
                lands = [i for i,e in enumerate(events) if isinstance(e, tuple) and e[0] in ("terminal-land","dynamic-land")]
                assert len(revoked) == len(lands) == 1
                assert events.count("watchdog-stop") == 1
                assert revoked[0] < lands[0] < events.index("watchdog-stop")
                temp.cleanup()
                print("PASS dead prepared worker after causal takeoff -> exactly one eligible recovery, no owner")
                return

            if mode in ("prepared-refusal", "prepared-dead", "composition-epoch-change", "teacher-close-failure"):
                send_line(caller_peer, {"op": "execute-next-inflight", "requestId": "step"})
                reply = read_line(caller_stream)
                assert reply["ok"] is False
                caller_peer.shutdown(socket.SHUT_WR)
                thread.join(3)
                assert not thread.is_alive() and "error" not in outcome, outcome
                assert len(processes) == 1 and processes[0][0].poll() is not None
                assert not owner_ready.is_set() and not base.ACTIVATION_COMPLETED.is_set()
                assert not any(isinstance(e, tuple) and e[0] in
                               ("transport-send", "terminal-land", "dynamic-land")
                               for e in base.EVENTS)
                if mode in ("prepared-dead", "composition-epoch-change", "teacher-close-failure"):
                    assert sum(isinstance(e, tuple) and e[0] == "teacher-close" for e in base.EVENTS) == 1
                    assert base.EVENTS.count("watchdog-stop") == 1
                if mode == "teacher-close-failure":
                    assert close_airborne == [False], close_airborne
                if mode == "composition-epoch-change":
                    assert composition_airborne == [False]
                    assert any("not bound to the exact active host epoch" in
                               item.get("message", "") for item in reply["diagnostic"]["causes"])
                temp.cleanup()
                print("PASS", mode, "reaped/no takeoff or owner")
                return

            if motion_case is not None or procedure_case is not None:
                send_line(caller_peer, {"op": "execute-next-inflight", "requestId": "step"})
                reason = motion_ground_error or motion_run_error
                deadline_case = "range-deadline" in (motion_case, procedure_case) or procedure_case == "loop-deadline"
                if deadline_case:
                    # Closing the mission also closes ordinary response delivery.
                    thread.join(3)
                    assert observed[0].close_reason == "mission deadline reached"
                else:
                    reply = read_line(caller_stream)
                if reason and not deadline_case:
                    assert reply["ok"] is False, reply
                    assert any(reason in item["message"] for item in reply["diagnostic"]["causes"]), reply
                elif not reason:
                    assert reply["ok"] is True, reply
                    if procedure_case is not None:
                        # The same exact activated program is still one-shot.
                        send_line(caller_peer, {"op": "execute-next-inflight", "requestId": "repeat"})
                        assert read_line(caller_stream)["ok"] is False
                caller_peer.shutdown(socket.SHUT_WR)
                thread.join(3)
                assert not thread.is_alive() and "error" not in outcome, outcome
                assert len(processes) == (0 if ground_no_worker else 1)
                assert all(process.poll() is not None for process, _ in processes)
                assert launches == ([] if ground_no_worker else [False]) and proofs == [False], (launches, proofs)
                events = base.EVENTS
                moves = [e for e in events if isinstance(e, tuple) and e[0] == "dynamic-move"]
                verticals = [e for e in events if isinstance(e, tuple) and e[0] == "dynamic-vertical"]
                lands = [i for i,e in enumerate(events) if isinstance(e, tuple) and e[0] in ("dynamic-land","terminal-land")]
                revoked = [i for i,e in enumerate(events) if isinstance(e, tuple) and e[0] == "teacher-close"]
                if motion_ground_error:
                    assert not owner_ready.is_set() and not results
                    assert "power-cycle" not in events and not lands and not moves and not verticals
                    assert ("transport-send", "epoch-after") not in events
                else:
                    assert owner_ready.is_set()
                    assert events.count(("transport-send", "epoch-after")) == 1
                    assert len(lands) == len(revoked) == 1 and events.count("watchdog-stop") == 1
                    assert events.count(("dynamic-range-read", "front")) == expected_ranges
                    if motion_run_error:
                        assert moves == (expected_moves if procedure_case == "loop-limit" else [])
                        assert not verticals and not results
                        assert revoked[0] < lands[0] < events.index("watchdog-stop"), events
                    else:
                        assert moves == expected_moves, moves
                        assert verticals == expected_vertical, verticals
                        assert len(results) == 1 and results[0].remaining_budget is None
                        assert results[0].variables == expected_variables
                        assert lands[0] < revoked[0] < events.index("watchdog-stop"), events
                temp.cleanup()
                print("PASS whole host", mode, reason or f"exact moves {expected_moves}, ordinary LAND")
                return

            if mode in ("budget-structure","budget-envelope"):
                send_line(caller_peer, {"op": "execute-next-inflight", "requestId": "step"})
                reply = read_line(caller_stream)
                assert reply["ok"] is False, reply
                reason = "variable read before assignment" if mode == "budget-structure" else "nominal-altitude bounds"
                assert any(reason in cause["message"] for cause in reply["diagnostic"]["causes"]), reply
                caller_peer.shutdown(socket.SHUT_WR)
                thread.join(3)
                assert not thread.is_alive() and "error" not in outcome, outcome
                assert not results and not owner_ready.is_set() and not base.ACTIVATION_COMPLETED.is_set()
                assert "power-cycle" not in base.EVENTS
                assert not any(isinstance(e, tuple) and e[0] in ("transport-send","dynamic-land","terminal-land") for e in base.EVENTS)
                assert len(processes) == (1 if mode == "budget-structure" else 0)
                assert all(p.poll() is not None for p,_ in processes)
                temp.cleanup()
                print("PASS whole host", mode, "refused before reset or takeoff")
                return

            if mode in ("budget-finite", "proof-budget-finite", "boundary-finite"):
                send_line(caller_peer, {"op": "execute-next-inflight", "requestId": "step"})
                reply = read_line(caller_stream)
                assert reply["ok"] is True, ("finite program refused", reply)
                expected_x = 16000 if mode == "proof-budget-finite" else 400
                expected_variables = {} if mode == "boundary-finite" else {"x": expected_x}
                assert len(results) == 1 and results[0].variables == expected_variables, results
                assert results[0].remaining_budget is None
                assert owner_ready.is_set() and observed[0].close_reason is None
                caller_peer.shutdown(socket.SHUT_WR)
                thread.join(3)
                assert not thread.is_alive() and "error" not in outcome, outcome
                assert launches == [False] and processes[0][0].poll() == 0
                assert proofs == [False], proofs
                events = base.EVENTS
                assert events.count(("transport-send", "epoch-after")) == 1
                lands = [i for i,e in enumerate(events) if isinstance(e, tuple) and e[0] in ("terminal-land","dynamic-land")]
                revoked = [i for i,e in enumerate(events) if isinstance(e, tuple) and e[0]=="teacher-close"]
                assert len(lands) == len(revoked) == 1 and events.count("watchdog-stop") == 1
                assert events[lands[0]][0] == "dynamic-land"
                assert lands[0] < revoked[0] < events.index("watchdog-stop"), events
                if mode == "boundary-finite":
                    height = 0.9
                    expected = []
                    for _ in range(7):
                        height -= 0.1
                        expected.append(("dynamic-vertical", "down", 0.1, height, "epoch-after"))
                    actual = [e for e in events if isinstance(e, tuple) and e[0] == "dynamic-vertical"]
                    assert actual == expected, actual
                    assert events[lands[0]] == ("dynamic-land", height, "epoch-after")
                    print(f"PASS boundary AST whole host: 7 fake vertical effects, nominal terminal {height!r}, ordinary landing")
                else:
                    print(f"PASS natural over-budget AST whole host x={expected_x}, no counter, ordinary landing")
                temp.cleanup()
                return

            assert base.ACTIVATION_COMPLETED.wait(2)
            assert len(observed) == 1 and observed[0]._deadline == 210
            if mode.startswith("compute-"):
                assert owner_ready.wait(1)
                started = monotonic()
                send_line(caller_peer, {"op": "execute-next-inflight", "requestId": "step"})
                limit = monotonic() + 1
                while not marker.exists() and monotonic() < limit:
                    sleep(.005)
                assert marker.exists(), "true interpreter did not reach pure computation"
                if mode in ("compute-deadline", "compute-eof"):
                    sleep(2.15)
                    assert processes[0][0].poll() is None, "silent computation ended before mission veto"
                    assert not any(isinstance(e, tuple) and e[0] in
                                   ("teacher-close", "dynamic-land", "terminal-land") for e in base.EVENTS)
                    if mode == "compute-deadline":
                        clock.now = 210
                    else:
                        caller_peer.shutdown(socket.SHUT_WR)
                        assert observed[0]._closed.wait(1)
                    expected = "mission deadline reached" if mode == "compute-deadline" else "caller EOF"
                    thread.join(3)
                    assert not thread.is_alive() and "error" not in outcome, outcome
                    assert observed[0].close_reason == expected
                else:
                    reply = read_line(caller_stream)
                    elapsed = monotonic() - started
                    if mode == "compute-finite":
                        assert reply["ok"] is True, ("finite computation rejected", elapsed, reply)
                        assert elapsed >= 2.4
                    else:
                        assert reply["ok"] is False
                        assert any("output delivery timed out" in x.get("message", "") for x in reply["diagnostic"]["causes"]), reply
                    assert observed[0].close_reason is None
                    caller_peer.shutdown(socket.SHUT_WR)
                    thread.join(3)
                    assert not thread.is_alive() and "error" not in outcome, outcome
                assert len(processes) == 1 and processes[0][0].poll() is not None
                events = base.EVENTS
                assert events.count(("transport-send", "epoch-after")) == 1, events
                revoked = [i for i,e in enumerate(events) if isinstance(e, tuple) and e[0]=="teacher-close"]
                lands = [i for i,e in enumerate(events) if isinstance(e, tuple) and e[0] in ("terminal-land","dynamic-land")]
                assert len(revoked) == len(lands) == 1 and events.count("watchdog-stop") == 1
                if mode == "compute-finite":
                    assert lands[0] < revoked[0] < events.index("watchdog-stop"), events
                    assert events[lands[0]][0] == "dynamic-land"
                else:
                    assert revoked[0] < lands[0] < events.index("watchdog-stop"), events
                temp.cleanup()
                print("PASS", mode, "ordinary completion" if mode == "compute-finite" else "one recovery after veto or incomplete IPC")
                return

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
                assert owner_ready.wait(1), "prepared worker was not handed off"
                assert len(processes) == 1 and marker.exists()
                process, real_kill = processes[0]
                if mode in ("worker-pipe", "worker-kill-fail"):
                    import fcntl
                    # The continuation frame is deliberately small. Force a
                    # real full kernel pipe AFTER successful ground validation;
                    # the stalled child never reads these harness-only bytes.
                    fcntl.fcntl(process.stdin, fcntl.F_SETPIPE_SZ, 4096)
                    assert fcntl.fcntl(process.stdin, fcntl.F_GETPIPE_SZ) == 4096
                    assert os.write(process.stdin.fileno(), b"x" * 4096) == 4096
                if mode == "worker-kill-fail":
                    def failed_kill():
                        raise OSError("injected kill failure")
                    process.kill = failed_kill
                try:
                    send_line(caller_peer, {"op": "execute-next-inflight", "requestId": "step"})
                    if mode in ("worker-pipe", "worker-kill-fail"):
                        limit = monotonic() + 1
                        while not any(t.name == "shared-interpreter-stdin" for t in live_threads()) and monotonic() < limit:
                            sleep(.005)
                        assert any(t.name == "shared-interpreter-stdin" for t in live_threads())
                    else:
                        assert continuation_read.wait(1), "host never waited for worker continuation"
                    clock.now = 210
                    reply = read_line(caller_stream)
                    assert reply["ok"] is False, reply
                    causes = reply["diagnostic"]["causes"]
                    assert any("mission deadline reached" in x.get("message", "") for x in causes), causes
                    worker_evidence = next(x["worker"] for x in causes if "worker" in x)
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
                    if process.poll() is None:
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
            release_ground_launch.set()
            release_composition.set()
            release_close.set()
            caller_stream.close()
            caller_peer.close()
            teacher_peer.close()
            thread.join(2)

    temp.cleanup()
    if dynamic_run:
        # In particular the parent of R6 records [False, True] for
        # prepared-launch; no new process may start once flying.
        assert launches == [False], ("expected one ground launch", launches)
        assert all(p.poll() is not None for p, _ in processes), "parked worker leaked"
    if mode.startswith("proof-"):
        assert dynamic_run and proofs == [False], (
            "expected one pre-effect proof and no airborne proof", proofs)
        print("PASS one pre-effect proof, no airborne traversal", mode)

    if mode == "proof-handoff":
        assert not owner_ready.is_set(), "expired activation transferred ordinary ownership"
    elif mode in ("proof-execute", "prepared-launch"):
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
