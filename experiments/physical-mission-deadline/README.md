# #157 — mission lifetime prototype (offline, not a flight candidate)

Base: `6f932b8dd79760df7ecbc0210fdbbae954a6e888`. This branch is an
experiment, not a proposal to activate real flight. It implements the
owner-approved 210 s ordinary mission ceiling in the actual host, using its
existing one-shot caller lifetime, Node worker termination and controller
shutdown. No battery threshold, endurance assumption, new radio authority,
changed interpreter/AST, enlarged physical domain or reduced budget is added.

- One host-local monotonic deadline begins immediately before the trusted
  takeoff transport, after teacher authorization and before possible emission.
  It cannot be restarted by caller traffic or worker RPCs.
- The existing caller intake stops at expiry, including the idle interval
  after takeoff without an execution request. Its terminal reason is the first
  observed revocation (deadline, EOF, invalid channel, stop).
- The same assertion reaches waits, current-program provenance, the static
  sequence and the dynamic worker. The worker's original **idle protocol
  timeout** remains distinct and is never refreshed by cancellation polling.
  A noncooperative Node process can be killed via the existing termination
  path. A synchronous backend call is allowed to settle; do not emit a new
  ordinary RPC after an observed expiry; do not send a competing recovery command.
- No timer thread sends a command. The surrounding host is still the sole
  owner of recovery, which does not depend on the ordinary-run assertion.
  A known stable FLYING phase may permit one independent LAND; ambiguity
  prevents that effect under the unchanged existing domain rules.

## Reproduce

With the existing Python/Node/Blockly test environment:

```sh
python tools/ci/test_physical_shared_interpreter.py
python tools/ci/test_physical_execution_domain.py
python tools/ci/test_dynamic_physical_run.py
python tools/ci/test_physical_host_inflight_sequence.py
python tools/ci/test_physical_caller_loss_races.py
python experiments/physical-mission-deadline/probe.py
for path in static dynamic; do
  for mode in idle wait; do
    python experiments/physical-mission-deadline/host_probe.py "$path" "$mode"
  done
done
python experiments/physical-mission-deadline/host_probe.py dynamic worker
```

Ten probe cases exercise true subprocess execution with synthetic time and
a fake backend, including actual noncooperative Node termination and no
ordinary replay. Five whole-host cases inject the same clock into the
existing fake authority/transport fixtures; verify the original 210 s
deadline is established before fake takeoff, keep caller IPC alive, trigger
expiry idle/in wait/in the dynamic worker, and verify one revocation,
eligible fake LAND and watchdog teardown in that order. The existing real
execution/ACK/completion test (radio collaborators fake) additionally runs
four deadline schedules: ACK, missing ACK, completion and epoch loss,
without changing the original EOF oracles.

## Bound of the result

**No 210-s physical motor-off promise.** The 50-ms cancellation polling
is a software pacing interval, not an upper bound on OS latency, radio
effect completion or controlled landing. Expiry during an already emitted
effect leaves the actual completion protocol in charge. A synchronous
blocked Python/radio call, pipe write, process reaping, or caller response
may prevent prompt control return; remaining blocking/provenance-to-emission
edges and battery/landing margin still need qualification. Do not send LAND
concurrently into an unresolved effect or cut the firmware watchdog just
because the program timer expired. The operation admission and interpreter
arbitrary budgets remain unchanged until stop/compute/resource properties
are sufficiently established, including the browser simulation path.
No cflib transport was used with hardware; no student program or private
trace is included. This is not a PR, Gate, checkpoint or authorization.

## Second experiment: commitment boundary (independent review R1/R2)

Parent prototype: e96eff2c2a8e2969bbc40c68e33d1e66b0b240cf.
The host supplies the same local CallerLifetime assertion to its existing
execution domain. All ordinary effect transactions now evaluate that veto
after preparation (including the ACK epoch read), immediately before committing
effect and ACK state and calling the transport once. The Color LED write uses
the same boundary; its pre-existing read-only receive fence is not a write.
The successful veto check is the logical commitment point, not an atomic
radio emission or a proven maximum elapsed time to emission. A loss after
commitment still follows ACK/completion/uncertainty handling, never a retry.

The ordinary landing marker is set by the controller only after commitment;
preparation alone does not set it. Both production adapters use the same
method. The lexical recovery transport independently checks revoked teacher
authority and physical evidence, and alone uses the recovery-specific
commitment (without the ordinary lifetime veto). A definitive rejection,
unknown outcome or post-commitment failure is not license for a second LAND.

Reproduction, from repository root (each case in a fresh process):
```sh
for c in motion-callback motion-epoch takeoff land-veto land-reject color; do
  python experiments/physical-mission-deadline/commit_probe.py "$c"
done
for c in static dynamic; do
  python experiments/physical-mission-deadline/host_probe.py "$c" landing-veto
done
```
The six probes use real transaction/transport/ACK code and fake radio and
clock. The two host probes reuse the existing broad fake transport with an
injected commitment boundary; they establish adapter wiring and owner
recovery, not the actual radio path. The earlier post-emission races remain
necessary to distinguish these two cases. Production current-program,
teacher, watchdog, powered-session and epoch assertions remain in place.
Unbound execution-domain handles remain available for isolated fixtures;
the exact production host passes its one guard through both compositions.
No new physical authority or second radio thread is created.

R3 (saturated host-to-caller response) and other synchronous blocking
boundaries are not corrected here. No actual 210-second landing guarantee,
battery threshold, algorithm-budget removal, native Gate or hardware test.

## Third experiment: caller response backpressure (independent review R3)

Parent: `1413aefbeeeedd439ee29feb70e52fc22dbad627`.
A blocked **host-to-caller** JSON reply previously retained the main host
thread in TextIOWrapper.write/flush indefinitely, even after CallerLifetime
revoked the ordinary attempt. Before the fix, the unchanged host with the
new static response-deadline probe reached established fake flight, then
remained alive for the entire 3 s discriminator until test cleanup closed
the peer. This reproduced R3, not an actual physical timing measurement.

The caller receiver and its existing lifetime are unchanged apart from
reusing the polling constant. The same lifetime delivers each serialized
non-authority response through one daemon using raw sendall. The ordinary
host waits at most a local IPC delivery interval (1 s, with 50 ms lifetime
polling), not for the peer to resume indefinitely. If delivery fails or is
still outstanding at timeout/revocation, the loop exits, retains the first
observed terminal reason, and invokes its existing recovery. A terminal
diagnostic on a readable channel gets one polling slice to settle; it does
not renew authority. No queue of outgoing replies, no retry of an incomplete
frame, no socket-mode change to disrupt the independent reader, no second
physical owner. One writer per serialized reply; no join of a blocked
writer before recovery. After recovery the host shuts down both directions
and closes the reader/socket. A possibly delivered late or partial response
is non-authority data and cannot reopen ordinary execution.

The 1 s parameter is an experimental *local response delivery* bound, not a
mission duration, instruction budget, radio bound or energy estimate. The
50 ms interval is a polling cadence rather than a hard real-time bound.
A daemon can still be outstanding until socket shutdown; actual Linux
kernel-backed contrasts verify its exit, not a universal OS guarantee.

Reproduction from root (each host invocation in its own process):
```sh
python experiments/physical-mission-deadline/response_probe.py
for path in static dynamic; do
  for c in response-deadline response-eof response-timeout response-partial; do
    python experiments/physical-mission-deadline/host_probe.py "$path" "$c"
  done
done
```
The two direct probes use real socketpairs: nominal serialized replies plus
a readable terminal diagnostic, and a large partial reply with a queued
ordinary request refused after revocation. The eight host contrasts use
real saturated sockets and fake physical collaborators. In the first three,
the peer never drains the prefilled buffer; the mission deadline, caller
half-close or response timeout must reach recovery without closing the peer.
The fourth first establishes flight and receives a normal validation reply,
then withholds reads of a long diagnostic reply; the actual partial frame
is observed only after host termination. Each case checks exactly one
eligible recovery, prior revocation, watchdog teardown and no outstanding
response writer while the peer remains open.

The earlier R1/R2 and post-commitment outcomes are unchanged. This corrects
R3 only, not all blocking backend/activation/worker boundaries. Linux
machine-only proofs; neither Windows native qualification nor a V5 Gate,
hardware flight, battery threshold or budget removal.

## Fourth experiment: child pipe backpressure and one worker lifecycle (R4)

Parent: `32978eeb115f37a9e95788ba2fedd3362865c930`.
The independent R4 contrast was reproduced on the unchanged parent with the
new host probe: the real in-flight Node child never reads stdin, the Linux
pipe capacity is explicitly reduced to 4096 bytes, the accepted AST has 60
additional variable assignments, and the host reaches established fake
flight. At expiry the caller's read times out (4 s discriminator); only
external test cleanup kills the child. No physical time bound is inferred.

One private worker session now owns the common validation/execution lifecycle.
All ordinary startup and successful RPC reply bytes use a single raw duplicate
pipe descriptor per serial write; one daemon owns that descriptor and closes
it. The host checks its existing ordinary veto during bounded IPC delivery
(2 s maximum local write wait, 50 ms polling). No parent TextIO write/flush,
no new writer queue, no retry of a partial frame. After a backend failure the
host already has the primary cause and AST site: it terminates the child
instead of sending an unnecessary failure reply down a potentially blocked
pipe. The stdout pump has one pending frame, with EOF/overflow/error separate
from the queue, not a blocking sentinel insertion. Stderr remains a bounded
tail. The two readers close their own streams.

One cleanup path polls/kills before any pipe close, observes exit or waits for
reaping at most 1 s, and gives the three pipe threads a shared 0.2 s settlement
window. No close on a reader-owned potentially locked stream. Only the unused
parent stdin wrapper is closed independently of the raw writer. A failed
kill/wait is recorded separately from an observed exit; `hostTerminated`
now requires a successful kill request and observed exit code, not just
a child that used to be live. The primary exception propagates even when
the child or daemons remain unresolved. No further backend dispatch is
possible from the abandoned one-shot session; host-owned recovery is separate.
The test harness, not product code, kills any deliberately unkillable child
after the recovery has been observed. This does not claim that such a child
is stopped or its resources universally released.

Reproduction from root (Linux with fcntl pipe-capacity injection):
```sh
python -W default experiments/physical-mission-deadline/worker_probe.py
python experiments/physical-mission-deadline/host_probe.py dynamic worker-pipe
python experiments/physical-mission-deadline/host_probe.py dynamic worker-kill-fail
```
The direct probes exercise: actually saturated return pipe, original backend
failure without diagnostic write, validation-only input timeout, actual
stdout flood stopped at one pending frame, mission expiry while waiting for
terminal child exit (successful reap and injected wait failure), and launch
error. The two host probes establish the prior full-host R4 discriminator,
then inject a kill failure with a live child and prove teacher revocation,
eligible LAND and watchdog teardown before external cleanup. All children
in the tests are eventually reaped by the product or the explicit harness.
The previous ten worker probes under `-W default` and the new direct probes
showed no ResourceWarning on this Linux run; not a universal OS guarantee.

The 2 s **delivery/exit** intervals and settlement windows are IPC/process
limits, not new algorithmic budgets. The distinct existing 2 s stdout idle
limit remains unchanged for now; long legitimate calculation without RPC,
Popen and synchronous backend/activation/physical calls remain to qualify.
No change to the shared JS, AST semantics, admitted physical domain, mission
limit or radio path. No hardware, Windows native Gate, budget removal or
physical authorization.

## Fifth experiment: one physical envelope proof and explicit handoff (R5)

Parent: `4112d31c702709682af691f8d3962f5873b59c51`.
The independent review identified a synchronous reachable-envelope traversal
during post-takeoff activation, where the host waits for activation ownership.
The same proof was also reconstructed again when the shared interpreter ran.
The host probe now counts the *actual top-level proof traversal*, not calls
through one particular imported alias. With the new probe and the unchanged
parent code/fixtures, `dynamic proof-execute` fails: the recorded sequence is
`[False, True, True, True]` (one proof before causal takeoff and three after).
The candidate records `[False]` on both idle/execute paths.

The existing immutable physical envelope is established by its validating
constructor; a normal constructor cannot supply arbitrary altitude facts.
One exact proof object from backend-free shared validation before reset is
passed to the dynamic landing transport and backend. The backend supplies
that object to the one-shot interpreter wrapper. Every consumer verifies the
exact AST (including teacher binding); standalone construction without evidence
still performs the full proof, and invalid or foreign evidence fails closed.
No cache, independent altitude input, proof from IPC, new evaluator or change
in admitted actions. This evidence is just a trusted process-local immutable
fact, not a credential against hostile Python code. Mutable authorization,
program provenance, watchdog, epoch, flight phase, observer and completion
checks are not replaced by it.

Check the same ordinary-run veto at preflight boundaries, at dynamic
post-takeoff composition boundaries and at the final handoff. If already
expired, activation itself retains responsibility for terminal shutdown and
does not return an ordinary run owner. The handoff probe injects expiry at
the end of color-transport construction and observes exactly one teacher
revocation, eligible fake LAND and watchdog stop, and no returned owner.
The idle case explicitly waits for a successful controller handoff; the
execute case tests the actual shared-interpreter/host chain with a fake
physical wait reaching the deadline.

Reproduce from repository root:
```sh
python tools/ci/test_physical_dynamic_preflight.py
python tools/ci/test_physical_dynamic_backend.py
python tools/ci/test_dynamic_physical_run.py
python experiments/physical-mission-deadline/host_probe.py dynamic proof-idle
python experiments/physical-mission-deadline/host_probe.py dynamic proof-execute
python experiments/physical-mission-deadline/host_probe.py dynamic proof-handoff
```

This removes the specific redundant pure traversal underlying R5 and rejects
expired handoff at observed boundaries. It does NOT prove that activation can
recover during an arbitrary indefinitely blocking session, physical constructor,
takeoff, backend/observer or teardown call: the host still waits for the
activation owner. No competing LAND or pretend bounded join. The shared JS
worker still validates its own input, and the previous preflight proof budget,
Runtime algorithms/budgets, physical bounds and worker idle timeout remain
unchanged. Next investigate the remaining blocking ownership boundaries
and legitimate computation without RPC before any budget removal. Linux
machine-only contrast and regression; no native Gate, hardware, battery
threshold or release.

## Sixth experiment: prepare the same one-shot worker on the ground (R6, process launch)

Parent: `96fe474d5fdd8e567d00b6203d2c562ec2146fcd`.
The independent R6 review held the second Popen in flight and demonstrated
that the host could not recover while that pure process launch was retained.
The new whole-host contrast counts **actual Popen calls** relative to the
causal takeoff marker. With the new harness on the exact unchanged parent,
`dynamic prepared-launch` fails with `[False, True]`; candidate `[False]`.

One `PreparedSharedProgram` now owns the existing _worker_session from
backend-free ground validation until the one-shot run or abandonment.
`prepare-bound-program` validates the exact AST and capabilities in the real
JS worker, sends the existing validated receipt and parks on input. A single
`execute-prepared-program` frame (op only) resumes that same AST in the
same child. A different AST or extra fields cannot replace the bound AST.
The proof and veto identity must be exact; a physical run cannot construct
without this prepared worker. No daemon service, reuse across missions,
heartbeat, queue or physical authority in the child. Existing standalone
validation/execution interfaces remain for their independent tests and callers;
production dynamic activation uses only preparation. The shared Runtime still
performs its existing run-time validation: no budget or semantic change.

Activation retains cleanup ownership until successful handoff: a failed
preflight, activation, refusal, dead child before takeoff, expired handoff or
idle shutdown closes the same session. Liveness/parked state and caller veto
are checked before reset, at the pre-emission preparation boundaries, and at
handoff/resumption. These are observations, not atomic process-liveness and
radio commitments. A dead worker discovered before causal takeoff vetoes the
departure; if death races the actual emission, ordinary effects still require
the existing host/physical authority and terminal recovery is necessary.

Whole-host tests in addition to the prior oracles:
- prepared-launch: actual one ground process; expiry during execution,
  one eligible fake recovery and teardown.
- prepared-ground-eof: retain Popen before launch, observe caller EOF with
  launch still held, release it; any returned child is cleaned, no reset,
  no takeoff or owner. This is **not** preemption of an indefinitely blocked
  preflight Popen, but there is no airborne process launch.
- prepared-refusal: teacher refusal after preparation, child reaped,
  no takeoff or owner.
- prepared-dead: kill the parked child during teacher approval, no
  takeoff/ordinary owner, receipt revoked, watchdog stopped.
- Prepared worker nominal trace, one-shot, exact proof and guard mismatch,
  closed session, late ground launch and malformed continuation tested
  in test_physical_shared_interpreter.py against real child processes.
- The previous whole-host worker fault modes now preload a test-only hook
  in the real worker. It validates normally then stalls after the validated
  frame. For worker-pipe and worker-kill-fail the harness fills the
  constrained 4096-byte pipe after successful preparation (the resumed op
  alone is small). Real continuation write blocked; expiry leads to the
  existing recovery, including the kill-fail contrast where the child can
  still be alive until external cleanup. The direct R4 probes remain
  unchanged and independently exercise initial/full RPC return pipes.

Reproduce from repository root:
```sh
python tools/ci/test_physical_shared_interpreter.py
python tools/ci/test_dynamic_physical_run.py
for mode in prepared-launch prepared-ground-eof prepared-refusal prepared-dead worker worker-pipe worker-kill-fail; do
  python experiments/physical-mission-deadline/host_probe.py dynamic "$mode"
done
```

This is the process-launch part of R6 only. The final live epoch read after
takeoff, blocking physical operations and activation ownership wait remain
unresolved. No new concurrency in the physical authority chain; no competing
LAND. A permanently stalled first Popen can still delay ground host exit;
no claim of bounded OS resources, preemption, physical latency or native
qualification. Existing 2 s worker idle limit, JS cost budget and physical
proof budget remain; distinguish compute silence from protocol delivery/exit
before removing them. No hardware, battery threshold, native Gate or release.

The lexical takeoff factory test fixtures formerly captured a transport
after deliberately failing activation and then used it. With the new ready
check this correctly sees a closed worker. Those tests instead exercise the
same real lexical transport and their unchanged observation/packet oracles
inside the simulated controller's start, while preparation is alive, then
abort the fake activation and close its child. No readiness guard is mocked.

## Seventh experiment: compose before departure and check readiness at commitment (R6)

Parent: `0f11cdcfb9b53d419041aa6a038d4937c2cce7f4`.
This targets the two remaining concrete counterexamples in the independent
review of that parent. It does not claim that every physical blocking call
is interruptible.

### Ground composition

Use the existing host-local start callback, invoked after the exact inactive,
teacher-authorized powered-session bundle exists and before the causal TAKEOFF.
Create the dynamic landing/motion and color transports, backend and one-shot
controller there, retaining the existing live epoch reads and exact proof.
Only then start the absolute mission timer and commit TAKEOFF through the
existing transport. No ordinary owner is published before causal flight.
The physical controller now returns the same immutable bundle retained before
emission, instead of rebuilding an identical one after flight. The prepared
run and recovery retain that exact object; the handoff verifies its identity.
The initial recovery altitude remains the proven takeoff height until an
accepted vertical completion; bind the same altitude source before departure.
Preparation uses INACTIVE, execution and effects still require FLYING and
the existing fresh authority, watchdog, epoch, observations, ACK and completion.
No new physical owner, concurrency, or cached replacement for a live check.

`dynamic composition-epoch` holds the exact final composition epoch reader,
after color construction, on an Event; EOF is observed while retained, then
the harness lets the real fake-session read return. Same new harness on the
exact parent gives airborne marker [True] and fails the new oracle. Candidate
[False], no emission/owner, known inactive, teacher receipt revoked, watchdog
stopped, child reaped. This solves the previously observed *airborne
composition* retention by never departing before composition; it does not
preempt a permanently retained ground read. In
`dynamic composition-epoch-change`, the retained check is instead supplied
a foreign epoch, and refuses departure with the exact composition error,
no LAND and no ordinary owner. The former proof-handoff scenario now injects
the 210-second expiration immediately after the fake causal takeoff rather
than in color construction, because the latter is no longer airborne; same
no-transfer and exactly-one recovery oracles.

### Final commitment

Move (do not duplicate) the prepared-worker readiness check from the end of
pre-takeoff range/supervisor preparation to the dynamic override of the same
takeoff commit seam as LAND, after final ACK epoch verification and before
either mark-emitted. Ordinary mission veto remains the final local check.
The base (static) transport simply commits as before. If readiness fails,
the ACK and effect transactions are still prepared, no packet and no false
ambiguous ACK. The check observes process/protocol state; no atomicity with
send, no new heartbeat, no universal worker progress guarantee.

`NativeAdmissionTests.test_dead_prepared_worker_vetoes_at_final_ack_commit`
uses real lexical production takeoff, admission, ACK and effect domains with
fake radio; real prepared Node process killed and reaped *after* successful
final ACK epoch read. Same test on the parent explicitly records a fake
command-9 packet and FLYING despite dead child; candidate refuses before
emission, phase INACTIVE, ACK unpoisoned. This lexical test uses the same
intentionally captured controller fixture, not a full-host recovery oracle.
`dynamic prepared-dead-after-takeoff` kills the prepared process after the
fake causal takeoff instead: failed handoff, receipt revoked, one eligible
fake LAND followed by watchdog stop, child reaped. Not a guarantee of
immediate detection of death after a successfully published idle owner.

Reproduce from repository root:
```sh
python tools/ci/test_physical_admission_observers.py NativeAdmissionTests.test_dead_prepared_worker_vetoes_at_final_ack_commit
for mode in composition-epoch composition-epoch-change proof-handoff prepared-dead-after-takeoff; do
  python experiments/physical-mission-deadline/host_probe.py dynamic "$mode"
done
```

All prior runtime rules and budgets, proof, mission duration and battery
policy unchanged. Remaining synchronous takeoff completion/authority checks,
decision-channel teardown, handoff process readiness and physical backend
calls have not been made universally interruptible. The host still waits for
the activation owner. A permanent failure of the live session/epoch source
can also prevent a qualified recovery; distinguish it from an artificial
retention of a redundant preparation. Continue with a discriminating
legitimate-computation-without-RPC experiment (separate computation silence
from delivery and terminal-process settlement), and physical ownership audit.
No native Gate, hardware, battery threshold or authorization for flight.

## Eighth experiment: separate computation from IPC and finish decision teardown on the ground

Parent: `01cb91ee03f29b5d9dddc60dae113cd2a2056394`.
Targets the two residual counterexamples of the independent review
(issue #157, comment 8288499077).

The teacher decision channel is closed by the existing ground start callback
before composition and mission commitment. One attempt only; if that attempt
fails, no departure. The fallback finally closes it if preparation never
reached that point. The outer raw socket disposal is unchanged and outside
the physical recovery chain. A retained close is now a ground retention, not
an airborne one; this is not preemption of an arbitrary OS call.

Only execution of the prepared child with the exact trusted CallerLifetime
and its original bound assertion callback may use the irreversible armed
mission deadline instead of the two-second computation-silence limit.
Ground validation and standalone executions retain the previous idle limit.
No new physical authority or timer; loss of caller, deadline, and failure
remain causal vetoes. No change to the worker or JS cost budget or Python
physical proof budget.

A silent stdout is not the same as an incomplete message. The existing
stdout pump reads available bytes, accumulates at most one bounded UTF-8
frame plus the existing single-frame queue, and requires a newline.
The two-second delivery limit starts when the first bytes of a partial
frame are observed, not when computation starts; subsequent bytes do not
refresh it. Truncated EOF, invalid UTF-8, oversize and overlapping frames
fail closed. The separate bounded input delivery and two-second process
exit settlement after terminal result are retained. The final worker
readiness observation also rejects a partial frame. This measures observed
delivery, not a kernel-level real-time bound.

Reproduce from repository root:
```sh
python -W default experiments/physical-mission-deadline/worker_probe.py
for mode in teacher-close-eof teacher-close-failure compute-finite compute-deadline compute-eof compute-partial; do
  python experiments/physical-mission-deadline/host_probe.py dynamic "$mode"
done
```

With only the new host harness substituted on the exact parent,
`teacher-close-eof` fails: retained close observed FLYING [True].
Candidate [False], no departure or owner, receipt revoked, watchdog stopped,
prepared child reaped. The exception variant also refuses departure.
`compute-finite` on parent fails at 2.006 s with
"shared interpreter protocol timed out"; candidate completes normally with
ordinary LAND. This uses a real Node process, the normal AST takeoff /
set_variable / land, and an injected 2.4 s CPU busy wait in the actual
Runtime beforeStep hook; it is a discriminating synthetic delay, not a claim
that this AST naturally takes that time. The infinite-computation variants
observe more than two seconds of silence while alive and without recovery,
then inject the 210 s clock boundary or EOF: one eligible fake recovery LAND,
receipt revoked, no owner, watchdog teardown and child reaped.
The partial-frame variant instead sends an opening brace and stalls;
delivery timeout triggers the same recovery without a mission expiration.
Worker probes cover exact lifetime binding/unarmed rejection, terminal exit
limit, fragmented valid UTF-8 and truncated/invalid/oversized frames.

Replay: 33 whole host invocations (7 static, 26 dynamic), the previous
lifetime/commit/response/worker probes with the new worker cases, and 24
targeted physical regression scripts completed locally. No native Gate,
real hardware or battery qualification. Synchronous physical operations,
activation-owner settlement and actual process/OS calls are not universally
preemptible. No change to the physical envelope or battery policy. Next
distinguish structural/resource limits of admission/proof from arbitrary
execution cost ceilings, and continue the physical ownership audit using
counterexamples rather than adding speculative mechanisms.

## Ninth experiment: remove the 1000-step ceiling from the supervised physical execution

Parent: `2b6cc51a654d79c793528403d7669a17d1d68053`.
Targets the concrete natural witness of independent review #157 comment
8289603478, not another pacing experiment or an increase of the limit.

The existing host selects the private prepare-supervised-program operation
only when PreparedSharedProgram has the exact trusted CallerLifetime and its
bound assertion. That child validates the same AST and backend capabilities
and parks on the ground, without the static execution-cost estimate. The
existing exact continuation (one op only) is still authorized exclusively by
the original callback, same proof/binding, readiness and armed lifetime check.
No new timer, process, backend, source of authority or caller option.
The normal prepare-bound-program, validate-bound-program and run-bound-program
operations retain their previous bounded behavior.

In the shared Node Runtime a separate CommonJS-only runSupervised entry
validates program and capabilities and uses the existing executeProgram /
evaluate / executeSequence, with the private SUPERVISED_EXECUTION marker
instead of an execution counter. The three historical step consumption
sites do not decrement any counter in this mode. This is not a large or
infinite numeric budget. Browser run, its maxSteps, static cost checks and
conditional-loop constraints are unchanged; the browser API has no supervised
entry and its exported evaluate cannot opt out by passing null. The unchanged
ordinary IPC grammar cannot request a mode switch. The terminal result
explicitly uses remainingBudget:null in supervised mode; the host checks
that exact result shape/mode (null only in the armed mode; nonnegative integer
otherwise). The physical owner does not consume a counter.

Natural witness: takeoff 0.8, x=0, repeat 20 {repeat 20 {x=x+1}}, land.
The AST's static/actual cost is 1625; an auxiliary JS bounded run with
maxSteps=2000 proves 375 residual, whereas default run fails at 1000.
This is a diagnostic control only. The identical AST through the actual
parent whole-host composition is refused in ground preparation
("reachable execution exceeds runtime budget before takeoff"). Candidate
whole host executes it through one actual Node child launched on the ground:
x=400, no remaining counter, single fake causal takeoff and ordinary dynamic
LAND before receipt revocation/watchdog stop, exit zero. No artificial
slowdown or hardware execution. The standalone/validation-only and ordinary
prepared paths still refuse this identical AST before effects. New whole-host
negative variants reject a read of an unassigned variable and an excessive
vertical altitude before reboot / departure (the latter before child launch).
Direct contrasts also reject unarmed or foreign lifetime continuation,
a terminal result inconsistent with its mode, and a partial stdout frame
delivered byte-by-byte slowly enough to exceed the unchanged delivery timer.

Teacher channel clarification from the independent review: the logical
decision is terminal before departure; the sole close attempt is at ground
preparation (or fallback if not reached). A propagated exception aborts
activation. Real socket shutdown/close catches OSError and is best effort;
the earlier wording must not be interpreted as physical fd closure attested
or all OS errors causing refusal. No retry, additional authority or airborne
teacher communication is introduced.

Reproduce from repository root:
```sh
python experiments/physical-mission-deadline/budget_probe.py
for mode in budget-finite budget-structure budget-envelope compute-finite compute-deadline compute-eof compute-partial; do
  python experiments/physical-mission-deadline/host_probe.py dynamic "$mode"
done
python -W default experiments/physical-mission-deadline/worker_probe.py
```
For the parent contrast, substitute ONLY the candidate host_probe.py and
budget_probe.py harnesses on the exact parent and run dynamic budget-finite.

Local replay: 36 whole-host invocations (7 static, 29 dynamic), 10 lifetime
tests, 6 effect commitment contrasts, 2 response contrasts, 10 worker probe
groups and the new budget probe. 24 targeted physical regression scripts
including the composite dynamic_physical_run, and six existing JS runtime
suites (elapsed_time, else_if, procedures, while, breakpoints, observability)
with Blockly present. Local evidence only.

The Python proof budget MAX_PROOF_STATEMENTS=10000, structural/depth/IPC
bounds, loop and capability restrictions, simulation budgets (including
20000), envelope and dynamic effect/recovery requirements remain. This
change does not enable every A1-A8 physical program, prove an upper bound
on a physically engaged call, prove battery safety, or certify flight.
Next: isolate the physical proof cost from actual physical safety, using
a discriminating repeat witness and conservative composition of intermediate
altitudes/branch envelopes where sufficient; avoid a second evaluator or
another arbitrary ceiling. Retain the ownership/physical interruption audit
and separate browser STOP/RESET yielding qualification. No native Gate or
real flight.

## Tenth experiment: structural physical proof without the 10,000-visit ceiling

Parent: `df42cd4c51e2e20f9d79565578c23f38ec2726b4`.
Responds to independent review #157 comment 8291160359.

Remove MAX_PROOF_STATEMENTS and the mutable proof_budget completely.
The existing physical preflight visitor still checks every source statement's
fields, integrated action semantics, control depth, both if branches and
repeat bounds. For each sequence, it computes both the absolute nominal
altitude enclosure for its first traversal and a relative exact-dyadic
summary (terminal min/max, all-prefix min/max, including empty prefix).
No expression evaluation or branch selection, no new authority or effect.
Only the existing preflight module changes in product code.

For summaries A then B, terminal extrema add; prefix extrema are the
extrema of A and displaced prefixes of B. Branch union is componentwise.
For repeat n, terminal extrema are n times terminal extrema of the body;
prefix extrema are body extrema plus min/max of the first/last iteration
entry displacement. Each repeat body is visited once, never n times.
If the resulting terminal bounded interval is contained in the incoming
interval, the first traversal itself is an inductive invariant and proves
every further traversal. This avoids artificial accumulated error for a
demonstrably invariant loop. Otherwise apply the summary to the remaining
n-1 iterations. Single-addition paths retain actual binary64 addition.

**Numerical contract:** exact Fraction values are derived from the same
binary64 operands validated by high_level_semantics. Summaries do not
assume real addition equals repeated float addition. For non-grid
additions the count of vertical additions on the longest possible path
is used only to bound rounding by count * 2^-53 m, not to limit execution
or proof. If every delta and both incoming endpoints are multiples of
2^-52 m, exactness follows for the established altitude domain; no margin
is charged. For an accepted non-grid enclosure, at step k the unrounded
sum stays within the exact prefix enclosure plus (k-1) half-ulp errors,
hence within the nominal [0.2,1.5] domain and its half-ulp bound. This
induction covers every prefix and terminal, not only net displacement.
Monotonicity of addition permits considering endpoints of incoming
intervals. On conversion to binary64 use outward rounding, never a
permissive epsilon. No change to physical arithmetic, control depth,
literal movement bounds, transport guards or immutable AST proof identity.
The existing host accepts only a <=8192-byte newline-terminated caller
message before staging an exact binding; the structural visitor works
on that bounded source, not on the number of expanded iterations. This
does not assert a real-time bound for arbitrary direct internal API inputs
or OS operations.

**Discriminants:**
- 711-byte natural AST takeoff .8 / x=0 / repeat 20^3 {x=x+1; x=x+1}
  / land. Parent fails with "physical safety proof exceeds bounded
  statement budget"; candidate through actual host and Node child
  returns x=16000, null remainingBudget, one proof and one Popen before
  departure, single causal fake takeoff, ordinary LAND, revocation,
  watchdog stop and child exit 0. No pacing, physical radio or real flight.
- Proof only: 18 nested repeat 20 containing wait visits exactly 19 source
  statements and preserves .5 m, rather than trying 20^18 waits.
  Balanced vertical dyadic 20^3 {up .125; down .125} visits 5 statements
  and proves [.75,.875], terminal .75. Non-grid .1 up/down with 18 nested
  repeats at .8 proves a fixed point, exactly [.8,.9], terminal .8, with
  20 visits. None of the vast effect sequences is executed.
- Reject intermediate overshoots, repeated branch drift, and the actual
  binary64 counterexample .26 + four .31 (sequential result
  1.5000000000000002). Exact dyadic boundary 1.5 remains accepted.
  Non-grid interior with 16000 vertical visits remains admissible.

**Differential proof-only evidence and explicit limitation:** compare the
real exact parent validator and new validator with deterministic seed 157,
1200 dyadic ASTs (787 accepted with identical four extrema, 413 both
refused), 1200 mixed decimal ASTs (762 jointly accepted, 436 jointly
refused, 2 conservative candidate-only refusals), and 3840 boundary cases
(2026 jointly accepted, 1792 jointly refused, 22 conservative candidate-only
refusals). No acceptance of a parent altitude refusal and no under-enclosure
of a parent accepted path in these 6240 inputs. The 24 candidate-only
refusals are real residual loss of boundary completeness, not safety
violations established for those ASTs. Example: at .2, repeat twice
{up .1; down .1}; old floating terminal .20000000000000004 is admissible,
conservative interval is not. Keep these differences visible; do not
weaken the envelope or assert identical admission. The invariant shortcut
reduces the boundary-grid candidate-only refusals from 107 to 22 without
a second traversal. The remaining uncertainty requires independent
assessment before any integration or change to the authorized domain.

Reproduce from repository root:
```sh
python tools/ci/test_physical_dynamic_preflight.py
python experiments/physical-mission-deadline/host_probe.py dynamic proof-budget-finite
python experiments/physical-mission-deadline/envelope_probe.py /path/to/exact-parent/tools/physical/physical_dynamic_preflight.py
```
For the whole-host parent contrast substitute only the candidate
host_probe.py and budget_probe.py into the exact parent. For the differential
probe verify the reference source hash against the parent tree before use.

Local replay: 37 whole-host invocations (7 static, 30 dynamic), 10 lifetime
tests, 6 effect commitment contrasts, 2 response contrasts, 10 worker probe
groups, budget_probe, 24 targeted physical regression scripts (composite
dynamic_physical_run included). No change to browser Runtime/profile budgets,
conditional loop/call capability, battery policy, or execution authority.
No native Gate or physical certification. Synchronous physical operations
remain non-universally preemptible. Next: independent numerical and
architectural review; examine the remaining boundary refusals against the
required A1-A8 physical domain and choose the least complex justified remedy,
not tolerance expansion or another artificial count limit.

## Eleventh experiment: recover flat-repeat boundary admissions

Parent: `4ce526bd658fd4c7f6f648eac6bd9890cb941873`.
Implements the local refinement discriminated by independent review #157
comment 8291648851. Only physical_dynamic_preflight.py changes in the
product. No change to nominal altitude bounds, physical effect admission,
ownership, Runtime semantics or either removed budget.

The inductive invariant and algebraic enclosure remain the ordinary path.
Only if enclosing the remaining repeats raises a preflight error *after*
the first body traversal was successfully validated, inspect the already
validated body. Stop inspection at a repeat, including repeats inside
either if branch. For a body with no descendant repeat, reuse the same
visitor and exact binary64 additions/branch extrema for the remaining
literal repetitions. Failure of this local proof still refuses. No retry
of first traversal validation, no new evaluator, no epsilon, no inherited
permission; the same relative summary is retained for the parent sequence.
Such repeat-free bodies are disjoint, and the existing Runtime literal
count 1..20 bounds each source occurrence to at most 20 visits; the
inspection does not descend into nested repeats. No global proof limit or
exponential fallback. If the language's literal-count contract changes,
revisit this complexity argument instead of preserving 20 as a proof budget.

A direct comparison of source counts and exact results proves the local
scope: balanced .2 up/down .1 at count 20 (<=41 visits), .3+4*.3 and
.9-7*.1, and both branches of a flat repeat recover the previous exact
binary64 extrema. A real floating overshoot (.26+4*.31) still refuses;
an invalid first traversal never invokes refinement. A repeat through
an if branch is not replayed (<=6 visits for the test). The 18-nested-repeat
balanced .2 contrast remains refused conservatively with <=58 visits;
that refusal is not an invariant required of future proof algorithms.
The nominal .8 fixed point still uses 20 visits as before.

Natural whole-host contrast: `dynamic boundary-finite` (takeoff .9,
repeat 7 down .1, land). Exact parent refuses before departure for the
conservative envelope; candidate has one proof and one real Node worker
prepared on the ground, one causal fake TAKEOFF, seven fake vertical
effects with exact sequential binary64 altitude, nominal terminal
.20000000000000015, ordinary LAND then revocation/watchdog stop, exit 0.
The chosen parameters are compatible with the lesson progression starting
at A3; the harness uses its historical fake qualification profile. This is
not an A3 mission success, physical transport measurement or authorization.

Differential replay vs the original sequential arithmetic validator
(blob 6fc0b338b274ca67a0f1e114827cf190bbc6b10d on df42cd4c):
- 1200 dyadic: 787 identical admissions, 413 matching refusals.
- 1200 decimal seed157: 764 matching admissions, 436 matching refusals.
- 3840 boundary cases: 2048 matching admissions, 1792 matching refusals.
All 24 previously observed conservative refusals restored, zero parent
altitude refusals admitted, no under-enclosure. `--extended` adds 12000
decimal ASTs (seeds158..167): 7414 matching admissions, 4575 matching
refusals, 11 residual conservative refusals (previous exact prototype:
7407/4575/18, independent review). No new unsafe admission or observed
under-enclosure. Not a claim of universal admission equivalence for
arbitrary nested loops; no arbitrary threshold to force completion.

**Private owner-witness probe, no WBB, AST or solution committed.**
Recompiled the 8 corrected locally supplied WBB files using the actual
browser Blockly 13.2.1 assets prepared previously, current candidate
product scripts including route setup up to host resource acquisition,
and ProjectFiles.validateProjectText portable import. All 8 ASTs exactly
match the previously compiled corrected witnesses. A1-A3: identical
nominal extrema on parent and candidate. A4-A6: identical rejection by
physical literal-distance check (computed horizontal movements). A7:
identical unsupported `call` rejection; A8: identical exact-first-takeoff
rejection (leading assignments, among further unqualified capabilities).
These are first causal proof outcomes only, not a complete list of each
activity's physical limitations; no student program executed. The 11
residual synthetic cases do not affect admission of these known eight
witnesses. Generated vendor assets are not Git source blobs; evidence is
local semantic compilation plus exact AST identity with the earlier probe,
not native Webots qualification.

Reproduce the public contrasts:
```sh
python tools/ci/test_physical_dynamic_preflight.py
python experiments/physical-mission-deadline/host_probe.py dynamic boundary-finite
python experiments/physical-mission-deadline/envelope_probe.py /path/to/df42cd4c/tools/physical/physical_dynamic_preflight.py --extended
```
For the whole-host parent contrast use the exact 4ce526bd parent with
only the new host_probe.py substituted. Local replay: 38 whole-host
invocations (7 static, 31 dynamic), ten lifetime tests, six commitments,
two response tests, ten worker groups, budget_probe, 24 targeted physical
scripts (composite included). No new JS source or simulation behavior.

Next meaningful product contrast: inspect the computed horizontal movement
needed from A4. The shared interpreter already evaluates motion operands
and the trusted physical transport rechecks the numeric and physical
constraints before an effect; establish a single exact-language preflight
and admission path without a duplicate evaluator or weakening the
live numeric/range/authority guards. Keep computed vertical and takeoff,
call, loops, profile admission and battery as distinct obligations.
Pursue native STOP/RESET yielding and engaged physical blocking/recovery
on independent discriminants. Do not iterate indefinitely on synthetic
boundary cases without a demonstrated A1-A8 requirement. No native Gate,
material qualification or authorization of flight.

## Twelfth experiment: computed horizontal distance (A4–A6)

Parent: `4d230ac3a78579de4b6d782205b33444d13eb44c` ; independent
review #157 comment 8292562284. Scope: the first actual A4 capability
obstacle, not general profile admission or qualification of all A1–A8.

**Explicit experimental dependency.** The activities.js blob
`e23d274024ab977e0572a9d71356ba2cbe2198ce` is imported byte-for-byte from
the *unintegrated* #1348 Ready `2c40a87b9993dade166ffc48bc9cd74b8a445783`.
No change to that PR, and no assertion that its red Gate is resolved.
Only that profile factory is composed here; the old browser setup remains
unchanged on this experimental branch. This temporary parallel definition
is not an architecture to integrate: the eventual candidate must reuse
the integrated common factory for both hosts after #1348 is settled.
Local comparison of all eight complete browser and Node profile documents
gave exact JSON identities. No new profile catalogue or supplied bounds.

The Python visitor proves nominal altitude as before. A structurally
horizontal move with an expression object contributes zero Z delta; this
is *not* prevalidation of the operand's physical distance. Direction and
literal numeric guards are unchanged. The prepared worker alone validates
the expression (finite number literals without coercion, exact operation
and range direction), collects the existing AST facts and requires the
canonical A4–A8 profile for computed horizontal motion. The existing
ActivityContract.preflightAst checks statements/directions/ranges and
literal bounds; the exact profile identifier comes from the already
host-staged binding, not a separately supplied set of bounds. The single
parked worker retains the AST and profile through the parameter-free
continuation, under the same externally armed 210 s lifetime. The profile
identity is checked against the staged identity before reset and the
active binding is still checked against the staged identity before
composition. Legacy unprofiled/unsupervised worker modes refuse computed
horizontal motion. Programs without computed horizontal operands retain
their existing admission path; this is deliberately not general profile
enforcement or an extension to computed vertical/takeoff, calls or while.

The existing shared interpreter evaluates the expression once per effect
and applies the profile motion bounds, including the direction-specific
bound, without expanding them by tolerance in this supervised/profile
path. The simulation tolerance and valid compiled AST semantics are
unchanged; malformed numeric literals and coercible expression fields
are now rejected by the common validator. Trusted downstream host
numeric, direction, freshness, authority, transport physical bounds,
ACK/completion and recovery guards are unchanged. The altitude proof
cannot be used as evidence that any arbitrary sensor value is admissible.
No second evaluator, new budget, energy estimate, or expanded physical
domain. Profile [0.01,1.9] forward and [0.01,0.6] lateral still intersect
the *existing* physical [0.1,2.0] move domain. No claim about XY
confinement or sensor/radio hardware.

**Causal positive and negative contrast.** `motion-finite` natural
A4 AST (takeoff .8, left range(front)−.2, land), real host + real Node
worker, fake range .5 and transport/time. Exact parent with only amended
host_probe.py substituted: `motion-parent` refuses before worker launch,
reset or takeoff (distance_m must be a finite number). Candidate: one
ground proof/worker, one causal fake takeoff, one fresh front range,
exact .3 m fake left move, ordinary LAND, revocation and watchdog stop,
remainingBudget=null. The fake motion transport is instrumented with the
real body_relative_move numeric guard before registering an effect.
Separately, the real trusted SETPOINT_HL transport with fake radio/ACK
is exercised for .05, 2.1, true, string, NaN: no packet, known flight
retained for recovery. No real movement or mission success asserted.

18 A4 whole-host contrasts including positive:
- 8 ground refusals (string, bool, coercible array operation, wrong unit,
  forbidden up range, unassigned variable, wrong profile, unknown profile)
  before reset/TAKEOFF, no effects.
- 9 in-flight negative cases: profile-max,
  profile-epsilon, profile-rounding, physical-min, zero, range-failure,
  range-deadline, divide-zero, boolean-result. All have one causal fake
  takeoff, no MOVE, one eligible recovery after revocation and watchdog
  teardown. Deadline is injected just after sensor read; no ordinary
  response is required after closure.
- Profile-rounding deliberately characterizes a residual: .8−.2 produces
  .6000000000000001, above .6. Unlike the altitude proof, this is the
  actual calculated binary64 value and the simulation tolerates it. The
  candidate errs conservatively at the strict profile boundary; review
  whether the existing pedagogical numerical contract should be reused
  at that boundary, without relaxing the separate strict physical guard.
  This contrast is not a requirement to keep that refusal forever.
- Worker wire negatives: no computed move in run-bound, validate-bound,
  prepare-bound, unprofiled supervised modes; unknown profile or
  arbitrary startup motionBounds refused; profile substitution in the
  continuation refused before RPC.

**Private corrected owner witnesses.** All eight WBB recompiled using
existing Blockly 13.2.1 browser VM, candidate product sources and exact
previous corrected witness ASTs; eight identities confirmed. On those
ASTs, nominal proof + real worker ground preparation (no continuation
or effect): A1–A6 pass; A7 still fails unsupported call; A8 still fails
exact first takeoff (initial assignments). For A1–A3 this is their
historical admission path, not new profile enforcement. A4–A6 now
cross both the proof and canonical profile checks, but this does not
prove the live calculated distances, timing, hardware admission or
mission execution. No private WBB/AST contents published.

Replayed 38 prior host modes, 10 lifetime tests, 6 commitment cases,
2 response tests, 10 worker groups and budget_probe PASS; 25 targeted
physical scripts PASS including the new wire and trusted radio-fake
negatives; 10 JS suites PASS (physical capability, motion expressions,
breakpoints, observability, variables composite, while, procedures,
elapsed time, Grand Prix progression and route profile). Sparse local
sources reconstructed from exact parent blobs; initially missing test
dependencies fetched and final reruns PASS. Numerical oracle replay
(6,240 historical, 12,000 extended) unchanged, including 11 residual
conservative altitude refusals. No native Webots Gate or hardware.

Reproduce from repository root:
```sh
python tools/ci/test_physical_shared_interpreter.py
python tools/ci/test_physical_setpoint_hl_transport.py
for mode in finite profile-max profile-epsilon profile-rounding physical-min zero range-failure range-deadline string bool invalid-op invalid-unit forbidden-range unassigned wrong-profile unknown-profile divide-zero boolean-result; do
  python experiments/physical-mission-deadline/host_probe.py dynamic "motion-$mode"
done
```
For the historical negative, use exact parent with only this host_probe.py
and run `dynamic motion-parent`. Resolving #1348, full canonical profile
admission, real sensor/physical distance domain intersection, STOP/RESET,
engaged blocking/recovery and battery remain explicit obligations. Next
structural need from the exact A7 owner witness: assess using the already
compiler-expanded `call.body` with the same shared interpreter and
nominal proof composition, separately from conditional loops and A8
leading assignments. No authorization to fly or integrate.

## Thirteenth experiment: A7 procedure bodies and shared numeric semantics

Parent exact `03569b702afa38d3cd659d53674373974dda2143`; independent
review #157 comment 8301350301. This is a bounded experimental advance,
not a Ready candidate or flight qualification. The canonical profile
factory from the pending #1348 remains byte-identical; its duplicate
declaration is intentionally not an integrable product architecture.

**Four product files, no new evaluator, protocol, counter or authority.**
The existing compiler expands procedure calls as `{kind,name,body}`.
The physical capability visitor descends the body exactly as for repeat
(and does not declare call as a radio action). The Python nominal proof
checks the exact call fields and composes the existing sequence's prefix
and terminal extrema at the current altitude. It does not interpret the
name, evaluate expressions, expand the body again or alter the AST.
The shared JS validator checks the procedure name, assigned variables
and nested flight boundaries. In particular `_repeat_free` now examines
call bodies transitively: a repeat hidden under calls/if cannot trigger
a nested replay. A locally mutated contrast omitting that check fails
the new regression ("replayed repeat hidden under call"). The same
flat refinement recovers .9 minus seven .1 steps through a call
(terminal .20000000000000015); an unsafe prefix still refuses.

The worker uses existing AST facts to require the canonical supervised
profile for any call, even a literal or empty procedure without computed
motion. The same profile preflight admits A7/A8, rejects A4–A6 calls
and unknown profiles; no runtime procedure-name lookup or RPC call
method. Legacy standalone/validation-only and ordinary prepared modes
cannot admit this extension. The continuation stays one-shot and
cannot substitute the profile. Conditional loops and elapsed time are
still not admitted. No general admission change for other programs.

The interpreter now applies the **existing** simulation tolerance
(1e-10) independently of the step counter. Both executions pass the
original binary64 value, without snap, clamp or rounding. Literal
profile preflight remains strict. The physical transport, altitude
proof, command/ACK and recovery boundaries are unchanged.

| Calculated input | Shared profile result | Strict physical transport |
| --- | --- | --- |
| .8-.2 left = .6000000000000001 | admit | admit |
| .80000000005-.2 left | admit | admit |
| .8000000002-.2 left | refuse | no MOVE |
| 2.1-.2 forward = 1.9000000000000001 | admit | admit |
| .3-.2 left = .09999999999999998 | admit | refuse |

This is profile continuity, not new physical tolerance: transport test
also refuses nextafter(.1,-inf) and nextafter(2.0,+inf) before any packet,
retaining known flight for recovery; pure geometry accepts exact .1 and
2.0. The whole-host range/transport fixtures are fake but run the actual
Node child, proof, lifetime, activation and guarded horizontal semantics.

**Causal contrasts.** On the exact parent reconstruction with only the
new host harness, `procedure-parent` refuses before worker/reset/takeoff
with unsupported call. Candidate `procedure-finite`: one ground proof
and child, one fake causal TAKEOFF, call measuring/assigning x=.3, two
traversal calls with nested call, two exact left .3 moves and two down/up
pairs, normal LAND, then revocation and watchdog teardown; exact variable
result, remainingBudget=null, child reaped. Repeated execution request
fails closed. `procedure-literal-a7` also succeeds, proving admission
does not depend on a calculated operand. A6 literal, unknown profile, bad
name and unassigned variable refuse on ground; excess altitude, nested
LAND and while inside call refuse before launching the worker. Range
failure or mission deadline after read inside call lead to no MOVE or
vertical effect, one eligible fake recovery LAND after revocation and
teardown. This is not a universal bound on physical recovery.

Reproduction from root (each host invocation is a fresh process):
```sh
python tools/ci/test_physical_dynamic_preflight.py
node tools/ci/test_physical_capability_contract.js
python tools/ci/test_physical_shared_interpreter.py
python tools/ci/test_physical_high_level_semantics.py
python tools/ci/test_physical_setpoint_hl_transport.py
python experiments/physical-mission-deadline/budget_probe.py
for mode in finite literal-a7 literal-a6 unknown bad-name unassigned envelope nested-land loop-while loop-until loop-zero loop-a6 loop-vertical loop-failure loop-deadline loop-limit range-failure range-deadline; do
  python experiments/physical-mission-deadline/host_probe.py dynamic "procedure-$mode"
done
for mode in finite profile-max profile-epsilon profile-rounding profile-within forward-rounding physical-min-rounding physical-min zero range-failure range-deadline string bool invalid-op invalid-unit forbidden-range unassigned wrong-profile unknown-profile divide-zero boolean-result; do
  python experiments/physical-mission-deadline/host_probe.py dynamic "motion-$mode"
done
```
The meanings of profile-rounding and profile-epsilon supersede the
previous experimental refusal at one ulp: the latter now exceeds the
existing tolerance. The budget probe compares browser VM and Node
supervised numerical results and exact values, while confirming the
old budget/API boundaries. The capability regression uses the real
semantic compiler with minimal Blockly-shaped fixtures and nested
definitions, not a second compiler. No private student files published.

Local Python 3.12.16 / Node 24.24.0, sparse reconstruction of exact
parent blobs; 38/38 prior whole-host modes plus 20/20 motion and 11/11
procedure modes PASS; six commitment probes, lifetime, response,
worker and budget probes PASS. Targeted physical scripts including
dynamic activation, shared interpreter, execution domain, caller loss,
24 admission-observer and seven pre-takeoff readiness tests PASS.
Capability, breakpoint, observability and route-profile JS suites PASS.
No new replay of the prior exhaustive altitude corpus: its existing
constructs are unchanged; new tests discriminate call composition and
the transitive replay guard rather than duplicate the prior evidence.
Full Blockly-based composite dynamic-run/progression suites and actual
private A1–A8 .wbb recompilation not run here (Blockly dependency
unavailable); full range-observer composite also could not run its
firmware-dependent diagnostic (binary not retrieved). No native Gate,
material qualification or release.

Next: independently challenge this exact experiment (especially
procedure canonical admission without expressions, prefix bounds,
transitive replay, range/stop handling and numerical continuity).
Reassess actual A7 witness after call admission; distinguish conditional
loops from A8 assignments before TAKEOFF and elapsed time. #1348's
native red Gate and #1342 remain unresolved; the common profile must
be integrated once (not copied). Independent STOP/RESET browser,
engaged physical blocking/recovery and battery remain obligations.
UNPROVEN / flight_authorized=false.

## 14. Conditional loops in the supervised profile

The procedure-loop modes above supersede the historical procedure-while
refusal. Run the same commands as in section 13. The capability visitor
checks both the condition and body. The canonical profile and shared JS
validator remain mandatory even without a call or computed movement.

The nominal proof checks the body once, combines its summary with the
empty path and repeats that union algebraically N times. Any exit after
k visits has N-k empty slots. This includes zero visits, every intermediate
prefix and the final exit. Nested loops cannot enter flat repeat refinement.
N is the existing validated AST maximum, enforced before the next body
entry by JS. Removing that language limit would invalidate this proof for
general vertical bodies. No condition evaluation in Python, new quota,
physical authority or change to simulation. Conservative refusals remain.

The host probes use fake observations and transport. WHILE and UNTIL each
move twice with three readings. UNTIL also exits immediately. A condition
still true at N triggers recovery without another move. Sensor failure
and expiry on the first reading allow no move. A6 without calls and a
compensated but unsafe vertical excursion refuse on the ground.
