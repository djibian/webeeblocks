"""Native variable-course evaluator, never a pupil-program implementation.

For classroom simulation, each evaluator attests the canonical native scene at
startup, then trusts its static geometry while continuing fresh 8-ms dynamic
observations. Deliberate direct scene edits are outside the classroom threat
model. No caller supplies observations or a validation boolean.
The Linux launcher remains gated on the separate native/GUI qualifications.
"""
import csv
import logging
import math
import os

from tools.grand_prix.evaluator_observation_v2 import NativeCourseObservation
from tools.grand_prix.a7_retreat import retreat_direction
from tools.grand_prix.evaluator_scene_identity_v2 import read_native_evaluator_scene
from tools.grand_prix.evaluator_native_contacts_v2 import read_contacts
from tools.grand_prix.evaluator_native_kinematics_v2 import _now_ms, read_kinematics
from tools.grand_prix.native_field_lookup_v2 import NativeFieldLookup
from tools.grand_prix.native_scene_snapshot_v2 import NativeSceneSnapshot
from tools.grand_prix.oracle_attempt_v2 import (
    start_pure_attempt, observe_pure_attempt, fail_pure_attempt,
)
from tools.grand_prix.oracle_u import DEADLINE_MS, RADIUS
from tools.grand_prix.route_courses_v2 import active_context_from_identifier
from tools.grand_prix.free_flight import FREE_FLIGHT
from tools.grand_prix.oracle_free_flight import start_free_attempt, observe_free_attempt, fail_free_attempt, supported
from tools.grand_prix.route_evaluator_wire_v2 import Challenge, EvaluatorHandshake, parse_flight_channel
from tools.grand_prix.route_flight_observation_v2 import parse_flight_observation
from tools.grand_prix.route_terminal_v2 import LANDING_TILE

ORACLE = 'grand-prix-route-v2'
SCENE_POLICY_CONTINUOUS = 'historical-continuous-v1'
SCENE_POLICY_CLASSROOM_STATIC = 'classroom-static-v1'
LOGGER = logging.getLogger(__name__)


class NativeRouteEvaluator:
    """One native process; failure is irreversible until a newer RESET attempt.

    READY requires 500 continuous ms of independently observed canonical ground
    pose, motion, contacts and the flight controller's own stable-ground bit.
    A lost tick or invalid read revokes this attempt, rather than repairing the
    observation in place. A later attempt must establish fresh ground evidence.
    """

    def __init__(self, robot, identifier, *, scene_policy=SCENE_POLICY_CONTINUOUS):
        if scene_policy not in (SCENE_POLICY_CONTINUOUS, SCENE_POLICY_CLASSROOM_STATIC):
            raise ValueError('unknown native evaluator scene policy')
        self._scene_policy = scene_policy
        self._robot = robot
        self.course = active_context_from_identifier(identifier)
        self._free = self.course is FREE_FLIGHT
        own = robot.getSelf()
        self._reply = own.getField('description') if own is not None else None
        if self._reply is None:
            raise RuntimeError('native evaluator description absent')
        self._reply.setSFString('')
        self._scene_fields = NativeFieldLookup()
        # Classroom: full native readback once, before any READY, without a
        # per-tick signature/cache. Historical continuous policy is retained
        # strictly for engineering comparisons and negative-mutation tests.
        self._scene_snapshot = (NativeSceneSnapshot(self.course)
                                if scene_policy == SCENE_POLICY_CONTINUOUS and not self._free else None)
        self._vehicle = read_native_evaluator_scene(
            robot, self.course, self._scene_fields, self._scene_snapshot)
        self._self_id = own.getId()
        self._vehicle_id = self._vehicle.getId()
        if type(self._vehicle_id) is not int or self._vehicle_id <= 0:
            raise RuntimeError('invalid native vehicle ID')
        self._channel = self._vehicle.getField('customData')
        self._request = own.getField('customData')
        self._model = own.getField('model')
        if any(field is None for field in (self._channel, self._request, self._model)):
            raise RuntimeError('native evaluator channel absent')
        # Ground coordinates must not be recalibrated from a restarted
        # evaluator's possibly airborne/terminal pose. The verified floor is
        # the z=0 Plane and the pinned robot's centered Cylinder is 30 mm high.
        # Read its actual base fields (read-only), as in the native contact
        # witness, and refuse a changed model instead of moving the oracle.
        bounds_field = self._vehicle.getBaseNodeField('boundingObject')
        physics_field = self._vehicle.getBaseNodeField('physics')
        bounds = bounds_field.getSFNode() if bounds_field is not None else None
        physics = physics_field.getSFNode() if physics_field is not None else None
        if (bounds is None or bounds.getTypeName() != 'Cylinder' or
                physics is None or physics.getTypeName() != 'Physics'):
            raise RuntimeError('native pinned vehicle physics unavailable')
        for key, expected in (('height', .03), ('radius', .05)):
            field = bounds.getField(key)
            value = field.getSFFloat() if field is not None else None
            if type(value) not in (int, float) or not math.isfinite(value) or abs(value - expected) > 1e-9:
                raise RuntimeError('native pinned vehicle bounds changed')
        self._origin_z = bounds.getField('height').getSFFloat() / 2
        self._last_ms = None
        self._clock_failed = False
        self._closed_attempt = 0
        self._context = None
        self._wire = EvaluatorHandshake(identifier)
        self._ground_since = None
        self._challenge_since = None
        self._ready = False
        self._active = None
        self._start_ms = None
        self._positive_written = False
        self._a3_trace_path = (None if self._free else os.environ.get('WEBEEBLOCKS_GP_A3_TRACE')
                               if self.course.progression == (3, 1) else
                               os.environ.get('WEBEEBLOCKS_GP_A8_TRACE')
                               if self.course.progression is None else None)
        self._a3_trace = [] if self._a3_trace_path else None
        self.observation = None
        self.phase = 'waiting'
        self.last_error = None

    def _close(self, now, reason, *, error=None, retreat=None):
        # A terminal cause must remain available until the pilot consumes it;
        # repeated failed ticks may never erase the latched terminal witness.
        if self._context is not None and self._context.attempt <= self._closed_attempt:
            return
        self._reply.setSFString('')  # revoke ALIVE before terminal classification
        if self._context is not None:
            self._closed_attempt = self._context.attempt
        self.last_error = reason if error is None else type(error).__name__ + ': ' + str(error)
        self.phase = 'authority-revoked' if self._positive_written else 'failed'
        self._ready = False
        self._ground_since = None
        if self._active is not None and not self._positive_written:
            self._active = (fail_free_attempt if self._free else fail_pure_attempt)(self._active,
                max(now, self._active.last_ms), reason)
            # The pilot alone publishes negative vehicle.customData outcomes.
            # This evaluator only attests a bounded cause on its own private
            # description channel; RESET cannot interpose on a vehicle write.
            cause = self._active.result.reason
            if (self._active.attempt == self._context.attempt and cause in (
                    'envelope-contact', 'course-boundary', 'altitude',
                    'low-outside-zone', 'wrong-landing')):
                suffix = f' retreat_dir={retreat}' if retreat is not None else ''
                self._reply.setSFString(
                    f'GP_ROUTE_TERMINAL_V1 attempt={self._context.attempt} '
                    f'config={self._context.config} epoch={self._context.epoch} '
                    f'time_ms={now} reason={cause}{suffix}')
        if self._context is not None:
            LOGGER.warning('GP_ROUTE_EVALUATOR_CLOSED attempt=%d time_ms=%d reason=%s detail=%r',
                           self._context.attempt, now, reason, self.last_error)
            # Actual post-PID position, not the requested Blockly takeoff
            # height. Observation only: no changes to admission or limits.
            if reason == 'altitude' and self.observation is not None:
                position = self.observation.kinematics.position
                velocity = self.observation.kinematics.velocity
                LOGGER.warning(
                    'GP_ROUTE_ALTITUDE_WITNESS attempt=%d time_ms=%d '
                    'actual_z=%.6f vz=%.6f origin_z=%.6f lower_z=%.6f ceiling_z=%.6f',
                    self._context.attempt, now, position[2], velocity[2],
                    self._origin_z, self._origin_z-.02, self._origin_z+1.15)
        # A2 native CI: discriminate a terminal-pad footprint miss from a
        # premature descent. This post-refusal witness is strictly diagnostic:
        # it cannot change the latched reason, oracle, 8-ms step or flight.
        if (reason == 'low-outside-zone' and not self._free and self.course.progression == (2, 1)
                and self._context is not None and self._active is not None
                and self.observation is not None):
            previous = self._active.progress.pose
            observed = self.observation.kinematics.position
            velocity = self.observation.kinematics.velocity
            target = self.course.landing_goal()
            half = LANDING_TILE / 2 - RADIUS
            LOGGER.warning(
                'GP_A2_TERMINAL_SWEEP attempt=%d time_ms=%d '
                'before=%.9f,%.9f,%.9f after=%.9f,%.9f,%.9f '
                'velocity=%.9f,%.9f,%.9f target=%.9f,%.9f '
                'offset_before=%.9f,%.9f offset_after=%.9f,%.9f '
                'safe_half=%.9f crossings=%d/%d',
                self._context.attempt, now,
                *previous, *observed, *velocity[:3], *target,
                previous[0] - target[0], previous[1] - target[1],
                observed[0] - target[0], observed[1] - target[1],
                half, self._active.progress.count, self.course.count)
        if self._a3_trace and not self._positive_written:
            self._write_a3_trace(now, reason)
        # A positive result is written only once. After publication, invalid
        # observations still revoke ALIVE, but may not overwrite a success that
        # the pilot already latched. The pilot independently fails if it had
        # not consumed valid success+landed before loss of ALIVE/the deadline.

    def _record_a3_tick(self, before, observation, completed):
        after = self._active.progress
        self._a3_trace.append((
            before.started_ms, before.last_ms, observation.time_ms, observation.flight.time_ms,
            *before.progress.pose, *observation.kinematics.position,
            *observation.kinematics.velocity[:3],
            before.progress.leg.active_leg, before.progress.count,
            after.leg.active_leg, after.count, completed, observation.flight.ground_confirmed,
        ))

    def _write_a3_trace(self, now, verdict):
        # Buffer only the first attempt, bounded by the native mission clock.
        # Format and write after publishing the native verdict and liveness.
        samples, self._a3_trace = self._a3_trace, None
        target_x, target_y = self.course.landing_goal()
        half = LANDING_TILE / 2 - RADIUS
        try:
            with open(self._a3_trace_path, 'w', encoding='utf-8', newline='') as output:
                rows = csv.writer(output)
                rows.writerow((
                    'start_ms', 'before_ms', 'time_ms', 'flight_sample_ms',
                    'before_x', 'before_y', 'before_z', 'x', 'y', 'z', 'vx', 'vy', 'vz',
                    'before_leg', 'before_crossings', 'leg', 'crossings', 'completed', 'ground',
                    'required_crossings', 'target_x', 'target_y', 'safe_half',
                    'before_margin_x', 'before_margin_y', 'margin_x', 'margin_y',
                    'terminal_ms', 'verdict',
                ))
                for index, sample in enumerate(samples, 1):
                    before_x, before_y, _, x, y = sample[4:9]
                    terminal = (now, verdict) if index == len(samples) else ('', '')
                    rows.writerow((
                        *sample, self.course.count, target_x, target_y, half,
                        half - abs(before_x - target_x), half - abs(before_y - target_y),
                        half - abs(x - target_x), half - abs(y - target_y), *terminal,
                    ))
        except OSError as error:
            LOGGER.warning('GP_A3_TRACE_UNAVAILABLE %s', error)

    def _outcome(self, status, reason=None):
        marker = (f'WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt={self._context.attempt} '
                  f'oracle={ORACLE} status={status}')
        # Publish only approved factual categories, never the native exception
        # detail, hidden route data, internal state or a guessed diagnosis.
        if status == 'not-achieved' and reason in (
                'envelope-contact', 'course-boundary', 'altitude',
                'low-outside-zone', 'wrong-landing', 'time-limit'):
            marker += f' reason={reason}'
        return marker

    def _ground(self, observation):
        p = observation.kinematics.position
        v = observation.kinematics.velocity
        m = observation.kinematics.orientation
        roll = math.atan2(m[7], m[8])
        pitch = math.asin(max(-1., min(1., -m[6])))
        yaw = math.atan2(m[3], m[0])
        return (observation.flight.ground_confirmed and
            math.dist(p[:2], (0., 0.) if self._free else self.course.route.legs[0].start) < .03 and
            0 <= p[2] and abs(p[2] - self._origin_z) < .05 and
            math.hypot(*v[:2]) < .12 and abs(v[2]) < .15 and
            max(abs(w) for w in v[3:]) < .10 and
            max(abs(roll), abs(pitch), abs(yaw)) < math.radians(2) and
            all(point.point[2] <= .012 for point in observation.contacts.points))

    def _landed(self, observation):
        p, v = observation.kinematics.position, observation.kinematics.velocity
        m = observation.kinematics.orientation
        target = None if self._free else self.course.landing_goal()
        return (observation.flight.ground_confirmed and
            (supported(p) if self._free else abs(p[0] - target[0]) <= .14 and abs(p[1] - target[1]) <= .14) and
            self._origin_z - .02 <= p[2] <= self._origin_z + .07 and
            math.hypot(*v[:2]) <= .12 and abs(v[2]) <= .12 and
            max(abs(w) for w in v[3:]) < .10 and
            abs(math.atan2(m[7], m[8])) < math.radians(2) and
            abs(math.asin(max(-1., min(1., -m[6])))) < math.radians(2) and
            all(point.point[2] <= .012 for point in observation.contacts.points))

    def tick(self):
        """Observe only live native APIs, after one real 8-ms Supervisor step."""
        if self._clock_failed:
            self._reply.setSFString('')
            raise RuntimeError('terminal native clock failure')
        # Retain the last still-fresh response while reading this tick. Clearing
        # and then replacing it on every healthy tick would expose a transient
        # empty field to the concurrently stepping pilot. Failures revoke
        # immediately in _close; valid ticks publish exactly one final value.
        try:
            now = _now_ms(self._robot.getTime())
        except Exception:
            self._clock_failed = True
            self._close(self._last_ms or 0, 'invalid-native-clock')
            raise
        if self._last_ms is not None and now <= self._last_ms:
            self._clock_failed = True
            self._close(self._last_ms, 'regressed-native-clock')
            raise RuntimeError('terminal native clock failure')
        if self._last_ms is not None and now - self._last_ms != 8:
            self._close(now, 'native-observation-gap')
            self._last_ms = now
            return
        self._last_ms = now
        try:
            source = self._robot.getFromId(self._vehicle_id)
            if (self._robot.getSelf().getId() != self._self_id or
                    source is None or source.getId() != self._vehicle_id):
                raise RuntimeError('native source replaced')
            raw = self._request.getSFString()
            event = parse_flight_channel(raw, self.course.identifier)
            if event is None:
                if self._context is not None:
                    self._close(now, 'native-context-revoked')
                else:
                    self._reply.setSFString('')
                return
            context = event if type(event) is Challenge else event.challenge
            if context.attempt <= self._closed_attempt:
                # Keep the exact terminal witness long enough for the independent
                # pilot to consume it, but never carry it into another epoch.
                if context != self._context:
                    self._reply.setSFString('')
                return
            if context != self._context:
                if type(event) is not Challenge:
                    self._context = context
                    self._close(now, 'start-without-fresh-reset')
                    return
                if self._context is not None and context.attempt <= self._context.attempt:
                    # During startup the pilot can lose raw idle/ground before
                    # its stable-ground bit exists, and issue a new nonce for
                    # the same still-unused attempt. No response was issued:
                    # discard that partial window and attest the new epoch.
                    # A Ready, admitted or refuted attempt cannot use this path.
                    unused_bootstrap = (context.attempt == self._context.attempt and
                        self.phase == 'observing-reset' and not self._ready and
                        self._active is None)
                    if not unused_bootstrap:
                        self._close(now, 'changed-native-epoch-without-reset')
                        return
                self._context = context
                self._reply.setSFString('')
                self._active = None
                self._start_ms = None
                self._positive_written = False
                self.observation = None
                self._ground_since = None
                self._challenge_since = now
                self._ready = False
                self._wire = EvaluatorHandshake(self.course.identifier)
                # The previous terminal diagnostic belongs to the closed epoch.
                self.last_error = None
                self.phase = 'observing-reset'
            # The pilot publishes its first challenge AFTER that tick's sample
            # hook. An initial empty model may therefore last one pilot period;
            # this bootstrap wait never grants READY. Once data have been
            # observed, absence is terminal.
            model = self._model.getSFString()
            if (self.observation is None and type(event) is Challenge and
                    model == '' and now - self._challenge_since <= 32):
                return
            # Deliberate classroom trust model: static colliders were fully
            # attested at this evaluator's startup; only the drone changes.
            # Keep source-ID continuity and all live safety/mission readings.
            if self._scene_policy == SCENE_POLICY_CLASSROOM_STATIC:
                vehicle = source
            else:
                vehicle = read_native_evaluator_scene(
                    self._robot, self.course, self._scene_fields, self._scene_snapshot)
            if vehicle.getId() != self._vehicle_id:
                raise RuntimeError('native observation vehicle replaced')
            observation = NativeCourseObservation(
                now, read_kinematics(vehicle, now),
                parse_flight_observation(model, event, now), read_contacts(vehicle, now))
            if observation.flight.challenge != context or _now_ms(self._robot.getTime()) != now:
                raise RuntimeError('native context/tick changed during observation')
            previous = self.observation
            self.observation = observation
            if (self._active is not None and previous is not None and
                    math.dist(previous.kinematics.position, observation.kinematics.position) > .06):
                raise RuntimeError('discontinuous native pose')
            data = self._channel.getSFString()
            if type(event) is Challenge:
                if self._active is not None or data != f'WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 {context.attempt}':
                    raise RuntimeError('native reset marker mismatch')
                if self._ground(observation):
                    if self._ground_since is None:
                        self._ground_since = now
                else:
                    if self._ready:
                        self._close(now, 'native-reset-evidence-lost')
                        return
                    self._ground_since = None
                    self._ready = False
                    self._reply.setSFString('')
                if self._ground_since is not None and now - self._ground_since >= 500:
                    reply = self._wire.observe(raw, now, native_validated=True)
                    if not reply:
                        raise RuntimeError('native readiness wire refused')
                    self._reply.setSFString(reply)
                    self._ready = True
                    self.phase = 'ready'
                return
            if event.state != 'admitted':
                self._close(now, 'time-limit' if event.state == 'deadline' else 'runtime-failure')
                return
            if self._active is None:
                if not self._ready or event.start_ms > now or now - event.start_ms > 32:
                    raise RuntimeError('native start without fresh admission')
                self._active = (start_free_attempt if self._free else start_pure_attempt)(self.course, context.attempt,
                                                  self._origin_z, event.start_ms)
                self._start_ms = event.start_ms
            elif event.start_ms != self._start_ms:
                raise RuntimeError('native start timestamp changed')
            if now - self._start_ms >= DEADLINE_MS:
                self._close(now, 'time-limit')
                return
            if now == self._start_ms:
                self._reply.setSFString('')
                return  # ALIVE must be strictly after admission, as in the C++ guard.
            if data == self._outcome('not-achieved') or data == (
                    f'WEBEEBLOCKS_ACTIVITY_FAILURE_PROBE_V1 attempt={context.attempt} oracle={ORACLE}'):
                self._close(now, 'runtime-failure')
                return
            completed = data == (f'WEBEEBLOCKS_ACTIVITY_COMPLETION_V1 attempt={context.attempt} oracle={ORACLE}')
            if data == self._outcome('achieved') and not self._positive_written:
                raise RuntimeError('unissued native positive outcome')
            if data not in (f'WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 {context.attempt}',
                            self._outcome('achieved')) and not completed:
                raise RuntimeError('native outcome/attempt marker mismatch')
            reply = self._wire.observe(raw, now, native_validated=True)
            if not reply:
                raise RuntimeError('native liveness wire refused')
            if not self._positive_written:
                before = self._active
                self._active = (observe_free_attempt if self._free else observe_pure_attempt)(self._active, context.attempt, now,
                    observation.kinematics.position, observation.kinematics.velocity[:3],
                    contacts=[point.point for point in observation.contacts.points], completed=completed)
                if self._a3_trace is not None and context.attempt == 1:
                    self._record_a3_tick(before, observation, completed)
                result = self._active.result
                if result is not None:
                    if result.status != 'achieved':
                        retreat = (retreat_direction(before, observation)
                                   if result.reason == 'envelope-contact' else None)
                        self._close(now, result.reason, retreat=retreat)
                        return
                    if not self._landed(observation):
                        self._close(now, 'unconfirmed-native-landing')
                        return
                    self._channel.setSFString(self._outcome('achieved'))
                    self._positive_written = True
            elif not self._landed(observation):
                self._close(now, 'native-landing-evidence-lost')
                return
            self._reply.setSFString(reply)  # keep ALIVE after a positive publication
            self.phase = 'result-published' if self._positive_written else 'active'
            if self._positive_written and self._a3_trace:
                self._write_a3_trace(now, 'achieved')
        except Exception as error:
            self._close(now, 'invalid-native-observation', error=error)


def serve_native(robot, identifier):
    # Trusted, teacher-managed Grand Prix simulation only. This does NOT
    # establish anti-tamper security or authorize any physical Crazyflie flight.
    # Keep this entrypoint self-contained for native timing fallbacks that
    # execute its function body in isolation during CI.
    import os
    # A small startup-only readout for the Windows launcher. It observes
    # native simulation time, never scene authority, admission or outcome.
    # No extra step, command or wall-clock timeout. At most three lines.
    # The engineering timing probe remains a separate mode.
    startup_enabled = (
        os.environ.get('WEBEEBLOCKS_GP_STARTUP_CLOCK') == '1' and
        os.environ.get('WEBEEBLOCKS_GP_STEP_WALL_PROBE') != '1')
    startup_samples = []

    def observe_startup():
        nonlocal startup_enabled
        if not startup_enabled:
            return
        try:
            seconds = robot.getTime()
            ms = round(seconds * 1000)
            if ms < 0 or ms % 8 or abs(seconds * 1000 - ms) > 1e-5:
                raise ValueError('invalid native startup clock')
            if startup_samples and ms < startup_samples[-1]:
                raise ValueError('startup clock discontinuity')
            if (not startup_samples or
                    (len(startup_samples) == 1 and ms > startup_samples[0]) or
                    (len(startup_samples) == 2 and
                     ms > startup_samples[-1] and ms - startup_samples[0] >= 1000)):
                print(f'GP_ROUTE_STARTUP_CLOCK_V1 sample={len(startup_samples)} time_ms={ms}',
                      flush=True)
                startup_samples.append(ms)
                if len(startup_samples) == 3:
                    startup_enabled = False
        except Exception:
            # Missing/failed observation is not a native failure or a PASS.
            startup_enabled = False

    observe_startup()
    evaluator = NativeRouteEvaluator(robot, identifier,
                                     scene_policy='classroom-static-v1')
    if os.environ.get('WEBEEBLOCKS_GP_STEP_WALL_PROBE') != '1':
        while robot.step(8) != -1:
            evaluator.tick()
            if startup_enabled:
                observe_startup()
        return

    import sys

    def disable_probe(error):
        # A broken diagnostic output stream must not interrupt the evaluator.
        try:
            print('GP_STEP_WALL_PROBE_DISABLED ' + type(error).__name__,
                  file=sys.stderr, flush=True)
        except Exception:
            pass

    try:
        import time
        from tools.grand_prix.step_wall_probe import StepWallProbe
        probe = StepWallProbe(identifier, lambda line: print(line, flush=True))
    except Exception as error:
        disable_probe(error)
        while robot.step(8) != -1:
            evaluator.tick()
        return

    while True:
        try:
            start_ns = time.perf_counter_ns()
        except Exception as error:
            disable_probe(error)
            break
        status = robot.step(8)
        if status == -1:
            try:
                probe.flush()
            except Exception as error:
                disable_probe(error)
            return
        try:
            step_end_ns = time.perf_counter_ns()
        except Exception as error:
            disable_probe(error)
            evaluator.tick()
            break
        evaluator.tick()
        try:
            probe.record(robot.getTime(), start_ns, step_end_ns,
                         time.perf_counter_ns())
        except Exception as error:
            disable_probe(error)
            break

    # On any instrumentation failure, finish through the original path.
    while robot.step(8) != -1:
        evaluator.tick()

