"""Pure safety/completion observations for a canonical free-flight context.

No route, crossing, altitude zone or designated landing pad. The same
general physical sample refusals, deadline and landing dwell survive.
This module is not a native READY or pilot authority.
"""
from dataclasses import dataclass, replace
import math

from tools.grand_prix.free_flight import FREE_FLIGHT, FREE_FLIGHT_HALF_EXTENT
from tools.grand_prix.oracle_attempt_v2 import PureResult, _motion_sample
from tools.grand_prix.oracle_terminal_dwell_v2 import _landing_dwell
from tools.grand_prix.oracle_u import RADIUS


def supported(pose):
    # The complete conservative envelope must stay over the attested floor.
    return all(abs(pose[i]) <= FREE_FLIGHT_HALF_EXTENT - RADIUS for i in (0, 1))


@dataclass(frozen=True)
class FreeAttempt:
    attempt: int
    origin_z: float
    started_ms: int
    last_ms: int
    pose: tuple
    airborne: bool = False
    completion_ms: int | None = None
    stationary_since_ms: int | None = None
    result: PureResult | None = None


def start_free_attempt(context, attempt, origin_z, now_ms):
    if (context is not FREE_FLIGHT or type(attempt) is not int or attempt < 1 or
            type(now_ms) is not int or now_ms < 0 or
            type(origin_z) not in (int, float) or not math.isfinite(origin_z)):
        raise ValueError('canonical free-flight attempt identity/clock/origin required')
    return FreeAttempt(attempt, float(origin_z), now_ms, now_ms, (0., 0., float(origin_z)))


def fail_free_attempt(state, now_ms, reason):
    if type(state) is not FreeAttempt:
        raise ValueError('valid free-flight attempt required')
    if state.result is not None:
        return state
    if (type(now_ms) is not int or now_ms < state.last_ms or
            type(reason) is not str or not reason or len(reason) > 128):
        raise ValueError('monotonic failure observation and reason required')
    return replace(state, result=PureResult('not-achieved', FREE_FLIGHT.identifier,
        state.attempt, now_ms - state.started_ms, reason, 0))


def observe_free_attempt(state, attempt, now_ms, pose, velocity, *, contacts=None, completed=False):
    if type(state) is not FreeAttempt:
        raise ValueError('valid free-flight attempt required')
    if state.result is not None:
        return state
    reason, observed, speed = _motion_sample(state, attempt, now_ms, pose, velocity,
                                              contacts, completed, state.pose)
    if reason:
        return fail_free_attempt(state, state.last_ms if reason == 'invalid-attempt-clock' else now_ms, reason)
    # Both endpoints over the same convex floor cover the continuous sweep.
    if not supported(state.pose) or not supported(observed):
        return fail_free_attempt(state, now_ms, 'course-boundary')
    airborne = state.airborne or observed[2] > state.origin_z + .20
    completion = state.completion_ms if state.completion_ms is not None else (now_ms if completed else None)
    since, dwell = None, 'open'
    if completion is not None:
        eligible = (airborne and state.origin_z - .02 <= observed[2] <= state.origin_z + .07 and
            math.hypot(*speed[:2]) <= .12 and abs(speed[2]) <= .12)
        since, dwell = _landing_dwell(state.stationary_since_ms, completion, eligible,
                                     state.last_ms, now_ms)
        if dwell == 'expired-window':
            return fail_free_attempt(state, now_ms, 'wrong-landing')
    state = replace(state, last_ms=now_ms, pose=observed, airborne=airborne,
                    completion_ms=completion, stationary_since_ms=since)
    if dwell == 'stable-window':
        return replace(state, result=PureResult('achieved', FREE_FLIGHT.identifier,
            attempt, now_ms - state.started_ms, None, 0))
    return state
