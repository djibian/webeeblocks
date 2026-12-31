# Reference Crazyflie capability matrix

This matrix records the **currently integrated** student-facing capability surface
for the reference hardware in issue #157. It is a product inventory, not a
workflow-state database and not a claim that deterministic host integration is
already real-device qualification.

**Scope update — 2026-12-30:** [#72](https://github.com/djibian/webeeblocks/issues/72) and [#157](https://github.com/djibian/webeeblocks/issues/157) target real execution across A1–A8, not one final activity. The rows below inventory the established primitive-level paths and their A1–A8 profile exposure, from `grand_prix_progression.js` and `grand_prix_route_v2/setup.js`. Exposure is distinct from physical compatibility and qualification. See the exact source audit in #157 for the progression gaps. The current qualification launcher uses teacher-named run authority; the product target removes pedagogical role management, not the independent technical authority and explicit operator action. No physical qualification or flight authorization is inferred.

Status vocabulary:

- **covered** — the generic Blockly/AST intent and the current Webots execution
  path both support the capability;
- **partial** — generic semantics exist, but the current Webots backend exposes
  only part of the intended hardware surface;
- **missing** — no current student-facing generic semantics/Webots behavior
  exists;
- **infrastructure only** — the capability is useful internally but is not a
  student-facing primitive;
- **deterministic physical path integrated** — the trusted physical-host execution
  path is covered by deterministic fake/injected-hardware regressions, but no
  corresponding real-device qualification is claimed;
- **physical unproven** — no current integrated evidence establishes the
  corresponding student physical execution path.

| Reference capability | Hardware source | Generic Blockly / AST | Current Webots path | Physical path | A1–A8 exposure | Status / smallest gap |
| --- | --- | --- | --- | --- | --- | --- |
| Take off / land | Crazyflie 2.1 airframe / flight control | `webeeblocks_v2_takeoff`, `webeeblocks_v2_land` → `takeoff`, `land` | Current WWI backend advertises and implements both actions | Exact-AST live capability/preflight is integrated. The trusted host deterministically composes causal takeoff and exact terminal command-10 landing through the same teacher/session/watchdog/supervisor/SafeLink/acknowledgement/exclusion authority domain; accepted landing completes only after fresh same-epoch non-flying/high-level-inactive evidence. This is fake/injected-hardware proof, not real-flight qualification | A1–A8 | **covered** in simulation; **deterministic physical path integrated; real-device unproven** |
| Horizontal movement | Crazyflie 2.1 airframe / flight control | `webeeblocks_v2_move` → `move(direction, distance)` with forward/back/left/right AST vocabulary | Current WWI backend advertises and executes forward/back/left/right | Exact-AST preflight plus trusted host-owned one-shot SETPOINT_HL effect execution is integrated for the exact next teacher-bound horizontal move after causal takeoff. Fresh current-program provenance, yaw, SafeLink, acknowledgement and causal completion remain required. No real-device qualification is claimed | A1–A3 forward/back; A4–A8 all four horizontal directions | **covered** in simulation; **deterministic physical path integrated; real-device unproven** |
| Vertical movement | Crazyflie 2.1 airframe / flight control | `webeeblocks_v2_vertical` → `vertical(up/down, distance)` | Current WWI backend advertises and executes up/down with horizontal-position/yaw hold and bounded altitude targets | Integrated #333 admits the exact teacher-bound vertical statement into the trusted physical sequence, eagerly validates the complete nominal-altitude path inside 0.2–1.5 m before flight, emits one relative-world-Z SETPOINT_HL GO_TO through the existing authority/acknowledgement/completion chain, and advances nominal altitude only after definitive completion. The host-owned vertical timing policy has a fixed 0.5 m/s peak ceiling independent of student horizontal `set_speed`; terminal command-10 descent follows the completed final nominal altitude. No real-device qualification is claimed | A2–A8 up/down | **covered** in simulation; **deterministic physical path integrated; real-device unproven** |
| Yaw turn | Crazyflie 2.1 airframe / flight control | `webeeblocks_v2_turn` → `turn(angle)` | Current WWI backend advertises and executes bounded signed yaw turns while holding position/altitude | Exact-AST preflight plus trusted host-owned one-shot SETPOINT_HL effect execution is integrated for the exact next teacher-bound yaw turn after causal takeoff, with the same authority, acknowledgement and completion boundaries as horizontal motion. No real-device qualification is claimed | A1–A8 | **covered** in simulation; **deterministic physical path integrated; real-device unproven** |
| Wait / pacing | Generic Runtime timing semantic; no dedicated hardware source | `webeeblocks_v2_wait` → `wait(seconds)` | Current WWI backend advertises and executes bounded waits while holding position, altitude and yaw; real-Webots CI checks requested simulated duration and hold tolerances | Exact-AST action/capability preflight is integrated. Integrated #316 admits exact teacher-bound `wait(seconds)` only inside the established takeoff/land envelope with its 0.1–5.0 s semantic bounds validated before takeoff. The ordinary host caller cannot supply duration, cursor or completion; host-monotonic pacing emits no cflib/CRTP/SETPOINT_HL, commander, reset or acknowledgement effect, keeps the powered session/watchdog and connection epoch live, re-establishes current-program provenance before and after the wait, and advances the exact action cursor only after completion. This is fake/injected-hardware proof, not real-device qualification | Not exposed in A1–A8; broader reactive profile | **covered** in simulation; **deterministic physical path integrated; real-device unproven** |
| Speed selection | Crazyflie 2.1 airframe / flight control | `webeeblocks_v2_speed` → `set_speed(speed)` | Webots Runtime v2 applies a bounded 0.1–0.35 m/s limit to subsequent horizontal `move` actions only; RESET restores the proven 0.35 m/s default; real-Webots CI compares slow/fast traversal causally | Integrated #322/#320 consumes the exact teacher-bound `set_speed` statement as per-run host-local no-effect state inside the proven 0.10–0.35 m/s physical envelope. Out-of-envelope values reject the complete physical program before takeoff; the speed step emits no cflib/CRTP/SETPOINT_HL, commander, reset or acknowledgement transaction and changes only later horizontal-move timing. Turn, takeoff, landing and vertical timing remain independent. No real-device qualification is claimed | A1–A8 | **covered** in simulation; **deterministic physical path integrated; real-device unproven** |
| Multi-ranger directional distance | Multi-ranger deck | `webeeblocks_v2_range` → `range(direction)`; AST vocabulary has front/back/left/right/up | Current WWI backend advertises and reads front/back/left/right/up through dedicated Webots sensors | Integrated #345/#362 binds exact teacher-authorized shared-interpreter `range(direction)` demand to the fresh same-epoch Multi-ranger observer under the observation exclusion/current-program/teacher/session/watchdog boundary. Only interpreter-selected front/back/left/right/up directions reach their exact firmware variables; valid values below the pinned 8000 mm no-measurement boundary are converted to metres exactly once, while stale/duplicate/malformed/unavailable/epoch-changing evidence fails closed. The observation emits no commander/PARAM effect or execution authority, and every selected downstream action still traverses its independent SafeLink/acknowledgement/completion chain. No real-device qualification is claimed | A4–A8 front/back/left/right | **covered** in simulation; **deterministic physical path integrated; real-device unproven** |
| Flow Deck V2 downward range | Flow Deck V2 | No `down` value exists in the current student range AST vocabulary | Downward ranging/flow is robot infrastructure rather than a student-visible Runtime v2 range direction | #70 contains physical research evidence, but not a proven student backend | Hardware prerequisite is named in profiles; no dedicated student block | **infrastructure only / justified student-vocabulary exclusion** at current evidence; reopen only for a concrete pupil-facing downward-clearance objective |
| Flow Deck V2 optical flow / stabilization | Flow Deck V2 | No direct student primitive by design | Used as simulation/flight infrastructure, not as an algorithm block | Physical behavior belongs to backend/safety validation | Implicit hardware requirement | **infrastructure only**; do not expose estimator/flow internals without a pedagogical need |
| Multi-ranger upward range | Multi-ranger deck | Generic AST already admits `up` | Current WWI backend advertises and reads `up` through a dedicated upward Webots distance sensor | The integrated #345/#362 path covers `up` through the same exact teacher-bound interpreter demand and fresh same-epoch observer boundary as the horizontal directions; ordinary callers cannot substitute direction/value/freshness/epoch data, and unavailable or stale evidence fails closed. No student `down` direction is introduced and no real-device qualification is claimed | Not exposed in A1–A8; broader reactive profile | **covered** in simulation; **deterministic physical path integrated; real-device unproven** |
| Bottom Color LED Deck light/color | Bottom-mounted Color LED Deck | `webeeblocks_v2_light` → `set_light(color)` with a bounded generic palette | Runtime v2 exposes the action through WWI on an attached bottom-deck envelope with side-visible diffuser and LED-driven nearby halo; fixed top/three-quarter/side R2025a render evidence is integrated | Integrated #341 consumes the exact next teacher-bound `set_light(color)` through a narrow one-shot `colorLedBot.wrgb8888` PARAM effect inside the existing session/teacher/watchdog/SafeLink/current-program/exclusion boundary. It requires a same-epoch causal freshness fence, exact write echo and direct exact-value readback before returning to `FLYING`; rejected/unemitted effects remain retryable only when no effect occurred, while uncertain emitted outcomes are terminal/recovery-required. No generic parameter-write API or real-device qualification is claimed | Not exposed in A1–A8; broader reactive profile | **covered** in simulation; **deterministic physical path integrated; real-device unproven** |
| Estimator diagnostics / tuning | Crazyflie 2.1 firmware/estimator infrastructure, informed by attached deck sensors | No student vocabulary | Internal only | #70 Lab/research only | None | **infrastructure only** by product rule |

## Conclusions for #157

The currently justified student-facing generic Runtime surface is covered in
simulation: takeoff/land, four-way horizontal movement, vertical movement, yaw,
wait/pacing, bounded speed selection, Multi-ranger
`front/back/left/right/up`, and the generic bottom Color LED light/color intent.
There is therefore no default #157 simulation primitive/backend backlog remaining.

Flow Deck downward ToF remains a deliberate infrastructure-only exclusion at
current product evidence. No current activity has a pupil-facing
downward-clearance learning objective, while the abandoned #70 investigated that signal for estimator
and safety research. Do not add `range(down)` merely for hardware completeness;
reopen the vocabulary only when a concrete activity demonstrates that need.

Color LED simulation uses one generic light/color action and an integrated
bottom-mounted deck representation with a side-visible diffuser and nearby
LED-driven halo. Fixed R2025a top, three-quarter and side renders exercise the
real `color_led` device and gate that normal-view color visibility without
modeling deck electronics or photometric fidelity.

The physical boundary is no longer uniformly “unproven.” Integrated
#193/#196/#238/#241/#243/#244/#246/#249 establish fresh exact-AST live capability
and connection-epoch evidence. Integrated #256/#257/#260 establish the pure
movement transform plus fresh supervisor/yaw observations. Integrated
#262/#264/#266/#267/#268/#271/#272/#273/#278/#279/#283 provide the reusable
powered-session, teacher, watchdog, SafeLink, acknowledgement, effect-exclusion,
current-program and completion trust chain. Integrated #295 binds the exact
teacher-authorized program sequence. #276 then consumes the exact next horizontal
move or yaw turn through one no-retry SETPOINT_HL effect after causal takeoff,
#305/#308 extend that same host-owned sequence through exact terminal controlled
landing and fresh non-flying completion, #316 admits exact teacher-bound bounded
waits as no-effect host-monotonic sequence steps, #322/#320 adds exact per-run
horizontal speed state without emitting a physical effect, #333 adds bounded
relative-world-Z vertical effects with eager nominal-altitude validation and
terminal landing descent derived from the completed final nominal altitude, #341
adds exact bottom Color LED effects through one-shot PARAM write plus same-epoch
freshness and direct readback, and #345/#362 compose exact shared-interpreter
`range(direction)` demand with fresh same-epoch Multi-ranger observations and the
existing independent downstream effect-authority/completion chain.

The currently integrated deterministic physical execution envelope is therefore:
trusted reset/postconditions and reconnect-sensitive preflight -> exact-run teacher
authorization -> watchdog activation/liveness -> causal takeoff -> host-owned
shared-interpreter evaluation of the exact teacher-bound AST, including fresh
non-authority Multi-ranger observations and branch/repeat selection -> zero or
more exact teacher-bound horizontal move/yaw-turn/vertical/bottom-light effects,
bounded no-effect waits, or no-effect `set_speed` state transitions -> exact
terminal controlled landing from the trusted final nominal altitude -> fresh
same-epoch finished/non-flying/high-level-inactive completion. Every observation,
effect boundary and no-effect step reconstructs the required host-owned authority/
provenance; caller-selected sensor direction/value/freshness/epoch, motion/light
parameters, speed/wait values, cursor/completion or caller-returned provenance do
not become authority. Ambiguous observation, acknowledgement, transport,
completion or lifecycle state remains fail-closed rather than authorizing
progress or retry.

That result is deterministic fake/injected-hardware integration evidence only.
It does **not** qualify real flight. Student Multi-ranger value consumption now
has a deterministic trusted-host path, but remains real-device unqualified. The
bottom Color LED effect likewise has a deterministic trusted-host path, but
remains real-device unqualified. The available real-device evidence from the
superseded #226 checkpoint established only bounded hardware identity/presence
observations and cannot be reused as execution qualification.

#70 was abandoned by the owner on 2026-12-30. Its historical estimator
evidence remains archived, not execution support. Uniform-floor real flight with
programmed vertical movement and passage under open H structures is retained.

The #157 scope now includes representative real-device qualification of A1–A8
and their compositions. Integrated [#1345](https://github.com/djibian/webeeblocks/pull/1345)
corrects capability facts for calculated motion operands; integrated
[#1346](https://github.com/djibian/webeeblocks/pull/1346) reuses the shared
interpreter's backend-capability checks before causal takeoff. Neither extends
the admitted physical domain.

| Progression capability | Simulation / profile exposure | Deterministic physical path and remaining gap |
| --- | --- | --- |
| Bounded repeat | A3–A8 | Integrated shared evaluation and conservative reachable nominal-altitude checks; cumulative resource envelope and representative real evidence remain open |
| Arithmetic and calculated movement | A4–A8 | Arithmetic exists in shared evaluation; exact capability facts corrected by #1345, but calculated action operands are still refused by the host preflight |
| Variables, comparisons and if/else | A5–A8 | Integrated shared evaluation of exact AST with branch-conservative preflight; mission compositions and real evidence remain open |
| Logical AND / OR | AND from A6; OR from A7 | Shared evaluation, with exact sensor-demand and short-circuit semantics; representative qualification remains open |
| Bounded conditional loops / procedures | A7–A8 | Simulated by shared interpreter; physical preflight/worker still refuse these capabilities |
| Elapsed time | A8 | Simulated clock only; physical worker has no qualified elapsed-time capability, and #1346 rejects it before effect |

Physical and simulation numeric domains differ. Language step/proof-statement
budgets are not a physical cumulative movement, motor-time or energy envelope
([#157 evidence](https://github.com/djibian/webeeblocks/issues/157#issuecomment-8236931507)).
Retain independent effect bounds, freshness and recovery; verify applicability
and establish cumulative resource and real-world limits from appropriate
evidence rather than enlarging limits or transferring Webots timing by default.
The bottom LED is not a prerequisite of the delivered A1–A8 profiles. See #157
for source references and closure criteria, and #72 for product acceptance.
The earlier first comparison is a recommended milestone, not the final goal.

Do not turn source availability, Lab firmware experiments, preflight
compatibility, simulation coverage or deterministic host regressions into a
real-hardware support claim.

This inventory should be updated only when integrated product evidence changes a
row; live PR/CI/review state remains on GitHub rather than in this document.
