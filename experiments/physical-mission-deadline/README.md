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
