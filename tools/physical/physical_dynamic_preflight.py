#!/usr/bin/env python3
"""Conservative pre-takeoff safety envelope for dynamic physical programs.

This module is deliberately non-authority and emits no physical effect. It
consumes only the exact canonical AST binding already established by trusted
current-program provenance and proves that every dynamically reachable physical
path remains inside the already integrated nominal-altitude bounds and
statically known action constraints. A computed horizontal distance does not
change nominal Z; its language/profile and resolved distance are checked by
the prepared worker and trusted transport, respectively, before the effect.

It does not evaluate expressions or choose branches. `if` is treated as either
branch being reachable. `repeat` combines exact relative prefix envelopes
without expanding nested iterations; binary64 addition error is bounded separately.
If a conservative enclosure fails for a repeat-free body, the existing
bounded literal count permits an exact local replay.
The shared Runtime interpreter remains the sole language evaluator; this module
only supplies a conservative physical safety proof before reset/takeoff.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import inf, isfinite, nextafter

import high_level_semantics
import high_level_timing
import physical_program_sequence
import takeoff_command

MAX_CONTROL_DEPTH = 20


class DynamicPhysicalPreflightError(RuntimeError):
    """Fail-closed error for an unsafe or unsupported dynamic physical program."""


@dataclass(frozen=True, slots=True, init=False)
class ReachablePhysicalEnvelope:
    """Bounded world-Z envelope proven across every admitted control-flow path."""

    ast_binding: str
    initial_altitude_m: float
    min_altitude_m: float
    max_altitude_m: float
    terminal_min_altitude_m: float
    terminal_max_altitude_m: float

    def __init__(self, ast_binding: object) -> None:
        # A normal constructor cannot mint arbitrary altitude evidence. Only
        # the existing conservative proof can establish these immutable facts.
        initial, terminal = _prove_bound_dynamic_program(ast_binding)
        object.__setattr__(self, "ast_binding", str(ast_binding))
        object.__setattr__(self, "initial_altitude_m", initial)
        object.__setattr__(self, "min_altitude_m", terminal.seen_low)
        object.__setattr__(self, "max_altitude_m", terminal.seen_high)
        object.__setattr__(self, "terminal_min_altitude_m", terminal.low)
        object.__setattr__(self, "terminal_max_altitude_m", terminal.high)


@dataclass(frozen=True, slots=True)
class _Bounds:
    low: float
    high: float
    seen_low: float
    seen_high: float


# In the admitted 0.2..1.5 m domain, binary64 spacing is at most 2**-52.
_GRID = 1 << 52
_HALF_ULP = Fraction(1, 2 * _GRID)
_ZERO = Fraction(0)


@dataclass(frozen=True, slots=True)
class _Displacement:
    """Relative terminal and prefix extrema in exact dyadic arithmetic.

    additions counts only vertical additions along the longest path, used
    solely to bound rounding error, never as an execution/proof ceiling.
    grid_aligned proves exact arithmetic when the incoming endpoint is also
    aligned to the largest spacing of the admitted altitude domain.
    """

    low: Fraction = _ZERO
    high: Fraction = _ZERO
    seen_low: Fraction = _ZERO
    seen_high: Fraction = _ZERO
    additions: int = 0
    grid_aligned: bool = True

    @staticmethod
    def vertical(delta: float) -> _Displacement:
        d = Fraction(delta)
        return _Displacement(d, d, min(_ZERO, d), max(_ZERO, d),
                             1, d.denominator <= _GRID)

    def then(self, other: _Displacement) -> _Displacement:
        if not self.additions:
            return other
        if not other.additions:
            return self
        return _Displacement(
            self.low + other.low, self.high + other.high,
            min(self.seen_low, self.low + other.seen_low),
            max(self.seen_high, self.high + other.seen_high),
            self.additions + other.additions,
            self.grid_aligned and other.grid_aligned,
        )

    def either(self, other: _Displacement) -> _Displacement:
        return _Displacement(
            min(self.low, other.low), max(self.high, other.high),
            min(self.seen_low, other.seen_low), max(self.seen_high, other.seen_high),
            max(self.additions, other.additions),
            self.grid_aligned and other.grid_aligned,
        )

    def repeated(self, count: int) -> _Displacement:
        if count == 0 or not self.additions:
            return _Displacement()
        return _Displacement(
            count * self.low, count * self.high,
            self.seen_low + min(_ZERO, (count - 1) * self.low),
            self.seen_high + max(_ZERO, (count - 1) * self.high),
            count * self.additions, self.grid_aligned,
        )

    def enclose(self, bounds: _Bounds) -> _Bounds:
        """Apply a summary to already admitted extrema, with outward rounding."""
        if not self.additions:
            return bounds
        if self.additions == 1:
            # At most one addition on each path: extrema are actual binary64
            # operands (or zero), so monotonic rounded addition is exact here.
            low = bounds.low + float(self.low)
            high = bounds.high + float(self.high)
            seen_low = min(bounds.seen_low, bounds.low + float(self.seen_low))
            seen_high = max(bounds.seen_high, bounds.high + float(self.seen_high))
            _require_altitude(seen_low, seen_high)
            return _Bounds(low, high, seen_low, seen_high)

        start_low, start_high = Fraction(bounds.low), Fraction(bounds.high)
        exact = (self.grid_aligned and start_low.denominator <= _GRID
                 and start_high.denominator <= _GRID)
        error = _ZERO if exact else self.additions * _HALF_ULP
        low = start_low + self.low - error
        high = start_high + self.high + error
        seen_low = start_low + self.seen_low - error
        seen_high = start_high + self.seen_high + error

        # First prove the whole exact dyadic prefix interval plus error fits.
        # Inductively each unrounded sum is then in [0.2,1.5], so half an ulp
        # bounds that addition; with aligned endpoints, every sum is exact.
        # Monotonicity of binary64 addition extends endpoint bounds to all
        # incoming values, even ones not on the same lattice.
        if (seen_low < Fraction(physical_program_sequence.MIN_NOMINAL_ALTITUDE_M)
                or seen_high > Fraction(physical_program_sequence.MAX_NOMINAL_ALTITUDE_M)):
            raise _error("conservative repeat envelope cannot establish 0.2-1.5 m nominal-altitude bounds")

        return _Bounds(
            _outward(low, upper=False), _outward(high, upper=True),
            min(bounds.seen_low, _outward(seen_low, upper=False)),
            max(bounds.seen_high, _outward(seen_high, upper=True)),
        )


def _outward(value: Fraction, *, upper: bool) -> float:
    rounded = float(value)
    if upper and Fraction(rounded) < value:
        return nextafter(rounded, inf)
    if not upper and Fraction(rounded) > value:
        return nextafter(rounded, -inf)
    return rounded


def _error(message: str) -> DynamicPhysicalPreflightError:
    return DynamicPhysicalPreflightError(message)


def _exact_fields(statement: dict[str, object], fields: set[str], context: str) -> None:
    if set(statement) != fields:
        raise _error(context + " contains unsupported fields")


def _number(value: object, context: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _error(context + " must be finite")
    parsed = float(value)
    if not isfinite(parsed):
        raise _error(context + " must be finite")
    return parsed


def _require_altitude(low: float, high: float) -> None:
    if (
        not isfinite(low)
        or not isfinite(high)
        or low < physical_program_sequence.MIN_NOMINAL_ALTITUDE_M
        or high > physical_program_sequence.MAX_NOMINAL_ALTITUDE_M
    ):
        raise _error(
            "a reachable physical path violates established 0.2-1.5 m nominal-altitude bounds"
        )


def _validate_action(statement: dict[str, object]) -> float | None:
    kind = statement.get("kind")
    try:
        if kind == "move":
            _exact_fields(statement, {"kind", "direction", "distance_m"}, "move statement")
            direction = statement["direction"]
            if not isinstance(direction, str):
                raise _error("move direction is malformed")
            if isinstance(statement["distance_m"], dict):
                # Horizontal motion has zero nominal Z displacement. The
                # shared worker must separately validate the exact expression
                # and profile before departure; the resolved distance still
                # crosses the trusted physical transport before any effect.
                if direction not in high_level_semantics.MOVE_DIRECTIONS:
                    raise _error("unsupported move direction")
                return 0.0
            high_level_semantics.body_relative_move(
                direction,
                statement["distance_m"],
                0.0,
            )
            return 0.0

        if kind == "vertical":
            _exact_fields(
                statement,
                {"kind", "direction", "distance_m"},
                "vertical statement",
            )
            direction = statement["direction"]
            if not isinstance(direction, str):
                raise _error("vertical direction is malformed")
            target = high_level_semantics.vertical_move(
                direction,
                statement["distance_m"],
            )
            return target.z_m

        if kind == "turn":
            _exact_fields(statement, {"kind", "angle_deg"}, "turn statement")
            high_level_semantics.relative_turn(statement["angle_deg"])
            return 0.0

        if kind == "wait":
            _exact_fields(statement, {"kind", "seconds"}, "wait statement")
            seconds = _number(statement["seconds"], "wait seconds")
            if (
                seconds < physical_program_sequence.MIN_WAIT_SECONDS
                or seconds > physical_program_sequence.MAX_WAIT_SECONDS
            ):
                raise _error("wait seconds violate established Runtime v2 bounds")
            return 0.0

        if kind == "set_speed":
            _exact_fields(statement, {"kind", "speed_m_s"}, "set_speed statement")
            speed = _number(statement["speed_m_s"], "set_speed speed_m_s")
            if (
                speed < high_level_timing.MIN_HORIZONTAL_SPEED_M_S
                or speed > high_level_timing.MAX_HORIZONTAL_SPEED_M_S
            ):
                raise _error(
                    "set_speed violates established physical horizontal-speed bounds"
                )
            return 0.0

        if kind == "set_light":
            _exact_fields(statement, {"kind", "color"}, "set_light statement")
            color = statement["color"]
            if (
                not isinstance(color, str)
                or color not in physical_program_sequence.LIGHT_COLORS
            ):
                raise _error("set_light color violates established Runtime v2 palette")
            return 0.0
    except DynamicPhysicalPreflightError:
        raise
    except (
        TypeError,
        ValueError,
        high_level_semantics.HighLevelSemanticError,
    ) as exc:
        raise _error("reachable physical action violates integrated semantics") from exc

    return None


def _repeat_free(sequence: list) -> bool:
    """Inspect an already validated body, stopping at any nested loop."""
    for statement in sequence:
        if statement["kind"] in ("repeat", "while"):
            return False
        if statement["kind"] == "call" and not _repeat_free(statement["body"]):
            return False
        if statement["kind"] == "if" and (
            not _repeat_free(statement["then"])
            or not _repeat_free(statement.get("else", []))
        ):
            return False
    return True


def _validate_sequence(
    sequence: object,
    bounds: _Bounds,
    *,
    depth: int,
) -> tuple[_Bounds, _Displacement]:
    if depth > MAX_CONTROL_DEPTH:
        raise _error("dynamic physical control-flow nesting is too deep")
    if not isinstance(sequence, list):
        raise _error("dynamic physical statement sequence must be an array")

    current = bounds
    summary = _Displacement()
    for statement in sequence:
        if not isinstance(statement, dict) or not isinstance(statement.get("kind"), str):
            raise _error("dynamic physical statement is malformed")

        delta = _validate_action(statement)
        if delta is not None:
            if delta:
                action = _Displacement.vertical(delta)
                current = action.enclose(current)
                summary = summary.then(action)
            continue

        kind = statement["kind"]
        if kind == "set_variable":
            _exact_fields(
                statement,
                {"kind", "variable", "value"},
                "set_variable statement",
            )
            variable = statement["variable"]
            if (
                not isinstance(variable, dict)
                or set(variable) != {"id", "name"}
                or not isinstance(variable.get("id"), str)
                or not variable["id"]
                or not isinstance(variable.get("name"), str)
                or not variable["name"].strip()
            ):
                raise _error("set_variable reference is malformed")
            if not isinstance(statement["value"], dict):
                raise _error("set_variable expression is malformed")
            continue

        if kind == "if":
            allowed = {"kind", "condition", "then", "else"}
            if set(statement) not in ({"kind", "condition", "then"}, allowed):
                raise _error("if statement contains unsupported fields")
            if not isinstance(statement["condition"], dict):
                raise _error("if condition is malformed")
            then_bounds, then_summary = _validate_sequence(
                statement["then"],
                current,
                depth=depth + 1,
            )
            else_bounds, else_summary = _validate_sequence(
                statement.get("else", []),
                current,
                depth=depth + 1,
            )
            current = _Bounds(
                low=min(then_bounds.low, else_bounds.low),
                high=max(then_bounds.high, else_bounds.high),
                seen_low=min(
                    current.seen_low,
                    then_bounds.seen_low,
                    else_bounds.seen_low,
                ),
                seen_high=max(
                    current.seen_high,
                    then_bounds.seen_high,
                    else_bounds.seen_high,
                ),
            )
            _require_altitude(current.low, current.high)
            summary = summary.then(then_summary.either(else_summary))
            continue

        if kind == "call":
            # The compiler already expands procedure bodies. Compose their
            # physical prefix and terminal extrema without evaluating language.
            _exact_fields(statement, {"kind", "name", "body"}, "call statement")
            current, body = _validate_sequence(
                statement["body"], current, depth=depth + 1,
            )
            summary = summary.then(body)
            continue

        if kind == "while":
            # The JS interpreter enforces the same AST limit. Do not
            # evaluate the condition or assume even one iteration here.
            _exact_fields(statement, {"kind", "mode", "condition", "max_iterations", "body"},
                          "while statement")
            limit = _number(statement["max_iterations"], "while max_iterations")
            if not limit.is_integer() or not 1 <= limit <= 100:
                raise _error("while limit violates established Runtime v2 bounds")
            _, body = _validate_sequence(statement["body"], current, depth=depth + 1)
            # Padding with empty iterations includes all prefixes and all
            # exits from zero through limit, even for nonzero vertical drift.
            loop = body.either(_Displacement()).repeated(int(limit))
            current = loop.enclose(current)
            summary = summary.then(loop)
            continue

        if kind == "repeat":
            _exact_fields(statement, {"kind", "count", "body"}, "repeat statement")
            count_value = statement["count"]
            if (
                isinstance(count_value, bool)
                or not isinstance(count_value, (int, float))
                or not float(count_value).is_integer()
            ):
                raise _error("repeat count must be an integer")
            count = int(count_value)
            if count < 1 or count > 20:
                raise _error("repeat count violates established Runtime v2 bounds")
            if not isinstance(statement["body"], list):
                raise _error("repeat body is malformed")
            # Visit the body once, including all its fields and possible
            # branches. Keep ordinary single additions exact for the first
            # iteration; enclose the remaining repetitions algebraically.
            incoming = current
            current, body = _validate_sequence(
                statement["body"], incoming, depth=depth + 1,
            )
            # If one traversal maps the interval into itself, induction
            # already proves the same envelope for every later traversal.
            # In particular, do not manufacture accumulated rounding error
            # for a demonstrated fixed-point body.
            if not (incoming.low <= current.low and current.high <= incoming.high):
                try:
                    current = body.repeated(count - 1).enclose(current)
                except DynamicPhysicalPreflightError:
                    # Only retry this failed enclosure, not validation of the
                    # first traversal. A repeat-free body has no nested
                    # expansion; disjoint such bodies cost at most the
                    # existing literal repeat bound per source occurrence.
                    if not _repeat_free(statement["body"]):
                        raise
                    for _iteration in range(count - 1):
                        current, _ = _validate_sequence(
                            statement["body"], current, depth=depth + 1,
                        )
            summary = summary.then(body.repeated(count))
            continue

        if kind in {"takeoff", "land"}:
            raise _error("takeoff and land are only allowed at top-level boundaries")

        raise _error("unsupported dynamic physical statement kind: " + kind)

    return current, summary


def _prove_bound_dynamic_program(ast_binding: object) -> tuple[float, _Bounds]:
    """Prove every reachable physical path before reset/takeoff.

    Expression evaluation and branch selection remain exclusively owned by the
    shared Runtime interpreter. This proof assumes either branch of every `if`
    can be selected and therefore cannot be weakened by a sensor value.
    """

    try:
        takeoff = takeoff_command.derive_bound_takeoff_command(ast_binding)
        parsed = takeoff_command._parse_ast_binding(ast_binding)
    except takeoff_command.TakeoffCommandError as exc:
        raise _error(str(exc)) from exc

    program = parsed["program"]
    if not isinstance(program, list):
        raise _error("physical AST program is unavailable")
    final = program[-1]
    if (
        not isinstance(final, dict)
        or set(final) != {"kind"}
        or final.get("kind") != "land"
    ):
        raise _error("physical AST must end with the exact landing statement")

    initial = float(takeoff.height_m)
    _require_altitude(initial, initial)
    start = _Bounds(
        low=initial,
        high=initial,
        seen_low=initial,
        seen_high=initial,
    )
    terminal, _ = _validate_sequence(
        program[1:-1],
        start,
        depth=0,
    )
    return initial, terminal


def validate_bound_dynamic_program(ast_binding: object) -> ReachablePhysicalEnvelope:
    """Establish immutable, exact-AST physical envelope evidence."""
    return ReachablePhysicalEnvelope(ast_binding)


def require_bound_dynamic_program(
    ast_binding: object, evidence: ReachablePhysicalEnvelope | None = None,
) -> ReachablePhysicalEnvelope:
    """Reuse host-local proof only for the exact AST; otherwise validate anew.

    This is no cache or physical authorization: the mutable authority checks
    of every consuming transport remain necessary. No IPC supplies evidence.
    """
    if evidence is None:
        return validate_bound_dynamic_program(ast_binding)
    if (
        type(evidence) is not ReachablePhysicalEnvelope
        or not isinstance(ast_binding, str)
        or evidence.ast_binding != ast_binding
    ):
        raise _error("dynamic physical envelope does not prove the exact AST binding")
    return evidence
