#!/usr/bin/env python3
"""Conservatively select WebeeBlocks CI suites from changed paths."""

from __future__ import annotations

import argparse
import fnmatch
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

DOC_ONLY = ("*.md", "docs/**", "documentation/**", ".github/pull_request_template.md")
FORCE_FULL = (
    ".github/workflows/**",
    "tools/ci/select_ci.py",
    "tools/ci/test_select_ci.py",
    "tools/ci/check_ci_gate.py",
    "tools/ci/test_ci_gate.py",
    "tools/ci/test_workflow_contract.py",
    "tools/ci/test_repository_hygiene.py",
    "tools/ci/test_windows_release_contract.py",
    # These native Windows composition fixtures are exercised only by the
    # full-gated runtime-v2-windows-release job, not the partial Runtime suite.
    "tools/ci/fixtures/gp_u_*",
    # These probes are exercised by the installed native Windows U campaign,
    # which runs ONLY when inputs.full is true. The generic grand_prix Runtime
    # path selection otherwise gives a green Gate with that job skipped.
    "tools/ci/run_grand_prix_windows_native.py",
    "tools/ci/test_grand_prix_windows_native.py",
    # Unified Windows delivery and its direct inputs use the same full-gated job.
    "tools/grand_prix/*.py",
    "controllers/grand_prix_route_evaluator/grand_prix_route_evaluator.py",
    "plugins/robot_windows/blockly/webeeblocks/grand_prix_progression.js",
    "plugins/robot_windows/grand_prix_route_v2/**",
    "worlds/.crazyflie_runtime_v2.wbproj",
    "docs/GRAND_PRIX_A1_A8_WINDOWS_ACCEPTANCE.md",
    "tools/ci/run_grand_prix_progression_windows_native.py",
    "tools/ci/test_grand_prix_progression_windows_package.py",
    "tools/ci/test_grand_prix_progression_windows_preflight.ps1",
    "tools/ci/test_progression_native_launcher.py",
    "tools/ci/run_grand_prix_route_windows_native.py",
    "tools/ci/test_grand_prix_route_windows_package.py",
    "tools/ci/grand_prix_route_windows_node_probe.js",
    "tools/ci/test_controller_contract.py",
    "tools/build_windows_classroom_release.ps1",
    "packaging/windows/**",
    "plugins/robot_windows/blockly_v2/webots/**",
    # Blockly 13.2.1 copies these historical assets into the shipped vendor.
    # Keep both the old Webots owner and the full Windows package owner.
    "plugins/robot_windows/blockly/google-blockly-31ee4ea/media/sprites.svg",
    "plugins/robot_windows/blockly/google-blockly-31ee4ea/media/sprites.png",
    # These inputs generate the modern vendor in the installed Windows ZIP.
    # The partial Runtime assets job is not the native release composition.
    "plugins/robot_windows/blockly_v2/package.json",
    "plugins/robot_windows/blockly_v2/package-lock.json",
    "plugins/robot_windows/blockly_v2/prepare_blockly_vendor.js",
    "tools/prepare_runtime_v2.*",
    # These U controller/evaluator inputs feed Runtime's native Grand Prix
    # probe and its full-only Windows release/composition job. Webots alone
    # cannot exercise either owner: request the entire gate.
    "controllers/grand_prix_u_flight/**",
    "controllers/grand_prix_u_evaluator/**",
    # The variable flight adapter shares the U native/Qt runtime and is built
    # by the same mandatory Runtime job, including when edited on its own.
    "controllers/grand_prix_route_flight/**",
    "controllers/crazyflie_runtime_v2/**",
    "worlds/crazyflie_runtime_v2*",
)
RUNTIME = (
    "plugins/robot_windows/blockly_v2/**",
    "plugins/robot_windows/blockly/webeeblocks/**",
    "tools/prepare_runtime_v2.*",
    "tools/ci/*runtime_v2*",
    "tools/ci/test_physical_host_activation.py",
    "experiments/runtime-v2-student-ui/**",
)
WEBOTS = (
    "controllers/**",
    "worlds/**",
    "plugins/robot_windows/blockly/google-blockly-31ee4ea/**",
    "tools/ci/**",
    "experiments/**",
)
# These tests/fixtures exercise the physical core from ci-runtime.yml. Their
# former generic tools/ci match selected only Webots, skipping their own oracles.
PHYSICAL_RUNTIME_EVIDENCE = (
    "tools/ci/test_physical_*",
    "tools/ci/test_dynamic_*",
    "tools/ci/test_production_takeoff_run.py",
    "tools/ci/test_teacher_run_authorization.py",
    "tools/ci/fixtures/physical_*",
)
SHARED_RUNTIME_WEBOTS = (
    # The isolated native PAUSE/WWI proof belongs to runtime-v2-webots,
    # not to the historical Webots suite. Preserve both owning selections.
    "controllers/ci_webots_pause_wwi/**",
    "worlds/ci_webots_pause_wwi.wbt",
    "plugins/robot_windows/ci_webots_pause_wwi/**",
    "tools/ci/run_webots_pause_wwi_probe.py",
    "tools/ci/pause_wwi_evidence.py",
    "tools/ci/test_pause_wwi_evidence.py",
    # This product Blockly source feeds the Runtime UI and Webots native paths.
    "plugins/robot_windows/blockly/webeeblocks/crazyflie_v2.js",
    # The pre-controller observer is exercised by Runtime's outcome preflight.
    "tools/ci/observe_outcome_startup.py",
    "tools/ci/test_outcome_startup_observer.py",
    # The native LAND contact/settling regression is invoked by Runtime's
    # sequence and neutral-start campaigns. Its real C/PID/PROTO inputs must
    # not route to the legacy Webots-only suite when edited in isolation.
    "tools/ci/run_land_contact_regression.py",
    "tools/ci/fixtures/land_contact_driver.c",
    "controllers/crazyflie_square/pid_controller.c",
    "controllers/crazyflie_square/pid_controller.h",
    "worlds/protos/QualificationCrazyflieR2025a.proto",
    # The sequence LAND diagnostic is compiled and exercised by Runtime's
    # progression shards; generic tools/ci selection would skip its own oracle.
    "tools/ci/run_progression_sequence_mission.py",
    "tools/ci/test_progression_land_instrumentation.py",
    # The LAND/contact forensic reader and its tests run in the native Runtime
    # progression preflight; a Webots-only selection skips their owning oracle.
    "tools/ci/land_contact_summary.py",
    "tools/ci/test_land_contact_summary.py",
    "plugins/robot_windows/sequence_probe/sequence_probe.js",
    # The product Blockly definition contract is executed by Runtime student-ui.
    # Generic tools/ci/** must not select Webots alone and skip that owner.
    "tools/ci/test_blockly_v2_product_definitions.js",
    # Transitive subprocess/require oracles of run_runtime_v2_core_harness.py.
    # Generic tools/ci/** would run Webots alone and skip the actual Runtime
    # owner, including physical authorization and reset-freshness negatives.
    "tools/ci/test_runtime_mission_failure.js",
    "tools/ci/test_runtime_outcome_settling.js",
    "tools/ci/test_runtime_mission_broker.py",
    # B4 Qt-free file parser test is executed by run_runtime_v2_core_harness.py.
    # Edits to either the C++ fake-provider oracle or its runner must not run
    # Webots-only and silently skip the native Runtime owner.
    "tools/ci/test_firefox_file_broker.cpp",
    "tools/ci/test_runtime_v2_file_broker_native.py",
    "tools/ci/test_simulation_clock.py",
    "tools/ci/test_teacher_decision_channel.py",
    "tools/ci/test_post_reset_teacher_decision.py",
    "tools/ci/test_post_reset_capability_bridge.py",
    "tools/ci/test_front_range_diagnostic.py",
    "tools/ci/test_progression_sequence_contract.js",
    # Activity 6's positive/negative native proof is in Runtime progression shard 4.
    # A Webots-only selection incorrectly reports green while skipping that proof.
    "tools/ci/run_progression_combined_decisions_mission.py",
    "tools/ci/test_progression_combined_decisions_contract.js",
    "tools/ci/test_activity6_setup_phase.py",
    # Each of these runs or checks the autonomous R2025a RESET probe.
    # Their earlier generic tools/ci match selected Webots only, silently
    # skipping the real runtime-v2-core job that owns their native evidence.
    "tools/ci/run_progression_autonomous_mission.py",
    "tools/ci/test_progression_autonomous_contract.js",
    "tools/ci/fixtures/autonomous_reset_observer.py",
    "tools/ci/reset_native_summary.py",
    "tools/ci/test_reset_native_summary.py",
    "tools/ci/reset_post_teleport.py",
    "tools/ci/test_reset_post_teleport.py",
    "experiments/runtime-v2-student-ui/**",
    "controllers/crazyflie_runtime_v2/**",
    "worlds/crazyflie_runtime_v2*",
    "plugins/robot_windows/blockly/webeeblocks/wwi_backend.js",
)

# Grand Prix's native probes and their host diagnostics live in ci-runtime.yml
# (grand-prix-prototype), not in ci-webots.yml. Keep existing Webots coverage
# and additionally select the Runtime suite for changes to those exact inputs.
GRAND_PRIX_RUNTIME_EVIDENCE = (
    "tools/ci/*grand_prix*",
    # The range producer/reader bench is owned by Runtime's native geometry job.
    "controllers/grand_prix_route_observation_*/**",
    "controllers/grand_prix_v2_contact_probe/**",
    "controllers/grand_prix_route_evaluator/**",
    "controllers/grand_prix_route_publisher_probe/**",
    "tools/ci/fixtures/gp_route_*",
    # These gp_u_* native pose fixtures are compiled by the Windows composition
    # test in ci-runtime.yml; the original grand_prix* name glob misses them.
    "tools/ci/fixtures/gp_u_*",
    "tools/ci/*webots_startup_diagnostics*",
)


# These native visual and Windows release checks are executed by ci-runtime.yml,
# not by ci-webots.yml. A generic tools/ci or controllers path selects only
# Webots; select Runtime as well without dropping existing Webots evidence.
RUNTIME_VISUAL_RELEASE_EVIDENCE = (
    "controllers/color_led_visual_probe/**",
    "tools/ci/*color_led*",
    "tools/ci/test_windows_classroom_release.ps1",
)

# These real R2025a progression/oracle inputs belong to ci-runtime.yml.
# Generic tools/ci/** otherwise selects Webots only, skipping their owner.
# Match future progression scripts/tests conservatively; never drop Webots.
RUNTIME_ORACLE_EVIDENCE = (
    "tools/ci/run_progression_*",
    "tools/ci/test_progression_*",
    "tools/ci/run_classroom_neutral_start.py",
    # The A4 native browser witnesses are executed by runtime-v2-core.
    "tools/ci/run_classroom_decision_h_pupil.py",
    "tools/ci/run_classroom_decision_h_blind.py",
    "tools/ci/test_runtime_activity_outcome.js",
    # Shared WWI event ingestion is also directly invoked from Runtime jobs.
    "tools/ci/runtime_wwi_event_server.py",
)


def matches(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)

@dataclass(frozen=True)
class Selection:
    runtime: bool
    webots: bool
    full: bool
    reason: str
    paths: tuple[str, ...]

    def outputs(self) -> dict[str, str]:
        return {
            "runtime": str(self.runtime).lower(),
            "webots": str(self.webots).lower(),
            "full": str(self.full).lower(),
            "reason": self.reason,
        }

def select(paths: Iterable[str], *, force_full: bool = False) -> Selection:
    changed = tuple(sorted({path.strip() for path in paths if path.strip()}))
    if force_full:
        return Selection(True, True, True, "scheduled or manual full verification", changed)
    if not changed:
        return Selection(True, True, True, "empty or indeterminate diff", changed)
    if any(matches(path, FORCE_FULL) for path in changed):
        return Selection(True, True, True, "full-gate path changed", changed)
    runtime = False
    webots = False
    unknown: list[str] = []
    for path in changed:
        if matches(path, PHYSICAL_RUNTIME_EVIDENCE):
            runtime = True
        if matches(path, DOC_ONLY):
            continue
        if (matches(path, SHARED_RUNTIME_WEBOTS) or matches(path, GRAND_PRIX_RUNTIME_EVIDENCE)
                or matches(path, RUNTIME_VISUAL_RELEASE_EVIDENCE)
                or matches(path, RUNTIME_ORACLE_EVIDENCE)):
            runtime = True
            webots = True
        elif matches(path, RUNTIME):
            runtime = True
        elif matches(path, WEBOTS):
            webots = True
        else:
            unknown.append(path)
    if unknown:
        return Selection(True, True, True, f"unknown/shared path: {unknown[0]}", changed)
    reason = "documentation only" if not runtime and not webots else "path-scoped suites"
    return Selection(runtime, webots, False, reason, changed)

def git_changed_paths(base: str, head: str) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", f"{base}...{head}"],
        check=True, capture_output=True, text=True,
    )
    return result.stdout.splitlines()

def write_github_output(path: Path, selection: Selection) -> None:
    with path.open("a", encoding="utf-8") as stream:
        for key, value in selection.outputs().items():
            stream.write(f"{key}={value}\n")

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--event", required=True)
    parser.add_argument("--base")
    parser.add_argument("--head")
    parser.add_argument("--base-ref", default="")
    parser.add_argument("--draft", default="false")
    parser.add_argument("--paths-file", type=Path)
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()

    if args.draft.lower() == "true":
        # V5 Draft stays non-decision: run the *existing* native suites when
        # the new Grand Prix evaluator implementation is changed, without
        # creating an experimental workflow or advertising the Ready CI Gate.
        # Other Drafts keep their current cheap host-only selection.
        draft_paths = (git_changed_paths(args.base, args.head)
                       if args.event == "pull_request" and args.base and args.head
                       else [])
        if any(path in draft_paths for path in (
                "packaging/windows/progression_launcher.c",
                "packaging/windows/progression_launcher.py",
                "tools/ci/test_progression_native_launcher.py")):
            # Owner #1165 requires Windows native evidence before Ready.
            # Reuse the full Runtime owner without publishing a decision Gate.
            selection = Selection(True, False, True,
                "draft native Windows launcher qualification", tuple(sorted(set(draft_paths))))
        elif "tools/grand_prix/evaluator_publisher_v2.py" in draft_paths:
            selection = Selection(True, True, False,
                "draft Grand Prix native evaluator qualification", tuple(sorted(set(draft_paths))))
        else:
            selection = Selection(False, False, False, "draft PR", ())
    else:
        force_full = args.event != "pull_request"
        if args.paths_file:
            paths = args.paths_file.read_text(encoding="utf-8").splitlines()
        elif force_full:
            paths = ()
        elif args.base and args.head:
            paths = git_changed_paths(args.base, args.head)
        else:
            paths = ()
        selection = select(paths, force_full=force_full)

    if args.github_output:
        write_github_output(args.github_output, selection)
    print(json.dumps({**selection.outputs(), "paths": selection.paths}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
