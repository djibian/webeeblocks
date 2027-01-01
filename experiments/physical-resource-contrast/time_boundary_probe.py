"""Offline contrast only: integer synthetic ticks, never a flight admission gate."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/physical"))
from physical_execution_domain import (  # noqa: E402
    AWAITING_COMPLETION, FLYING, INACTIVE, RECOVERY_REQUIRED,
    PhysicalExecutionDomain, PhysicalExecutionDomainError,
)


class Rejected(RuntimeError):
    pass


class Clock:
    now = 0

    def __call__(self):
        return self.now


class ConditionalVeto:
    """A falsification model, not an authority or a certified clock/bound."""

    def __init__(self, clock, endurance, reserve):
        self.clock = clock
        self.endurance = endurance
        self.reserve = reserve
        # Called before the earliest possible motor-on emission in this model.
        self.start = self.last = clock()
        self.stopped = False

    def check(self, operation_upper):
        now = self.clock()
        valid = (
            all(type(x) is int for x in (
                now, self.start, self.last, self.endurance,
                self.reserve, operation_upper,
            ))
            and 0 <= self.start <= self.last <= now
            and self.endurance > 0 and self.reserve > 0
            and operation_upper >= 0
        )
        if (self.stopped or not valid
                or now - self.start + operation_upper + self.reserve > self.endurance):
            self.stopped = True
            raise Rejected("ordinary operation vetoed")
        self.last = now


class Contrast(unittest.TestCase):
    def setUp(self):
        # Use the actual exclusion/completion state machine with fake reset,
        # ACK and completion collaborators. No transport is imported.
        self.domain = PhysicalExecutionDomain()
        self.emissions = 0
        if self.domain.phase == FLYING:
            self.complete_fake(INACTIVE)
        self.domain.run_reset_establishment(object)
        self.clock = Clock()
        self.veto = ConditionalVeto(self.clock, endurance=20, reserve=5)
        self.emissions = 0
        self.complete_fake(FLYING, lambda: self.veto.check(2))
        self.clock.now = 2

    def emit_fake(self, *checks):
        with self.domain.effect_transaction(*(checks or (lambda: None,))) as effect:
            effect.mark_emitted()
            self.emissions += 1
            return effect.mark_accepted()

    def complete_fake(self, next_phase, *checks):
        permit = self.emit_fake(*checks)
        self.domain.complete_accepted_effect(permit, next_phase, lambda: True)

    def test_deadline_alone_admits_too_long_operation(self):
        self.clock.now = 14
        self.assertLess(self.clock.now, 20 - 5)
        with self.assertRaises(Rejected):
            self.veto.check(2)
        with self.assertRaises(Rejected):  # no retry with a smaller bound
            self.veto.check(0)

    def test_exact_boundary_and_late_stage_recheck(self):
        self.clock.now = 10
        self.veto.check(5)  # exact synthetic equality
        with self.assertRaises(Rejected):
            with self.domain.effect_transaction(lambda: self.veto.check(5)) as effect:
                self.clock.now = 11  # fake blocking preparations
                self.veto.check(5)   # last check before mark_emitted
                effect.mark_emitted()
                self.emissions += 1
        self.assertEqual(self.emissions, 1)
        self.assertEqual(self.domain.phase, FLYING)

    def test_veto_does_not_change_recovery_eligibility(self):
        self.clock.now = 15
        with self.assertRaises(Rejected):
            self.emit_fake(lambda: self.veto.check(1))
        self.assertEqual(self.emissions, 1)
        self.assertEqual(self.domain.phase, FLYING)
        # Model only the exclusion domain: actual controller must independently
        # establish revoked teacher authority, same epoch, fresh flight, etc.
        self.complete_fake(INACTIVE)
        self.assertEqual(self.domain.phase, INACTIVE)

    def test_pending_completion_blocks_even_recovery(self):
        permit = self.emit_fake(lambda: self.veto.check(4))
        self.clock.now = 21  # deliberately violate the assumed bound
        self.assertEqual(self.domain.phase, AWAITING_COMPLETION)
        with self.assertRaises(Rejected):
            self.veto.check(0)
        with self.assertRaises(PhysicalExecutionDomainError):
            self.emit_fake()
        self.assertEqual(self.emissions, 2)
        # Only the existing causal completion proof changes this phase.
        self.domain.complete_accepted_effect(permit, FLYING, lambda: True)
        self.assertEqual(self.domain.phase, FLYING)
        # A late completion is not proof of timely motor-off.

    def test_ambiguous_emission_blocks_recovery_effect(self):
        with self.assertRaises(RuntimeError):
            with self.domain.effect_transaction(lambda: self.veto.check(4)) as effect:
                effect.mark_emitted()
                self.emissions += 1
                raise RuntimeError("fake missing ACK")
        self.assertEqual(self.domain.phase, RECOVERY_REQUIRED)
        with self.assertRaises(PhysicalExecutionDomainError):
            self.emit_fake()

    def test_sensor_stall_consumes_actual_elapsed_time(self):
        self.clock.now = 9
        with self.domain.observation_transaction(lambda: self.veto.check(2)):
            self.clock.now = 16  # deliberately violate assumed observation bound
        self.assertEqual(self.emissions, 1)
        self.assertEqual(self.domain.phase, FLYING)
        with self.assertRaises(Rejected):
            self.veto.check(0)
        # A post-call veto reports lateness, not an enforced deadline.

    def test_unknown_bound_fails_closed(self):
        with self.assertRaises(Rejected):
            self.veto.check(None)

    def test_regressing_clock_fails_closed(self):
        self.veto.check(0)
        self.clock.now = 1
        with self.assertRaises(Rejected):
            self.veto.check(0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
