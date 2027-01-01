# #157 – offline resource contrast (experiment only)

This experiment is **not a flight gate, qualification or product change**. It
runs the existing product interpreter against an entirely fictitious backend.
It also folds a program's syntax into independent, conditional resource
estimates without evaluating arithmetic, reading a physical sensor or selecting
a real branch. No radio, physical session, transport, permission or authority
is created. It does not alter any budget, limit, admission or CI obligation.

Run from the repository root (Python 3 and Node):

    python experiments/physical-resource-contrast/probe.py

Optional: pass a local JSON file containing eight already compiled AST records
in A1–A8 order, each with an `ast` field. The source must be independently
identified as the intended corpus; this probe does not establish .wbb
provenance or compile projects. The Python entry point prints only summaries
and never writes the supplied ASTs or traces to disk. The JS child protocol
contains those private values; do not publish its raw stdout or private input.

## Method and limitations

- The interpreter checks the real product profile, static step cost and fake
  execution traces. The four prefix contrasts stop at a fictitious takeoff
  intent and veto any sensor or other backend access; they are not a physical
  takeoff implementation.
- Resource fold: retain a map keyed by the last selected horizontal speed;
  compose sequential costs, merge branches by componentwise maximum per
  speed, expand literal repeat and call bodies, and include zero through the
  declared maximum iterations plus the final condition read for while.
  Count both operands of logic conservatively. For a calculated motion
  substitute the maximum of the **conditionally admitted** intersection
  (minimum of profile and existing transform upper limits). A rejected
  operand causes no further motion in the hypothesized guard. No expression
  is evaluated by this fold. Different component maxima need not jointly
  occur or correspond to a geometrically reachable path.
- Sum only nominal horizontal/vertical/turn durations from the actual
  HighLevelTimingPolicy plus explicit waits. This excludes takeoff, landing,
  feedback, observations, ACK, scheduling, retries, recovery, energy,
  environment and all real dynamics. Distance sums are path lengths, not
  radial excursions or clearance. Range reads are counts, not latency
  bounds. The diagnostic uses strict intersections, not the interpreter's
  floating-point boundary tolerance. Binary floats and rounded reporting are
  indicative, not certified outward-rounded bounds. Keep this experiment
  outside a physical gate.
- 142 actual shared-interpreter traces under synthetic sensor values check
  the diagnostic summary component by component, including speed changes,
  every branch in three repeats, bounded procedures, early exit, exhaustion
  of a loop and a sensor-only loop. The synthetic programs do not certify
  the admissibility of while, procedures or calculated operands in the
  existing physical host.

## Discriminant

One synthetic A7 loop costs 507 interpreter steps statically; its real
interpreter traces on fake values ask for 0, 3 or 100 motions, corresponding
to 0, 124.6875 or 4156.25 seconds of nominal motion duration. The last case
fails with LOOP_ITERATION_LIMIT (no real time elapses for its fake effects).
A sensor-only loop costs 406 steps, has zero nominal movement duration but
demands 101 sensor reads before that error. All of these are within the
existing 1000-step language budget; none is permission to fly.

A language-step budget or nominal motion sum alone cannot establish
motor-on time, energy or safe recovery. A finite structural summary is
useful for diagnosis and planning, not as the sole physical admission
criterion. The independent physical inputs in
`tools/physical/CONDITIONAL_FLIGHT_BUDGET.md` remain unproven. Do not
substitute simulation duration or a chosen constant for those inputs.

## Temporal boundary contrast (offline, no radio)

Run `python experiments/physical-resource-contrast/time_boundary_probe.py`
from the repository root. Eight synthetic tests reuse the actual
`PhysicalExecutionDomain` with fake ACK and completion collaborators. The
integer ticks (20 endurance, 5 reserve) are arbitrary, not seconds or
physical limits. The experiment is not a proposed production implementation.

Conditional contract: time starts no later than the first possible motor-on
emission. Before each ordinary operation require
`elapsed + complete_operation_upper + recovery_reserve <= endurance_lower`.
Unknown bounds, a regressing clock, or insufficient remaining time veto the
ordinary run; later checks cannot reopen it. The operation bound must include
host/radio preparation, ACK, completion evidence and cleanup as applicable.
The reserve is not available for ordinary work.

Two falsifications: a deadline-only check at tick 14 admits a two-tick
operation with only one ordinary tick left; a check before blocking
preparation passes at tick 10, but a second check at tick 11 must refuse the
same five-tick operation before emission. Sensor-only stalls consume elapsed
time despite producing no movement. An overrun during an already accepted
effect is not cured by a veto: the actual exclusion domain blocks a new
effect while completion is pending, or while an emitted effect is ambiguous.
The ordinary veto does not modify the stable flying phase and must not be a
precondition for the independent terminal recovery path.

Placement implications in the experimental branch (base `a89e7a64`;
verified domain and transport blobs also match `main@6f932b8d`):
- `setpoint_hl_transport._send_go_to_once` performs blocking request building
  and fresh flight checks after entering the exclusion; checking only on
  entry is insufficient. A last-chance veto must precede both ACK and effect
  emission markers after those checks, with any remaining latency bounded.
  `takeoff_transport` has the equivalent emission boundary.
- `DynamicPhysicalBackend.readRange` holds observation exclusion across the
  fresh read and cleanup; an entry check cannot enforce a blocking call's
  completion. `physical_run_activation._execute_exact_wait` checks caller
  lifetime in slices; a zero-argument lifetime check alone cannot reserve a
  complete operation's time. Interpreter work, LEDs, idle/IPC and ordinary
  landing also consume time; none can be assumed free.
- `ProductionTakeoffRunController.shutdown` revokes ordinary authorization
  and attempts independent recovery only from the eligible causal phase.
  Keep those predicates, the watchdog and recovery authority unchanged.
  No concurrent landing, reset or watchdog cut is justified by elapsed time.

A successful conditional veto does not certify time-to-motor-off. The
overrun counterexamples deliberately violate their synthetic operation
bounds; they demonstrate precisely why real upper bounds, including
uncertain/failing paths, must be supported independently. The conditional
evidence sheet remains the reference for assessing the missing inputs.
No new physical admission, profile, runtime or safety threshold is added.
