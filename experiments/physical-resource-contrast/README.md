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
