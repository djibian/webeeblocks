#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PHYSICAL = ROOT / "tools/physical"
if str(PHYSICAL) not in sys.path:
    sys.path.insert(0, str(PHYSICAL))

import takeoff_command  # noqa: E402
from high_level_semantics import HighLevelSemanticError  # noqa: E402
from physical_program_sequence import (  # noqa: E402
    PhysicalProgramSequence,
    PhysicalProgramSequenceError,
)
from physical_dynamic_preflight import (  # noqa: E402
    DynamicPhysicalPreflightError,
    ReachablePhysicalEnvelope,
    require_bound_dynamic_program,
    validate_bound_dynamic_program,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def canonical(program: list[dict[str, object]]) -> str:
    return takeoff_command._canonical_json(
        {
            "version": 1,
            "semantics": "webeeblocks-ast-v1",
            "program": program,
        }
    )


def expect_error(program: list[dict[str, object]], pattern: str) -> None:
    try:
        validate_bound_dynamic_program(canonical(program))
    except DynamicPhysicalPreflightError as exc:
        require(pattern in str(exc), f"expected {pattern!r} in {str(exc)!r}")
        return
    raise AssertionError("expected DynamicPhysicalPreflightError containing " + repr(pattern))


def number(value: float) -> dict[str, object]:
    return {"kind": "number", "value": value}


def variable(identifier: str = "distance", name: str = "distance") -> dict[str, str]:
    return {"id": identifier, "name": name}


def representative_dynamic_program() -> list[dict[str, object]]:
    ref = variable()
    return [
        {"kind": "takeoff", "height_m": 0.8},
        {
            "kind": "set_variable",
            "variable": ref,
            "value": {"kind": "range", "direction": "front", "unit": "m"},
        },
        {
            "kind": "if",
            "condition": {
                "kind": "compare",
                "op": "LT",
                "left": {"kind": "variable_get", "variable": ref},
                "right": number(1.0),
            },
            "then": [
                {"kind": "vertical", "direction": "up", "distance_m": 0.2},
                {"kind": "set_light", "color": "green"},
            ],
            "else": [
                {"kind": "vertical", "direction": "down", "distance_m": 0.1},
                {"kind": "set_light", "color": "red"},
            ],
        },
        {
            "kind": "repeat",
            "count": 2,
            "body": [
                {"kind": "move", "direction": "forward", "distance_m": 0.3},
                {"kind": "wait", "seconds": 0.1},
            ],
        },
        {"kind": "set_speed", "speed_m_s": 0.2},
        {"kind": "turn", "angle_deg": -90.0},
        {"kind": "land"},
    ]


def test_representative_dynamic_program_is_proven_conservatively() -> None:
    binding = canonical(representative_dynamic_program())
    envelope = validate_bound_dynamic_program(binding)
    require(envelope.ast_binding == binding, "exact AST binding identity was not preserved")
    require(envelope.initial_altitude_m == 0.8, "takeoff altitude changed")
    require(abs(envelope.min_altitude_m - 0.7) < 1e-12, "reachable lower branch altitude was not retained")
    require(envelope.max_altitude_m == 1.0, "reachable upper branch altitude was not retained")
    require(
        abs(envelope.terminal_min_altitude_m - 0.7) < 1e-12
        and envelope.terminal_max_altitude_m == 1.0,
        "terminal reachable altitude interval is wrong",
    )


def test_any_unsafe_if_branch_rejects_before_effect() -> None:
    expect_error(
        [
            {"kind": "takeoff", "height_m": 1.4},
            {
                "kind": "if",
                "condition": {
                    "kind": "range",
                    "direction": "front",
                    "unit": "m",
                },
                "then": [
                    {"kind": "vertical", "direction": "up", "distance_m": 0.2}
                ],
                "else": [],
            },
            {"kind": "land"},
        ],
        "reachable physical path violates",
    )


def test_repeat_expands_the_full_altitude_path() -> None:
    expect_error(
        [
            {"kind": "takeoff", "height_m": 0.3},
            {
                "kind": "repeat",
                "count": 2,
                "body": [
                    {"kind": "vertical", "direction": "down", "distance_m": 0.1}
                ],
            },
            {"kind": "land"},
        ],
        "reachable physical path violates",
    )


def test_nested_flight_boundaries_and_unknown_statements_fail_closed() -> None:
    for statement, pattern in (
        ({"kind": "takeoff", "height_m": 0.8}, "top-level boundaries"),
        ({"kind": "land"}, "top-level boundaries"),
        ({"kind": "future_action"}, "unsupported dynamic physical statement kind"),
    ):
        expect_error(
            [
                {"kind": "takeoff", "height_m": 0.8},
                {"kind": "repeat", "count": 1, "body": [statement]},
                {"kind": "land"},
            ],
            pattern,
        )


def test_all_existing_action_bounds_apply_inside_dynamic_control_flow() -> None:
    cases = [
        (
            {"kind": "move", "direction": "forward", "distance_m": 2.1},
            "reachable physical action violates",
        ),
        (
            {"kind": "vertical", "direction": "up", "distance_m": 0.9},
            "reachable physical action violates",
        ),
        (
            {"kind": "turn", "angle_deg": 180.0},
            "reachable physical action violates",
        ),
        (
            {"kind": "wait", "seconds": 0.05},
            "wait seconds violate",
        ),
        (
            {"kind": "set_speed", "speed_m_s": 10.0},
            "set_speed violates",
        ),
        (
            {"kind": "set_light", "color": "magenta"},
            "set_light color violates",
        ),
    ]
    for statement, pattern in cases:
        expect_error(
            [
                {"kind": "takeoff", "height_m": 0.8},
                {
                    "kind": "if",
                    "condition": number(1.0),
                    "then": [statement],
                    "else": [],
                },
                {"kind": "land"},
            ],
            pattern,
        )


def test_both_physical_paths_reject_coerced_motion_operands() -> None:
    for action in (
        {"kind": "move", "direction": "forward", "distance_m": True},
        {"kind": "move", "direction": "forward", "distance_m": "0.2"},
        {"kind": "vertical", "direction": "up", "distance_m": "0.2"},
        {"kind": "turn", "angle_deg": True},
        {"kind": "turn", "angle_deg": "90"},
    ):
        binding = canonical([
            {"kind": "takeoff", "height_m": 0.5},
            action,
            {"kind": "land"},
        ])
        for check in (PhysicalProgramSequence, validate_bound_dynamic_program):
            try:
                check(binding)
            except (PhysicalProgramSequenceError, DynamicPhysicalPreflightError) as exc:
                require(
                    isinstance(exc.__cause__, HighLevelSemanticError),
                    f"{check.__name__} failed for wrong reason: {exc}",
                )
                require(
                    "must be a finite number" in str(exc.__cause__),
                    "numeric type rejection was not established",
                )
                continue
            raise AssertionError(f"{check.__name__} accepted nonnumeric motion: {action!r}")


def test_control_flow_metadata_cannot_hide_unsupported_fields() -> None:
    expect_error(
        [
            {"kind": "takeoff", "height_m": 0.8},
            {
                "kind": "repeat",
                "count": 1,
                "body": [],
                "callerBranch": "left",
            },
            {"kind": "land"},
        ],
        "repeat statement contains unsupported fields",
    )
    expect_error(
        [
            {"kind": "takeoff", "height_m": 0.8},
            {
                "kind": "if",
                "condition": number(1.0),
                "then": [],
                "else": [],
                "selected": "then",
            },
            {"kind": "land"},
        ],
        "if statement contains unsupported fields",
    )


def test_noncanonical_or_malformed_binding_fails_closed() -> None:
    program = representative_dynamic_program()
    noncanonical = json.dumps(
        {
            "program": program,
            "semantics": "webeeblocks-ast-v1",
            "version": 1,
        },
        ensure_ascii=False,
    )
    try:
        validate_bound_dynamic_program(noncanonical)
    except DynamicPhysicalPreflightError as exc:
        require("canonical" in str(exc), "noncanonical binding failed for the wrong reason")
    else:
        raise AssertionError("noncanonical AST binding was accepted")

    malformed = canonical(
        [
            {"kind": "takeoff", "height_m": 0.8},
            {"kind": "set_variable", "variable": {"id": "", "name": "x"}, "value": number(1)},
            {"kind": "land"},
        ]
    )
    try:
        validate_bound_dynamic_program(malformed)
    except DynamicPhysicalPreflightError as exc:
        require("reference is malformed" in str(exc), "malformed variable failed for wrong reason")
    else:
        raise AssertionError("malformed set_variable reference was accepted")


def test_exponential_preflight_is_bounded_without_effects():
    import physical_dynamic_preflight as subject
    body = [{"kind": "wait", "seconds": 0.1}]
    for _ in range(18):
        body = [{"kind": "repeat", "count": 20, "body": body}]
    # The former refusal by budget served a resource-safety obligation.
    # Prove structural work directly instead of executing 20**18 visits.
    with patch.object(subject, "_validate_action", wraps=subject._validate_action) as action:
        evidence = validate_bound_dynamic_program(canonical([
            {"kind": "takeoff", "height_m": 0.5}, *body, {"kind": "land"}]))
        require(action.call_count == 19, "preflight expanded repeat occurrences")
    require((evidence.min_altitude_m, evidence.max_altitude_m,
             evidence.terminal_min_altitude_m, evidence.terminal_max_altitude_m)
            == (0.5, 0.5, 0.5, 0.5), "neutral repetitions changed altitude")


def test_repeat_summary_over_many_vertical_paths():
    import physical_dynamic_preflight as subject
    def vertical(direction, distance):
        return {"kind": "vertical", "direction": direction, "distance_m": distance}
    def repeat(body, count=20):
        return {"kind": "repeat", "count": count, "body": body}
    def program(height, *body):
        return [{"kind": "takeoff", "height_m": height}, *body, {"kind": "land"}]

    balanced = repeat([repeat([repeat([vertical("up", 0.125), vertical("down", 0.125)])])])
    with patch.object(subject, "_validate_action", wraps=subject._validate_action) as action:
        proof = validate_bound_dynamic_program(canonical(program(0.75, balanced)))
        require(action.call_count == 5, "proof unfolded 16000 vertical visits")
    require((proof.min_altitude_m, proof.max_altitude_m,
             proof.terminal_min_altitude_m, proof.terminal_max_altitude_m)
            == (0.75, 0.875, 0.75, 0.75), "balanced repeat prefix or terminal extrema lost")

    expect_error(program(1.375, repeat([vertical("up", 0.25), vertical("down", 0.25)])),
                 "nominal-altitude bounds")
    expect_error(program(0.75, repeat([{"kind": "if", "condition": number(1),
        "then": [vertical("up", 0.125)], "else": [vertical("down", 0.125)]}], 7)),
                 "nominal-altitude bounds")
    # Exact-real sum = 1.5, actual binary64 sequential sum >1.5.
    expect_error(program(0.26, repeat([vertical("up", 0.31)], 4)), "nominal-altitude bounds")
    # Violation occurs only after the first iteration, never at the terminal
    # because the next motion compensates the preceding overshoot.
    expect_error(program(0.75, repeat([vertical("up", 0.25), vertical("down", 0.125)], 6),
                         vertical("down", 0.75)), "nominal-altitude bounds")
    # Exact grid-aligned boundary is still allowed (not a permissive epsilon).
    proof = validate_bound_dynamic_program(canonical(program(0.75,
        repeat([vertical("up", 0.125)], 6))))
    require(proof.max_altitude_m == proof.terminal_max_altitude_m == 1.5,
            "exact boundary was rejected or widened")

    # A non-dyadic balanced body, well inside the physical limits, admits
    # the explicit cumulative rounding enclosure, not a count-based veto.
    non_grid = repeat([repeat([repeat([vertical("up", 0.1), vertical("down", 0.1)])])])
    proof = validate_bound_dynamic_program(canonical(program(0.75, non_grid)))
    require(0.74 < proof.min_altitude_m <= 0.75 and 0.85 <= proof.max_altitude_m < 0.86,
            "non-grid repeat was not enclosed within a small physical margin")
    require(proof.terminal_min_altitude_m <= 0.75 <= proof.terminal_max_altitude_m,
            "non-grid terminal envelope under-approximated")

    # A non-grid body demonstrated to map the initial interval into itself
    # needs no pessimistic accumulation even at 20**18 repetitions.
    fixed_point = [vertical("up", 0.1), vertical("down", 0.1)]
    for _ in range(18):
        fixed_point = [repeat(fixed_point)]
    with patch.object(subject, "_validate_action", wraps=subject._validate_action) as action:
        proof = validate_bound_dynamic_program(canonical(program(0.8, *fixed_point)))
        require(action.call_count == 20, "fixed-point proof unfolded repeated bodies")
    require((proof.min_altitude_m, proof.max_altitude_m,
             proof.terminal_min_altitude_m, proof.terminal_max_altitude_m)
            == (0.8, 0.9, 0.8, 0.8), "proved invariant accumulated rounding uncertainty")



def test_repeat_free_boundary_refinement():
    import physical_dynamic_preflight as subject

    def vertical(direction, distance):
        return {"kind": "vertical", "direction": direction, "distance_m": distance}

    def repeat(body, count=20):
        return {"kind": "repeat", "count": count, "body": body}

    def program(height, *body):
        return [{"kind": "takeoff", "height_m": height}, *body, {"kind": "land"}]

    def extrema(proof):
        return (proof.min_altitude_m, proof.max_altitude_m,
                proof.terminal_min_altitude_m, proof.terminal_max_altitude_m)

    # All literal counts remain admissible when the same binary64 sequence
    # actually stays in the unchanged nominal envelope.
    balanced = [vertical("up", 0.1), vertical("down", 0.1)]
    with patch.object(subject, "_validate_action", wraps=subject._validate_action) as action:
        proof = validate_bound_dynamic_program(canonical(program(0.2, repeat(balanced))))
        require(action.call_count <= 41, "flat replay exceeded the existing literal count")
    require(extrema(proof) == (0.2, 0.30000000000000004,
                              0.20000000000000004, 0.20000000000000004),
            "balanced boundary was not recovered with exact binary64 extrema")
    proof = validate_bound_dynamic_program(canonical(program(0.3, repeat([vertical("up", 0.3)], 4))))
    require(extrema(proof) == (0.3, 1.5, 1.5, 1.5), "rounded monotone upper boundary lost")
    height = 0.9
    for _ in range(7):
        height -= 0.1
    proof = validate_bound_dynamic_program(canonical(program(0.9, repeat([vertical("down", 0.1)], 7))))
    require(extrema(proof) == (height, 0.9, height, height), "A3-like lower boundary lost")

    branch = {"kind": "if", "condition": number(1), "then": [{"kind": "wait", "seconds": 0.1}],
              "else": [vertical("down", 0.2), {"kind": "wait", "seconds": 0.1}]}
    proof = validate_bound_dynamic_program(canonical(program(0.5,
        repeat([branch, vertical("up", 0.25)], 4))))
    require(extrema(proof) == (0.3, 1.5, 0.7000000000000002, 1.5),
            "flat branch replay did not cover both alternatives")

    # A true later excursion must still fail, not pass on replay; no first
    # validation failure may be reinterpreted as numerical uncertainty.
    expect_error(program(0.26, repeat([vertical("up", 0.31)], 4)), "nominal-altitude bounds")
    with patch.object(subject, "_repeat_free", side_effect=AssertionError("first-pass failure retried")):
        expect_error(program(0.8, repeat([vertical("up", 0.8)])), "nominal-altitude bounds")

    # The repeat-free test must examine branches, not just immediate children.
    # Current conservative refusal is not an obligation: a future more precise
    # structural proof can admit the AST, but must not replay nested bodies.
    nested = repeat([vertical("up", 0.3)], 2)
    branch = {"kind": "if", "condition": number(1), "then": [nested], "else": [nested]}
    with patch.object(subject, "_validate_action", wraps=subject._validate_action) as action:
        try:
            proof = validate_bound_dynamic_program(canonical(program(0.3, repeat([branch], 2))))
        except DynamicPhysicalPreflightError as exc:
            require("nominal-altitude bounds" in str(exc), "wrong nested-refinement refusal")
        else:
            require(extrema(proof) == (0.3, 1.5, 1.5, 1.5), "nested boundary not enclosed")
        require(action.call_count <= 6, "replayed a nested repeat through an if branch")

    # Contrast a huge balanced non-grid body at the lower boundary. A safe
    # structural refusal or better invariant is allowed; exponential work
    # is not. Only the innermost repeat-free body may be replayed.
    body = balanced
    for _ in range(18):
        body = [repeat(body)]
    with patch.object(subject, "_validate_action", wraps=subject._validate_action) as action:
        try:
            proof = validate_bound_dynamic_program(canonical(program(0.2, *body)))
        except DynamicPhysicalPreflightError as exc:
            require("nominal-altitude bounds" in str(exc), "wrong deep-boundary refusal")
        else:
            require(proof.min_altitude_m >= 0.2 and proof.max_altitude_m <= 1.5,
                    "deep-boundary proof exceeded nominal domain")
        require(action.call_count <= 58, "refinement expanded nested repetitions")


def test_call_composes_prefixes_and_repeat_free_is_transitive():
    import physical_dynamic_preflight as subject
    from pre_takeoff_range_readiness import demanded_range_directions

    def v(direction, distance):
        return {"kind": "vertical", "direction": direction, "distance_m": distance}

    def call(*body):
        return {"kind": "call", "name": "sub", "body": list(body)}

    def repeat(count, *body):
        return {"kind": "repeat", "count": count, "body": list(body)}

    def program(height, *body):
        return [{"kind": "takeoff", "height_m": height}, *body, {"kind": "land"}]

    move = {"kind": "move", "direction": "left", "distance_m":
            {"kind": "range", "direction": "front", "unit": "m"}}
    exact = canonical(program(0.8, call(v("down", 0.2), call(move, v("up", 0.2))), call(move)))
    proof = validate_bound_dynamic_program(exact)
    require(proof.ast_binding == exact, "proof lost call-bearing AST")
    require((proof.min_altitude_m, proof.max_altitude_m,
             proof.terminal_min_altitude_m, proof.terminal_max_altitude_m)
            == (0.8 - 0.2, 0.8, 0.8, 0.8), "call treated as zero vertical effect")
    require(demanded_range_directions(exact) == ("front",), "nested call lost range demand")
    expect_error(program(0.8, call(v("up", 0.8), v("down", 0.8))), "nominal-altitude bounds")
    expect_error(program(0.8, call({"kind": "land"})), "top-level boundaries")
    expect_error(program(0.8, dict(call(), extra=True)), "call statement contains unsupported fields")
    expect_error(program(0.8, call({"kind": "while"})), "while statement contains unsupported fields")
    loop = {"kind": "while", "mode": "UNTIL", "max_iterations": 2,
            "condition": {"kind": "range", "direction": "right", "unit": "m"},
            "body": [call(move)]}
    exact = canonical(program(0.8, call(loop), v("down", 0.2)))
    proof = validate_bound_dynamic_program(exact)
    require(proof.terminal_min_altitude_m == proof.terminal_max_altitude_m == 0.8 - 0.2,
            "loop changed subsequent altitude")
    require(set(demanded_range_directions(exact)) == {"front", "right"}, "lost loop sensor")
    drift = dict(loop, body=[call(v("up", 0.25))])
    proof = validate_bound_dynamic_program(canonical(program(0.5, drift)))
    require((proof.terminal_min_altitude_m, proof.terminal_max_altitude_m) == (0.5, 1.0),
            "loop omitted zero or final exit")
    expect_error(program(0.5, drift, v("down", 0.4)), "nominal-altitude bounds")
    expect_error(program(0.8, repeat(2, call(drift))), "nominal-altitude bounds")
    expect_error(program(0.8, dict(loop, body=[v("up", 0.4), v("down", 0.2)]),
                         v("up", 0.4)), "nominal-altitude bounds")
    for invalid in (False, 0, 1.5, 101, "2"):
        expect_error(program(0.8, dict(loop, max_iterations=invalid)), "while")
    expect_error(program(0.8, dict(loop, body=[call({"kind": "land"})])), "top-level boundaries")

    height = 0.9
    for _ in range(7):
        height -= 0.1
    proof = validate_bound_dynamic_program(canonical(program(0.9, repeat(7, call(v("down", 0.1))))))
    require(proof.terminal_min_altitude_m == proof.terminal_max_altitude_m == height,
            "repeat-free call no longer refines the binary64 boundary")

    # A nested repeat under calls (including through if) must not be replayed.
    # A future more precise enclosure may safely admit this exact boundary.
    inner = call(call(repeat(2, v("up", 0.3))))
    for body, limit in ((inner, 5), (call(call(dict(loop, body=[v("up", 0.3)]))), 5),
                        ({"kind": "if", "condition": number(1),
                                      "then": [inner], "else": [inner]}, 10)):
        with patch.object(subject, "_validate_action", wraps=subject._validate_action) as action:
            try:
                proof = validate_bound_dynamic_program(canonical(program(0.3, repeat(2, body))))
            except DynamicPhysicalPreflightError as exc:
                require("nominal-altitude bounds" in str(exc), "wrong nested call refusal")
            else:
                require(proof.terminal_max_altitude_m == 1.5, "invalid nested call enclosure")
            require(action.call_count <= limit, "replayed repeat hidden under call")


def test_exact_proof_reuse_preserves_validation():
    from dynamic_controlled_landing_transport import (
        TrustedDynamicControlledLandingTransport, DynamicControlledLandingTransportError,
    )
    from controlled_landing_transport import TrustedControlledLandingTransport
    from shared_interpreter_host import BoundSharedInterpreter

    exact = canonical(representative_dynamic_program())
    proof = validate_bound_dynamic_program(exact)
    different = canonical([{"kind": "takeoff", "height_m": 0.6}, {"kind": "land"}])
    unsafe = canonical([{"kind": "takeoff", "height_m": 1.4},
                        {"kind": "vertical", "direction": "up", "distance_m": 0.2},
                        {"kind": "land"}])
    try:
        ReachablePhysicalEnvelope(unsafe)
    except DynamicPhysicalPreflightError:
        pass
    else:
        raise AssertionError("proof constructor accepted an unsafe AST")
    try:
        ReachablePhysicalEnvelope(ast_binding=unsafe, initial_altitude_m=0.8)
    except TypeError:
        pass
    else:
        raise AssertionError("proof constructor accepted invented altitude evidence")
    with patch("physical_dynamic_preflight._prove_bound_dynamic_program",
               side_effect=AssertionError("proof must not be reconstructed")):
        require(require_bound_dynamic_program(exact, proof) is proof, "proof identity lost")
        require(BoundSharedInterpreter(exact, object(), safety_evidence=proof).safety_evidence is proof,
                "interpreter must receive the same proof")
        for supplied_ast, evidence in ((different, proof), (unsafe, proof),
                                        (exact, SimpleNamespace(ast_binding=exact))):
            try:
                require_bound_dynamic_program(supplied_ast, evidence)
            except DynamicPhysicalPreflightError:
                pass
            else:
                raise AssertionError("foreign or invented evidence was accepted")
        # Use the actual dynamic constructor, isolating the already-tested
        # lower-level transport/session wiring.
        with patch.object(TrustedControlledLandingTransport, "__init__", return_value=None):
            authority = SimpleNamespace(binding=SimpleNamespace(ast_binding=exact))
            transport = TrustedDynamicControlledLandingTransport(
                teacher_authorization=authority, safety_evidence=proof)
            require(transport.initial_nominal_altitude_m == proof.initial_altitude_m,
                    "transport did not retain the pre-effect altitude root")
            authority.binding.ast_binding = different
            try:
                TrustedDynamicControlledLandingTransport(
                    teacher_authorization=authority, safety_evidence=proof)
            except DynamicControlledLandingTransportError:
                pass
            else:
                raise AssertionError("transport accepted proof for another teacher AST")


def main() -> int:
    test_exact_proof_reuse_preserves_validation()
    test_exponential_preflight_is_bounded_without_effects()
    test_repeat_summary_over_many_vertical_paths()
    test_repeat_free_boundary_refinement()
    test_call_composes_prefixes_and_repeat_free_is_transitive()
    test_representative_dynamic_program_is_proven_conservatively()
    test_any_unsafe_if_branch_rejects_before_effect()
    test_repeat_expands_the_full_altitude_path()
    test_nested_flight_boundaries_and_unknown_statements_fail_closed()
    test_all_existing_action_bounds_apply_inside_dynamic_control_flow()
    test_both_physical_paths_reject_coerced_motion_operands()
    test_control_flow_metadata_cannot_hide_unsupported_fields()
    test_noncanonical_or_malformed_binding_fails_closed()
    print(
        "PASS dynamic physical preflight: every reachable control-flow path "
        "stays inside integrated action and altitude bounds before effect"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
