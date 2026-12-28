#!/usr/bin/env python3
"""Static contract for V5 CI and human-checkpoint topology."""

from pathlib import Path
import os
import ast
import textwrap
import sys
import json
import hashlib
import re
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"

EXPECTED = {
    "human-checkpoint.yml": {"validate", "historical-boost-support", "runtime", "webots", "physical", "grand-prix-linux", "publish"},
    "ci.yml": {"select", "runtime", "webots", "x3", "gate"},
    "grand-prix-native.yml": {"native"},
    # Isolated native Floor-contact A2 diagnostic, Draft-only and never CI Gate.
    "ci-progression-a2-draft.yml": {"a2-grounded-flight-draft"},
    # Independent Draft-only A4 real R2025a witness; neither merge nor release authority.
    "ci-progression-a4-draft.yml": {"a4-native-draft-only"},
    "ci-progression-a4-core.yml": {"runtime-v2-core"},  # workflow_call only
    # Independent A7 diagnostics remain Draft-only, without CI Gate authority.
    "ci-progression-a7-draft.yml": {"a7-draft-source-only"},
    "ci-progression-a7-native.yml": {"native"},  # workflow_call only, same obligations
    # Independent Draft-only Windows evidence; no CI Gate or release authority.
    "grand-prix-variable-windows.yml": {"windows-variable-route-experimental"},
    "ci-runtime.yml": {
        "grand-prix-prototype",
        "runtime-v2-core", "runtime-v2-progression", "runtime-v2-windows-assets", "runtime-v2-windows-release",
        "clean-checkout-runtime-v2", "runtime-v2-observability",
        "runtime-v2-project-files", "reset-contract-fast", "reset-replay-webots",
        "runtime-v2-webots", "student-ui", "grand-prix-u-geometry", "grand-prix-route-evaluator",
        "grand-prix-v2-native-matrix", "progression-mini-gp-native",
        "grand-prix-progression-a1-native",
        "grand-prix-progression-a2-native",
        "grand-prix-progression-a3-native",
        "grand-prix-progression-a4-native",
        "grand-prix-progression-a5-native",
        "grand-prix-progression-late-native",
        "grand-prix-progression-a8-first", "grand-prix-progression-a8-second",
        "grand-prix-progression-a8-witness",
    },
    "ci-webots.yml": {
        "crazyflie-ab-matrix", "crazyflie-b-edges", "crazyflie-blockly-l",
        "timed-challenge-ux", "first-collision-obstacle", "crazyflie-l-course",
        "parametric-blockly-obstacle", "crazyflie-primitive-matrix",
        "crazyflie-runtime-wwi", "crazyflie-square-position", "crazyflie-square",
        "stop-vs-chain", "strategy-timing", "historical-blockly-ui",
        "encoders-historical", "gyro-gps-historical", "light-sensor-historical",
        "sensor-probing-historical", "robot-window-roundtrip", "webots-smoke",
        "s3-surface-offset-build", "c-world-z-research", "pioneer-archive-scope",
    },
}

def job_ids(text: str) -> set[str]:
    jobs = text.split("\njobs:\n", 1)[1]
    return set(re.findall(r"^  ([A-Za-z0-9_-]+):\s*$", jobs, re.MULTILINE))

def workflow_files() -> list[Path]:
    return sorted(
        path for path in WORKFLOWS.iterdir()
        if path.is_file() and path.suffix in {".yml", ".yaml"}
    )


def a4_projected_steps(diagnostic: bool) -> str:
    """Resolve the two literal profiles of the shared A4 workflow for assertions."""
    source = (WORKFLOWS / "ci-progression-a4-core.yml").read_text(encoding="utf-8")
    result = []
    for step in re.split(r"(?m)(?=^      - )", source.split("\n    steps:\n", 1)[1]):
        if not step.startswith("      - "):
            continue
        guard = re.search(r"(?m)^        if: inputs\.diagnostic == (true|false)\n", step)
        if guard:
            if (guard[1] == "true") != diagnostic:
                continue
            step = step[:guard.start()] + step[guard.end():]
        step = re.sub(r"\$\{\{ inputs\.diagnostic && '([^']*)' \|\| '([^']*)' \}\}",
                      lambda m: m[1] if diagnostic else m[2], step)
        result.append(step)
    return "".join(result)


class WorkflowTests(unittest.TestCase):
    def test_unified_progression_delivery_uses_existing_canonical_owner(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        release = workflow.split("\n  runtime-v2-windows-release:\n", 1)[1].split(
            "\n  grand-prix-prototype:\n", 1)[0]
        for required in (
                "fetch-depth: 0",
                "build_windows_route_controller.ps1",
                "tools/grand_prix/package_windows_progression.py --include-a8 --webots-home",
                "--classroom 'ci-artifacts/windows-release/WebeeBlocks-Windows-R2025a'",
                "--python-support 'ci-artifacts/gp-windows-evaluator/WebeeBlocks-Grand-Prix-Evaluator-Windows-R2025a'",
                "--webots-source '.ci-webots-r2025a'",
                "tools/ci/test_grand_prix_progression_windows_package.py --include-a8",
                "tools/ci/test_grand_prix_progression_windows_preflight.ps1",
                "tools/ci/run_grand_prix_progression_windows_native.py --include-a8",
                "name: WebeeBlocks-Progression-A1-A8-Windows-R2025a",
                "WebeeBlocks-Progression-A1-A8-Windows-R2025a.zip.sha256",
                "if-no-files-found: error"):
            self.assertIn(required, release)
        self.assertNotIn("package_windows_route.py", release)
        self.assertNotIn("ci-artifacts/windows-route/", release)
        self.assertLess(release.index("Falsify installed Grand Prix project closure"),
                        release.index("Build and independently verify unified"))
        self.assertLess(release.index("Falsify all 35 Windows native"),
                        release.index("Smoke exact extracted A1 A6 A7 A8"))
        self.assertLess(release.index("Smoke exact extracted A1 A6 A7 A8"),
                        release.index("Upload verified unified Grand Prix"))
        added = release.split("      - name: Compile exact native variable Grand Prix pilot", 1)[1]
        self.assertNotIn("continue-on-error", added)
        self.assertNotIn("if: ${{", added)
        self.assertIn("python3 -m unittest -v tools.grand_prix.test_launch_progression_linux",
                      workflow.split("\n  grand-prix-prototype:\n", 1)[1])

    def test_a5_canonical_native_job_is_decision_required(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        section = workflow.split("\n  grand-prix-progression-a5-native:\n", 1)[1].split(
            "\n  grand-prix-v2-native-matrix:\n", 1)[0]
        for required in (
                "ref: ${{ inputs.target_sha || github.sha }}",
                "tools/prepare_runtime_v2.sh",
                "run_grand_prix_u_geometry.py --progression-activity 5",
                "grand-prix-progression-a5-native-r2025a",
                "if-no-files-found: error"):
            self.assertIn(required, section)

    def test_grand_prix_route_evaluator_is_a_separate_required_runtime_job(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        geometry = workflow.split("\n  grand-prix-u-geometry:\n", 1)[1].split(
            "\n  grand-prix-route-evaluator:\n", 1)[0]
        evaluator = workflow.split("\n  grand-prix-route-evaluator:\n", 1)[1].split(
            "\n  runtime-v2-core:\n", 1)[0]
        self.assertIn("run: python3 tools/ci/run_grand_prix_u_geometry.py\n", geometry)
        self.assertIn("run: python3 tools/ci/run_grand_prix_u_geometry.py --evaluator-only", evaluator)
        self.assertIn("if-no-files-found: error", evaluator)
        self.assertIn("grand-prix-route-evaluator-r2025a", evaluator)
        runner = (ROOT / "tools/ci/run_grand_prix_u_geometry.py").read_text(encoding="utf-8")
        deadlines = (ROOT / "tools/ci/run_grand_prix_u_deadline_native.py").read_text(encoding="utf-8")
        self.assertIn("def run_evaluator_native_only(home):", runner)
        self.assertIn("run_evaluator(home, env)", runner)
        self.assertNotIn("run_evaluator(home,env)", deadlines)
        self.assertIn("run_pose_native(home,env)", deadlines)
        self.assertIn("run_route_observation_native(home,env)", deadlines)
        # The full reference matrix and the complete A5 H/flight campaign
        # are mandatory independent jobs, not path-selected or full-only.
        for job, invocation in (
                ("grand-prix-v2-native-matrix", "run_grand_prix_u_geometry.py --full-matrix-only"),
                ("grand-prix-progression-a5-native", "run_grand_prix_u_geometry.py --progression-activity 5")):
            section = re.split(r"\n  [a-z][a-z0-9-]+:\n",
                               workflow.split("\n  " + job + ":\n", 1)[1], maxsplit=1)[0]
            job_header = section.split("\n    steps:", 1)[0]
            self.assertNotIn("\n    if:", job_header)
            self.assertNotIn("\n    needs:", job_header)
            self.assertIn("ref: ${{ inputs.target_sha || github.sha }}", section)
            self.assertIn("run: python3 tools/ci/" + invocation, section)
        self.assertIn("run_h(home, variants, activity=5, output_root=evidence / 'geometry')", runner)

    def test_geometry_common_unit_owners_are_unconditional_and_exact_target(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        marker = "WEBEEBLOCKS_GEOMETRY_COMMON_UNIT_OWNERS"
        self.assertIn("env:\n  " + marker +
                      ": ${{ github.event_name == 'pull_request' && 'U_A5' || '' }}\n\njobs:", workflow)
        for job, invocation in (
                ("grand-prix-u-geometry", "run_grand_prix_u_geometry.py\n"),
                ("grand-prix-progression-a5-native", "run_grand_prix_u_geometry.py --progression-activity 5\n")):
            section = re.split(r"\n  [a-z][a-z0-9-]+:\n",
                               workflow.split("\n  " + job + ":\n", 1)[1], maxsplit=1)[0]
            def check_owner_steps(section):
                header, steps_text = section.split('\n    steps:\n', 1)
                self.assertNotRegex(header, r'(?m)^    (?:if|needs|continue-on-error):')
                self.assertIn('runs-on: ubuntu-22.04', header)
                steps = re.split(r'(?m)(?=^      - )', steps_text)

                def required_step(pattern):
                    matches = [step for step in steps if re.search(pattern, step, re.M)]
                    self.assertEqual(len(matches), 1, pattern)
                    step = matches[0]
                    self.assertNotRegex(step, r'(?m)^(?:      - |        )(?:if|continue-on-error)\s*:')
                    return step

                checkout = required_step(r'^(?:      - |        )uses:\s+actions/checkout@')
                self.assertRegex(checkout, r'(?m)^(?:      - |        )uses: actions/checkout@v4$')
                self.assertIn('          ref: ${{ inputs.target_sha || github.sha }}\n', checkout)
                command = required_step(r'^(?:      - |        )run: python3 tools/ci/'
                                        + re.escape(invocation.rstrip('\n')) + r'$')
                required = [checkout]
                if job == 'grand-prix-progression-a5-native':
                    node = required_step(r'^(?:      - |        )uses: actions/setup-node@v4$')
                    self.assertIn("          node-version: '22'\n", node)
                    required.extend([node, required_step(
                        r'^(?:      - |        )run: bash tools/prepare_runtime_v2\.sh$')])
                required.append(command)
                self.assertEqual([steps.index(step) for step in required],
                                 sorted(steps.index(step) for step in required))
                self.assertNotIn('continue-on-error:', section)
                return required

            required = check_owner_steps(section)
            for step in required:
                first, rest = step.split('\n', 1)
                for guard in ('if: false', 'continue-on-error: true'):
                    with self.subTest(job=job, step=first, guard=guard):
                        mutated = section.replace(step, first + '\n        ' + guard + '\n' + rest, 1)
                        self.assertNotEqual(mutated, section)
                        with self.assertRaises(AssertionError):
                            check_owner_steps(mutated)
            checkout, command = required[0], required[-1]
            wrong_checkout = checkout.replace('actions/checkout@v4', 'actions/checkout@v5')
            wrong_checkout = wrong_checkout.replace('ref: ${{ inputs.target_sha || github.sha }}', 'ref: main')
            for mutated in (section.replace(checkout, ''), section.replace(command, ''),
                            section.replace(checkout, checkout + wrong_checkout),
                            section.replace(checkout, wrong_checkout),
                            section.replace(command, command + command),
                            section.replace('ref: ${{ inputs.target_sha || github.sha }}', 'ref: main')):
                with self.assertRaises(AssertionError):
                    check_owner_steps(mutated)
        for path in ("grand-prix-native.yml", "human-checkpoint.yml"):
            self.assertNotIn(marker, (WORKFLOWS / path).read_text(encoding="utf-8"))

    def test_only_approved_workflows_exist(self):
        names = {path.name for path in workflow_files()}
        self.assertEqual(names, set(EXPECTED))

    def test_grand_prix_native_dispatch_is_exact_and_reusable(self):
        source = (WORKFLOWS / "grand-prix-native.yml").read_text(encoding="utf-8")
        triggers = source.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
        self.assertEqual(re.findall(r"^  (\w+):", triggers, re.M), ["workflow_dispatch", "workflow_call"])
        self.assertIn("permissions:\n  contents: read\n\njobs:", source)
        self.assertIn('[[ "$TARGET_SHA" =~ ^[0-9a-f]{40}$ ]]', source)
        self.assertIn('[[ "$ACTIVITY" =~ ^[1-8]$ ]]', source)
        self.assertIn("options: ['1', '2', '3', '4', '5', '6', '7', '8']", source)
        # A direct dispatch is still non-decision; only the canonical Runtime
        # caller makes the result part of the existing CI Gate needs chain.
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        late = runtime.split("\n  grand-prix-progression-late-native:\n", 1)[1].split(
            "\n  grand-prix-progression-a8-first:\n", 1)[0]
        for required in ("fail-fast: false", "activity: ['6', '7']",
                         "uses: ./.github/workflows/grand-prix-native.yml",
                         "activity: ${{ matrix.activity }}",
                         "target_sha: ${{ inputs.target_sha || github.sha }}"):
            self.assertIn(required, late)
        self.assertNotRegex(late, r"(?m)^    (?:if|continue-on-error):")
        self.assertIn('test "$(git -C candidate rev-parse HEAD)" = "$TARGET_SHA"', source)
        self.assertIn('test "$(git -C harness rev-parse HEAD)" = "$GITHUB_WORKFLOW_SHA"', source)
        self.assertEqual(source.count("persist-credentials: false"), 3)
        self.assertIn("always() && hashFiles('provenance/run.txt') != ''", source)
        self.assertNotIn("CI Gate", source)
        self.assertNotIn("continue-on-error", source)

    def test_a8_native_partitions_preserve_common_saved_projects(self):
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        source = (WORKFLOWS / "grand-prix-native.yml").read_text(encoding="utf-8")
        runner = (ROOT / "tools/ci/run_grand_prix_native_campaign.sh").read_text(encoding="utf-8")
        for part in ("first", "second"):
            job = runtime.split(f"\n  grand-prix-progression-a8-{part}:\n", 1)[1]
            job = re.split(r"\n  [\w-]+:\n", job, 1)[0]
            self.assertIn("uses: ./.github/workflows/grand-prix-native.yml", job)
            self.assertIn("activity: '8'", job)
            self.assertIn(f"a8_partition: {part}", job)
            self.assertIn("target_sha: ${{ inputs.target_sha || github.sha }}", job)
            self.assertNotRegex(job, r"(?m)^    (?:if|continue-on-error):")
        self.assertIn("first) first=1; last=6 ;;", runner)
        self.assertIn("second) first=7; last=12 ;;", runner)
        self.assertIn("all) first=1; last=12 ;;", runner)
        self.assertIn('cmp "$evidence/pupil-project.wbb" "$out/pupil-project.wbb" || failures=1', runner)
        self.assertIn('cmp "$evidence/wrong-landing.wbb" "$out/wrong-landing.wbb" || failures=1', runner)
        self.assertIn('default: all', source)
        self.assertIn('a8_witness: ${{ steps.witness.outputs.digest }}', source)
        self.assertIn('value: ${{ jobs.native.outputs.a8_witness }}', source)
        join = runtime.split("\n  grand-prix-progression-a8-witness:\n", 1)[1]
        join = re.split(r"\n  [\w-]+:\n", join, 1)[0]
        self.assertIn("needs: [grand-prix-progression-a8-first, grand-prix-progression-a8-second]", join)
        self.assertIn("if: ${{ always() }}", join)
        self.assertIn("FIRST_WITNESS: ${{ needs.grand-prix-progression-a8-first.outputs.a8_witness }}", join)
        self.assertIn("SECOND_WITNESS: ${{ needs.grand-prix-progression-a8-second.outputs.a8_witness }}", join)
        command = textwrap.dedent(join.split("        run: |\n", 1)[1])
        valid = "a" * 64 + ":" + "b" * 64
        different = "a" * 64 + ":" + "c" * 64
        identical_programs = "a" * 64 + ":" + "a" * 64
        for first, second, w1, w2, expected in (
                ("success", "success", valid, valid, True),
                ("success", "success", valid, different, False),
                ("success", "success", identical_programs, identical_programs, False),
                ("success", "success", "", "", False),
                ("success", "success", "invalid", "invalid", False),
                ("success", "failure", valid, valid, False),
                ("cancelled", "success", valid, valid, False),
                ("skipped", "success", valid, valid, False),
                ("success", "success", valid, "", False)):
            with self.subTest(first=first, second=second, w1=w1, w2=w2):
                result = subprocess.run(["bash", "-c", command], capture_output=True,
                    env=dict(os.environ, FIRST_RESULT=first, SECOND_RESULT=second,
                             FIRST_WITNESS=w1, SECOND_WITNESS=w2))
                self.assertEqual(result.returncode == 0, expected)

    def test_activity2_draft_floor_contact_workflow_is_non_decision(self):
        path = WORKFLOWS / "ci-progression-a2-draft.yml"
        source = path.read_text(encoding="utf-8")
        self.assertEqual(job_ids(source), {"a2-grounded-flight-draft"})
        self.assertIn("  pull_request:\n", source)
        self.assertIn("if: github.event.pull_request.draft == true", source)
        self.assertIn("permissions:\n  contents: read\n", source)
        self.assertIn("ref: ${{ github.event.pull_request.head.sha }}", source)
        self.assertIn("tools.ci.test_progression_altitude_native", source)
        self.assertIn("python3 tools/ci/run_classroom_altitude_pupil.py", source)
        self.assertIn("cyberbotics/webots@sha256:f0023e30daf38b172e4e6ad24ed345909bcd9551df34d63d824e121a7cebf099", source)
        self.assertIn("if-no-files-found: warn", source)
        for forbidden in ("name: CI Gate", "  push:\n", "  schedule:\n",
                          "continue-on-error", "permissions: write",
                          "pull-requests: write", "actions: write", "|| true"):
            self.assertNotIn(forbidden, source)

    def test_windows_variable_grand_prix_workflow_is_non_decision_and_pinned(self):
        workflow = (WORKFLOWS / "grand-prix-variable-windows.yml").read_text(encoding="utf-8")
        self.assertTrue(workflow.startswith(
            "name: Experimental Windows Variable Grand Prix (non-decision)\n"))
        self.assertEqual(job_ids(workflow), {"windows-variable-route-experimental"})
        self.assertIn("  pull_request:\n", workflow)
        self.assertIn("  workflow_dispatch:\n", workflow)
        self.assertNotIn("\n  push:", workflow)
        self.assertNotIn("\n  schedule:", workflow)
        self.assertIn("permissions:\n  contents: read\n", workflow)
        for forbidden in ("contents: write", "actions: write", "pull-requests: write",
                          "issues: write", "checks: write", "name: CI Gate\n",
                          "continue-on-error: true", "exit 0 # ignore"):
            self.assertNotIn(forbidden, workflow)
        for must in (
            "runs-on: windows-2022",
            "name: Windows R2025a real product (Draft evidence only)",
            "ref: ${{ github.event.pull_request.head.sha || github.sha }}",
            "persist-credentials: false",
            "ref: c6793d8f7230a311c4bc2a3101d9f1a8bc0aa01b",
            "python tools/ci/test_grand_prix_route_windows_package.py",
            "python tools/ci/run_grand_prix_route_windows_native.py",
            "grand-prix-variable-windows-experimental-r2025a",
            "grand-prix-variable-windows-native-r2025a",
        ):
            self.assertIn(must, workflow)
        self.assertEqual(workflow.count("if: always()"), 2)
        self.assertEqual(workflow.count("if-no-files-found: warn"), 2)

    def test_activity4_draft_witness_is_scoped_and_non_decision(self):
        workflow = (WORKFLOWS / "ci-progression-a4-draft.yml").read_text(encoding="utf-8")
        self.assertTrue(workflow.startswith(
            "# Temporary, non-decision witness for the A4 Draft. Does NOT supply CI Gate."))
        self.assertEqual(job_ids(workflow), {"a4-native-draft-only"})
        self.assertIn("  pull_request:\n", workflow)
        self.assertIn("  types: [opened, synchronize, reopened]\n", workflow)
        self.assertIn("  paths:\n", workflow)
        self.assertIn("  contents: read\n", workflow)
        self.assertIn("if: github.event.pull_request.draft == true", workflow)
        self.assertIn("      - '.github/workflows/ci-progression-a4-core.yml'", workflow)
        self.assertIn("uses: ./.github/workflows/ci-progression-a4-core.yml", workflow)
        self.assertIn("target_sha: ${{ github.event.pull_request.head.sha }}", workflow)
        self.assertIn("diagnostic: true", workflow)
        projected = a4_projected_steps(True)
        for required in (
            "ref: ${{ inputs.target_sha }}",
            "tools.ci.test_progression_decision_h_scene",
            "tools.ci.test_progression_decision_h_oracle",
            "cyberbotics/webots@sha256:f0023e30daf38b172e4e6ad24ed345909bcd9551df34d63d824e121a7cebf099",
            "make clean; make",
            "python3 tools/ci/run_classroom_decision_h_native_start.py",
            "make clean; make",
            "python3 tools/ci/run_classroom_decision_h_range.py",
            "controllers/progression_decision_h_range_probe",
            "if: always()",
            "ci-artifacts/progression-decision-h-native-start/",
        ):
            self.assertIn(required, projected)
        for forbidden in (
            "\n  push:", "\n  schedule:", "\n  workflow_call:",
            "continue-on-error: true", "contents: write", "checks: write",
            "pull-requests: write", "issues: write", "actions: write",
            "name: CI Gate\n", "if: false",
        ):
            self.assertNotIn(forbidden, workflow)

    def test_a7_draft_native_geometry_workflow_is_non_decision(self):
        source = (WORKFLOWS / "ci-progression-a7-draft.yml").read_text(encoding="utf-8")
        self.assertEqual(job_ids(source), {"a7-draft-source-only"})
        self.assertIn("  pull_request:\n", source)
        self.assertIn("  types: [opened, synchronize, reopened]\n", source)
        self.assertIn("      - '.github/workflows/ci-progression-a7-native.yml'", source)
        self.assertIn("  contents: read\n", source)
        caller = source.split("\n  a7-draft-source-only:\n", 1)[1]
        self.assertEqual(caller, """    name: A7 compiled C oracle, scenes and native Webots geometry (not CI Gate)
    if: github.event.pull_request.draft == true
    uses: ./.github/workflows/ci-progression-a7-native.yml
    with:
      target_sha: ${{ github.event.pull_request.head.sha }}
      diagnostic: true
""")
        for forbidden in ("\n  push:", "\n  schedule:", "\n  workflow_call:",
                          "\n  workflow_dispatch:", "continue-on-error:",
                          "name: CI Gate\n", "pull-requests: write", "issues: write"):
            self.assertNotIn(forbidden, source)

    def test_inventory_rejects_extra_or_missing_workflows(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            for name in EXPECTED:
                (directory / name).touch()
            with patch(f"{__name__}.WORKFLOWS", directory):
                self.test_only_approved_workflows_exist()
                for suffix in (".yml", ".yaml"):
                    with self.subTest(suffix=suffix):
                        extra = directory / f"unexpected{suffix}"
                        extra.touch()
                        with self.assertRaises(AssertionError):
                            self.test_only_approved_workflows_exist()
                        extra.unlink()
                (directory / "ci.yml").unlink()
                with self.assertRaises(AssertionError):
                    self.test_only_approved_workflows_exist()

    def test_push_trigger_check_covers_both_yaml_extensions(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            with patch(f"{__name__}.WORKFLOWS", directory):
                for suffix in (".yml", ".yaml"):
                    with self.subTest(suffix=suffix):
                        workflow = directory / f"unexpected{suffix}"
                        workflow.write_text("on:\n  push:\n", encoding="utf-8")
                        with self.assertRaises(AssertionError):
                            self.test_no_post_merge_push_trigger()
                        workflow.unlink()

    def test_parametric_obstacle_browser_archive_is_reused_with_integrity(self):
        # A second HTTP GET between direct and detour silently failed with wget
        # exit 8 on PR #643; native oracles must remain unchanged.
        source = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        scoped = source.split("\n  parametric-blockly-obstacle:\n", 1)[1].split(
            "\n  crazyflie-primitive-matrix:\n", 1)[0]
        direct = scoped.split("      - name: Run direct Blockly mission into physical obstacle", 1)[1].split(
            "      - name: Run Blockly L detour around the same obstacle", 1)[0]
        detour = scoped.split("      - name: Run Blockly L detour around the same obstacle", 1)[1]
        cache = 'webeeblocks-parametric-browser'
        self.assertIn('mkdir -p "$RUNNER_TEMP/' + cache + '"', scoped)
        self.assertIn('-v "$RUNNER_TEMP/' + cache + ':/browser-cache"', direct)
        self.assertIn('-v "$RUNNER_TEMP/' + cache + ':/browser-cache:ro"', detour)
        self.assertEqual(scoped.count('https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb'), 1)
        self.assertIn('wget --server-response --no-verbose -O /browser-cache/google-chrome.deb', direct)
        self.assertNotIn('wget --server-response', detour)
        self.assertNotIn('wget -q -O', detour)
        for phase in (direct, detour):
            self.assertIn('sha256sum -c google-chrome.sha256', phase)
            self.assertIn('apt-get install -y /browser-cache/google-chrome.deb', phase)
            self.assertIn('set -e', phase)
        self.assertIn('timeout -k 5s 45s xvfb-run', direct)
        self.assertIn('timeout -k 5s 60s xvfb-run', detour)
        self.assertIn('WEBEEBLOCKS_OBSTACLE_RESULT status=COLLISION', direct)
        self.assertIn('WEBEEBLOCKS_CF_L_RESULT status=success gates=2', detour)

    def test_activity3_native_job_is_required_and_not_skipped(self):
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        a3 = runtime.split("\n  grand-prix-progression-a3-native:\n", 1)[1].split(
            "\n  grand-prix-progression-a4-native:\n", 1)[0]
        for required in (
            "runs-on: ubuntu-22.04",
            "timeout-minutes: 20",
            "uses: actions/setup-node@v4",
            "node-version: '22'",
            "ref: \u0024{{ inputs.target_sha || github.sha }}",
            "run: python3 tools/ci/run_grand_prix_u_geometry.py --progression-activity 3",
            "if: always()",
            "grand-prix-progression-a3-native-r2025a",
            "route-a3-native/",
            "if-no-files-found: error",
        ):
            self.assertIn(required, a3)
        for forbidden in ("continue-on-error", "if: false",
                          "if: github.event.pull_request.draft == true",
                          "|| true", "allow-failure"):
            self.assertNotIn(forbidden, a3)

    def test_activity4_native_job_is_required_and_not_skipped(self):
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        a4 = runtime.split("\n  grand-prix-progression-a4-native:\n", 1)[1].split(
            "\n  grand-prix-v2-native-matrix:\n", 1)[0]
        for required in (
            "runs-on: ubuntu-22.04",
            "timeout-minutes: 25",
            "node-version: '22'",
            "ref: \u0024{{ inputs.target_sha || github.sha }}",
            "run: bash tools/prepare_runtime_v2.sh",
            "run: python3 tools/ci/run_grand_prix_u_geometry.py --progression-activity 4",
            "if: always()",
            "grand-prix-progression-a4-native-r2025a",
            "route-a4-v*-native/",
            "if-no-files-found: error",
        ):
            self.assertIn(required, a4)
        for forbidden in ("continue-on-error", "if: false", "if: github.event", "|| true"):
            self.assertNotIn(forbidden, a4)

    def test_activity2_native_job_is_required_and_not_skipped(self):
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        a2 = runtime.split("\n  grand-prix-progression-a2-native:\n", 1)[1].split(
            "\n  grand-prix-v2-native-matrix:\n", 1)[0]
        for required in (
            "runs-on: ubuntu-22.04",
            "timeout-minutes: 20",
            "uses: actions/setup-node@v4",
            "node-version: '22'",
            "ref: \u0024{{ inputs.target_sha || github.sha }}",
            "run: python3 tools/ci/run_grand_prix_u_geometry.py --progression-activity 2",
            "if: always()",
            "grand-prix-progression-a2-native-r2025a",
            "route-a2-native/",
            "if-no-files-found: error",
        ):
            self.assertIn(required, a2)
        for forbidden in (
            "continue-on-error", "if: false",
            "if: github.event.pull_request.draft == true",
            "|| true", "allow-failure",
        ):
            self.assertNotIn(forbidden, a2)

    def test_progression_native_has_pinned_host_node22_mount(self):
        runner = (ROOT / "tools/ci/run_grand_prix_u_geometry.py").read_text(encoding="utf-8")
        for must in (
            "node_mount = []",
            "if args.progression_activity is not None:",
            "version.startswith('v22.')",
            "node_root = Path(node_binary).resolve().parent.parent",
            "node_mount = ['-v', f'{node_root}:/opt/ci-node:ro']",
            "export PATH=/opt/ci-node/bin:$PATH",
        ):
            self.assertIn(must, runner)

    def test_activity1_native_job_is_required_and_not_skipped(self):
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        a1 = runtime.split("\n  grand-prix-progression-a1-native:\n", 1)[1].split(
            "\n  grand-prix-v2-native-matrix:\n", 1)[0]
        for required in (
            "runs-on: ubuntu-22.04",
            "timeout-minutes: 20",
            "uses: actions/setup-node@v4",
            "node-version: '22'",
            "ref: \u0024{{ inputs.target_sha || github.sha }}",
            "run: python3 tools/ci/run_grand_prix_u_geometry.py --progression-activity 1",
            "if: always()",
            "grand-prix-progression-a1-native-r2025a",
            "route-a1-native/",
            "if-no-files-found: error",
        ):
            self.assertIn(required, a1)
        for forbidden in (
            "continue-on-error", "if: false",
            "if: github.event.pull_request.draft == true",
            "|| true", "allow-failure",
        ):
            self.assertNotIn(forbidden, a1)

    def test_activity7_public_native_ready_is_required_and_not_skipped(self):
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        caller = runtime.split("\n  progression-mini-gp-native:\n", 1)[1].split(
            "\n  runtime-v2-core:\n", 1)[0]
        self.assertEqual(caller, """    name: progression-mini-gp-native
    # Required in the canonical Runtime suite; no diagnostic exemption.
    uses: ./.github/workflows/ci-progression-a7-native.yml
    with:
      target_sha: ${{ inputs.target_sha || github.sha }}
      diagnostic: false
""")
        a7 = (WORKFLOWS / "ci-progression-a7-native.yml").read_text(encoding="utf-8")
        triggers = a7.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
        self.assertEqual(re.findall(r"^  (\w+):", triggers, re.M), ["workflow_call"])
        self.assertEqual(job_ids(a7), {"native"})
        self.assertIn("permissions:\n  contents: read\n\njobs:", a7)
        for required in (
            "runs-on: ubuntu-22.04", "timeout-minutes: 28",
            "ref: ${{ inputs.target_sha }}", "persist-credentials: false",
            '[[ "$TARGET_SHA" =~ ^[0-9a-f]{40}$ ]]',
            '[[ "$EVENT_NAME" == "pull_request" && "$PR_DRAFT" == "true" ]]',
            '[[ "$DIAGNOSTIC" == "false" ]]',
            'test "$(git rev-parse HEAD)" = "$TARGET_SHA"',
            "cyberbotics/webots@sha256:f0023e30daf38b172e4e6ad24ed345909bcd9551df34d63d824e121a7cebf099",
            "if: always()", "uses: actions/upload-artifact@v4",
            "name: ${{ inputs.diagnostic && 'a7-draft-native-geometry-and-observer-negative' || 'progression-mini-gp-native-evidence' }}",
            "if-no-files-found: ${{ inputs.diagnostic && 'warn' || 'error' }}",
        ):
            self.assertIn(required, a7)
        self.assertEqual(a7.count("uses: actions/checkout@v4"), 1)
        self.assertEqual(re.findall(r"(?m)^ +if: (.+)$", a7), ["always()"])
        for bypass in ("continue-on-error", "if: false", "|| true", "allow-failure",
                       "name: CI Gate", "pull-requests: write", "issues: write",
                       "contents: write"):
            self.assertNotIn(bypass, a7)
        for module in ("scene", "oracle", "native", "selector", "pupil"):
            self.assertIn("tools.ci.test_progression_mini_grand_prix_" + module, a7)
        self.assertIn("tools.ci.test_progression_mini_gp_product_ui", a7)
        runners = ("geometry", "native_observer", "wrong_timestep", "low_contact",
                   "foreign_scene", "ground_start", "scene_selector", "pupil", "product_ui")
        for runner in runners:
            self.assertEqual(a7.count("python3 tools/ci/run_classroom_mini_gp_" + runner + ".py"), 1)
            command = next(line for line in a7.splitlines()
                           if "python3 tools/ci/run_classroom_mini_gp_" + runner + ".py" in line)
            self.assertIn("python3 tools/ci/run_classroom_mini_gp_offline.py ", command)
        self.assertIn("ci-artifacts/progression-mini-gp-assets/*.json", a7)
        for evidence in ("geometry", "native-observer", "foreign-scene", "wrong-timestep",
                         "low-contact", "ground-start", "scene-selector", "blockly", "product-ui"):
            self.assertIn("ci-artifacts/progression-mini-gp-" + evidence + "/", a7)
        self.assertLess(a7.index('[[ "$TARGET_SHA" =~'), a7.index("uses: actions/checkout@v4"))
        self.assertLess(a7.index('test "$(git rev-parse HEAD)" = "$TARGET_SHA"'),
                        a7.index("python3 -m unittest -v"))

    def test_classroom_asset_preparation_separates_native_and_browser_dependencies(self):
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            import run_classroom_mini_gp_offline as runner
            from localize_webots_world import localize
        native = ('native_start', 'range', 'low_contact', 'scene_selector')
        witnesses = [(f'run_classroom_decision_h_{name}', False) for name in native]
        witnesses += [(f'run_classroom_decision_h_{name}', True) for name in ('pupil', 'blind')]
        witnesses += [('run_classroom_mini_gp_geometry', True), ('run_classroom_mini_gp_pupil', True)]
        for script, browser in witnesses:
            with self.subTest(script=script), tempfile.TemporaryDirectory() as name:
                root = Path(name)
                home = root / 'webots'
                command = ['python3', f'tools/ci/{script}.py']
                def prepare(folder, source, receipt):
                    self.assertEqual(source, ROOT / 'worlds/crazyflie_classroom_start.wbt')
                    self.assertEqual(os.environ['WEBEEBLOCKS_OUTCOME_ASSET_CACHE'],
                                     str(root / '.ci-r2025a-outcome-assets'))
                    folder.mkdir()
                    world = folder / 'localized.wbt'
                    localize(source, world, expected=4)
                    receipt.write_text('{}', encoding='utf-8')
                    return world, folder / 'projects'
                def run(cmd, *, cwd, env, check):
                    self.assertEqual((cmd, cwd, check), (command, root, False))
                    source = runner.SOURCE.read_text(encoding='utf-8')
                    self.assertEqual(Path(env['WEBEEBLOCKS_CI_LOCAL_CLASSROOM_SOURCE']).read_text(),
                                     source.replace('https://raw.githubusercontent.com/cyberbotics/webots/R2025a/', 'webots://'))
                    return subprocess.CompletedProcess(cmd, 7)
                with patch.dict(os.environ, {'GITHUB_ACTIONS': 'true'}, clear=True), \
                     patch.object(sys, 'argv', [runner.__file__, *command]), \
                     patch.object(runner, 'ROOT', root), \
                     patch.object(runner, 'webots_home', return_value=home), \
                     patch.object(runner, 'prepare', side_effect=prepare), \
                     patch.object(runner, 'install_verified_projects') as install, \
                     patch.object(runner, 'ensure_webots_assets') as verify, \
                     patch.object(runner, 'ensure_blockly_assets') as blockly, \
                     patch.object(runner.subprocess, 'run', side_effect=run) as execute:
                    self.assertEqual(runner.main(), 7)
                    install.assert_called_once()
                    verify.assert_called_once_with(home)
                    self.assertEqual(blockly.call_count, int(browser))
                    execute.assert_called_once()
                    # No stale preparation receipt may authorize another launch.
                    with self.assertRaises(FileExistsError):
                        runner.main()
                    execute.assert_called_once()

    def test_a7_localized_source_refuses_non_uri_changes(self):
        source = ROOT / "worlds/crazyflie_classroom_start.wbt"
        original = source.read_text(encoding="utf-8")
        prefix = "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/"
        self.assertEqual(original.count(prefix), 4)
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "localized.wbt"
            valid = original.replace(prefix, "webots://")
            env = dict(os.environ, WEBEEBLOCKS_CI_LOCAL_CLASSROOM_SOURCE=str(path),
                       PYTHONPATH=str(ROOT / "tools/ci"))
            cmd = [sys.executable, "-c",
                   "from prepare_classroom_altitude_scene_ack import SOURCE, compose; "
                   "assert compose(SOURCE.read_text(encoding='utf-8')).count('webots://') == 4"]
            for content, accepted in ((valid, True),
                                      (valid.replace("basicTimeStep 32", "basicTimeStep 64"), False),
                                      (original, False)):
                with self.subTest(accepted=accepted):
                    path.write_text(content, encoding="utf-8")
                    result = subprocess.run(cmd, env=env, capture_output=True, timeout=5)
                    self.assertEqual(result.returncode == 0, accepted, result.stderr)

    def test_a7_shared_input_guard_fails_closed(self):
        source = (WORKFLOWS / "ci-progression-a7-native.yml").read_text(encoding="utf-8")
        guard = source.split("      - name: Require exact candidate and legitimate diagnostic context\n", 1)[1]
        guard = guard.split("        run: |\n", 1)[1].split("      - uses: actions/checkout@v4", 1)[0]
        script = "\n".join(line[10:] for line in guard.splitlines())
        historical_sha = "5ba3016bfbebaf977735d206dbf6d1eabc55fbc5"
        cases = [
            (historical_sha, "false", "issue_comment", "", True),
            ("a" * 40, "false", "pull_request", "false", True),
            ("a" * 40, "false", "pull_request", "true", True),
            ("a" * 40, "true", "pull_request", "true", True),
            ("a" * 40, "true", "pull_request", "false", False),
            ("a" * 40, "true", "schedule", "", False),
            ("a" * 40, "true", "issue_comment", "", False),
            ("a" * 40, "", "pull_request", "true", False),
            ("main", "false", "pull_request", "false", False),
            ("a" * 39, "false", "pull_request", "false", False),
        ]
        for sha, diagnostic, event, draft, expected in cases:
            with self.subTest(sha=sha, diagnostic=diagnostic, event=event, draft=draft):
                result = subprocess.run(["bash", "-c", script], env={
                    "TARGET_SHA": sha, "DIAGNOSTIC": diagnostic,
                    "EVENT_NAME": event, "PR_DRAFT": draft,
                }, capture_output=True, timeout=5)
                self.assertEqual(result.returncode == 0, expected)


    def test_a4_shared_body_exact_profile_routing_and_order(self):
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        caller = runtime.split("\n  runtime-v2-core:\n", 1)[1].split("\n  # Seven bounded", 1)[0]
        self.assertEqual(caller, """    name: runtime-v2-core
    uses: ./.github/workflows/ci-progression-a4-core.yml
    with:
      target_sha: ${{ inputs.target_sha || github.sha }}
      diagnostic: false
""")
        source = (WORKFLOWS / "ci-progression-a4-core.yml").read_text(encoding="utf-8")
        triggers = source.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
        self.assertEqual(re.findall(r"^  (\w+):", triggers, re.M), ["workflow_call"])
        self.assertEqual(job_ids(source), {"runtime-v2-core"})
        self.assertIn("permissions:\n  contents: read", source)
        self.assertIn("timeout-minutes: ${{ inputs.diagnostic && 18 || 360 }}", source)
        self.assertIn('test "$(git rev-parse HEAD)" = "$TARGET_SHA"', source)
        self.assertIn('test "$GITHUB_JOB" = runtime-v2-core', source)
        # The same guard is exercised by the ten Bash cases below.
        a7 = (WORKFLOWS / "ci-progression-a7-native.yml").read_text(encoding="utf-8")
        def guard(text):
            return text.split("      - name: Require exact candidate and legitimate diagnostic context\n", 1)[1].split("      - uses: actions/checkout@v4", 1)[0]
        self.assertEqual(guard(source), guard(a7))
        cache = """      - name: Restore or save verified R2025a outcome asset cache
        uses: actions/cache@v4
        with:
          path: .ci-r2025a-outcome-assets
          key: r2025a-outcome-${{ runner.os }}-${{ hashFiles('tools/ci/runtime_v2_outcome_assets.lock.json') }}-v1
"""
        self.assertIn(cache, runtime)
        self.assertEqual(source.count(cache), 1)
        self.assertEqual(a7.count(cache), 1)
        for forbidden in ("continue-on-error", "if: false", "allow-failure", "name: CI Gate", "contents: write"):
            self.assertNotIn(forbidden, source)
        self.assertEqual(source.count("uses: actions/checkout@v4"), 1)
        self.assertEqual(source.count("uses: actions/upload-artifact@v4"), 6)
        self.assertEqual(source.count("if: always()"), 6)
        draft_order = [
            "name: Require exact candidate and legitimate diagnostic context",
            "uses: actions/checkout@v4",
            "name: Verify exact candidate and preserve Runtime job identity",
            "name: Restore or save verified R2025a outcome asset cache",
            "uses: actions/setup-node@v4",
            "name: Prepare pinned Blockly 13.2.1 assets for real A4 pupil",
            "name: Refute A4 public variant toggle during pending native verdict",
            "name: Execute source geometry and compiled C mission adversaries",
            "name: Falsify exact A4 reason transport in compiled native school broker",
            "name: Falsify A4 school scene selector and existing school contracts",
            "name: Validate real Blockly A4 pupil fixture JS/Python and its fail-closed protocol",
            "name: Build school-only C++ selector against actual Webots R2025a SDK",
            "name: Build the separate observer with actual Webots R2025a headers",
            "name: Require real scene A/B READY and malformed H refusal",
            "name: Compile independent A4 real-scene selector probe",
            "name: Prove live A-B-A imported scenes and native evaluator restarts",
            "name: Build isolated native front-range probe against R2025a headers",
            "name: Read actual A/B front range at identical physical decision pose",
            "name: Observe A4 near-floor obstacle-side contacts independently on A/B",
            "name: Execute same actual Blockly project on A then B in R2025a",
            "name: Retain actual low-floor physical obstacle contacts A4",
            "name: Preserve A4 same .wbb native pupil flight evidence",
            "name: Preserve native blind-path rejection evidence",
            "name: Retain exact native witnesses including failures",
            "name: Preserve native A-B-A scene selector results",
            "name: Retain measured A/B front-distance logs including failures",
        ]
        runtime_order = [
            "name: Require exact candidate and legitimate diagnostic context",
            "uses: actions/checkout@v4",
            "name: Verify exact candidate and preserve Runtime job identity",
            "name: Restore or save verified R2025a outcome asset cache",
            "uses: actions/setup-node@v4",
            "name: Reject malformed WWI native evidence before logging",
            "name: Falsify Activity 4 geometric scenes and isolated C oracle",
            "name: Compile independent A4 Webots observer against actual R2025a headers",
            "name: Build actual A4 school scene controller before native pupil witnesses",
            "name: Attest A4 native scene startup A/B and reject mutated H",
            "name: Build isolated native front-range probe against R2025a headers",
            "name: Read actual A/B front range at identical physical decision pose",
            "name: Refute A4 low-floor collisions with genuine native obstacle contacts A/B",
            "name: Compile independent A4 real-scene selector probe",
            "name: Prove live A-B-A imported scenes and native evaluator restarts",
            "name: Prepare pinned Blockly 13.2.1 assets for real A4 pupil",
            "name: Execute same actual Blockly project on A then B in R2025a",
            "name: Preserve A4 native low-contact physical proof",
            "name: Preserve A4 same .wbb native pupil flight evidence",
            "name: Preserve A4 native blind-path refusal evidence",
            "name: Preserve A4 R2025a startup/refusal transcripts",
            "name: Preserve A4 live scene selector A-B-A witness",
            "name: Preserve real A/B Multi-ranger observations",
            "name: Prepare product Blockly 13.2.1 assets",
            "name: Check product JavaScript syntax",
            "name: Reject malformed AST before backend actions",
            "name: Exercise reactive semantics through product Blockly and Runtime v2 core",
        ]
        draft_artifacts = [
            "a4-draft-r2025a-low-native-contact",
            "a4-draft-r2025a-same-wbb-pupil",
            "a4-draft-r2025a-blind-path-adversaries",
            "a4-draft-r2025a-startup-evidence",
            "a4-draft-r2025a-live-selector",
            "a4-draft-r2025a-real-range",
        ]
        runtime_artifacts = [
            "progression-decision-h-low-contact",
            "progression-decision-h-same-wbb-pupil",
            "progression-decision-h-native-blind",
            "progression-decision-h-native-start",
            "progression-decision-h-native-selector",
            "progression-decision-h-native-range",
        ]
        for diagnostic, expected, artifacts in ((True, draft_order, draft_artifacts),
                                                (False, runtime_order, runtime_artifacts)):
            with self.subTest(diagnostic=diagnostic):
                steps = a4_projected_steps(diagnostic)
                self.assertEqual(re.findall(r"(?m)^      - (.+)$", steps), expected)
                self.assertEqual(re.findall(r"(?m)^          name: (.+)$", steps), artifacts)
                self.assertEqual(steps.count("if-no-files-found: error"), 0 if diagnostic else 1)
                self.assertEqual(steps.count("if-no-files-found: warn"), 6 if diagnostic else 5)
                for runner in ("native_start", "range", "low_contact", "scene_selector", "pupil", "blind"):
                    self.assertEqual(steps.count("python3 tools/ci/run_classroom_decision_h_" + runner + ".py"), 1)
                    command = next(line for line in steps.splitlines()
                                   if "python3 tools/ci/run_classroom_decision_h_" + runner + ".py" in line)
                    self.assertIn("python3 tools/ci/run_classroom_mini_gp_offline.py ", command)
                self.assertEqual(steps.count("-e GITHUB_ACTIONS=true"), 5)
                self.assertIn("ci-artifacts/progression-decision-h-assets/*.json", steps)
                for evidence in ("native-start", "range", "low-contact", "scene-selector", "blockly", "blind"):
                    self.assertIn("ci-artifacts/progression-decision-h-" + evidence + "/", steps)
                self.assertIn('test "$pupil_status" -eq 0', steps)
                self.assertIn('test "$blind_status" -eq 0', steps)

    def test_job_sets(self):
        for name, expected in EXPECTED.items():
            self.assertEqual(job_ids((WORKFLOWS / name).read_text(encoding="utf-8")), expected, name)

    def test_native_progression_sharding_preserves_required_gate(self):
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        core = a4_projected_steps(False)
        shards = runtime.split("\n  runtime-v2-progression:\n", 1)[1].split(
            "\n  runtime-v2-windows-assets:\n", 1
        )[0]
        self.assertIn("WEBEEBLOCKS_CI_NATIVE_PROGRESSION_MODE: sharded", core)
        self.assertIn("WEBEEBLOCKS_RESET_PHASE_TRACE: '1'", core)
        self.assertIn("WEBEEBLOCKS_RESET_PHASE_DEFER_STEPS: '0'", core)
        for required in (
            "runs-on: ubuntu-22.04",
            "timeout-minutes: 60",
            "fail-fast: false",
            "shard: [0, 1, 6]",
            "ref: ${{ inputs.target_sha || github.sha }}",
            "node-version: '22'",
            "bash ./tools/prepare_runtime_v2.sh",
            "WEBEEBLOCKS_RESET_PHASE_TRACE: '1'",
            "WEBEEBLOCKS_RESET_PHASE_DEFER_STEPS: '0'",
            "WEBEEBLOCKS_CI_TARGET_SHA: ${{ inputs.target_sha || github.sha }}",
            'python3 tools/ci/run_runtime_v2_outcome_probe.py --shard "${{ matrix.shard }}"',
            "Require full native shard attestation",
            "test -s ci-artifacts/runtime-v2-progression-shard-${{ matrix.shard }}/manifest.json",
            "if: always()",
            "name: runtime-v2-progression-shard-${{ matrix.shard }}",
            "ci-artifacts/runtime-v2-progression-shard-${{ matrix.shard }}/",
            "ci-artifacts/runtime-v2-outcome-provider/",
            "ci-artifacts/progression-*/",
            "if-no-files-found: error",
        ):
            self.assertIn(required, shards)
        self.assertNotIn("continue-on-error:", shards)
        self.assertNotIn("if: false", shards)
        self.assertNotIn("needs:", shards)
        outcome = (ROOT / "tools/ci/test_runtime_activity_outcome.js").read_text(encoding="utf-8")
        for required in (
            "if (mode !== undefined)",
            "assert.strictEqual(mode, 'sharded'",
            "assert.strictEqual(process.env.GITHUB_ACTIONS, 'true'",
            "assert.strictEqual(process.env.GITHUB_JOB, 'runtime-v2-core'",
            "proveRealWebotsOutcomeFreshness();",
        ):
            self.assertIn(required, outcome)
        gate = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("uses: ./.github/workflows/ci-runtime.yml", gate)
        self.assertIn("needs: [select, runtime, webots, x3]", gate)
        self.assertIn("python3 tools/ci/check_ci_gate.py", gate)

    def test_active_negative_shell_oracles_fail_closed(self):
        # Bash errexit exempts negated commands. Exercise the actual workflow
        # fragments with all three grep outcomes and a subsequent command.
        groups = [
          [
            "ci-runtime.yml",
            "Validate observability product sources and semantic invariants",
            [
              "call.?stack|developer console|suggested block|automatic diagnosis"
            ]
          ],
          [
            "ci-runtime.yml",
            "Validate project file core contract",
            [
              "autosave|attemptHistory|scoreHistory|studentIdentity|moodle|cloudSync"
            ]
          ],
          [
            "ci-runtime.yml",
            "Validate Runtime v2 product sources",
            [
              "bridge.py"
            ]
          ],
          [
            "ci-runtime.yml",
            "Validate UI experiment sources and canonical fixture",
            [
              "vendor/msg/en.js",
              "#workspaceToolbar .toolbarText { display: none; }"
            ]
          ],
          [
            "ci-webots.yml",
            "Validate semantic equality and STOP reference behavior",
            [
              "WEBEEBLOCKS_CF_L_RESULT status=failure",
              "ERROR:"
            ]
          ],
          [
            "ci-webots.yml",
            "Validate ordered virtual gates and landing",
            [
              "WEBEEBLOCKS_CF_L_RESULT status=failure",
              "ERROR:",
              "WEBEEBLOCKS_CF_POSITION_FAILED"
            ]
          ]
        ]
        for filename, step_name, patterns in groups:
            workflow = (WORKFLOWS / filename).read_text(encoding="utf-8")
            step = workflow.split("      - name: " + step_name + "\n", 1)[1]
            lines = step.split("\n      - name:", 1)[0].splitlines()
            for pattern in patterns:
                matches = [
                    i for i, line in enumerate(lines)
                    if pattern in line and line.lstrip().startswith(("! grep ", "grep "))
                ]
                self.assertEqual(len(matches), 1, (step_name, pattern))
                start = end = matches[0]
                while lines[end].rstrip().endswith("\\"):
                    end += 1
                if end + 1 < len(lines) and lines[end + 1].strip() == 'test "$?" -eq 1':
                    end += 1
                fragment = textwrap.dedent("\n".join(lines[start:end + 1]))
                script = 'grep() { return "$STUB_STATUS"; }\n' + fragment + "\nprintf 'continued\\n'\n"
                for status in (0, 1, 2):
                    with self.subTest(step=step_name, pattern=pattern, status=status):
                        run = subprocess.run(
                            ["bash", "--noprofile", "--norc", "-e", "-u", "-o", "pipefail", "-c", script],
                            env={**os.environ, "STUB_STATUS": str(status), "LOG": "unused", "RESULT": "unused"},
                            capture_output=True, text=True, check=False,
                        )
                        if status == 1:
                            self.assertEqual(run.returncode, 0, run.stderr)
                            self.assertEqual(run.stdout, "continued\n")
                        else:
                            self.assertNotEqual(run.returncode, 0)
                            self.assertNotIn("continued", run.stdout)

    def test_reactive_fixture_discovery_requires_exact_path_and_git_success(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        fragment = workflow.split(
            "          # Reusable CI may check out an older exact target with the original fixture path.\n", 1
        )[1].split("          python3 -m json.tool experiments/runtime-v2-student-ui/expected_ast.json", 1)[0]
        script = textwrap.dedent(fragment) + "\nprintf 'continued\\n'\n"
        current = "tools/ci/fixtures/CrazyflieReactiveV2.xml"
        historic = "controllers/Blockly_Programs/CrazyflieReactiveV2.xml"
        witness = (ROOT / current).read_bytes()
        cases = (
            ("current", (current,), True),
            ("historic", (historic,), True),
            ("absent", (), False),
            ("both", (current, historic), False),
            ("directory-descendant", (current + "/nested",), False),
            ("wrong-digest", (current,), False),
            ("partial-git-failure", (current,), False),
        )
        for name, paths, expected in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                subprocess.run(["git", "init", "-q"], cwd=root, check=True)
                for path in paths:
                    target = root / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(b"wrong" if name == "wrong-digest" else witness)
                subprocess.run(["git", "add", "--", "."], cwd=root, check=True)
                stub = ('git() { printf "%s\\n" "$STUB_FIXTURE"; return 128; }\n'
                        if name == "partial-git-failure" else "")
                run = subprocess.run(
                    ["bash", "--noprofile", "--norc", "-e", "-u", "-o", "pipefail", "-c", stub + script],
                    cwd=root, env={**os.environ, "STUB_FIXTURE": current},
                    capture_output=True, text=True, check=False,
                )
                if expected:
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertEqual(run.stdout, "continued\n")
                else:
                    self.assertNotEqual(run.returncode, 0)
                    self.assertNotIn("continued", run.stdout)

    def test_student_ui_real_webots_oracle_retained_with_outer_budget(self):
        # Canonical Ready CI 39777648835 proved all seven progression shards,
        # but student-ui was canceled at its old 15-minute outer budget.
        # Keep the full physical/visual assertion chain rather than skipping it.
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        student = runtime.split("\n  student-ui:\n", 1)[1].split(
            "\n  runtime-v2-windows-release:\n", 1
        )[0]
        for required in (
            "timeout-minutes: 30",
            "python3 tools/ci/run_runtime_v2_core_harness.py",
            "bash tools/ci/pull_pinned_historical_webots.sh",
            "bash /workspace/experiments/runtime-v2-student-ui/run.sh",
            "Validate visual shell, strict AST and keyboard path",
            "test -s ci-artifacts/runtime-v2-student-ui/metrics.json",
            "test -s ci-artifacts/runtime-v2-student-ui/workspace-1366x768.png",
            "if: always()",
            "if-no-files-found: error",
        ):
            self.assertIn(required, student)
        self.assertNotIn("continue-on-error:", student)
        self.assertNotIn("if: false", student)

    def test_timeout_wrapped_runtime_logs_reject_terminal_native_crash_or_capture_failure(self):
        # GNU timeout returns 124 even when its child reports a fatal exit
        # after TERM. Exercise the actual shell tails, not a second predicate.
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        logs = (
            "ci-artifacts/runtime-v2-clean-checkout/webots.log",
            "ci-artifacts/runtime-v2-observability/step-webots.log",
            "ci-artifacts/runtime-v2-observability/unsafe-webots.log",
            "ci-artifacts/runtime-v2-project-files/webots.log",
            "ci-artifacts/runtime-v2-reset/webots.log",
            "ci-artifacts/runtime-v2-webots/webots.log",
        )
        cases = (
            (0, 0, "DONE\n", True),
            (124, 0, "DONE\n", True),
            (124, 0, "DONE\nWARNING: controller crashed\n", True),
            (124, 0, "DONE\nFATAL unsafe attitude or action timeout\n", True),
            (124, 0, "DONE\nSegmentation fault (core dumped)\n", False),
            (0, 0, "DONE\nfree(): corrupted unsorted chunks\n", False),
            (124, 0, 'DONE\nAborted                 "$webots_home/bin/webots-bin" "$@"\n', False),
            (124, 0, 'DONE\nBus error               "$webots_home/bin/webots-bin" "$@"\n', False),
            (124, 0, 'DONE\nFloating point exception"$webots_home/bin/webots-bin" "$@"\n', False),
            (124, 0, 'DONE\nIllegal instruction     "$webots_home/bin/webots-bin" "$@"\n', False),
            (124, 0, "DONE\nAborted student program\n", True),
            (139, 0, "DONE\n", False),
            (124, 0, None, False),
            (0, 1, "DONE\n", False),
            (124, 1, "DONE\n", False),
        )
        for log in logs:
            capture = "2>&1 | tee " + log + "\n"
            self.assertEqual(workflow.count(capture), 1)
            tail = workflow.split(capture, 1)[1].split("\n      - name:", 1)[0]
            script = textwrap.dedent(tail)
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / log
                path.parent.mkdir(parents=True)
                for code, capture_code, output, accepted in cases:
                    with self.subTest(log=log, code=code, capture_code=capture_code, output=output):
                        if output is None:
                            path.unlink(missing_ok=True)
                        else:
                            path.write_text(output, encoding="utf-8")
                        run = subprocess.run(
                            ["bash", "-o", "pipefail", "-c",
                             f"set +e\nstrict_wwi=0\nstrict_reset=0\nstrict_project=0\n(exit {code}) | (cat; exit {capture_code})\n" + script +
                             "\nprintf 'continued\\n'\n"],
                            cwd=tmp, env={**os.environ, "PYTHONPATH": str(ROOT)},
                            capture_output=True, text=True)
                        self.assertEqual(run.returncode == 0, accepted, run.stderr)
                        self.assertEqual("continued" in run.stdout, accepted)

    def test_clean_checkout_strict_retirement_is_exact_target_opt_in(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text()
        job = workflow.split("  clean-checkout-runtime-v2:\n", 1)[1].split(
            "  runtime-v2-observability:", 1)[0]
        self.assertIn("timeout -k 5s 35s xvfb-run -a python3 /workspace/tools/ci/run_runtime_v2_wwi_native.py --clean-checkout", job)
        self.assertIn("timeout -k 5s 35s xvfb-run -a webots --stdout --stderr --batch --mode=realtime", job)
        self.assertIn("python3 tools/ci/run_runtime_v2_wwi_native.py --clean-checkout --verify", job)
        self.assertIn('if [ "$code" -ne 0 ] && { [ "$WEBEEBLOCKS_STRICT_CLEAN_CHECKOUT" = 1 ] || [ "$code" -ne 124 ]; }; then', job)
        self.assertIn("drain_args=(--drain-on-term)", job)
        self.assertIn('kill -TERM "$event_server_pid"\n                trap - EXIT\n                wait "$event_server_pid"', job)
        selector = textwrap.dedent("          target_workflow=" + job.split(
            "          target_workflow=", 1)[1].split("          echo \"WEBEEBLOCKS_STRICT_CLEAN_CHECKOUT", 1)[0])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            wf = root / ".github/workflows/ci-runtime.yml"
            runner = root / "tools/ci/run_runtime_v2_wwi_native.py"
            server = root / "tools/ci/runtime_wwi_event_server.py"
            wf.parent.mkdir(parents=True)
            runner.parent.mkdir(parents=True)
            for marker, tracked, present, event, explicit, expected in (
                (False, False, False, "issues", True, "0"),
                (False, True, True, "issues", True, "0"),
                (False, True, True, "workflow_dispatch", False, None),
                (False, True, True, "pull_request", True, None),
                (True, False, True, "issues", True, None),
                (True, True, False, "pull_request", False, None),
                (True, True, True, "pull_request", False, "1"),
                (True, True, True, "issues", True, "1"),
            ):
                with self.subTest(marker=marker, tracked=tracked, present=present, event=event):
                    wf.write_text("# CLEAN_CHECKOUT_STRICT_RETIREMENT_V1\n" if marker else "historical\n")
                    for path in (runner, server):
                        path.unlink(missing_ok=True)
                        if tracked:
                            path.write_text("# tracked\n")
                    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
                    subprocess.run(["git", "-c", "user.name=CI", "-c", "user.email=ci@example.invalid",
                                    "commit", "-qm", "subject", "--allow-empty"], cwd=root, check=True)
                    # A different on-disk workflow cannot opt-in or opt-out.
                    wf.write_text("historical\n" if marker else "# CLEAN_CHECKOUT_STRICT_RETIREMENT_V1\n")
                    for path in (runner, server):
                        if present:
                            path.write_text("# present\n")
                        else:
                            path.unlink(missing_ok=True)
                    result = subprocess.run(
                        ["bash", "-e", "-c", selector + '\nprintf "selected=%s\\n" "$strict_clean"\n'],
                        cwd=root, env={**os.environ, "GITHUB_EVENT_NAME": event,
                                       "WEBEEBLOCKS_EXPLICIT_TARGET_SHA": "explicit" if explicit else ""},
                        capture_output=True, text=True)
                    if expected is None:
                        self.assertNotEqual(result.returncode, 0)
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn("selected=" + expected, result.stdout)

    def test_clean_checkout_preparation_truncates_harness_only_after_guard(self):
        path = ROOT / "tools/ci/prepare_runtime_v2_webots.py"
        tree = ast.parse(path.read_text())
        script = next(node for node in tree.body if isinstance(node, ast.Assign)
                      and [getattr(target, "id", None) for target in node.targets] == ["script"])
        profile = tree.body[tree.body.index(script) + 1]
        self.assertIsInstance(profile, ast.If)
        self.assertEqual(ast.unparse(profile.test), "clean_checkout")
        def render(clean):
            env = {"clean_checkout": clean, "fixture": "<xml/>", "json": json}
            exec(compile(ast.Module(body=[script, profile], type_ignores=[]), str(path), "exec"), env)
            return env["script"]
        default = render(False)
        clean = render(True)
        boundary = "    await report('PRE_READY_GUARD_OK', snapshot());"
        self.assertEqual(default.count(boundary), 1)
        self.assertEqual(clean, default.replace(boundary, boundary + "\n    return;", 1))
        self.assertLess(default.index(boundary), default.index("await report('READY', snapshot());"))
        self.assertIn("await report('DONE',", default)

    def test_clean_checkout_terminal_and_drained_suffix_refuse_false_green(self):
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            from run_runtime_v2_wwi_native import observe, verify_retirement, PREFIX, profile_settings
        snap = dict(hasBlockly=True, hasWorkspace=True, hasRobotWindow=True, hasBackend=True,
                    submitDisabled=True, blocklyVersion="13.2.1", state="INITIALISATION",
                    backendReady=False, runtimeRunning=False, astEvents=0, wwiTxCount=0,
                    backendPending=0, backendNextId=1)
        def rows(*pairs):
            return [dict(seq=i, wall_ms=i, event=event, detail=detail)
                    for i, (event, detail) in enumerate(pairs)]
        def encode(entries):
            return b"".join((json.dumps(row) + "\n").encode() for row in entries)
        good = rows(("HARNESS_START", snap), ("DIAG", snap), ("STATE", {"state":"INITIALISATION"}),
                    ("BLOCKLY_VERSION", "13.2.1"), ("FIXTURE_IMPORTED", {"topBlocks":1}),
                    ("PRE_READY", snap), ("PRE_READY_GUARD_OK", snap))
        events = encode(good)
        native = (PREFIX + "CI READY_DELAY_BEGIN time=2.016\n").encode()
        ready = native + (PREFIX + "CI READY_DELAY_END time=12.000\n" + PREFIX + "READY\n").encode()
        trigger = observe("clean-checkout", events, native)
        self.assertIsNotNone(trigger)
        suffix = rows(("WWI_RX", PREFIX+"READY"), ("STATE", {"state":"PRÊT"}),
                      ("WWI_RX", PREFIX+"READY HELLO"), ("DIAG", dict(snap, backendReady=True,
                                                                   state="PRÊT", submitDisabled=False)))
        suffix = [dict(row, seq=i+len(good)) for i,row in enumerate(suffix)]
        extended = encode(good + suffix)
        self.assertEqual(observe("clean-checkout", extended, ready), trigger)
        self.assertIsNone(observe("clean-checkout", extended, native))
        self.assertNotIn("--no-rendering", profile_settings("clean-checkout")[1])
        self.assertIn("--no-rendering", profile_settings("wwi")[1])
        for i in range(len(good)):
            self.assertIsNone(observe("clean-checkout", encode(good[:i]), native))
        for key, value in (("backendReady", True), ("submitDisabled", False), ("runtimeRunning", True),
                           ("astEvents", 1), ("wwiTxCount", 1), ("backendPending", 1),
                           ("backendNextId", 2), ("hasRobotWindow", False), ("blocklyVersion", "1"),
                           ("state", "PRÊT"), ("backendPending", False), ("backendNextId", True)):
            for idx in (5, 6):
                bad = list(good)
                bad[idx] = dict(good[idx], detail=dict(snap, **{key:value}))
                with self.subTest(key=key, idx=idx):
                    self.assertIsNone(observe("clean-checkout", encode(bad), native))
        for name in ("ERROR", "WINDOW_ERROR", "UNHANDLED_REJECTION", "AST", "WWI_TX", "NATIVE_PROTOCOL_TX",
                     "SUBMIT", "READY", "DONE", "PRE_READY_GUARD_OK"):
            self.assertIsNone(observe("clean-checkout", extended + encode(
                [dict(seq=len(good+suffix), wall_ms=10, event=name, detail=None)]), ready))
        self.assertIsNone(observe("clean-checkout", extended + encode(
            [dict(seq=len(good+suffix), wall_ms=10, event="STATE", detail={"state":"EXÉCUTION"})]), ready))
        self.assertIsNone(observe("clean-checkout", events[:-1], native))
        self.assertIsNone(observe("clean-checkout", events, b""))
        for line in ("TRACE TAKEOFF", "RESPONSE 1 OK", "FATAL", "REQUEST 1 TAKEOFF", "CI MOVE_END extra"):
            self.assertIsNone(observe("clean-checkout", events, native + (PREFIX+line+"\n").encode()))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "browser-events.jsonl").write_bytes(extended)
            (root / "native-retirement.log").write_bytes(ready)
            (root / "webots.log").write_bytes(ready)
            (root / "exit-code.txt").write_text("0\n")
            seal = {"strict_retirement": True, "stdout_eof": True, "launcher_exit": 0,
                    "before_term": None, "group": {"status": "empty", "members": [],
                                                    "evidence": "kernel-pgid-esrch"},
                    "native_sha256": hashlib.sha256(ready).hexdigest(),
                    "trigger": trigger, "post_retirement_terminal": trigger,
                    "retired_journal_bytes": len(events),
                    "retired_journal_sha256": hashlib.sha256(events).hexdigest()}
            (root / "retirement.json").write_text(json.dumps(seal))
            verify_retirement(root, "clean-checkout")
            for mutation in ({"retired_journal_sha256": "wrong"}, {"retired_journal_bytes": len(events)-1},
                             {"stdout_eof":False}, {"launcher_exit":124}, {"native_sha256":"wrong"}):
                (root / "retirement.json").write_text(json.dumps({**seal, **mutation}))
                with self.assertRaises(RuntimeError):
                    verify_retirement(root, "clean-checkout")
            (root / "retirement.json").write_text(json.dumps(seal))
            for bad in (extended.replace(b'"wall_ms": 1', b'"wall_ms": 2', 1),
                        extended + encode([dict(seq=len(good+suffix), wall_ms=10, event="WWI_TX", detail="flight")])):
                (root / "browser-events.jsonl").write_bytes(bad)
                with self.assertRaises(RuntimeError):
                    verify_retirement(root, "clean-checkout")
            (root / "browser-events.jsonl").write_bytes(extended)
            (root / "exit-code.txt").write_text("124\n")
            with self.assertRaises(RuntimeError):
                verify_retirement(root, "clean-checkout")

    def test_wwi_retirement_selection_uses_exact_tracked_subject(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        for step_name, strict, drain, strict_marker in (
                ("Run real Blockly to dynamic Webots Runtime v2", "strict_wwi", "wwi_drain",
                 "run_runtime_v2_wwi_native.py"),
                ("Run real Webots reset/replay scenario", "strict_reset", "reset_drain",
                 "# RESET_REPLAY_STRICT_RETIREMENT_V1")):
            step = workflow.split("      - name: " + step_name + "\n", 1)[1]
            selector = textwrap.dedent("          target_workflow=" + step.split(
                "          target_workflow=", 1)[1].split("          docker run --rm", 1)[0]
                .split("          asset_args=()", 1)[0])
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                subprocess.run(["git", "init", "-q"], cwd=root, check=True)
                wf = root / ".github/workflows/ci-runtime.yml"
                runner = root / "tools/ci/run_runtime_v2_wwi_native.py"
                server = root / "tools/ci/runtime_wwi_event_server.py"
                wf.parent.mkdir(parents=True)
                runner.parent.mkdir(parents=True)
                # tracked vs on-disk files must be distinguished for fixed historical subjects.
                for advertised, tracked, present, draining, server_tracked, server_present, event, expected in (
                    (False, False, False, False, False, False, "issues", "0:0"),
                    (False, False, True, False, False, False, "issues", "0:0"),
                    (False, False, False, False, False, False, "pull_request", None),
                    (True, False, False, False, False, False, "issues", None),
                    (True, True, True, False, True, True, "issues", "1:0"),
                    (True, True, True, False, True, True, "pull_request", None),
                    (True, True, False, False, False, False, "issues", None),
                    (True, True, True, True, True, True, "pull_request", "1:1"),
                    (True, True, True, True, True, True, "issues", "1:1"),
                    (True, True, True, True, False, True, "issues", None),
                    (True, True, True, True, True, False, "pull_request", None),
                    (False, False, False, True, True, True, "issues", None),
                ):
                    with self.subTest(step=step_name, event=event, drain=draining, expected=expected):
                        wf.write_text((strict_marker + "\n" if advertised else "historical\n")
                                      + ("# WWI_HTTP_DRAIN_V1\n" if draining else ""))
                        for path, is_tracked in ((runner, tracked), (server, server_tracked)):
                            path.unlink(missing_ok=True)
                            if is_tracked:
                                path.write_text("# tracked\n")
                        subprocess.run(["git", "add", "-A"], cwd=root, check=True)
                        subprocess.run(["git", "-c", "user.name=CI", "-c", "user.email=ci@example.invalid",
                                        "commit", "-qm", "subject", "--allow-empty"], cwd=root, check=True)
                        for path, exists in ((runner, present), (server, server_present)):
                            if exists:
                                path.write_text("# present\n")
                            else:
                                path.unlink(missing_ok=True)
                        result = subprocess.run(
                            ["bash", "-o", "pipefail", "-c",
                             selector + f'\nprintf "selected=%s:%s\\n" "${strict}" "${drain}"\n'],
                            cwd=root, env={**os.environ, "GITHUB_EVENT_NAME": event},
                            capture_output=True, text=True)
                        if expected is None:
                            self.assertNotEqual(result.returncode, 0)
                        else:
                            self.assertEqual(result.returncode, 0, result.stderr)
                            self.assertIn("selected=" + expected, result.stdout)

    def test_reset_replay_requires_verified_offline_world_for_current_subject(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        self.assertIn("# RESET_REPLAY_OFFLINE_ASSETS_V1\n", workflow)
        job = re.split(r"\n  [\w-]+:\n", workflow.split("\n  reset-replay-webots:\n", 1)[1], maxsplit=1)[0]
        self.assertIn("key: r2025a-outcome-${{ runner.os }}-${{ hashFiles('tools/ci/runtime_v2_outcome_assets.lock.json') }}-v1", job)
        self.assertLess(job.index("uses: actions/cache@v4"), job.index("from runtime_v2_outcome_assets import prepare"))
        self.assertIn('docker run --rm "${docker_init[@]}" "${asset_args[@]}"', job)
        self.assertLess(job.index("from runtime_v2_outcome_assets import prepare"), job.index("timeout -k 5s 300s"))
        script = textwrap.dedent("          asset_args=()" + job.split("          asset_args=()", 1)[1]
                                 .split("          docker run --rm", 1)[0])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            wf = root / ".github/workflows/ci-runtime.yml"
            wf.parent.mkdir(parents=True)
            assets = root / "tools/ci/runtime_v2_outcome_assets.py"
            lock = assets.with_suffix(".lock.json")
            assets.parent.mkdir(parents=True)
            # Stub only the already-qualified preparation; exercise the exact
            # shell selection, mount args, and failure despite set +e.
            stub = """python3() {
                test "$FAIL_PREPARE" != 1 || return 17
                test "$WEBEEBLOCKS_OUTCOME_ASSET_CACHE" = "$PWD/.ci-r2025a-outcome-assets" || return 18
                [[ "$2" == *'Path("worlds/crazyflie_runtime_v2.wbt")'* ]] || return 19
                [[ "$2" == *'ci-artifacts/runtime-v2-reset/verified-official-assets.json'* ]] || return 20
                mkdir -p "$3/assets/projects" && touch "$3/assets/runtime_v2_outcome_probe.wbt"
            }
            """
            for marker, tracked, strict, drain, browser, event, fail, expected in (
                    (False, False, "1", "1", "locked", "issues", False, "historical"),
                    (False, True, "1", "1", "locked", "pull_request", False, None),
                    (True, False, "1", "1", "locked", "pull_request", False, None),
                    (True, True, "0", "1", "locked", "pull_request", False, None),
                    (True, True, "1", "0", "locked", "pull_request", False, None),
                    (True, True, "1", "1", "historical", "issues", False, None),
                    (True, True, "1", "1", "locked", "pull_request", True, None),
                    (True, True, "1", "1", "locked", "pull_request", False, "offline")):
                with self.subTest(marker=marker, tracked=tracked, strict=strict, drain=drain,
                                  browser=browser, event=event, fail=fail):
                    wf.write_text("# RESET_REPLAY_OFFLINE_ASSETS_V1\n" if marker else "historical\n")
                    for path in (assets, lock):
                        path.unlink(missing_ok=True)
                        if tracked:
                            path.touch()
                    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
                    subprocess.run(["git", "-c", "user.name=CI", "-c", "user.email=ci@example.invalid",
                                    "commit", "-qm", "subject", "--allow-empty"], cwd=root, check=True)
                    # On-disk untracked inputs cannot authorize the modern arm.
                    for path in (assets, lock):
                        path.touch()
                    result = subprocess.run(
                        ["bash", "-o", "pipefail", "-c",
                         stub + 'set +e\ntarget_workflow="$(git show HEAD:.github/workflows/ci-runtime.yml)"\n'
                         + script + 'printf "asset=%s\\n" "${asset_args[@]}"\n'],
                        cwd=root, env={**os.environ, "GITHUB_EVENT_NAME": event,
                                       "strict_reset": strict, "reset_drain": drain, "browser_source": browser,
                                       "FAIL_PREPARE": "1" if fail else "0"},
                        capture_output=True, text=True)
                    self.assertEqual(result.returncode == 0, expected is not None, result.stderr)
                    if expected == "offline":
                        self.assertIn("asset=--network\nasset=none\n", result.stdout)
                        self.assertIn(":/usr/local/webots/projects:ro", result.stdout)
                        self.assertIn(":/workspace/worlds/crazyflie_runtime_v2.wbt:ro", result.stdout)
                    else:
                        self.assertNotIn("asset=--network", result.stdout)

    def test_student_ui_requires_verified_offline_world_for_current_subject(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        self.assertIn("# STUDENT_UI_OFFLINE_ASSETS_V1\n", workflow)
        job = re.split(r"\n  [\w-]+:\n", workflow.split("\n  student-ui:\n", 1)[1], maxsplit=1)[0]
        self.assertLess(job.index("uses: actions/cache@v4"), job.index("from runtime_v2_outcome_assets import prepare"))
        self.assertIn('docker run --rm "${asset_args[@]}"', job)
        script = textwrap.dedent("          asset_args=()" + job.split("          asset_args=()", 1)[1]
                                 .split("          docker run --rm", 1)[0])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            wf = root / ".github/workflows/ci-runtime.yml"
            wf.parent.mkdir(parents=True)
            paths = [root / "tools/ci" / name for name in (
                "prepare_webots_browser.py", "runtime_v2_outcome_assets.py", "runtime_v2_outcome_assets.lock.json")]
            paths[0].parent.mkdir(parents=True)
            evidence = root / "ci-artifacts/runtime-v2-student-ui/verified-official-assets.json"
            evidence.parent.mkdir(parents=True)
            stub = """python3() {
                test "$FAIL_PREPARE" != 1 || return 17
                test "$WEBEEBLOCKS_OUTCOME_ASSET_CACHE" = "$PWD/.ci-r2025a-outcome-assets" || return 18
                [[ "$2" == *'Path("worlds/crazyflie_runtime_v2.wbt")'* ]] || return 19
                [[ "$2" == *'ci-artifacts/runtime-v2-student-ui/verified-official-assets.json'* ]] || return 20
                mkdir -p "$3/assets/projects" && touch "$3/assets/runtime_v2_outcome_probe.wbt"
                test "$NO_EVIDENCE" = 1 || echo '{}' > ci-artifacts/runtime-v2-student-ui/verified-official-assets.json
            }
            """
            for marker, tracked, event, fail, no_evidence, expected in (
                    (False, False, "issues", False, False, "historical"),
                    (False, True, "pull_request", False, False, None),
                    (True, False, "pull_request", False, False, None),
                    (True, True, "pull_request", True, False, None),
                    (True, True, "pull_request", False, True, None),
                    (True, True, "pull_request", False, False, "offline")):
                with self.subTest(marker=marker, tracked=tracked, event=event, fail=fail, no_evidence=no_evidence):
                    wf.write_text("# STUDENT_UI_OFFLINE_ASSETS_V1\n" if marker else "historical\n")
                    evidence.unlink(missing_ok=True)
                    for path in paths:
                        path.unlink(missing_ok=True)
                        if tracked:
                            path.touch()
                    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
                    subprocess.run(["git", "-c", "user.name=CI", "-c", "user.email=ci@example.invalid",
                                    "commit", "-qm", "subject", "--allow-empty"], cwd=root, check=True)
                    for path in paths:
                        path.touch()
                    result = subprocess.run(
                        ["bash", "-o", "pipefail", "-c",
                         stub + 'set +e\n' + script + 'printf "asset=%s\\n" "${asset_args[@]}"\n'],
                        cwd=root, env={**os.environ, "GITHUB_EVENT_NAME": event,
                                       "FAIL_PREPARE": "1" if fail else "0",
                                       "NO_EVIDENCE": "1" if no_evidence else "0"},
                        capture_output=True, text=True)
                    self.assertEqual(result.returncode == 0, expected is not None, result.stderr)
                    if expected == "offline":
                        self.assertIn("asset=--network\nasset=none\n", result.stdout)
                        self.assertIn(":/usr/local/webots/projects:ro", result.stdout)
                        self.assertIn(":/workspace/worlds/crazyflie_runtime_v2.wbt:ro", result.stdout)
                    else:
                        self.assertNotIn("asset=--network", result.stdout)

    def test_shared_wwi_drain_requires_checked_collector_retirement(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        outcome = (ROOT / "tools/ci/run_runtime_v2_outcome_freshness.py").read_text(encoding="utf-8")
        arms = []
        for artifact, flag, pid in (
                ("runtime-v2-reset", "WEBEEBLOCKS_RESET_HTTP_DRAIN", "server"),
                ("runtime-v2-webots", "WEBEEBLOCKS_WWI_HTTP_DRAIN", "event_server_pid")):
            # Extract the actual inner shell tail, retaining its checked wait.
            step = workflow.split("              drain_args=()\n" +
                                  f'              if [ "${flag}" = 1 ]; then\n', 1)[1]
            self.assertIn('drain_args=(--drain-on-term)', step.split("sleep 0.5", 1)[0])
            self.assertIn(f'--output /workspace/ci-artifacts/{artifact}/browser-events.jsonl "${{drain_args[@]}}" &', step)
            tail = textwrap.dedent(f'              if [ "${flag}" = 1 ]; then\n' +
                                   step.rsplit(f'              if [ "${flag}" = 1 ]; then\n', 1)[1]
                                   .split("            ' \\", 1)[0])
            arms.append((artifact, f'{flag}=1\n{pid}=$server\n', tail))
        self.assertIn("runtime-v2-outcome-provider/browser-events.jsonl --drain-on-term &", outcome)
        tail = outcome.split("# Preserve the existing observer retirement/validation, but check the collector.\n", 1)[1].split("'''.strip()", 1)[0]
        # This is a shell propagation test, not a Webots or HTTP replay.
        # The real child handles TERM and exits with each controlled status.
        child = ("import pathlib,signal,sys;"
                 "signal.signal(signal.SIGTERM,lambda *_:sys.exit(int(sys.argv[1])));"
                 "pathlib.Path('child-ready').touch();"
                 "signal.pause()")
        observer = shlex.quote(child.replace("child-ready", "observer-ready"))
        observer_prefix = (shlex.quote(sys.executable) + " -c " + observer
                           + " 0 &\nstartup_observer=$!\n"
                           + 'for i in {1..100}; do test -f observer-ready && break; sleep .01; done\n'
                           + 'test -f observer-ready\n')
        arms.append(("outcome", observer_prefix, tail))
        for name, prefix, tail in arms:
            for status in (0, 1, 142):
                with self.subTest(profile=name, status=status), tempfile.TemporaryDirectory() as tmp:
                    script = ("set -e\n" + shlex.quote(sys.executable) + " -c " + shlex.quote(child)
                              + f" {status} &\nserver=$!\n"
                              + 'trap "kill $server 2>/dev/null || true; wait $server 2>/dev/null || true" EXIT\n'
                              + 'for i in {1..100}; do test -f child-ready && break; sleep .01; done\n'
                              + 'test -f child-ready\n' + prefix + tail + '\necho continued\n')
                    result = subprocess.run(["bash", "-c", script], cwd=tmp, timeout=10,
                                            capture_output=True, text=True)
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertEqual("continued" in result.stdout, status == 0)

    def test_current_wwi_shell_tail_refuses_timeout_even_with_nominal_log(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        log = "ci-artifacts/runtime-v2-webots/webots.log"
        tail = textwrap.dedent(workflow.split("2>&1 | tee " + log + "\n", 1)[1]
                               .split("\n      - name:", 1)[0])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / log
            path.parent.mkdir(parents=True)
            path.write_text("DONE\n")
            for code in (124, 137, 139):
                result = subprocess.run(
                    ["bash", "-o", "pipefail", "-c",
                     f"set +e\nstrict_wwi=1\n(exit {code}) | cat\n" + tail],
                    cwd=tmp, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("run exited unexpectedly", result.stdout)

    def test_wwi_direct_retirement_refuses_incomplete_or_contradictory_evidence(self):
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            from run_runtime_v2_wwi_native import terminal, observe, verify_retirement, PREFIX, TX, RX

        rows = [{"seq": i, "event": event, "detail": detail, "wall_ms": i}
                for i, (event, detail) in enumerate((
                    ("WWI_TX", TX), ("WWI_RX", RX), ("SPEED_RESET_OK", {}),
                    ("DONE", "terminal")))]
        def encode(events):
            return b"".join((json.dumps(row) + "\n").encode() for row in events)
        events = encode(rows)
        native = (PREFIX + "TRACE LAND stop=1\n" + RX + "\n").encode()
        trigger = terminal(events, native)
        self.assertEqual(trigger, {"seq": 3, "wall_ms": 3})
        for i in range(len(rows)):
            self.assertIsNone(terminal(encode(rows[:i]), native))
        for bad in (events[:-1], b'not-json\n', b'null\n',
                    encode([dict(rows[0], seq=False), *rows[1:]]),
                    encode([*rows[:-1], dict(rows[-1], wall_ms=None)]),
                    encode([*rows[:-1], {k: value for k, value in rows[-1].items() if k != "wall_ms"}]),
                    encode(rows + [dict(rows[-1], seq=4)]),
                    encode([dict(rows[0], detail=TX + " extra"), *rows[1:]]),
                    encode([*rows[:2], dict(rows[2], event="ERROR"), rows[3]]),
                    encode([*rows[:2], dict(rows[2], event="WINDOW_ERROR"), rows[3]]),
                    encode([*rows[:2], dict(rows[2], event="UNHANDLED_REJECTION"), rows[3]]),
                    encode([*rows[:2], dict(rows[2], seq=9), rows[3]])):
            self.assertIsNone(terminal(bad, native))
        for bad in (b"", (RX + "\n").encode(), native[:-1], native + (RX + "\n").encode(),
                    native + (PREFIX + "RESPONSE 42 OK\n").encode(),
                    native.replace(b"stop=1", b"stop=0")):
            self.assertIsNone(terminal(events, bad))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "browser-events.jsonl").write_bytes(events)
            (root / "native-retirement.log").write_bytes(native)
            bound = observe("wwi", events, native)
            seal = {"strict_retirement": True, "stdout_eof": True, "launcher_exit": 0,
                    "before_term": None, "group": {"status": "empty", "members": [],
                                                    "evidence": "kernel-pgid-esrch"},
                    "native_sha256": hashlib.sha256(native).hexdigest(),
                    "trigger": bound, "post_retirement_terminal": bound}
            (root / "exit-code.txt").write_text("0\n")
            (root / "retirement.json").write_text(json.dumps(seal))
            verify_retirement(root)
            for change in ({"strict_retirement": False}, {"stdout_eof": False},
                           {"launcher_exit": 139}, {"launcher_exit": False}, {"before_term": 0},
                           {"group": {"status": "nonempty"}}, {"group": {"status": "empty"}},
                           {"post_retirement_terminal": None},
                           {"trigger": {"seq": 2, "wall_ms": 2}}):
                (root / "retirement.json").write_text(json.dumps({**seal, **change}))
                with self.assertRaises(RuntimeError):
                    verify_retirement(root)
            (root / "retirement.json").write_text(json.dumps(seal))
            log_path = root / "native-retirement.log"
            for warning in (b"Segmentation fault", b"XIO:  fatal IO error",
                            b"X11 connection broke", b"controller crashed",
                            b"Starts the <generic> controller instead.",
                            b"controller exited with status: 2.", b"ERROR:"):
                with self.subTest(warning=warning):
                    log_path.write_bytes(native + warning + b"\n")
                    with self.assertRaises(RuntimeError):
                        verify_retirement(root)
            for tail in ((PREFIX + "RESPONSE 42 OK").encode(),
                         (PREFIX + "TRACE LAND stop=1").encode(),
                         b"WEBEEBLOCKS_RUNTIME_V2", b"WEBEEBLOCKS_RUN"):
                with self.subTest(tail=tail):
                    # An incomplete live read is not a new complete record.
                    self.assertEqual(terminal(events, native + tail), trigger)
                    log_path.write_bytes(native + tail)
                    with self.assertRaisesRegex(RuntimeError, "incomplete protocol record"):
                        verify_retirement(root)
            # Do not impose a new newline requirement on unrelated diagnostics.
            harmless = native + b"INFO: native diagnostic"
            log_path.write_bytes(harmless)
            with self.assertRaises(RuntimeError):
                verify_retirement(root)
            (root / "retirement.json").write_text(json.dumps(
                {**seal, "native_sha256": hashlib.sha256(harmless).hexdigest()}))
            verify_retirement(root)
            log_path.write_bytes(native)
            (root / "retirement.json").write_text(json.dumps(seal))
            (root / "exit-code.txt").write_text("124\n")
            with self.assertRaises(RuntimeError):
                verify_retirement(root)
            (root / "exit-code.txt").write_text("0\n")
            (root / "browser-events.jsonl").write_bytes(events + encode([dict(rows[-1], seq=4)]))
            with self.assertRaises(RuntimeError):
                verify_retirement(root)

    def test_wwi_native_other_profiles_keep_distinct_causal_oracles(self):
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            from run_runtime_v2_wwi_native import observe, verify_retirement, require_clean_native, profile_settings
        def encode(rows):
            return b"".join((json.dumps(row) + "\n").encode() for row in rows)
        records = (
            ("PROBE_READY", {"ready": True}),
            ("ATTEMPT_A_COMPLETED", {"oracle": "ci-outcome-v1"}),
            ("ATTEMPT_A", {"status": "achieved"}),
            ("RESET_OK", {"ready": True}),
            ("NO_STALE_AFTER_RESET", {"code": "OUTCOME_UNAVAILABLE"}),
            ("ATTEMPT_B_COMPLETED", {"oracle": "ci-outcome-v1"}),
            ("ATTEMPT_B", {"status": "not-achieved"}),
            ("OUTCOME_PROVIDER_TEST_COMPLETE", {"first": "achieved", "second": "not-achieved"}),
        )
        rows = [{"event": name, "detail": detail, "wall_ms": i}
                for i, (name, detail) in enumerate(records)]
        outcome = encode(rows)
        first = b"WEBEEBLOCKS_OUTCOME_PROBE observe attempt=1\nWEBEEBLOCKS_OUTCOME_PROBE publish attempt=1 status=achieved\n"
        reset = b"WEBEEBLOCKS_RUNTIME_V2 TRACE RESET x=0 y=0 z=0.015\nWEBEEBLOCKS_RUNTIME_V2 RESPONSE 4 OK\n"
        second = b"WEBEEBLOCKS_OUTCOME_PROBE observe attempt=2\nWEBEEBLOCKS_OUTCOME_PROBE publish attempt=2 status=not-achieved\n"
        native = first + reset + second
        self.assertIsNotNone(observe("outcome-freshness", outcome, native))
        # Different controllers can observe attempt2 before RESET stdout.
        lines = second.splitlines(keepends=True)
        self.assertIsNotNone(observe("outcome-freshness", outcome, first + lines[0] + reset + lines[1]))
        for bad in (outcome[:-1], encode(rows[:-1]), encode(rows[::-1]),
                    encode(rows[:2] + [rows[3], rows[2]] + rows[4:]),
                    encode(rows[:1] + rows[2:]), encode(rows[:5] + rows[6:]),
                    encode(rows + [dict(rows[6], detail={"status": "achieved"})]),
                    encode([dict(rows[0], detail={"ready": 1}), *rows[1:]]),
                    encode([*rows[:3], dict(rows[3], detail={"ready": 1}), *rows[4:]]),
                    encode([*rows[:-1], dict(rows[-1], detail={"first": "not-achieved", "second": "achieved"})])):
            self.assertIsNone(observe("outcome-freshness", bad, native))
        for bad in (first + second, reset + first + second,
                    native.replace(b"WEBEEBLOCKS_RUNTIME_V2 RESPONSE 4 OK\n", b""),
                    native.replace(reset.splitlines(keepends=True)[0], b""),
                    second + reset + first, native + second):
            self.assertIsNone(observe("outcome-freshness", outcome, bad))
        names = ('NORMAL_FIRST_DONE', 'RESET_EVENT', 'RESET_OK',
                 'NORMAL_REPLAY_DONE', 'RESET_EVENT', 'RESET_OK',
                 'UNSAFE_FIRST_DONE', 'RESET_EVENT', 'RESET_OK', 'UNSAFE_REPLAY_DONE')
        replay_rows = [{"seq": i, "wall_ms": i, "event": n} for i, n in enumerate(names)]
        replay = encode(replay_rows)
        fatal = b"WEBEEBLOCKS_RUNTIME_V2 FATAL unsafe attitude or action timeout\n"
        err1 = b"WEBEEBLOCKS_RUNTIME_V2 RESPONSE 13 ERR UNSAFE_OR_TIMEOUT\n"
        err2 = b"WEBEEBLOCKS_RUNTIME_V2 RESPONSE 17 ERR UNSAFE_OR_TIMEOUT\n"
        land1 = b"WEBEEBLOCKS_RUNTIME_V2 TRACE LAND stop=1\nWEBEEBLOCKS_RUNTIME_V2 RESPONSE 4 OK\n"
        reset1 = reset.replace(b"RESPONSE 4 OK", b"RESPONSE 5 OK")
        land2 = land1.replace(b"RESPONSE 4 OK", b"RESPONSE 9 OK")
        reset2 = reset.replace(b"RESPONSE 4 OK", b"RESPONSE 10 OK")
        reset3 = reset.replace(b"RESPONSE 4 OK", b"RESPONSE 14 OK")
        replay_prefix = land1 + reset1 + land2 + reset2
        replay_native = replay_prefix + fatal + err1 + reset3 + fatal + err2
        self.assertIsNotNone(observe("reset-replay", replay, replay_native))
        self.assertIsNotNone(observe("reset-replay", replay, replay_prefix + err1 + fatal + reset3 + err2 + fatal))
        for bad in (encode(replay_rows[:-1]), encode(replay_rows + [dict(replay_rows[-1], seq=10)]),
                    encode([dict(row, seq=i) for i, row in enumerate(
                        replay_rows[:1] + replay_rows[2:4] + replay_rows[1:2] + replay_rows[4:])])):
            self.assertIsNone(observe("reset-replay", bad, replay_native))
        for bad in (replay_native.replace(err2, b""), replay_native + fatal,
                    replay_native.replace(fatal, b"WEBEEBLOCKS_RUNTIME_V2 FATAL other\n"),
                    replay_native.replace(b"RESPONSE 14 OK\n", b"RESPONSE 14 ERR RESET_TIMEOUT\n"),
                    replay_native.replace(b"WEBEEBLOCKS_RUNTIME_V2 RESPONSE 5 OK\n", b""),
                    replay_native.replace(b"WEBEEBLOCKS_RUNTIME_V2 RESPONSE 10 OK\n", b""),
                    replay_native.replace(b"WEBEEBLOCKS_RUNTIME_V2 RESPONSE 14 OK\n", b""),
                    replay_native.replace(b"RESPONSE 14 OK", b"RESPONSE 10 OK"),
                    replay_native.replace(b"WEBEEBLOCKS_RUNTIME_V2 TRACE LAND stop=1\n", b"", 1)):
            self.assertIsNone(observe("reset-replay", replay, bad))
        for profile, journal, log in (("outcome-freshness", outcome, native),
                                       ("reset-replay", replay, replay_native)):
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path = root / "native-retirement.log"
                path.write_bytes(log)
                self.assertEqual(require_clean_native(path, profile), log)
                (root / "browser-events.jsonl").write_bytes(journal)
                (root / "exit-code.txt").write_text("0\n")
                bound = observe(profile, journal, log)
                seal = {"strict_retirement": True, "stdout_eof": True, "launcher_exit": 0,
                        "before_term": None, "group": {"status": "empty", "members": [],
                                                        "evidence": "kernel-pgid-esrch"},
                        "native_sha256": hashlib.sha256(log).hexdigest(),
                        "trigger": bound, "post_retirement_terminal": bound}
                (root / "retirement.json").write_text(json.dumps(seal))
                verify_retirement(root, profile)
                for tail in (b"INFO: late diagnostic\n", b"X11 connection broke\n",
                             b"WEBEEBLOCKS_RUNTIME_V2 FATAL other\n", b"WEBEEBLOCKS_RUNTIME_V2"):
                    path.write_bytes(log + tail)
                    with self.assertRaises(RuntimeError):
                        verify_retirement(root, profile)
                path.write_bytes(log)
                (root / "browser-events.jsonl").write_bytes(journal + journal)
                with self.assertRaises(RuntimeError):
                    verify_retirement(root, profile)
        self.assertIn("--no-rendering", profile_settings("wwi")[1])
        for profile in ("reset-replay", "outcome-freshness"):
            self.assertNotIn("--no-rendering", profile_settings(profile)[1])


    def test_observability_retirement_binds_steps_and_native_protocol(self):
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            from run_runtime_v2_wwi_native import observe, reactive_project_ast, PREFIX
        import copy
        rows = []
        protocol = []
        def emit(event, detail):
            rows.append({"event": event, "detail": detail, "wall_ms": len(rows)})
        def request(command, args, traces, result):
            number = 1 + sum(r["event"] == "WWI_TX" for r in rows)
            emit("WWI_TX", PREFIX + f"REQUEST {number} {command}" + (" " + args if args else ""))
            protocol.extend(PREFIX + trace for trace in traces)
            protocol.append(PREFIX + f"RESPONSE {number} {result}")
        def hold(kind, block_type, marker, extra=None, **fields):
            detail = {"kind": kind, "blockType": block_type, "blockId": kind, "path": [kind],
                      **fields, "txCount": sum(r["event"] == "WWI_TX" for r in rows)}
            emit("DEBUG_PAUSED", detail)
            emit(marker, extra(detail) if extra else detail)
            emit("DEBUG_RESUMED", {k: v for k, v in detail.items() if k != "txCount"})
            return detail
        ast = reactive_project_ast(.3)
        nonce = "1" * 64
        request("SCENE", "legacy-v1 " + nonce, [], "SCENE_OK " + nonce)
        emit("AST", ast)
        emit("TECHNICAL_FAILURE_OK", {"state": "ERREUR"})
        request("RESET", "", ["TRACE RESET x=0"], "OK")
        emit("TECHNICAL_FAILURE_RESET_OK", {"state": "PRÊT"})
        emit("AST", ast)
        request("SCENE", "legacy-v1 " + "2"*64, [], "SCENE_OK " + "2"*64)
        hold("takeoff", "webeeblocks_v2_takeoff", "STEP_TAKEOFF_HELD")
        request("TAKEOFF", "0.5", ["TRACE TAKEOFF height=0.500000000 stop=1"], "OK")
        hold("repeat", "controls_repeat_ext", "STEP_REPEAT_HELD", iteration=0)
        first_range = hold("range", "webeeblocks_v2_range", "STEP_RANGE_HELD", direction="front")
        def sense(value):
            v = f"{value:.9f}"
            request("RANGE", "front", ["TRACE RANGE front value=" + v], "VALUE " + v)
            sensor = {k: first_range[k] for k in ("path", "blockId", "blockType", "direction")}
            sensor.update(sensorDirection="front", sensorValue=value)
            emit("DEBUG_SENSOR", sensor)
            return sensor
        def move(direction):
            request("MOVE", direction + " 0.3", [f"TRACE MOVE {direction} distance=0.300000000 stop=1"], "OK")
        sensor = sense(.42)
        number = hold("number", "math_number", "STEP_NUMBER_HELD_AFTER_SENSOR",
                      extra=lambda p: {"sensor": sensor, "pause": p})
        compare = hold("compare", "logic_compare", "STEP_COMPARE_HELD")
        branch = hold("if", "controls_if", "STEP_IF_HELD")
        hold("move", "webeeblocks_v2_move", "SEMANTIC_DECISION_CHAIN_OK",
             extra=lambda p: {"sensor": sensor, "pauses": [first_range, number, compare, branch, p]},
             direction="left")
        move("left")
        sense(.67)
        move("forward")
        sense(.38)
        move("left")
        request("LAND", "", ["TRACE LAND_TOUCHDOWN time=20.000000000", "TRACE LAND stop=1"], "OK")
        final = {"state": "TERMINÉ", "pending": 0, "runtimeRunning": False,
                 "nextDisabled": True, "continueDisabled": True}
        emit("STEP_CONTINUE_DONE", {"ast": ast, "snapshot": final})
        emit("STEP_SCENARIO_DONE", final)
        def encode(entries):
            return b"".join((json.dumps({**r, "seq": i}) + "\n").encode() for i, r in enumerate(entries))
        native = ("\n".join(protocol) + "\n").encode()
        profile = "observability-step"
        self.assertIsNotNone(observe(profile, encode(rows), native))
        # Late reports, missing resume, wrong copied measurement and wrong AST.
        def where(entries, name):
            return next(i for i, r in enumerate(entries) if r["event"] == name)
        for name in ("DEBUG_RESUMED", "DEBUG_SENSOR", "SEMANTIC_DECISION_CHAIN_OK"):
            changed = copy.deepcopy(rows)
            changed.pop(where(changed, name))
            self.assertIsNone(observe(profile, encode(changed), native))
        changed = copy.deepcopy(rows)
        changed[where(changed, "STEP_NUMBER_HELD_AFTER_SENSOR")]["detail"]["sensor"] = {"sensorValue": .99}
        self.assertIsNone(observe(profile, encode(changed), native))
        changed = copy.deepcopy(rows)
        i = next(i for i,r in enumerate(changed) if r["event"] == "WWI_TX" and "MOVE left" in r["detail"])
        changed.insert(where(changed, "SEMANTIC_DECISION_CHAIN_OK"), changed.pop(i))
        self.assertIsNone(observe(profile, encode(changed), native))
        self.assertIsNone(observe(profile, encode(rows), native.replace(
            b"TRACE RANGE front value=0.670000000", b"TRACE RANGE front value=0.870000000")))
        self.assertIsNone(observe(profile, encode(rows), native.replace(
            b"TRACE TAKEOFF height=0.500000000 stop=1\n" + (PREFIX+"RESPONSE 4 OK\n").encode(),
            b"TRACE TAKEOFF height=0.500000000 stop=0\n" + (PREFIX+"RESPONSE 4 OK\n").encode())))

    def test_observability_unsafe_preserves_intended_fatal_and_closed_evidence(self):
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            from run_runtime_v2_wwi_native import observe, verify_retirement, PREFIX, EXPECTED_RESET_FATAL
        diagnostic = {"machineCode": "UNSAFE_OR_TIMEOUT", "studentState": "ARRÊTÉ"}
        snapshot = {"state": "ARRÊTÉ", "detail": "L’action n’a pas pu être terminée",
                    "pending": 0, "runtimeRunning": False, "nextDisabled": True, "continueDisabled": True}
        records = [("STATE", {"state": v}) for v in ("INITIALISATION","PRÊT","EXÉCUTION")]
        records += [("DIAGNOSTIC", diagnostic), ("STATE", {"state": "ARRÊTÉ", "detail": snapshot["detail"]}),
                    ("UNSAFE_SCENARIO_DONE", {"diagnostic": diagnostic, "snapshot": snapshot})]
        journal = b"".join((json.dumps({"seq": i, "wall_ms": i, "event": n, "detail": d})+"\n").encode()
                           for i,(n,d) in enumerate(records))
        log = ("\n".join([PREFIX+"RESPONSE 1 SCENE_OK "+"a"*64,
                           PREFIX+"TRACE TAKEOFF height=1.000000000 stop=1",
                           PREFIX+"RESPONSE 2 OK", EXPECTED_RESET_FATAL,
                           PREFIX+"RESPONSE 3 ERR UNSAFE_OR_TIMEOUT"])+"\n").encode()
        profile = "observability-unsafe"
        bound = observe(profile,journal,log)
        self.assertIsNotNone(bound)
        self.assertIsNone(observe(profile,journal,log.replace((EXPECTED_RESET_FATAL+"\n").encode(),b"")))
        self.assertIsNone(observe(profile,journal,log+(EXPECTED_RESET_FATAL+"\n").encode()))
        self.assertIsNone(observe(profile,journal,log+(PREFIX+"RESPONSE 4 OK\n").encode()))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"unsafe"
            root.mkdir()
            evidence = {"browser-events.jsonl": journal, "native-retirement.log": log, "exit-code.txt": b"0\n",
                        "retirement.json": json.dumps({"strict_retirement": True, "stdout_eof": True,
                            "launcher_exit": 0, "before_term": None,
                            "group": {"status": "empty", "members": [], "evidence": "kernel-pgid-esrch"},
                            "native_sha256": hashlib.sha256(log).hexdigest(),
                            "trigger": bound, "post_retirement_terminal": bound}).encode()}
            for name,data in evidence.items():
                (root/name).write_bytes(data)
            aggregate = root.parent/"unsafe-webots.log"
            aggregate.write_bytes(log)
            verify_retirement(root,profile)
            for path,data in ((aggregate,log+b"ERROR: late shutdown\n"),(root/"exit-code.txt",b"124\n"),
                              (root/"browser-events.jsonl",journal+b'{"event":"ERROR","seq":6,"wall_ms":6}\n')):
                old=path.read_bytes()
                path.write_bytes(data)
                with self.assertRaises(RuntimeError):
                    verify_retirement(root,profile)
                path.write_bytes(old)


    def test_shared_verified_asset_installation_refuses_conflicts(self):
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            from runtime_v2_outcome_assets import install_verified_projects
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            projects, home = root / "prepared", root / "webots"
            projects.mkdir()
            (projects / "asset.proto").write_bytes(b"verified")
            home.mkdir()
            install_verified_projects(home, projects)
            target = home / "projects/asset.proto"
            self.assertEqual(target.read_bytes(), b"verified")
            install_verified_projects(home, projects)
            target.write_bytes(b"conflict")
            with self.assertRaises(RuntimeError):
                install_verified_projects(home, projects)
            self.assertEqual(target.read_bytes(), b"conflict")
            target.unlink()
            target.symlink_to(projects / "asset.proto")
            with self.assertRaises(RuntimeError):
                install_verified_projects(home, projects)

    def test_observability_private_world_only_changes_pinned_uris(self):
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            from run_runtime_v2_wwi_native import profile_settings, observability_native_command
            from localize_webots_world import localize
            import shutil
            with tempfile.TemporaryDirectory() as name:
                project = Path(name)
                (project / "worlds").mkdir()
                for directory in ("controllers", "plugins"):
                    (project / directory).symlink_to(ROOT / directory, target_is_directory=True)
                profile = "observability-step"
                _, command = profile_settings(profile)
                source = Path(command[-1])
                world = project / "worlds" / source.name
                config = "." + source.stem + ".wbproj"
                shutil.copyfile(source.parent / config, world.parent / config)
                localize(source, world, 4)
                env = {"WEBEEBLOCKS_CI_OBSERVABILITY_PROJECT": str(project), "GITHUB_ACTIONS": "true"}
                with patch.dict(os.environ, env):
                    self.assertEqual(observability_native_command(profile, command), [*command[:-1], str(world)])
                    with self.assertRaises(RuntimeError):
                        observability_native_command("wwi", command)
                    canonical = world.read_text()
                    world.write_text(canonical.replace("basicTimeStep 32", "basicTimeStep 64"))
                    with self.assertRaises(RuntimeError):
                        observability_native_command(profile, command)
                    world.write_text(canonical)
                    (world.parent / config).write_text("wrong project")
                    with self.assertRaises(RuntimeError):
                        observability_native_command(profile, command)

    def test_observability_retirement_dispatch_and_checked_drain(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text()
        for mode, name, budget in (
                ("step", "Run real Robot Window semantic step scenario", 125),
                ("unsafe", "Run real wall-blocked action to controller fail-safe", 190)):
            block = workflow.split("      - name: " + name + "\n", 1)[1].split("\n      - name:", 1)[0]
            selector = textwrap.dedent("          target_workflow=" + block.split(
                "          target_workflow=", 1)[1].split("          docker run", 1)[0])
            self.assertIn(f"timeout -k 5s {budget}s xvfb-run", block)
            self.assertIn(f"--observability-{mode} --verify", block)
            self.assertLess(block.index(f"--mode {mode} --native-project"), block.index(f"timeout -k 5s {budget}s xvfb-run"))
            self.assertIn('if [ "$code" -ne 0 ] && { [ "$strict_obs" = 1 ] || [ "$code" -ne 124 ]; }', block)
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                wf = root / ".github/workflows/ci-runtime.yml"
                runner = root / "tools/ci/run_runtime_v2_wwi_native.py"
                server = root / "tools/ci/runtime_wwi_event_server.py"
                wf.parent.mkdir(parents=True)
                runner.parent.mkdir(parents=True)
                subprocess.run(["git","init","-q"], cwd=root, check=True)
                preparer = root / "tools/ci/prepare_runtime_v2_observability.py"
                assets = root / "tools/ci/runtime_v2_outcome_assets.py"
                for marker, offline, tracked, disk, event, expected in (
                        (False, False, False, False, "issues", "0:0"),
                        (False, False, True, True, "issues", "0:0"),
                        (False, False, True, True, "pull_request", None),
                        (True, False, False, True, "issues", None),
                        (True, False, True, False, "pull_request", None),
                        (True, False, True, True, "issues", "1:0"),
                        (True, False, True, True, "pull_request", None),
                        (True, True, True, True, "pull_request", "1:1"),
                        (False, True, True, True, "issues", None)):
                    wf.write_text(("# OBSERVABILITY_STRICT_RETIREMENT_V1\n" if marker else "# historical\n") +
                                  ("# OBSERVABILITY_OFFLINE_ASSETS_V1\n" if offline else ""))
                    for path in (runner, server, preparer, assets):
                        path.unlink(missing_ok=True)
                        if tracked: path.touch()
                    subprocess.run(["git","add","-A"], cwd=root, check=True)
                    subprocess.run(["git","-c","user.name=test","-c","user.email=test@example.invalid",
                                    "commit","-qm","subject","--allow-empty"], cwd=root, check=True)
                    for path in (runner, server, preparer, assets):
                        if disk: path.touch()
                        else: path.unlink(missing_ok=True)
                    result = subprocess.run(["bash","-c",selector+'\nprintf "%s:%s" "$strict_obs" "$offline_obs"'],
                                            cwd=root, env={**os.environ,"GITHUB_EVENT_NAME":event},
                                            capture_output=True,text=True)
                    self.assertEqual(result.returncode == 0, expected is not None, result.stderr)
                    if expected is not None:
                        self.assertEqual(result.stdout, expected)
            tail = textwrap.dedent("                kill -TERM" + block.split(
                "                kill -TERM", 1)[1].split("              else", 1)[0])
            child = ("import pathlib,signal,sys;"
                     "signal.signal(signal.SIGTERM,lambda *_:sys.exit(int(sys.argv[1])));"
                     "pathlib.Path('child-ready').touch();signal.pause()")
            for status in (0, 1, 142):
                with tempfile.TemporaryDirectory() as tmp:
                    script = ("set -e\n" + shlex.quote(sys.executable) + " -c " + shlex.quote(child)
                              + f" {status} &\nserver=$!\n"
                              + 'for i in {1..100}; do test -f child-ready && break; sleep .01; done\n'
                              + 'test -f child-ready\n' + tail + "\necho continued\n")
                    result = subprocess.run(["bash","-c",script],cwd=tmp,timeout=10,capture_output=True,text=True)
                    self.assertEqual(result.returncode,status,result.stderr)
                    self.assertEqual("continued" in result.stdout,status == 0)


    def test_project_files_strict_profile_preserves_transaction_and_native_flight(self):
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            from run_runtime_v2_wwi_native import observe, verify_retirement, profile_settings
        def ast(distance):
            return {"version": 1, "semantics": "webeeblocks-ast-v1", "program": [
                {"kind": "takeoff", "height_m": 0.5},
                {"kind": "repeat", "count": 3, "body": [{"kind": "if", "condition": {
                    "kind": "compare", "op": "LT", "left": {"kind": "range", "direction": "front", "unit": "m"},
                    "right": {"kind": "number", "value": 0.5}},
                    "then": [{"kind": "move", "direction": "left", "distance_m": distance}],
                    "else": [{"kind": "move", "direction": "forward", "distance_m": 0.3}]}]},
                {"kind": "land"}]}
        boundary = {"open": True, "save": True, "secureContext": True}
        simple = {"version": 1, "semantics": "webeeblocks-ast-v1", "program": [
            {"kind": "takeoff", "height_m": 0.5}, {"kind": "land"}]}
        records = (
            ("FILE_API_BOUNDARY", boundary), ("INITIAL_AST", ast(0.3)),
            ("CANCELLATION_STATE_OK", {"writes": 1}), ("SAVE_AS_OK", {"writes": 1, "bytes": 4421}),
            ("SAVE_WRITE_ABORT_OK", {"writes": 1, "aborts": 1, "bytes": 4421}),
            ("EDIT_NO_WRITE_OK", {"writes": 1}), ("OPEN_ROUNDTRIP_OK", ast(0.3)),
            ("PICKER_OPTIONS_OK", {"save": [".wbb"], "open": [".wbb", ".json"], "suggestedName": "project.wbb"}),
            ("SAVE_UPDATE_OK", {"writes": 2, "ast": ast(0.7)}),
            ("FAIL_CLOSED_OK", {"writes": 2, "ast": ast(0.7)}),
            ("RUN_DEBUG_NO_WRITE_OK", {"writes": 2, "pauses": 2}),
            ("PROJECT_FILES_TEST_COMPLETE", {"ast": simple, "fileApi": boundary}),
        )
        def encode(items):
            return b"".join((json.dumps({"seq": i, "wall_ms": i, "event": n, "detail": d}) + "\n").encode()
                            for i, (n, d) in enumerate(items))
        journal = encode(records)
        native = (("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 1 SCENE_OK " + "a" * 64 + "\n")
                  + "WEBEEBLOCKS_RUNTIME_V2 TRACE TAKEOFF height=0.500000000 stop=1\n"
                  + "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2 OK\n"
                  + "WEBEEBLOCKS_RUNTIME_V2 TRACE LAND_TOUCHDOWN time=8.832000000\n"
                  + "WEBEEBLOCKS_RUNTIME_V2 TRACE LAND stop=1\nWEBEEBLOCKS_RUNTIME_V2 RESPONSE 3 OK\n").encode()
        profile = "project-files"
        bound = observe(profile, journal, native)
        self.assertIsNotNone(bound)
        for i in range(len(records)):
            self.assertIsNone(observe(profile, encode(records[:i] + records[i+1:]), native))
        for i, detail in (
            (0, dict(boundary, open=1)), (2, {"writes": 2}), (3, {"writes": True, "bytes": 4421}),
            (4, {"writes": 1, "aborts": 0, "bytes": 4421}), (4, {"writes": 1, "aborts": 1, "bytes": 7}),
            (5, {"writes": 2}), (6, ast(0.7)), (7, dict(records[7][1], save=[".json"])),
            (8, {"writes": 2, "ast": ast(0.3)}), (9, {"writes": 2, "ast": ast(0.3)}),
            (10, {"writes": 2, "pauses": 1}), (11, {"ast": ast(0.7), "fileApi": boundary}),
            (11, {"ast": simple, "fileApi": dict(boundary, save=False)}),
        ):
            with self.subTest(event=records[i][0], detail=detail):
                bad = records[:i] + ((records[i][0], detail),) + records[i+1:]
                self.assertIsNone(observe(profile, encode(bad), native))
        for bad in (journal[:-1], encode(records[:4] + records[5:6] + records[4:5] + records[6:]),
                    encode(records + records[-1:])):
            self.assertIsNone(observe(profile, bad, native))
        for bad in (native.replace(b"RESPONSE 2 OK\n", b"RESPONSE 2 ERR UNSAFE_OR_TIMEOUT\n"),
                    native.replace(b"RESPONSE 3 OK", b"RESPONSE 2 OK"),
                    native.replace(b"TRACE LAND stop=1", b"TRACE LAND stop=0"),
                    native.replace(b"WEBEEBLOCKS_RUNTIME_V2 RESPONSE 3 OK\n", b""),
                    native.replace(b"WEBEEBLOCKS_RUNTIME_V2 TRACE LAND_TOUCHDOWN time=8.832000000\n", b""),
                    native.replace(b"TRACE LAND_TOUCHDOWN time=8.832000000", b"TRACE LAND_TOUCHDOWN time=nan"),
                    native.replace(b"WEBEEBLOCKS_RUNTIME_V2 TRACE LAND_TOUCHDOWN time=8.832000000\n",
                                   b"WEBEEBLOCKS_RUNTIME_V2 TRACE LAND_TOUCHDOWN time=8.832000000\n" * 2),
                    native.replace(b"WEBEEBLOCKS_RUNTIME_V2 TRACE LAND_TOUCHDOWN time=8.832000000\n", b"")
                          .replace(b"WEBEEBLOCKS_RUNTIME_V2 TRACE TAKEOFF", b"WEBEEBLOCKS_RUNTIME_V2 TRACE LAND_TOUCHDOWN time=8.832000000\nWEBEEBLOCKS_RUNTIME_V2 TRACE TAKEOFF", 1),
                    native.replace(b"TRACE LAND stop=1", b"TRACE LAND stop=0\nWEBEEBLOCKS_RUNTIME_V2 TRACE LAND stop=1"),
                    native.replace(b"TRACE LAND_TOUCHDOWN", b"TRACE RESET x=0 y=0 z=0\nWEBEEBLOCKS_RUNTIME_V2 TRACE LAND_TOUCHDOWN")):
            self.assertIsNone(observe(profile, journal, bad))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "browser-events.jsonl").write_bytes(journal)
            log = root / "native-retirement.log"
            log.write_bytes(native)
            aggregate = root / "webots.log"
            aggregate.write_bytes(native)
            (root / "exit-code.txt").write_text("0\n")
            seal = {"strict_retirement": True, "stdout_eof": True, "launcher_exit": 0,
                    "before_term": None, "group": {"status": "empty", "members": [],
                                                    "evidence": "kernel-pgid-esrch"},
                    "native_sha256": hashlib.sha256(native).hexdigest(),
                    "trigger": bound, "post_retirement_terminal": bound}
            (root / "retirement.json").write_text(json.dumps(seal))
            verify_retirement(root, profile)
            # ERROR from the outer container/server need not be in the sealed native log.
            aggregate.write_bytes(native + b"ERROR: event-server diagnostic\n")
            with self.assertRaisesRegex(RuntimeError, "project-file aggregate contains ERROR"):
                verify_retirement(root, profile)
            aggregate.write_bytes(native)
            for tail in (b"INFO: late diagnostic\n", b"WEBEEBLOCKS_RUNTIME_V2 FATAL other\n"):
                log.write_bytes(native + tail)
                with self.assertRaises(RuntimeError):
                    verify_retirement(root, profile)
        self.assertEqual(profile_settings(profile)[1][-1], str(ROOT / "worlds/crazyflie_runtime_v2.wbt"))
        self.assertNotIn("--no-rendering", profile_settings(profile)[1])

    def test_project_files_strict_dispatch_and_timeout(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        job = workflow.split("\n  runtime-v2-project-files:\n", 1)[1].split("\n  reset-contract-fast:\n", 1)[0]
        self.assertIn("timeout -k 5s 90s python3 /workspace/tools/ci/run_runtime_v2_wwi_native.py --project-files", job)
        self.assertIn("timeout -k 5s 90s xvfb-run -a webots", job)
        self.assertIn("python3 tools/ci/run_runtime_v2_wwi_native.py --project-files --verify", job)
        self.assertIn("drain_args=(--drain-on-term)", job)
        self.assertIn('kill -TERM "$server"\n                wait "$server"\n                trap - EXIT', job)
        self.assertIn('docker run --rm "${docker_init[@]}" "${asset_args[@]}"', job)
        self.assertLess(job.index("from runtime_v2_outcome_assets import prepare"), job.index("timeout -k 5s 90s python3"))
        selector = textwrap.dedent("          target_workflow=" + job.split("          target_workflow=", 1)[1]
                                   .split("          docker run --rm", 1)[0])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            wf = root / ".github/workflows/ci-runtime.yml"
            runner = root / "tools/ci/run_runtime_v2_wwi_native.py"
            server = root / "tools/ci/runtime_wwi_event_server.py"
            assets = root / "tools/ci/runtime_v2_outcome_assets.py"
            lock = assets.with_suffix(".lock.json")
            wf.parent.mkdir(parents=True)
            runner.parent.mkdir(parents=True)
            # Stub only asset preparation; exercise the exact shell selection and mount args.
            bin_dir = root / "bin"
            bin_dir.mkdir()
            python = bin_dir / "python3"
            python.write_text("#!/bin/sh\ntest \"$FAIL_PREPARE\" != 1 || exit 17\nmkdir -p \"$3/assets/projects\" && touch \"$3/assets/runtime_v2_outcome_probe.wbt\"\n")
            python.chmod(0o755)
            for advertised, tracked, present, drain, server_tracked, offline, assets_tracked, browser, event, expected in (
                (False, False, False, False, False, False, False, "historical", "issues", "0:0"),
                (False, True, True, False, False, False, False, "historical", "issues", "0:0"),
                (False, True, True, False, False, False, False, "locked", "pull_request", None),
                (True, False, True, False, False, False, False, "historical", "issues", None),
                (True, True, False, False, False, False, False, "historical", "issues", None),
                (True, True, True, False, False, False, False, "historical", "issues", "1:0"),
                (True, True, True, False, True, False, False, "locked", "pull_request", None),
                (True, True, True, True, False, False, False, "locked", "pull_request", None),
                (False, True, True, True, True, False, False, "historical", "issues", None),
                (True, True, True, True, True, False, False, "locked", "issues", "1:1"),
                (True, True, True, True, True, False, True, "locked", "pull_request", None),
                (True, True, True, True, True, True, False, "locked", "pull_request", None),
                (True, True, True, True, True, True, True, "historical", "issues", None),
                (True, True, True, True, True, True, True, "locked", "pull_request", "1:1:offline"),
                (True, True, True, True, True, True, True, "locked-fail", "pull_request", None),
            ):
                wf.write_text(("# PROJECT_FILES_STRICT_RETIREMENT_V1\n" if advertised else "historical\n")
                              + ("# PROJECT_FILES_HTTP_DRAIN_V1\n" if drain else "")
                              + ("# PROJECT_FILES_OFFLINE_ASSETS_V1\n" if offline else ""))
                for item in (assets, lock):
                    item.unlink(missing_ok=True)
                    if assets_tracked:
                        item.write_text("# fixture\n")
                runner.unlink(missing_ok=True)
                server.unlink(missing_ok=True)
                if tracked:
                    runner.write_text("# runner\n")
                if server_tracked:
                    server.write_text("# server\n")
                subprocess.run(["git", "add", "-A"], cwd=root, check=True)
                subprocess.run(["git", "-c", "user.name=CI", "-c", "user.email=ci@example.invalid",
                                "commit", "-qm", "subject", "--allow-empty"], cwd=root, check=True)
                if present:
                    runner.write_text("# runner\n")
                else:
                    runner.unlink(missing_ok=True)
                result = subprocess.run(["bash", "-o", "pipefail", "-c",
                                         selector + '\nprintf "selected=%s:%s\\n" "$strict_project" "$project_drain"\n'
                                         + 'printf "asset=%s\\n" "${asset_args[@]}"\n'],
                                        cwd=root, env={**os.environ, "GITHUB_EVENT_NAME": event,
                                                       "browser_source": browser.removesuffix("-fail"),
                                                       "FAIL_PREPARE": "1" if browser.endswith("-fail") else "0",
                                                       "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"]},
                                        capture_output=True, text=True)
                if expected is None:
                    self.assertNotEqual(result.returncode, 0)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("selected=" + expected.removesuffix(":offline") + "\n", result.stdout)
                    if expected.endswith(":offline"):
                        self.assertIn("asset=--network\nasset=none\n", result.stdout)
                        self.assertIn(":/usr/local/webots/projects:ro", result.stdout)
                        self.assertIn(":/workspace/worlds/crazyflie_runtime_v2.wbt:ro", result.stdout)
                    else:
                        self.assertNotIn("asset=--network", result.stdout)
            log = "ci-artifacts/runtime-v2-project-files/webots.log"
            path = root / log
            path.parent.mkdir(parents=True)
            path.write_text("DONE\n")
            tail = textwrap.dedent(job.split("2>&1 | tee " + log + "\n", 1)[1].split("\n      - name:", 1)[0])
            result = subprocess.run(["bash", "-o", "pipefail", "-c",
                                     "set +e\nstrict_project=1\n(exit 124) | cat\n" + tail],
                                    cwd=root, capture_output=True, text=True)
            self.assertEqual(result.returncode, 124)

    def test_other_active_native_logs_refuse_fatal_output_and_failed_capture(self):
        # Exercise only executed capture boundaries; historical skipped jobs
        # are not reactivated. Keep each original status envelope.
        captures = (
            ("ci-runtime.yml", "ci-artifacts/runtime-v2-webots/color-led-render/webots-render.log",
             "ci-artifacts/runtime-v2-webots/color-led-render/webots-render.log", (0,), "", False),
            ("ci-webots.yml", "ci-artifacts/webots-sensor-probing.log",
             "ci-artifacts/webots-sensor-probing.log", (0, 124, 137), "", True),
            ("ci-webots.yml", "-a ci-artifacts/robot-window.log",
             "ci-artifacts/robot-window.log", (0, 124, 137), "", True),
            ("ci-webots.yml", "ci-artifacts/crazyflie-blockly-l/webots.log",
             "ci-artifacts/crazyflie-blockly-l/webots.log", (0,), "", True),
            ("ci-webots.yml", "ci-artifacts/crazyflie-l-course/webots.log",
             "ci-artifacts/crazyflie-l-course/webots.log", (0,), "", True),
            ("ci-webots.yml", "ci-artifacts/crazyflie-square-position.log",
             "ci-artifacts/crazyflie-square-position.log", (0,), "", True),
            ("ci-webots.yml", '"$LOG"', "ci-artifacts/crazyflie-repeatability/run-01.log",
             (0,), 'run=1; LOG=ci-artifacts/crazyflie-repeatability/run-01.log; '
             'EXIT_FILE=ci-artifacts/crazyflie-repeatability/run-01-exit-code.txt\n', True),
            ("ci-webots.yml", '"ci-artifacts/crazyflie-handoff/${policy}.log"',
             "ci-artifacts/crazyflie-handoff/STOP.log", (0,), "policy=STOP\n", True),
            ("ci-webots.yml", "ci-artifacts/webots-box-challenge.log",
             "ci-artifacts/webots-box-challenge.log", (0, 124, 137), "", True),
            ("ci-webots.yml", "ci-artifacts/webots-restart.log",
             "ci-artifacts/webots-restart.log", (0,), "", True),
        )
        for workflow_name, tee_args, log, statuses, prefix, manual_status in captures:
            workflow = (WORKFLOWS / workflow_name).read_text(encoding="utf-8")
            capture = "2>&1 | tee " + tee_args + "\n"
            self.assertEqual(workflow.count(capture), 1)
            tail = textwrap.dedent(workflow.split(capture, 1)[1].split("\n      - name:", 1)[0])
            if prefix:
                # The two loop bodies continue with physical/result checks.
                # Run exactly the post-capture boundary through the new veto.
                lines = tail.splitlines()
                boundary = next(i for i, line in enumerate(lines)
                                if "require_no_terminal_crash(sys.argv[1])" in line)
                tail = "\n".join(lines[:boundary + 1]) + "\n"
            cases = (
                (0, 0, "DONE", True),
                (124, 0, "DONE", 124 in statuses),
                (137, 0, "DONE", 137 in statuses),
                (139, 0, "DONE", False),
                (0, 0, "DONE\nWARNING: controller crashed\nFATAL unsafe attitude or action timeout", True),
                (0, 0, "DONE\nSegmentation fault", False),
                (124 if 124 in statuses else 0, 0,
                 'DONE\nBus error "$webots_home/bin/webots-bin" "$@"', False),
                (0, 1, "DONE", False),
                (124, 1, "DONE", False),
            )
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / log
                path.parent.mkdir(parents=True)
                for code, capture_code, output, accepted in cases:
                    with self.subTest(log=log, code=code, capture_code=capture_code, output=output):
                        path.write_text(output + "\n", encoding="utf-8")
                        run = subprocess.run(
                            ["bash", "-e", "-o", "pipefail", "-c",
                             prefix + ("set +e\n" if manual_status else "") +
                             f"(exit {code}) | (cat; exit {capture_code})\n" + tail],
                            cwd=tmp, env={**os.environ, "PYTHONPATH": str(ROOT)},
                            capture_output=True, text=True)
                        self.assertEqual(run.returncode == 0, accepted, run.stderr)

    def test_project_files_share_preparation_and_preserve_private_offline_world(self):
        workflow = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        job = workflow.split("\n  runtime-v2-project-files:\n", 1)[1].split(
            "\n  reset-contract-fast:\n", 1)[0]
        self.assertIn("steps.project-files-harness.outputs.browser_image", job)
        self.assertIn("WEBEEBLOCKS_OUTCOME_ASSET_CACHE:", job)
        self.assertLess(job.index('elif [ "$GITHUB_EVENT_NAME" = pull_request ]'),
                        job.index('elif [ -f tools/ci/prepare_webots_browser.py ]'))
        code = r'''
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch
import prepare_runtime_v2_project_files as wrapper
import run_runtime_v2_firefox_project_files as firefox

image = "sha256:" + "a" * 64
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    output = root / "output"
    with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}), \
         patch.object(wrapper, "prepare", return_value=image) as prepare, \
         patch.object(wrapper.subprocess, "run") as invoke, \
         patch.object(wrapper.runpy, "run_path"):
        wrapper.main()
        prepare.assert_called_once_with("chrome")
        assert invoke.call_args.args[0][-2:] == ["--browser-image", image]
        assert output.read_text() == "browser_image=" + image + "\n"
        output.unlink()
        invoke.side_effect = subprocess.CalledProcessError(1, ["firefox"])
        try:
            wrapper.main()
        except subprocess.CalledProcessError:
            pass
        else:
            raise AssertionError("failed Firefox accepted")
        assert not output.exists()
    html = root / "html"
    html.write_bytes(b"original html")
    source = root / "worlds/crazyflie_runtime_v2.wbt"
    source.parent.mkdir()
    source.write_bytes(b"original world")
    artifact = root / "artifact"
    def prepare_browser(directory):
        target = directory / "firefox"
        target.mkdir()
        return target
    def prepare_assets(directory, world, evidence):
        assert world == source
        directory.mkdir()
        localized = directory / "localized.wbt"
        localized.write_bytes(b"localized world")
        projects = directory / "projects"
        projects.mkdir()
        return localized, projects
    def invoke(args, **kwargs):
        if args[0] != "docker":
            html.write_bytes(b"fixture html")
            return
        assert args[1:5] == ["run", "--rm", "--network", "none"]
        assert image in args and "apt-get" not in args[-1]
        assert "wget" not in args[-1] and "cp -a /wbb-input/firefox" in args[-1]
        mount = next(arg for arg in args if arg.endswith(":/workspace/worlds/crazyflie_runtime_v2.wbt:ro"))
        assert Path(mount.split(":", 1)[0]).read_bytes() == b"localized world"
        assert source.read_bytes() == b"original world"
        raise subprocess.CalledProcessError(1, args)
    with patch.object(firefox, "ROOT", root), patch.object(firefox, "HTML", html), \
         patch.object(firefox, "ARTIFACT", artifact), \
         patch.object(firefox, "prepare_firefox", side_effect=prepare_browser), \
         patch.object(firefox, "prepare_assets", side_effect=prepare_assets), \
         patch.object(firefox.subprocess, "run", side_effect=invoke):
        try:
            firefox.run_scenario(image)
        except subprocess.CalledProcessError:
            pass
        else:
            raise AssertionError("failed native run accepted")
    assert html.read_bytes() == b"original html"
    assert source.read_bytes() == b"original world"
    archive_root = root / "bad"
    archive_root.mkdir()
    def bad_download(args, **kwargs):
        assert args[0] == "curl", args
        Path(args[args.index("--output") + 1]).write_bytes(b"corrupt")
    with patch.object(firefox.subprocess, "run", side_effect=bad_download) as invoke:
        try:
            firefox.prepare_firefox(archive_root)
        except ValueError:
            pass
        else:
            raise AssertionError("corrupt publisher archive accepted")
        assert invoke.call_count == 1
'''
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT / "tools/ci")},
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_firefox_project_files_retirement_rejects_observed_native_fatal_evidence(self):
        # Exercise the actual Firefox validator with an otherwise valid
        # synthetic transcript, not the Chrome path or a duplicate predicate.
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            from run_runtime_v2_wwi_native import reactive_project_ast
        name = "roundtrip.wbb"
        def saved(distance):
            return {"name": name, "ast": reactive_project_ast(distance)}
        records = [
            ("FIREFOX_BROKER_READY", {"mode": "wwi-native", "userAgent": "Firefox/155.0",
                                      "ast": reactive_project_ast(0.3)}),
            ("FIREFOX_SAVE_AS_OK", saved(0.3)),
            ("FIREFOX_SAVE_AS_CANCEL_OK", {"target": name}),
            ("FIREFOX_OPEN_CANCEL_OK", {"target": name}),
            ("FIREFOX_OPEN_OK", saved(0.3)),
            ("FIREFOX_SAME_FILE_SAVE_OK", saved(0.7)),
            *(("INVALID_OPEN_REJECTED", {"label": label, "message": "rejected"})
              for label in ("malformed", "unsupported-version", "unknown-activity")),
            ("FIREFOX_TARGET_PRESERVED_OK", saved(0.6)),
            ("FIREFOX_PROJECT_FILES_TEST_COMPLETE", dict(saved(0.6), mode="wwi-native")),
        ]
        def encode(items):
            return "".join(json.dumps({"seq": i, "wall_ms": i, "event": n, "detail": d}) + "\n"
                           for i, (n, d) in enumerate(items))
        save_title = "Enregistrer le projet WebeeBlocks"
        open_title = "Ouvrir un projet WebeeBlocks"
        dialogs = "\n".join([
            f"DIALOG_STEP_OK 1 accept {save_title}", f"DIALOG_STEP_OK 2 cancel {save_title}",
            f"DIALOG_STEP_OK 3 cancel {open_title}", f"DIALOG_STEP_OK 4 accept {open_title}",
            "INVALID_PROJECT_FIXTURES_READY",
            *[f"DIALOG_STEP_OK {i} accept {open_title}" for i in (5, 6, 7)],
            "FIREFOX_DIALOG_PLAN_COMPLETE",
        ]) + "\n"
        def project(distance):
            number = {"type": "math_number", "fields": {"NUM": distance}}
            move = {"type": "webeeblocks_v2_move", "fields": {"DIRECTION": "left"},
                    "inputs": {"DISTANCE": {"shadow": number}}}
            conditional = {"type": "controls_if", "inputs": {"DO0": {"block": move}}}
            repeat = {"type": "controls_repeat_ext", "inputs": {"DO": {"block": conditional}}}
            takeoff = {"type": "webeeblocks_v2_takeoff", "next": {"block": repeat}}
            return {"format": "webeeblocks-project", "version": 1,
                    "activity": {"id": "reactive-obstacle-v2", "semantics": "webeeblocks-ast-v1"},
                    "workspace": {"blocks": {"blocks": [takeoff]}}}
        runner = (
            "import sys\nfrom pathlib import Path\nfrom unittest.mock import patch\n"
            "import run_runtime_v2_firefox_project_files as runner\n"
            "runner.ARTIFACT = Path(sys.argv[1])\n"
            "with patch.object(runner, 'verify_saved_project') as verify:\n"
            "    runner.validate()\n"
            "    verify.assert_called_once_with(runner.ARTIFACT / 'roundtrip.wbb', runner.reactive_project_ast(0.6))\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = {
                "firefox-version.txt": "Mozilla Firefox 155.0",
                "browser-events.jsonl": encode(records),
                "x11-stale-regression.log":
                    "PASS: real X11 stale-window probe consumes only the exact vanished XID",
                "dialog-driver.log": dialogs,
                "roundtrip.wbb": json.dumps(project(0.6)),
            }
            for name, value in files.items():
                (root / name).write_text(value, encoding="utf-8")
            cases = (
                ("Terminating", 0, True),
                ("WARNING: controller crashed", 143, False),
                ("FATAL unsafe attitude or action timeout", 137, False),
                ("Terminating", 1, False),
                ("Aborted student program", 0, True),
                ("WARNING: ordinary diagnostic", 0, True),
                *(("WARNING: 'crazyflie_runtime_v2' controller exited with status: " + str(status) + ".", 0, False)
                  for status in (1, 2, 134, 139)),
                ("WARNING: controller crashed", 0, False),
                ("Starts the <generic> controller instead.", 0, False),
                ("XIO:  fatal IO error 2", 0, False),
                ("X11 connection broke", 0, False),
                ("X connection to :99 broken (explicit kill or server shutdown).", 0, False),
                ("WEBEEBLOCKS_RUNTIME_V2 FATAL unsafe attitude or action timeout\n", 0, False),
                ("WEBEEBLOCKS_RUNTIME_V2 TRACE LAND", 0, False),
                ("Segmentation fault", 0, False),
                ('Bus error "$webots_home/bin/webots-bin" "$@"', 0, False),
                ('Could not find the Qt platform plugin "xcb"', 0, False),
                ("ERROR: Missing declaration for Crazyflie", 0, False),
                * (("Terminating", status, False) for status in (132, 134, 135, 136, 139)),
                ("Terminating", None, False),
            )
            for output, status, accepted in cases:
                with self.subTest(output=output, status=status):
                    (root / "webots.log").write_text(output, encoding="utf-8")
                    code = root / "webots-exit-code.txt"
                    if status is None:
                        code.unlink(missing_ok=True)
                    else:
                        code.write_text(str(status), encoding="utf-8")
                    run = subprocess.run(
                        [sys.executable, "-c", runner, tmp],
                        cwd=tmp, env={**os.environ, "PYTHONPATH": str(ROOT / "tools/ci")},
                        capture_output=True, text=True)
                    self.assertEqual(run.returncode == 0, accepted, run.stderr)
                    self.assertEqual("PASS: Firefox 155" in run.stdout, accepted)

            (root / "webots.log").write_text("Terminating\n")
            (root / "webots-exit-code.txt").write_text("0\n")
            for filename, value in (
                ("browser-events.jsonl", encode(records[:-1])),
                ("browser-events.jsonl", encode(records)[:-1]),
                ("browser-events.jsonl", encode(records + records[-1:])),
                ("browser-events.jsonl", encode(records[:1] + records[4:5] + records[1:4] + records[5:])),
                ("browser-events.jsonl", encode(records[:1] + [("FIREFOX_SAVE_AS_OK", saved(0.7))] + records[2:])),
                ("browser-events.jsonl", encode(records[:2] + [("FIREFOX_SAVE_AS_CANCEL_OK", {"target": "other.wbb"})] + records[3:])),
                ("browser-events.jsonl", encode(records[:3] + [("FIREFOX_OPEN_CANCEL_OK", {"target": "other.wbb"})] + records[4:])),
                ("browser-events.jsonl", encode(records[:5] + [("FIREFOX_SAME_FILE_SAVE_OK", saved(0.3))] + records[6:])),
                ("browser-events.jsonl", encode(records[:6] + [("INVALID_OPEN_REJECTED", {"label": "malformed", "message": ""})] + records[7:])),
                ("browser-events.jsonl", encode(records[:9] + [("FIREFOX_TARGET_PRESERVED_OK", saved(0.7))] + records[10:])),
                ("browser-events.jsonl", encode(records[:-1] + [("FIREFOX_PROJECT_FILES_TEST_COMPLETE", dict(saved(0.6), mode="browser-native"))])),
                ("dialog-driver.log", "DIALOG_STEP_OK\n" * 7 + "FIREFOX_DIALOG_PLAN_COMPLETE"),
                ("roundtrip.wbb", json.dumps({"format": "webeeblocks-project", "version": 1})),
                # Saved AST mismatches are exercised with real Blockly in the existing JS project-files suite.
                ("roundtrip.wbb", json.dumps(dict(project(0.6), version=True))),
            ):
                with self.subTest(filename=filename, value=value[:100]):
                    (root / filename).write_text(value, encoding="utf-8")
                    run = subprocess.run([sys.executable, "-c", runner, tmp], cwd=tmp,
                                         env={**os.environ, "PYTHONPATH": str(ROOT / "tools/ci")},
                                         capture_output=True, text=True)
                    self.assertNotEqual(run.returncode, 0, run.stdout)
                    (root / filename).write_text(files[filename], encoding="utf-8")

    def test_bounded_native_jobs_retain_complete_oracles_after_outer_budget_adjustment(self):
        # CI 39782202176: two jobs reached their original 12/15-min outer
        # budgets. All native constraints, assertions and event chains remain.
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        obs = runtime.split("\n  runtime-v2-observability:\n", 1)[1].split(
            "\n  runtime-v2-project-files:\n", 1
        )[0]
        for required in (
            "timeout-minutes: 30",
            "node tools/ci/test_runtime_v2_observability.js",
            "Run real wall-blocked action to controller fail-safe",
            "timeout -k 5s 190s xvfb-run",
            "if: always()",
            "if-no-files-found: error",
        ):
            self.assertIn(required, obs)
        self.assertNotIn("continue-on-error:", obs)
        self.assertNotIn("if: false", obs)

        webots = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        challenge = webots.split("\n  timed-challenge-ux:\n", 1)[1].split(
            "\n  first-collision-obstacle:\n", 1
        )[0]
        for required in (
            "timeout-minutes: 30",
            "Run three student attempts in one Robot Window session",
            "for i in $(seq 1 1500)",
            "Prove causal states timer results and same-session resubmission",
            "test -s ci-artifacts/crazyflie-challenge-ux/complete.sentinel",
            "WEBEEBLOCKS_MISSION_V1 VALIDATED",
            "CHALLENGE_TEST_COMPLETE",
            "if: always()",
            "if-no-files-found: warn",
        ):
            self.assertIn(required, challenge)
        self.assertNotIn("continue-on-error:", challenge)
        self.assertNotIn("if: false", challenge)

    def test_runtime_semantic_core_is_qualified_once_on_exact_subject(self):
        suite = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        marker = "# RUNTIME_CORE_SINGLE_QUALIFICATION_V1"
        self.assertEqual(suite.splitlines().count(marker), 1)
        core = suite.split("\n  runtime-v2-core:\n", 1)[1].split(
            "\n  runtime-v2-progression:\n", 1)[0]
        self.assertIn("uses: ./.github/workflows/ci-progression-a4-core.yml", core)
        self.assertIn("target_sha: ${{ inputs.target_sha || github.sha }}", core)
        self.assertIn("diagnostic: false", core)
        self.assertNotRegex(core, r"(?m)^    (?:if|needs|continue-on-error):")
        shards = suite.split("\n  runtime-v2-progression:\n", 1)[1].split(
            "\n  runtime-v2-windows-assets:\n", 1)[0]
        self.assertIn("fail-fast: false", shards)
        self.assertIn("shard: [0, 1, 6]", shards)
        self.assertNotRegex(shards, r"(?m)^    (?:if|needs|continue-on-error):")
        scripts = []
        for name in ("Re-prove Runtime v2 semantic core",
                     "Re-prove unchanged Runtime v2 semantic core"):
            block = suite.split("      - name: " + name + "\n", 1)[1].split(
                "\n      - name: ", 1)[0]
            self.assertIn("TARGET_SHA: ${{ inputs.target_sha || github.sha }}", block)
            self.assertNotIn("continue-on-error:", block)
            scripts.append(textwrap.dedent(block.split("        run: |\n", 1)[1]).strip())
        self.assertEqual(scripts[0], scripts[1])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            workflow = root / ".github/workflows/ci-runtime.yml"
            workflow.parent.mkdir(parents=True)
            harness = root / "tools/ci/run_runtime_v2_core_harness.py"
            harness.parent.mkdir(parents=True)
            harness.write_text(
                "import os\nprint('HISTORICAL_CORE_RAN')\n"
                "raise SystemExit(int(os.environ.get('CORE_EXIT', '0')))\n",
                encoding="utf-8")
            def commit(text):
                workflow.write_text(text, encoding="utf-8")
                subprocess.run(["git", "-C", tmp, "add", "."], check=True)
                subprocess.run(["git", "-C", tmp, "-c", "user.name=CI", "-c",
                                "user.email=ci@example.invalid", "-c", "commit.gpgsign=false",
                                "commit", "-qm", "runtime scope fixture"], check=True)
                return subprocess.check_output(["git", "-C", tmp, "rev-parse", "HEAD"],
                                               text=True).strip()
            old = commit("name: old\n")
            modern = commit("name: current\n" + marker + "\n")
            def check(sha, event, expected, target=None, core_exit=0):
                subprocess.run(["git", "-C", tmp, "checkout", "-q", "--detach", sha], check=True)
                env = dict(os.environ, TARGET_SHA=sha if target is None else target,
                           GITHUB_EVENT_NAME=event, CORE_EXIT=str(core_exit))
                result = subprocess.run(["bash", "-c", scripts[0]], cwd=root, env=env,
                                        capture_output=True, text=True)
                ran = "HISTORICAL_CORE_RAN" in result.stdout
                delegated = "RUNTIME_CORE: DELEGATED" in result.stdout
                if expected == "delegated":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(delegated)
                    self.assertIn("target=" + sha, result.stdout)
                    self.assertFalse(ran)
                elif expected == "historical":
                    self.assertEqual(result.returncode, core_exit, result.stderr)
                    self.assertTrue(ran)
                    self.assertFalse(delegated)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(ran)
                    self.assertFalse(delegated)
            for event in ("pull_request", "schedule", "workflow_dispatch", "issues"):
                check(modern, event, "delegated", core_exit=17)
            for event in ("schedule", "workflow_dispatch", "issues"):
                check(old, event, "historical")
                check(old, event, "historical", core_exit=17)
            check(old, "pull_request", None)
            check(modern, "workflow_dispatch", None, target=old)
            check(modern, "workflow_dispatch", None, target="bad")

    def test_runtime_v2_webots_dynamic_evidence_retained_after_outer_budget_adjustment(self):
        # Run 39798558609: the original 12-minute runner envelope cancelled
        # the dynamic Blockly/Webots proof, despite intact native timeouts.
        # A raised outer budget must never omit downstream assertions.
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        webots = runtime.split("\n  runtime-v2-webots:\n", 1)[1].split(
            "\n  student-ui:\n", 1
        )[0]
        for required in (
            "timeout-minutes: 30",
            "Re-prove Runtime v2 semantic core",
            "Render fixed Color LED evidence in official Webots R2025a",
            "Prove Color LED is perceptible from fixed normal views",
            "Run real Blockly to dynamic Webots Runtime v2",
            "timeout -k 5s 300s xvfb-run -a python3 /workspace/tools/ci/run_runtime_v2_wwi_native.py",
            "timeout -k 5s 300s xvfb-run -a webots",
            "python3 tools/ci/run_runtime_v2_wwi_native.py --verify",
            "Prove pre-READY gate, pinned Blockly runtime and dynamic STOP actions",
            "test -s ci-artifacts/runtime-v2-webots/browser-launch.log",
            "grep -Fq 'WEBEEBLOCKS_RUNTIME_V2 READY' \"$LOG\"",
            "if: always()",
            "if-no-files-found: error",
        ):
            self.assertIn(required, webots)
        self.assertNotIn("continue-on-error:", webots)
        self.assertNotIn("if: false", webots)

    def test_historical_webots_jobs_keep_all_oracles_with_runner_headroom(self):
        # CI 39809565629: apt index/network stalls consumed the entire
        # external envelopes (smoke 7 min; strategy 12 min). No native oracle,
        # offline-world condition or test-level timeout may be altered.
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        smoke = suite.split("\n  webots-smoke:\n", 1)[1]
        strategy = suite.split("\n  strategy-timing:\n", 1)[1].split(
            "\n  historical-blockly-ui:\n", 1
        )[0]
        for required in (
            "timeout-minutes: 30",
            "Checkout pinned Webots R2025a projects",
            "Execute historical Blockly browser oracle",
            "Rebuild and exercise Blockly sidecar protocol",
            "Rebuild supervisor for Webots R2025a",
            "Run historical empty world in Webots R2025a",
            "Validate Webots runtime diagnostics",
            "Execute generated historical controller in box challenge",
            "Exercise simulation reset and controller restart",
            "Validate controller restart diagnostics",
            "if: always()",
            "if-no-files-found: error",
        ):
            self.assertIn(required, smoke)
        self.assertEqual(smoke.count("--network none"), 3)
        for required in (
            "timeout-minutes: 30",
            "Run both Blockly strategies in fresh Webots processes",
            "run_strategy S0 controllers/Blockly_Programs/CrazyflieL.xml",
            "run_strategy S1 controllers/Blockly_Programs/CrazyflieShortcut85.xml",
            "source /workspace/tools/ci/stop_webots_group.sh",
            "Compare physical success and Webots times",
            "assert delta > 0.0",
            "if: always()",
            "if-no-files-found: error",
        ):
            self.assertIn(required, strategy)
        for text in (smoke, strategy):
            self.assertNotIn("continue-on-error:", text)
            self.assertNotIn("if: false", text)

    def test_native_progression_partition_is_complete_and_fail_closed(self):
        # Unit-check the actual dispatch code; never run or stub a physical
        # acceptance oracle. The required native scripts run in CI unchanged.
        import importlib.util
        from types import SimpleNamespace

        path = ROOT / "tools/ci/run_runtime_v2_outcome_probe.py"
        spec = importlib.util.spec_from_file_location("progression_shard_test_target", path)
        probe = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(probe)
        exact_scripts = (
            "tools/ci/run_progression_sequence_mission.py",
            "tools/ci/run_classroom_neutral_start.py",
        )
        archived = "tools/ci/run_progression_autonomous_mission.py"
        self.assertEqual(probe.ARCHIVED_AUTONOMOUS, archived)
        self.assertFalse((ROOT / archived).exists())
        self.assertEqual(probe.ARCHIVED_AUTONOMOUS_SHA, "d60438e004835be5d44f988ac02e19f15485cd46")
        self.assertEqual(subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", f"{probe.ARCHIVED_AUTONOMOUS_SHA}:{archived}"],
            text=True,
        ).strip(), "81da479b7a48d28153cab4e62bc0e9df26df6c03")
        self.assertEqual(probe.ARCHIVED_REPEAT, "tools/ci/run_progression_repeat_mission.py")
        self.assertEqual(probe.ARCHIVED_REPEAT_SHA, "aff3eec25373b00047eb13163a88857040ae1dd5")
        self.assertEqual(subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", f"{probe.ARCHIVED_REPEAT_SHA}:{probe.ARCHIVED_REPEAT}"],
            text=True,
        ).strip(), "3433f11c7b171004c9df8fff2111647484a7aa5c")
        self.assertFalse((ROOT / probe.ARCHIVED_REPEAT).exists())
        self.assertFalse((ROOT / "plugins/robot_windows/repeat_probe").exists())
        for archived_path, archived_blob in (
            ("plugins/robot_windows/repeat_probe/repeat_probe.js",
             "2e8af5f0390deb1e14613bc2e4f34259222e3603"),
            ("plugins/robot_windows/repeat_probe/repeat_probe.html",
             "2b915ad66468cedcd577c4dfe44152dd936f9fc3"),
        ):
            self.assertEqual(subprocess.check_output(
                ["git", "-C", str(ROOT), "rev-parse",
                 f"{probe.ARCHIVED_REPEAT_SHA}:{archived_path}"],
                text=True,
            ).strip(), archived_blob)
        self.assertNotIn(probe.ARCHIVED_REPEAT, exact_scripts)
        self.assertEqual(probe.ARCHIVED_SIMPLE_DECISION,
                         "tools/ci/run_progression_simple_decision_mission.py")
        self.assertEqual(probe.ARCHIVED_SIMPLE_DECISION_SHA, "4d3b6768cc32a857ebfe62cf0f9b9daaef79435a")
        for archived_path, archived_blob in (
            (probe.ARCHIVED_SIMPLE_DECISION, "962a257627e705b4e9689ed20c6f01fe5d7e312e"),
            ("tools/ci/test_progression_simple_decision_contract.js",
             "36b643b6748a8277f5207288af3c3a94c0c5430f"),
            ("plugins/robot_windows/simple_decision_probe/simple_decision_probe.js",
             "3371be7c1e5e6b31b02ebbec2c342a8f26a09505"),
            ("plugins/robot_windows/simple_decision_probe/simple_decision_probe.html",
             "363fe689d34616c0e19f829d6772a6a180eb7356"),
        ):
            self.assertEqual(subprocess.check_output(
                ["git", "-C", str(ROOT), "rev-parse",
                 f"{probe.ARCHIVED_SIMPLE_DECISION_SHA}:{archived_path}"],
                text=True,
            ).strip(), archived_blob)
            self.assertFalse((ROOT / archived_path).exists())
        self.assertFalse((ROOT / "plugins/robot_windows/simple_decision_probe").exists())
        self.assertNotIn(probe.ARCHIVED_SIMPLE_DECISION, exact_scripts)
        self.assertEqual(probe.ARCHIVED_MEMORY_SHA, "352c19706244312adefb9fb90e05d86aa1879721")
        self.assertEqual(probe.ARCHIVED_MEMORY, "tools/ci/run_progression_memory_mission.py")
        self.assertEqual(probe.ARCHIVED_MEMORY_OVERWRITE, "tools/ci/run_progression_memory_overwrite.py")
        for archived_path, archived_blob in (
            ("controllers/ci_progression_retirement/ci_progression_retirement.py",
             "b796b56e5b282ff69b7af04c774f56133295fad2"),
            ("plugins/robot_windows/memory_overwrite_probe/memory_overwrite_probe.html",
             "338b19caa398357a777326395f917e643b01a8b9"),
            ("plugins/robot_windows/memory_overwrite_probe/memory_overwrite_probe.js",
             "83a120fb78abf0592ef6a69e2593b738a259386e"),
            ("plugins/robot_windows/memory_probe/memory_probe.html",
             "e39dfbe6e68e2b07e7f1adc652381bc6c25906e7"),
            ("plugins/robot_windows/memory_probe/memory_probe.js",
             "82723a97426f012a71bed1cba6ace36ab9b22699"),
            ("tools/ci/progression_native_retirement.py",
             "c35c319180d32b2ce3a88aa30f776b492f8d11de"),
            ("tools/ci/run_progression_memory_mission.py",
             "e81f2f905ce93e8cda08461da6d74e39a05e7f8f"),
            ("tools/ci/run_progression_memory_overwrite.py",
             "15b06ee5bcf72a57d3501ad27efca26819915768"),
            ("tools/ci/test_progression_memory_contract.js",
             "1c015673b3b59b7d2a4d5d3df59dd6d96cd0ab35"),
            ("tools/ci/test_progression_native_retirement.py",
             "694ea1897447ceb44f6ad5fdb54660bb10b97e67"),
        ):
            self.assertEqual(subprocess.check_output(
                ["git", "-C", str(ROOT), "rev-parse",
                 f"{probe.ARCHIVED_MEMORY_SHA}:{archived_path}"],
                text=True,
            ).strip(), archived_blob)
            self.assertFalse((ROOT / archived_path).exists())
        self.assertFalse((ROOT / "plugins/robot_windows/memory_probe").exists())
        self.assertFalse((ROOT / "plugins/robot_windows/memory_overwrite_probe").exists())
        self.assertFalse((ROOT / "controllers/ci_progression_retirement").exists())
        self.assertNotIn(probe.ARCHIVED_MEMORY, exact_scripts)
        self.assertNotIn(probe.ARCHIVED_MEMORY_OVERWRITE, exact_scripts)
        self.assertEqual(probe.ARCHIVED_COMBINED_SHA, "0c139544ff6663508a9680607d9f94d03efe9365")
        self.assertEqual(probe.ARCHIVED_COMBINED, "tools/ci/run_progression_combined_decisions_mission.py")
        for archived_path, archived_blob in (
            ("plugins/robot_windows/combined_decisions_probe/combined_decisions_probe.html", "f7eecd3c57dd40eb8a0bb69f984d023817fe1e18"),
            ("plugins/robot_windows/combined_decisions_probe/combined_decisions_probe.js", "90416683948c59b69a52acf0093a5176bc4984d2"),
            ("tools/ci/run_progression_combined_decisions_mission.py", "4b643e7f2d4c2e54fba66b9a30f9b7a131804f4a"),
            ("tools/ci/test_progression_combined_decisions_contract.js", "0cb108b47eca1de893c1d57405590aa95f41bdd7"),
        ):
            self.assertEqual(subprocess.check_output(
                ["git", "-C", str(ROOT), "rev-parse",
                 f"{probe.ARCHIVED_COMBINED_SHA}:{archived_path}"],
                text=True,
            ).strip(), archived_blob)
            self.assertFalse((ROOT / archived_path).exists())
        self.assertFalse((ROOT / "plugins/robot_windows/combined_decisions_probe").exists())
        self.assertNotIn(probe.ARCHIVED_COMBINED, exact_scripts)
        self.assertEqual(probe.ARCHIVED_REACTIVE_SHA, "06191f5a5ec593ed37da894814fcc49d4a43eb07")
        self.assertEqual(probe.ARCHIVED_REACTIVE, "tools/ci/run_progression_reactive_mission.py")
        for archived_path, archived_blob in (
            ("plugins/robot_windows/reactive_probe/reactive_probe.html", "f6efb2175610917f2b595d589c175efdc8abca82"),
            ("plugins/robot_windows/reactive_probe/reactive_probe.js", "21681ecb8b40e8e959f88ae79a4facff79f31bae"),
            ("tools/ci/run_progression_reactive_mission.py", "9f1ff0029997d947d5b326a65f91abe2a58edf83"),
            ("tools/ci/test_progression_reactive_contract.js", "2edc19bba02ff3b1144700cfa142e9540d93ad9d"),
        ):
            self.assertEqual(subprocess.check_output(
                ["git", "-C", str(ROOT), "rev-parse",
                 f"{probe.ARCHIVED_REACTIVE_SHA}:{archived_path}"],
                text=True,
            ).strip(), archived_blob)
            self.assertFalse((ROOT / archived_path).exists())
        self.assertFalse((ROOT / "plugins/robot_windows/reactive_probe").exists())
        self.assertNotIn(probe.ARCHIVED_REACTIVE, exact_scripts)
        self.assertEqual(probe.ARCHIVED_ORIENTATION_PUPIL_SHA, "b86edc2d67130d7d66bd300437e4c1d7e2bdb52a")
        self.assertEqual(probe.ARCHIVED_ORIENTATION_PUPIL, "tools/ci/run_classroom_orientation_pupil.py")
        for archived_path, archived_blob in (
            ("plugins/robot_windows/orientation_pupil_probe/orientation_pupil_probe.html", "39ce86cc2ab711b3cba0a7ce4034528eadad445e"),
            ("plugins/robot_windows/orientation_pupil_probe/orientation_pupil_probe.js", "6450def90aa521dd515e63e30339dbbdb0419ffa"),
            ("tools/ci/prepare_classroom_orientation_pupil.py", "0abd56a262a866248a7811f8a7f713194b95321d"),
            ("tools/ci/run_classroom_orientation_pupil.py", "4b2bfd39c94bf7308e5bd9cd6340a13322cf9d40"),
            ("tools/ci/test_progression_orientation_pupil_world.py", "18ca245bb4d3308734355756e5cc22b3d8415825"),
        ):
            self.assertEqual(subprocess.check_output(
                ["git", "-C", str(ROOT), "rev-parse",
                 f"{probe.ARCHIVED_ORIENTATION_PUPIL_SHA}:{archived_path}"],
                text=True,
            ).strip(), archived_blob)
            self.assertFalse((ROOT / archived_path).exists())
        self.assertNotIn(probe.ARCHIVED_ORIENTATION_PUPIL, exact_scripts)
        self.assertEqual(probe.PROGRESSION, exact_scripts)
        self.assertEqual(probe.proofs_for_job("runtime-v2-core"),
                         (probe.FRESHNESS, *exact_scripts))
        self.assertEqual(probe.proofs_for_job("runtime-v2-webots"), (probe.FRESHNESS,))
        self.assertEqual(probe.proofs_for_job("student-ui"), (probe.FRESHNESS,))
        expected_shards = {0: (exact_scripts[0],), 1: (exact_scripts[1],),
                           6: (probe.FRESHNESS,)}
        self.assertEqual(probe.SHARD_PROOFS, expected_shards)
        visited = []
        for shard, expected in expected_shards.items():
            actual = probe.proofs_for_shard(shard)
            self.assertEqual(actual, expected)
            self.assertTrue(actual)
            visited.extend(actual)
        self.assertEqual(visited.count(probe.FRESHNESS), 1)
        self.assertEqual(len(visited), len(exact_scripts) + 1)
        self.assertEqual(set(visited), {probe.FRESHNESS, *exact_scripts})
        for invalid in (-1, 2, 3, 4, 5, 7, 99):
            with self.assertRaises(ValueError):
                probe.proofs_for_shard(invalid)
            with (patch.object(probe.sys, "argv", [str(path), "--shard", str(invalid)]),
                  patch.object(probe.subprocess, "run") as runner):
                with self.assertRaises(SystemExit) as failure:
                    probe.main()
                self.assertEqual(failure.exception.code, 2)
                runner.assert_not_called()

        # An exit code from any native mission is never converted to PASS and
        # subsequent missions are not executed after a failed dependency.
        for codes in ((17,), (0, 17)):
            with (patch.object(probe.sys, "argv", [str(path)]),
                  patch.dict(probe.os.environ, {"WEBEEBLOCKS_CI_TARGET_SHA": "",
                                                "GITHUB_JOB": "runtime-v2-core"}),
                  patch.object(probe.subprocess, "run",
                               side_effect=[SimpleNamespace(returncode=code) for code in codes]) as runner):
                self.assertEqual(probe.main(), 17)
            self.assertEqual(runner.call_count, len(codes))
            self.assertEqual([call.args[0][1] for call in runner.call_args_list],
                             [probe.FRESHNESS, *exact_scripts][:len(codes)])

        # Only exact-subject shard 1 delegates the identical independent shell
        # regression runs. A standalone neutral run still executes them.
        for shard, expected_sha, delegated in ((1, "a" * 40, True),
                                               (1, "", False), (0, "a" * 40, False)):
            with self.subTest(shard=shard, exact=bool(expected_sha)):
                with tempfile.TemporaryDirectory() as tmp:
                    tmp_root = Path(tmp)
                    sha = "a" * 40
                    with (patch.object(probe, "ROOT", tmp_root),
                          patch.object(probe.sys, "argv", [str(path), "--shard", str(shard)]),
                          patch.dict(probe.os.environ, {"WEBEEBLOCKS_CI_TARGET_SHA": expected_sha}),
                          patch.object(probe.subprocess, "check_output", return_value=sha + "\n"),
                          patch.object(probe.subprocess, "run",
                                       return_value=SimpleNamespace(returncode=0)) as runner):
                        self.assertEqual(probe.main(), 0)
                    commands = [call.args[0] for call in runner.call_args_list]
                    self.assertEqual(commands, [
                        [sys.executable, script] +
                        (["--delegate-shared-regressions"] if delegated else [])
                        for script in probe.proofs_for_shard(shard)
                    ])
                    manifest = tmp_root / f"ci-artifacts/runtime-v2-progression-shard-{shard}/manifest.json"
                    attestation = json.loads(manifest.read_text())
                    if shard == 1:
                        self.assertEqual(attestation["historical_orientation_pupil"], {
                            "script": probe.ARCHIVED_ORIENTATION_PUPIL,
                            "source_sha": probe.ARCHIVED_ORIENTATION_PUPIL_SHA,
                            "disposition": "ARCHIVE_ONLY",
                            "execution": "NOT_EXECUTED",
                        })
                        self.assertEqual(attestation["required_proofs"], [probe.NEUTRAL_START])
                        self.assertEqual([x["script"] for x in attestation["completed_proofs"]], [probe.NEUTRAL_START])
                    else:
                        self.assertNotIn("historical_orientation_pupil", attestation)
                    if delegated:
                        self.assertEqual(attestation["shared_native_regressions"], {
                            "cases": ["land", "airborne-idle", "idle-stop"],
                            "head_sha": sha, "required_shard": 0,
                            "execution": "NOT_EXECUTED", "disposition": "DELEGATED",
                        })
                    else:
                        self.assertNotIn("shared_native_regressions", attestation)

        # Shard 0 still proves sequence; the door campaign is never executed
        # or attested as completed. Failed sequence yields no manifest.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            sha = "a" * 40
            with (patch.object(probe, "ROOT", tmp_root),
                  patch.object(probe.sys, "argv", [str(path), "--shard", "0"]),
                  patch.dict(probe.os.environ, {"WEBEEBLOCKS_CI_TARGET_SHA": sha}),
                  patch.object(probe.subprocess, "check_output", return_value=sha + "\n"),
                  patch.object(probe.subprocess, "run",
                               return_value=SimpleNamespace(returncode=0)) as runner):
                self.assertEqual(probe.main(), 0)
            sequence = exact_scripts[0]
            runner.assert_called_once_with([sys.executable, sequence], cwd=tmp_root, check=False)
            manifest = tmp_root / "ci-artifacts/runtime-v2-progression-shard-0/manifest.json"
            attestation = json.loads(manifest.read_text())
            self.assertEqual(attestation["head_sha"], sha)
            self.assertEqual(attestation["required_proofs"], [sequence])
            self.assertEqual([p["script"] for p in attestation["completed_proofs"]], [sequence])
            self.assertEqual(attestation["historical_simple_decision"], {
                "script": probe.ARCHIVED_SIMPLE_DECISION,
                "source_sha": probe.ARCHIVED_SIMPLE_DECISION_SHA,
                "disposition": "ARCHIVE_ONLY",
                "execution": "NOT_EXECUTED",
            })
            manifest.unlink()
            with (patch.object(probe, "ROOT", tmp_root),
                  patch.object(probe.sys, "argv", [str(path), "--shard", "0"]),
                  patch.dict(probe.os.environ, {"WEBEEBLOCKS_CI_TARGET_SHA": sha}),
                  patch.object(probe.subprocess, "check_output", return_value=sha + "\n"),
                  patch.object(probe.subprocess, "run",
                               return_value=SimpleNamespace(returncode=17)) as runner):
                self.assertEqual(probe.main(), 17)
            runner.assert_called_once_with([sys.executable, sequence], cwd=tmp_root, check=False)
            self.assertFalse(manifest.exists())

        # Every surviving proof is indispensable to its own shard: no failed
        # active subprocess may write a complete manifest, including shard 1.
        for shard in (1,):
            with self.subTest(shard=shard), tempfile.TemporaryDirectory() as tmp:
                tmp_root = Path(tmp)
                sha = "a" * 40
                with (patch.object(probe, "ROOT", tmp_root),
                      patch.object(probe.sys, "argv", [str(path), "--shard", str(shard)]),
                      patch.dict(probe.os.environ, {"WEBEEBLOCKS_CI_TARGET_SHA": sha}),
                      patch.object(probe.subprocess, "check_output", return_value=sha + "\n"),
                      patch.object(probe.subprocess, "run",
                                   return_value=SimpleNamespace(returncode=17)) as runner):
                    self.assertEqual(probe.main(), 17)
                command = [sys.executable, expected_shards[shard][0]]
                if shard == 1:
                    command.append("--delegate-shared-regressions")
                runner.assert_called_once_with(command, cwd=tmp_root, check=False)
                self.assertFalse((tmp_root / f"ci-artifacts/runtime-v2-progression-shard-{shard}/manifest.json").exists())

        # Shard 6 must still execute the native provider proof. A successful
        # attestation lists all retired campaigns only as not executed.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            sha = "a" * 40
            with (patch.object(probe, "ROOT", tmp_root),
                  patch.object(probe.sys, "argv", [str(path), "--shard", "6"]),
                  patch.dict(probe.os.environ, {"WEBEEBLOCKS_CI_TARGET_SHA": sha}),
                  patch.object(probe.subprocess, "check_output", return_value=sha + "\n"),
                  patch.object(probe.subprocess, "run",
                               return_value=SimpleNamespace(returncode=0)) as runner):
                self.assertEqual(probe.main(), 0)
            runner.assert_called_once_with([sys.executable, probe.FRESHNESS],
                                           cwd=tmp_root, check=False)
            manifest = tmp_root / "ci-artifacts/runtime-v2-progression-shard-6/manifest.json"
            attestation = json.loads(manifest.read_text())
            self.assertEqual(attestation["head_sha"], sha)
            self.assertEqual(attestation["required_proofs"], [probe.FRESHNESS])
            self.assertEqual([p["script"] for p in attestation["completed_proofs"]],
                             [probe.FRESHNESS])
            for key, script, source in (
                ("historical_autonomous", archived, probe.ARCHIVED_AUTONOMOUS_SHA),
                ("historical_repeat", probe.ARCHIVED_REPEAT, probe.ARCHIVED_REPEAT_SHA),
                ("historical_memory", probe.ARCHIVED_MEMORY, probe.ARCHIVED_MEMORY_SHA),
                ("historical_memory_overwrite", probe.ARCHIVED_MEMORY_OVERWRITE, probe.ARCHIVED_MEMORY_SHA),
                ("historical_combined_decisions", probe.ARCHIVED_COMBINED, probe.ARCHIVED_COMBINED_SHA),
                ("historical_reactive", probe.ARCHIVED_REACTIVE, probe.ARCHIVED_REACTIVE_SHA),
            ):
                self.assertEqual(attestation[key], {
                    "script": script,
                    "source_sha": source,
                    "disposition": "ARCHIVE_ONLY",
                    "execution": "NOT_EXECUTED",
                })
            manifest.unlink()
            with (patch.object(probe, "ROOT", tmp_root),
                  patch.object(probe.sys, "argv", [str(path), "--shard", "6"]),
                  patch.dict(probe.os.environ, {"WEBEEBLOCKS_CI_TARGET_SHA": sha}),
                  patch.object(probe.subprocess, "check_output", return_value=sha + "\n"),
                  patch.object(probe.subprocess, "run",
                               return_value=SimpleNamespace(returncode=17)) as runner):
                self.assertEqual(probe.main(), 17)
            runner.assert_called_once_with([sys.executable, probe.FRESHNESS],
                                           cwd=tmp_root, check=False)
            self.assertFalse(manifest.exists())

    def test_ci_targets_main_only(self):
        text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("branches: [main]", text)
        self.assertNotIn("develop", text)
        self.assertIn("types: [opened, synchronize, reopened, ready_for_review]", text)

    def test_ready_gate_is_exact_head_and_nondecision_checks_have_distinct_names(self):
        text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        candidate = "${{ github.event.pull_request.head.sha || github.sha }}"
        self.assertEqual(text.count(candidate), 5)
        self.assertNotIn("target_sha: ${{ github.sha }}", text)
        gate = text.split("\n  gate:\n", 1)[1]
        self.assertEqual(
            gate.splitlines()[0],
            "    name: ${{ github.event_name == 'pull_request' && "
            "toJSON(github.event.pull_request.draft) == 'false' && 'CI Gate' || "
            "github.event_name == 'pull_request' && 'CI Gate (Draft)' || "
            "'CI Gate (Maintenance)' }}",
        )
        self.assertIn('--draft "${{ github.event.pull_request.draft || false }}"', text)

    def test_full_selection_reaches_both_suites_and_windows_owner(self):
        # The selector's CLI is exercised by test_select_ci.py. This checks
        # the wiring to the real qualification owners, not selector syntax.
        text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("if: ${{ github.event_name != 'pull_request' || github.event.pull_request.draft == false || needs.select.outputs.runtime == 'true' }}", text)
        self.assertIn("if: ${{ github.event_name != 'pull_request' || github.event.pull_request.draft == false || needs.select.outputs.webots == 'true' }}", text)
        self.assertIn("full: ${{ github.event_name != 'pull_request' || github.event.pull_request.draft == false || needs.select.outputs.full == 'true' }}", text)
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        release = runtime.split("\n  runtime-v2-windows-release:\n", 1)[1]
        self.assertIn("needs: runtime-v2-windows-assets", release)
        self.assertIn("github.event_name != 'pull_request' || inputs.full", release)

    def test_checkpoint_is_exact_full_single_slot_and_fail_closed(self):
        text = (WORKFLOWS / "human-checkpoint.yml").read_text(encoding="utf-8")
        for required in (
            "CHECKPOINT_REQUEST ([0-9a-f]{40})",
            "github.actor == 'djibian'",
            "uses: ./.github/workflows/ci-runtime.yml",
            "uses: ./.github/workflows/ci-webots.yml",
            "full: true",
            "group: webeeblocks-human-test-open",
            "WEBEEBLOCKS_HUMAN_TEST_OPEN=1",
            "WEBEEBLOCKS_TEST_FINGERPRINT=",
            "'windows-low-end': 'WebeeBlocks-Windows-R2025a',",
            "'s3-props-off': 'experimental-s3-surface-offset-2026-08',",
            "'s3-props-off': {'checkpoint'},",
            "'physical-capabilities-readonly': 'WebeeBlocks-Physical-Capability-Probe',",
            "'physical-capabilities-readonly': {'checkpoint'},",
            "needs.validate.outputs.test_profile == 'physical-capabilities-readonly'",
            "repository: bitcraze/crazyflie-lib-python",
            "ref: 45fdb784c9d13074c42835f3b5ac1d12133bf873",
            "git -C .ci-cflib rev-parse 'HEAD:cflib'",
            "--no-deps --only-binary=:all:",
            "sha256sum -c",
            'PYTHONPATH="$ambient" "$bundle/run_reference_probe.sh" --verify-environment',
            "name: WebeeBlocks-Physical-Capability-Probe",
            "Purpose {purpose} is not allowed for profile {profile}",
            "Unknown test profile; add deterministic preparation before enabling it",
            "Required artifact is missing a valid sha256 digest",
            "sha256:[0-9a-f]{64}",
            "/issues?state={state}&per_page=100&page={page}",
            "[TEST_REQUIRED]",
            "https://ntfy.sh/",
        ):
            self.assertIn(required, text)
        self.assertNotIn("search/issues", text)
        self.assertNotIn("artifact.get('digest', 'unavailable')", text)
        self.assertNotIn("profile.startswith('windows')", text)
        webots = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        self.assertIn(
            "cp .ci-crazyflie-firmware/build/cf2.bin ci-artifacts/s3-surface-offset/cf2.bin",
            webots,
        )
        self.assertIn(
            "name: experimental-s3-surface-offset-2026-08",
            webots,
        )
        for obsolete in ("READY_FOR_REVIEW", "SESSION_LIMIT", "RELANCE CONTRÔLEUR", "Candidate Evidence"):
            self.assertNotIn(obsolete, text)

    def test_grand_prix_windows_checkpoint_requires_exact_native_artifact(self):
        checkpoint = (WORKFLOWS / "human-checkpoint.yml").read_text(encoding="utf-8")
        suite = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        self.assertIn("'grand-prix-windows': 'grand-prix-u-windows-project',", checkpoint)
        self.assertIn("'grand-prix-windows': {'checkpoint'},", checkpoint)
        self.assertNotIn("'grand-prix-windows': {'checkpoint', 'release'}", checkpoint)
        self.assertIn("full: true", checkpoint)
        self.assertIn("uses: ./.github/workflows/ci-runtime.yml", checkpoint)
        self.assertIn("needs.runtime.result == 'success'", checkpoint)
        self.assertIn("matching = [a for a in artifacts if a.get('name') == required_artifact]", checkpoint)
        self.assertIn("if len(matching) != 1:", checkpoint)
        self.assertIn("if artifact.get('expired'):", checkpoint)
        self.assertIn("sha256:[0-9a-f]{64}", checkpoint)
        release = suite.split("\n  runtime-v2-windows-release:\n", 1)[1].split(
            "\n  grand-prix-prototype:\n", 1
        )[0]
        self.assertIn("inputs.full", release)
        self.assertIn("ref: ${{ inputs.target_sha || github.sha }}", release)
        self.assertIn("Falsify installed Grand Prix project closure", release)
        self.assertIn("test_grand_prix_windows_project.ps1", release)
        self.assertIn("name: grand-prix-u-windows-native", release)
        self.assertIn("name: grand-prix-u-windows-project", release)
        self.assertIn(
            "path: ci-artifacts/gp-windows-project/WebeeBlocks-Grand-Prix-Windows-R2025a.zip",
            release,
        )
        self.assertIn("if-no-files-found: error", release)
        self.assertLess(
            release.index("Falsify installed Grand Prix project closure"),
            release.index("Upload installed Grand Prix Windows project"),
        )
        self.assertLess(
            release.index("test_grand_prix_windows_project.ps1"),
            release.index("name: grand-prix-u-windows-project"),
        )
        native = release.split("      - name: Falsify installed Grand Prix project closure", 1)[1]
        upload = release.split("      - name: Upload installed Grand Prix Windows project", 1)[1]
        self.assertIn("test_grand_prix_windows_native.py", native)
        self.assertIn("test_grand_prix_windows_project.ps1", native)
        self.assertIn("if-no-files-found: error", upload)


    def test_unified_grand_prix_windows_checkpoint_is_exact_and_checkpoint_only(self):
        import ast
        checkpoint = (WORKFLOWS / "human-checkpoint.yml").read_text(encoding="utf-8")
        suite = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        profile = "grand-prix-progression-windows-r2025a"
        artifact = "WebeeBlocks-Progression-A1-A8-Windows-R2025a"
        # Inspect the actual literal maps; do not accept a comment or substring
        # claiming a restriction while the executable map permits release.
        profiles = ast.literal_eval(checkpoint.split("PROFILES = ", 1)[1].split("\n          }", 1)[0] + "\n}")
        purposes = ast.literal_eval(checkpoint.split("PURPOSES = ", 1)[1].split("\n          }", 1)[0] + "\n}")
        self.assertEqual(profiles[profile], artifact)
        self.assertEqual(purposes[profile], {"checkpoint"})
        self.assertEqual(profiles["grand-prix-windows"], "grand-prix-u-windows-project")
        self.assertEqual(list(profiles.values()).count(artifact), 1)
        runtime = checkpoint.split("\n  runtime:\n", 1)[1].split("\n  webots:\n", 1)[0]
        self.assertIn("uses: ./.github/workflows/ci-runtime.yml", runtime)
        self.assertIn("target_sha: ${{ needs.validate.outputs.target_sha }}", runtime)
        self.assertIn("full: true", runtime)
        publish = checkpoint.split("\n  publish:\n", 1)[1]
        self.assertIn("needs.runtime.result == 'success'", publish)
        self.assertIn("needs.webots.result == 'success'", publish)
        self.assertIn("matching = [a for a in artifacts if a.get('name') == required_artifact]", publish)
        self.assertIn("if len(matching) != 1:", publish)
        release = suite.split("\n  runtime-v2-windows-release:\n", 1)[1].split("\n  grand-prix-prototype:\n", 1)[0]
        self.assertIn("ref: ${{ inputs.target_sha || github.sha }}", release)
        for before, after in (
                ("Build and independently verify unified Grand Prix", "Falsify all 35 Windows native"),
                ("Falsify all 35 Windows native", "Smoke exact extracted A1 A6 A7 A8"),
                ("Smoke exact extracted A1 A6 A7 A8", "Upload verified unified Grand Prix")):
            self.assertLess(release.index(before), release.index(after))
        upload = release.split("      - name: Upload verified unified Grand Prix", 1)[1]
        self.assertIn("name: " + artifact, upload)
        self.assertIn(artifact + ".zip.sha256", upload)
        self.assertIn("if-no-files-found: error", upload)

    def test_grand_prix_linux_checkpoint_prepares_and_gates_exact_archive(self):
        checkpoint = (WORKFLOWS / "human-checkpoint.yml").read_text(encoding="utf-8")
        self.assertIn("'grand-prix-linux-r2025a': 'WebeeBlocks-Grand-Prix-Linux-R2025a',", checkpoint)
        self.assertIn("'grand-prix-linux-r2025a': {'checkpoint'},", checkpoint)
        self.assertNotIn("'grand-prix-linux-r2025a': {'checkpoint', 'release'}", checkpoint)
        preparation = checkpoint.split("\n  grand-prix-linux:\n", 1)[1].split("\n  publish:\n", 1)[0]
        for required in (
            "needs: validate",
            "if: needs.validate.outputs.test_profile == 'grand-prix-linux-r2025a'",
            "ref: ${{ needs.validate.outputs.target_sha }}",
            'test "$(git rev-parse HEAD)" = "$TARGET_SHA"',
            "python3 -m unittest tools.grand_prix.test_launch_linux",
            'git archive --format=tar --prefix=webeeblocks/ "$TARGET_SHA" | gzip -n',
            "tar -tzf",
            "tools/grand_prix/launch_linux.py",
            "controllers/grand_prix_route_evaluator/grand_prix_route_evaluator.py",
            "plugins/robot_windows/grand_prix_route_v2/setup.js",
            "sha256sum -c SHA256SUMS",
            "name: WebeeBlocks-Grand-Prix-Linux-R2025a",
            "if-no-files-found: error",
        ):
            self.assertIn(required, preparation)
        publish = checkpoint.split("\n  publish:\n", 1)[1]
        self.assertIn("needs: [validate, runtime, webots, physical, grand-prix-linux]", publish)
        self.assertIn("needs.runtime.result == 'success'", publish)
        self.assertIn("needs.webots.result == 'success'", publish)
        self.assertIn("needs.validate.outputs.test_profile != 'grand-prix-linux-r2025a' ||", publish)
        self.assertIn("needs.grand-prix-linux.result == 'success'", publish)
        self.assertIn("len(matching) != 1", publish)
        self.assertIn("sha256:[0-9a-f]{64}", publish)
        self.assertIn("group: webeeblocks-human-test-open", publish)

    def test_checkpoint_python_heredocs_remain_inside_yaml_scalars(self):
        text = (WORKFLOWS / "human-checkpoint.yml").read_text(encoding="utf-8")
        blocks = text.split("          python3 - <<'PY'\n")[1:]
        self.assertEqual(len(blocks), 3)
        for block in blocks:
            body, separator, _ = block.partition("          PY\n")
            self.assertTrue(separator, "checkpoint Python heredoc is not closed at YAML scalar indentation")
            for line in body.splitlines():
                if line:
                    self.assertTrue(
                        line.startswith("          "),
                        f"checkpoint Python escaped YAML scalar indentation: {line!r}",
                    )

    def test_checkpoint_ignores_spoofed_slot_and_fingerprint_markers(self):
        text = (WORKFLOWS / "human-checkpoint.yml").read_text(encoding="utf-8")
        for required in (
            "'pull_request' not in item",
            ".startswith('[TEST_REQUIRED] ')",
            "user.get('login') == 'github-actions[bot]'",
            "WEBEEBLOCKS_TEST_FINGERPRINT=[0-9a-f]{64}$",
            "history = [item for item in issues('all') if canonical_test_issue(item)]",
        ):
            self.assertIn(required, text)
        self.assertNotIn("history = issues('all')\n          if any(marker", text)

    def test_reusable_suites_receive_exact_target(self):
        ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        candidate = "${{ github.event.pull_request.head.sha || github.sha }}"
        self.assertEqual(ci.count(f"target_sha: {candidate}"), 2)
        target = "ref: ${{ inputs.target_sha || github.sha }}"
        for name in ("ci-runtime.yml", "ci-webots.yml"):
            suite = (WORKFLOWS / name).read_text(encoding="utf-8")
            all_checkouts = suite.count("uses: actions/checkout@v4")
            external = (
                suite.count("repository: cyberbotics/webots")
                + suite.count("repository: bitcraze/crazyflie-firmware")
            )
            self.assertEqual(suite.count(target), all_checkouts - external, name)

    def test_s3_build_is_bounded_before_external_checkout(self) -> None:
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        s3 = suite.split("\n  s3-surface-offset-build:\n", 1)[1].split(
            "\n  crazyflie-ab-matrix:\n", 1
        )[0]
        self.assertIn("python3 tools/ci/select_s3_build.py", s3)
        self.assertIn("id: s3-scope", s3)
        self.assertIn("fetch-depth: 0", s3)
        self.assertGreaterEqual(
            s3.count("if: steps.s3-scope.outputs.run == 'true'"), 2
        )
        self.assertEqual(
            s3.count("always() && steps.s3-scope.outputs.run == 'true'"), 2
        )
        orchestrator = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("python3 tools/ci/test_select_s3_build.py", orchestrator)
        selector = (ROOT / "tools" / "ci" / "select_s3_build.py").read_text(
            encoding="utf-8"
        )
        self.assertIn('"experiments/crazyflie-ukf-surface-range/**"', selector)
        self.assertIn('".github/workflows/ci-webots.yml"', selector)


    def test_robot_window_roundtrip_ack_proof_survives_webots_shutdown(self) -> None:
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        job = suite.split("\n  robot-window-roundtrip:\n", 1)[1].split(
            "\n  webots-smoke:\n", 1
        )[0]
        controller = (
            ROOT / "controllers" / "ci_robot_window_probe" / "ci_robot_window_probe.py"
        ).read_text(encoding="utf-8")

        proof = "robot-window-roundtrip-proof.txt"
        self.assertIn("timeout-minutes: 8", job)
        self.assertIn("timeout -k 5s 60s", job)
        self.assertIn('grep -Fq "BROWSER_LAUNCHED"', job)
        self.assertIn('grep -F "WEBEEBLOCKS_CI_WINDOW_TO_CONTROLLER_OK" "$LOG"', job)
        self.assertIn('grep -F "WEBEEBLOCKS_CI_CONTROLLER_TO_WINDOW_SENT" "$LOG"', job)
        self.assertIn(f"rm -f ci-artifacts/{proof}", job)
        self.assertIn(f"PROOF=ci-artifacts/{proof}", job)
        self.assertIn(
            'grep -Fx "WEBEEBLOCKS_CI_WWI_RX=WEBEEBLOCKS_CI_WINDOW_ACK" "$PROOF"',
            job,
        )
        self.assertIn(
            'grep -Fx "WEBEEBLOCKS_CI_ROBOT_WINDOW_ROUNDTRIP_OK" "$PROOF"',
            job,
        )
        self.assertNotIn(
            'grep -F "WEBEEBLOCKS_CI_WWI_RX=WEBEEBLOCKS_CI_WINDOW_ACK" "$LOG"',
            job,
        )
        self.assertNotIn(
            'grep -F "WEBEEBLOCKS_CI_ROBOT_WINDOW_ROUNDTRIP_OK" "$LOG"',
            job,
        )

        self.assertIn(proof, controller)
        self.assertIn('elif message == ACK:', controller)
        self.assertIn('temp_proof.replace(PROOF)', controller)
        self.assertLess(
            controller.index('temp_proof.replace(PROOF)'),
            controller.index('robot.simulationQuit(0)'),
        )

    def test_windows_release_requires_full_or_non_pr_and_is_pinned(self) -> None:
        orchestrator = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        runtime = (WORKFLOWS / "ci-runtime.yml").read_text(encoding="utf-8")
        self.assertIn("full: ${{ github.event_name != 'pull_request' || github.event.pull_request.draft == false || needs.select.outputs.full == 'true' }}", orchestrator)
        release = runtime.split("\n  runtime-v2-windows-release:\n", 1)[1]
        self.assertIn("github.event_name != 'pull_request' || inputs.full", release)
        self.assertIn("ref: c6793d8f7230a311c4bc2a3101d9f1a8bc0aa01b", release)
        self.assertIn(
            "9e326a54c104fc5fc88121e26014a409d1e35f0bbf30e23f3a712e7f842b08e7",
            release,
        )
        self.assertIn("test_windows_classroom_release.ps1", release)

    def test_webots_projects_checkout_is_commit_pinned(self) -> None:
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        self.assertNotIn("ref: R2025a", suite)
        self.assertEqual(
            suite.count("ref: c6793d8f7230a311c4bc2a3101d9f1a8bc0aa01b"),
            5,
        )

    def test_pioneer_native_jobs_are_non_pr_only(self) -> None:
        # #1176: retain the three Pioneer native maintenance runs outside PRs.
        # qualification. Preserve their complete historical benches for scheduled,
        # manual and human-checkpoint runs, including older target SHAs.
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        jobs = suite.split("\njobs:\n", 1)[1]
        conditions = dict(re.findall(
            r"^  ([A-Za-z0-9_-]+):\n(?:    #[^\n]*\n)*    if: ([^\n]+)$",
            jobs, re.MULTILINE))
        non_pr = "github.event_name != 'pull_request'"
        old_ready = (non_pr + " || github.event.action == 'ready_for_review' || "
                     "github.event.pull_request.draft == false")
        self.assertEqual(
            {name for name, condition in conditions.items() if condition == non_pr},
            {"encoders-historical", "gyro-gps-historical", "light-sensor-historical"},
        )
        for name in ("sensor-probing-historical", "robot-window-roundtrip", "webots-smoke"):
            self.assertEqual(conditions.get(name), old_ready, name)
        self.assertEqual(conditions.get("historical-blockly-ui"),
                         "needs.pioneer-archive-scope.outputs.mode == 'historical' && (" + old_ready + ")")
        self.assertEqual(conditions.get("strategy-timing"),
                         "needs.pioneer-archive-scope.outputs.strategy_timing_mode != 'archive_only' && (" + old_ready + ")")
        self.assertEqual(conditions.get("crazyflie-runtime-wwi"),
                         "needs.pioneer-archive-scope.outputs.runtime_wwi_mode != 'archive_only' && (" + old_ready + ")")
        self.assertEqual(conditions.get("parametric-blockly-obstacle"),
                         "needs.pioneer-archive-scope.outputs.parametric_mode != 'archive_only' && (" + old_ready + ")")
        self.assertEqual(conditions.get("timed-challenge-ux"),
                         "needs.pioneer-archive-scope.outputs.timed_ux_mode != 'archive_only' && (" + old_ready + ")")

    def test_pioneer_xml_archive_scope_and_native_obligations(self):
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        scope = suite.split("\n  pioneer-archive-scope:\n", 1)[1].split(
            "\n  c-world-z-research:\n", 1)[0]
        self.assertIn("ref: ${{ inputs.target_sha || github.sha }}", scope)
        self.assertIn("TARGET_SHA: ${{ inputs.target_sha || github.sha }}", scope)
        self.assertIn("mode: ${{ steps.scope.outputs.mode }}", scope)
        self.assertEqual(suite.splitlines().count("# PIONEER_XML_ARCHIVE_ONLY_V1"), 1)
        self.assertEqual(suite.splitlines().count("# CRAZYFLIE_V1_STRATEGY_TIMING_ARCHIVE_ONLY_V1"), 1)
        self.assertIn("strategy_timing_mode: ${{ steps.scope.outputs.strategy_timing_mode }}", scope)
        self.assertEqual(suite.splitlines().count("# CRAZYFLIE_V1_RUNTIME_WWI_ARCHIVE_ONLY_V1"), 1)
        self.assertIn("runtime_wwi_mode: ${{ steps.scope.outputs.runtime_wwi_mode }}", scope)
        self.assertEqual(suite.splitlines().count("# CRAZYFLIE_V1_PARAMETRIC_ARCHIVE_ONLY_V1"), 1)
        self.assertIn("parametric_mode: ${{ steps.scope.outputs.parametric_mode }}", scope)
        self.assertEqual(suite.splitlines().count("# CRAZYFLIE_V1_TIMED_UX_ARCHIVE_ONLY_V1"), 1)
        self.assertIn("timed_ux_mode: ${{ steps.scope.outputs.timed_ux_mode }}", scope)
        ux_job = suite.split("\n  timed-challenge-ux:\n", 1)[1]
        ux_job = re.split(r"(?m)^  [a-z][a-z0-9-]+:$", ux_job, maxsplit=1)[0]
        self.assertIn("needs: pioneer-archive-scope", ux_job)
        self.assertIn("Run three student attempts in one Robot Window session", ux_job)
        self.assertIn("Prove causal states timer results and same-session resubmission", ux_job)
        parametric_job = suite.split("\n  parametric-blockly-obstacle:\n", 1)[1]
        parametric_job = re.split(r"(?m)^  [a-z][a-z0-9-]+:$", parametric_job, maxsplit=1)[0]
        self.assertIn("needs: pioneer-archive-scope", parametric_job)
        self.assertIn("CrazyflieDirect.xml", parametric_job)
        self.assertIn("CrazyflieL.xml", parametric_job)
        self.assertIn("controller-before.sha256", parametric_job)
        wwi_job = suite.split("\n  crazyflie-runtime-wwi:\n", 1)[1]
        wwi_job = re.split(r"(?m)^  [a-z][a-z0-9-]+:$", wwi_job, maxsplit=1)[0]
        self.assertIn("needs: pioneer-archive-scope", wwi_job)
        self.assertIn("node tools/ci/test_crazyflie_v1_modern_blockly.js", wwi_job)
        strategy_job = suite.split("\n  strategy-timing:\n", 1)[1].split("\n  historical-blockly-ui:\n", 1)[0]
        self.assertIn("needs: pioneer-archive-scope", strategy_job)
        script = textwrap.dedent(scope.split("        run: |\n", 1)[1]).strip()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            workflow = root / ".github/workflows/ci-webots.yml"
            workflow.parent.mkdir(parents=True)
            def commit(text):
                workflow.write_text(text, encoding="utf-8")
                subprocess.run(["git", "-C", tmp, "add", "."], check=True)
                subprocess.run(["git", "-C", tmp, "-c", "user.name=CI", "-c",
                                "user.email=ci@example.invalid", "-c", "commit.gpgsign=false",
                                "commit", "-qm", "scope fixture"], check=True)
                return subprocess.check_output(["git", "-C", tmp, "rev-parse", "HEAD"], text=True).strip()
            markers = ("# PIONEER_XML_ARCHIVE_ONLY_V1",
                       "# CRAZYFLIE_V1_STRATEGY_TIMING_ARCHIVE_ONLY_V1",
                       "# CRAZYFLIE_V1_RUNTIME_WWI_ARCHIVE_ONLY_V1",
                       "# CRAZYFLIE_V1_PARAMETRIC_ARCHIVE_ONLY_V1",
                       "# CRAZYFLIE_V1_TIMED_UX_ARCHIVE_ONLY_V1")
            subjects = {
                mask: commit("name: fixture\n" + "".join(
                    marker + "\n" for i, marker in enumerate(markers) if mask & (1 << i)))
                for mask in range(1 << len(markers))
            }
            def check(sha, event, expected, target=None):
                subprocess.run(["git", "-C", tmp, "checkout", "-q", "--detach", sha], check=True)
                output = root / "scope-output"
                output.unlink(missing_ok=True)
                env = dict(os.environ, TARGET_SHA=sha if target is None else target,
                           GITHUB_EVENT_NAME=event, GITHUB_OUTPUT=str(output))
                result = subprocess.run(["bash", "-c", script], cwd=root, env=env,
                                        capture_output=True, text=True)
                if expected is None:
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertFalse(output.exists())
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    pioneer, strategy, wwi, parametric, ux = expected
                    self.assertEqual(output.read_text(), "mode=" + pioneer + "\n" +
                                     "strategy_timing_mode=" + strategy + "\n" +
                                     "runtime_wwi_mode=" + wwi + "\n" +
                                     "parametric_mode=" + parametric + "\n" +
                                     "timed_ux_mode=" + ux + "\n")
                    for mode, name in zip(expected, ("PIONEER_XML_WEBSOCKET",
                                                   "CRAZYFLIE_V1_STRATEGY_TIMING",
                                                   "CRAZYFLIE_V1_RUNTIME_WWI",
                                                   "CRAZYFLIE_V1_PARAMETRIC",
                                                   "CRAZYFLIE_V1_TIMED_UX")):
                        detail = ("ARCHIVE_ONLY, NOT_EXECUTED" if mode == "archive_only"
                                  else "historical exact-target qualification required")
                        self.assertIn(f"{name}: {detail}; target={sha}", result.stdout)
            for mask, sha in subjects.items():
                expected = tuple("archive_only" if mask & (1 << i) else "historical"
                                 for i in range(len(markers)))
                for event in ("schedule", "workflow_dispatch", "issues"):
                    check(sha, event, expected)
                check(sha, "pull_request", expected if mask == (1 << len(markers)) - 1 else None)
            modern = subjects[(1 << len(markers)) - 1]
            check(modern, "workflow_dispatch", None, target=subjects[0])
            check(modern, "workflow_dispatch", None, target="bad")

        ui = suite.split("\n  historical-blockly-ui:\n", 1)[1].split(
            "\n  encoders-historical:\n", 1)[0]
        self.assertIn("needs: pioneer-archive-scope", ui)
        self.assertIn("if: needs.pioneer-archive-scope.outputs.mode == 'historical' && ", ui)
        self.assertIn("python3 tools/ci/run_blockly_ui_sidecar_diagnostic.py", ui)
        smoke = suite.split("\n  webots-smoke:\n", 1)[1]
        self.assertIn("needs: pioneer-archive-scope", smoke)
        self.assertIn("Require explicit Pioneer XML qualification scope", smoke)
        self.assertIn("PIONEER_XML_MODE: ${{ needs.pioneer-archive-scope.outputs.mode }}", smoke)
        self.assertIn("historical|archive_only) ;;", smoke)
        self.assertIn('*) echo "::error::Missing or invalid Pioneer XML qualification scope."; exit 1 ;;', smoke)
        legacy_steps = {
            "Validate historical Blockly programs", "Execute historical Blockly browser oracle",
            "Validate camera generator API", "Rebuild and exercise Blockly sidecar protocol",
            "Rebuild supervisor for Webots R2025a", "Run historical empty world in Webots R2025a",
            "Restore historical robot controller", "Validate Webots runtime diagnostics",
        }
        live_steps = {
            "Export historical BoxWithDistSensor controller",
            "Isolate the preloaded BoxWithDistSensor witness",
            "Execute generated historical controller in box challenge",
            "Restore controller after box challenge", "Validate generated historical controller diagnostics",
            "Prepare controller restart smoke fixture", "Exercise simulation reset and controller restart",
            "Restore restart smoke fixtures", "Validate controller restart diagnostics",
        }
        found = set()
        for step in re.split(r"(?m)(?=^      - name: )", smoke):
            if not step.startswith("      - name: "):
                continue
            name = step.splitlines()[0].removeprefix("      - name: ")
            if name in legacy_steps:
                found.add(name)
                condition = "always() && " if name == "Restore historical robot controller" else ""
                self.assertIn("        if: " + condition +
                              "needs.pioneer-archive-scope.outputs.mode == 'historical'\n", step)
            if name in live_steps:
                found.add(name)
                self.assertNotIn("pioneer-archive-scope", step)
                self.assertNotRegex(step, r"(?m)^        if: (?!always\(\)$)")
        self.assertEqual(found, legacy_steps | live_steps)
        self.assertNotIn("continue-on-error:", smoke)

    def test_historical_pioneer_audio_closure_and_native_offline_oracles(self) -> None:
        """#747: no optional wheel-audio HTTP fetch, without changing physics."""
        workflow = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        for job, following, script_call in (
            ("encoders-historical", "gyro-gps-historical", "run: python3 tools/ci/historical_pioneer_audio.py"),
            ("light-sensor-historical", "sensor-probing-historical", "neutralize_wheel_sound(projects)"),
            ("sensor-probing-historical", "robot-window-roundtrip", "run: python3 tools/ci/historical_pioneer_audio.py"),
        ):
            with self.subTest(job=job):
                segment = workflow.split("\n  " + job + ":\n", 1)[1].split("\n  " + following + ":\n", 1)[0]
                self.assertIn(script_call, segment)
                self.assertIn("rotational_motor.wav", segment)
                self.assertIn("Cannot download", segment)
                self.assertIn("timeout -k 5s 30s xvfb-run", segment)
                self.assertIn("--network none", segment)
                self.assertIn("/usr/local/webots/projects:ro", segment)
                self.assertNotIn("continue-on-error:", segment)
                # A disabled oracle is caught, not merely counted elsewhere.
                self.assertEqual(segment.count("Cannot download"), 1)
                self.assertTrue(segment.index("Cannot download") > segment.index("timeout -k 5s 30s xvfb-run"))
        script = ROOT / "tools/ci/historical_pioneer_audio.py"
        with tempfile.TemporaryDirectory(prefix="historical-wheel-audio-") as temp:
            proto = Path(temp) / "robots/adept/pioneer3/protos/Pioneer3dx.proto"
            proto.parent.mkdir(parents=True)
            original = ''.join(
                f'RotationalMotor {{\n            name "{wheel} wheel"\n            maxVelocity 12.3\n}}\n'
                for wheel in ("left", "right")
            )
            proto.write_text(original, encoding="utf-8")
            success = subprocess.run([sys.executable, str(script), temp], cwd=ROOT,
                                     capture_output=True, text=True, timeout=10)
            self.assertEqual(success.returncode, 0, success.stderr)
            prepared = proto.read_text(encoding="utf-8")
            self.assertEqual(prepared.count('sound ""'), 2)
            self.assertEqual(prepared.replace('\n            sound ""', ''), original)
            # Re-running a non-idempotent rewrite must not silently duplicate.
            repeat = subprocess.run([sys.executable, str(script), temp], cwd=ROOT,
                                    capture_output=True, text=True, timeout=10)
            self.assertNotEqual(repeat.returncode, 0)
            self.assertEqual(proto.read_text(encoding="utf-8"), prepared)
            # All-or-nothing on changed or duplicated source seams.
            invalids = (original.replace('name "right wheel"', 'name "front wheel"'),
                        original + original.split('}\n', 1)[0] + '}\n',
                        original.replace('maxVelocity 12.3', 'maxVelocity 12.4', 1))
            for candidate in invalids:
                proto.write_text(candidate, encoding="utf-8")
                failure = subprocess.run([sys.executable, str(script), temp], cwd=ROOT,
                                         capture_output=True, text=True, timeout=10)
                self.assertNotEqual(failure.returncode, 0)
                self.assertEqual(proto.read_text(encoding="utf-8"), candidate)

    def test_historical_pioneer_warning_guard_rejects_under_pipefail(self) -> None:
        """Exercise the real shell guard, including a SIGPIPE-producing log."""
        workflow = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        for job, following in (
            ("encoders-historical", "gyro-gps-historical"),
            ("light-sensor-historical", "sensor-probing-historical"),
            ("sensor-probing-historical", "robot-window-roundtrip"),
        ):
            section = workflow.split("\n  " + job + ":\n", 1)[1].split(
                "\n  " + following + ":\n", 1)[0]
            start_token = "if grep -F 'Cannot download' \"$LOG\" | "
            self.assertEqual(section.count(start_token), 1)
            start = section.index(start_token)
            end = section.index("\n          fi", start) + len("\n          fi")
            real_guard = section[start:end]
            with tempfile.TemporaryDirectory(prefix="pioneer-audio-guard-") as temp:
                log = Path(temp) / "webots.log"
                for count, expected_exit in ((0, 0), (1, 1), (5000, 1)):
                    with self.subTest(job=job, forbidden_warnings=count):
                        log.write_text(
                            "normal Webots log\n" +
                            "WARNING Cannot download rotational_motor.wav\n" * count,
                            encoding="utf-8",
                        )
                        result = subprocess.run(
                            ["bash", "-e", "-o", "pipefail", "-c",
                             'LOG="$1"\n' + real_guard, "guard", str(log)],
                            cwd=ROOT, text=True, capture_output=True, timeout=10,
                        )
                        self.assertEqual(
                            result.returncode, expected_exit,
                            f"{job} count={count}: {result.stdout} {result.stderr}",
                        )

    def test_encoders_historical_runtime_is_offline(self) -> None:
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        encoders = suite.split("\n  encoders-historical:\n", 1)[1].split(
            "\n  gyro-gps-historical:\n", 1
        )[0]
        self.assertIn("Prepare offline historical encoder world", encoders)
        self.assertIn(
            "/workspace/worlds/.ci-boxChallenge-encoders-local.wbt",
            encoders,
        )
        self.assertIn("--network none", encoders)
        self.assertIn("/usr/local/webots/projects:ro", encoders)

    def test_historical_cold_provisioning_preserves_native_trial(self) -> None:
        """#747: cold transport gets bounded headroom, never a weaker native oracle."""
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        sections = (
            ("encoders-historical", "gyro-gps-historical"),
            ("light-sensor-historical", "sensor-probing-historical"),
            ("sensor-probing-historical", "robot-window-roundtrip"),
        )
        def check(section: str, expected_network_uses: int) -> None:
            self.assertIn("timeout-minutes: 12", section)
            self.assertEqual(section.count("bash tools/ci/pull_pinned_historical_webots.sh"), 1)
            self.assertNotIn("run: docker pull cyberbotics/webots:R2025a-ubuntu22.04", section)
            self.assertIn("timeout -k 5s 30s xvfb-run", section)
            self.assertEqual(section.count("--network none"), expected_network_uses)
            self.assertIn("Validate ", section)
            self.assertIn('if [ "$code" -eq 124 ] || [ "$code" -eq 137 ]', section)
            self.assertIn('exit "$code"', section)
            self.assertNotIn("continue-on-error:", section)
        for name, following in sections:
            with self.subTest(job=name):
                start, end = "\n  " + name + ":\n", "\n  " + following + ":\n"
                self.assertEqual(suite.count(start), 1)
                section = suite.split(start, 1)[1].split(end, 1)[0]
                # The legacy light-sensor's second occurrence was a comment,
                # not another Docker invocation. Only one real --network none
                # remains after the shared helper removes that documentation.
                expected_network_uses = 1
                check(section, expected_network_uses)
                for damaged in (
                    section.replace("timeout -k 5s 30s xvfb-run", "xvfb-run", 1),
                    section.replace("--network none", "--network host", 1),
                    section.replace("bash tools/ci/pull_pinned_historical_webots.sh", "true", 1),
                ):
                    with self.assertRaises(AssertionError):
                        check(damaged, expected_network_uses)

    def test_literal_official_webots_tags_require_prior_pinned_preparation(self):
        tag = "cyberbotics/webots:R2025a-ubuntu22.04"
        for path in workflow_files():
            workflow = path.read_text(encoding="utf-8")
            for job in re.split(r"(?m)^  [A-Za-z0-9_-]+:\s*$",
                                workflow.split("\njobs:\n", 1)[1]):
                if tag not in job:
                    continue
                with self.subTest(workflow=path.name, job=job[:100]):
                    self.assertNotIn("docker pull " + tag, job)
                    self.assertIn("run: bash tools/ci/pull_pinned_historical_webots.sh",
                                  job.split(tag, 1)[0])

    def test_historical_image_digest_provisioning_is_fail_closed(self) -> None:
        import os
        helper = ROOT / "tools/ci/pull_pinned_historical_webots.sh"
        script = helper.read_text(encoding="utf-8")
        image = "cyberbotics/webots"
        digest = "sha256:f0023e30daf38b172e4e6ad24ed345909bcd9551df34d63d824e121a7cebf099"
        self.assertIn('DIGEST="' + digest + '"', script)
        self.assertIn('timeout -k 5s 480s docker pull "$SOURCE"', script)
        self.assertIn('docker tag "$SOURCE" "$TARGET"', script)
        self.assertNotIn('docker pull "$TARGET"', script)
        self.assertIn('[[ "$tag_id" != "$source_id" ]]', script)
        self.assertIn('set -euo pipefail', script)
        with tempfile.TemporaryDirectory(prefix="native-webots-oci-747-") as temp:
            directory = Path(temp)
            trace = directory / "calls.txt"
            mock_docker = directory / "docker"
            mock_docker.write_text("""#!/bin/sh
echo "$*" >> "$TRACE_FILE"
case "$1" in
  pull)
    [ "$2" = "cyberbotics/webots@sha256:f0023e30daf38b172e4e6ad24ed345909bcd9551df34d63d824e121a7cebf099" ] || exit 64 ;;
  tag)
    [ "$2" = "cyberbotics/webots@sha256:f0023e30daf38b172e4e6ad24ed345909bcd9551df34d63d824e121a7cebf099" ] || exit 65
    [ "$3" = "cyberbotics/webots:R2025a-ubuntu22.04" ] || exit 66 ;;
  image)
    [ "$2" = inspect ] || exit 67
    [ "$3" = --format ] || exit 68
    if [ "$5" = "cyberbotics/webots:R2025a-ubuntu22.04" ] && [ "${BAD_DOCKER_TAG:-0}" = 1 ]; then
      printf 'sha256:%064d\\n' 1
    else
      printf 'sha256:%064d\\n' 2
    fi ;;
  *) exit 69 ;;
esac
""", encoding="utf-8")
            mock_docker.chmod(0o755)
            env = dict(os.environ, PATH=str(directory) + os.pathsep + os.environ["PATH"], TRACE_FILE=str(trace))
            good = subprocess.run(["bash", str(helper)], cwd=ROOT, env=env,
                                  text=True, capture_output=True, timeout=12)
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertIn("PASS exact historical Webots R2025a OCI manifest", good.stdout)
            calls = trace.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(calls), 4)
            self.assertEqual(calls[0], "pull " + image + "@" + digest)
            self.assertEqual(calls[2], "tag " + image + "@" + digest + " " + image + ":R2025a-ubuntu22.04")
            trace.unlink()
            bad = subprocess.run(["bash", str(helper)], cwd=ROOT,
                                 env=dict(env, BAD_DOCKER_TAG="1"),
                                 text=True, capture_output=True, timeout=12)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("identity mismatch", bad.stderr)

    def test_gyro_gps_historical_runtime_is_offline(self) -> None:
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        gyro = suite.split("\n  gyro-gps-historical:\n", 1)[1].split(
            "\n  light-sensor-historical:\n", 1
        )[0]
        self.assertIn("timeout-minutes: 5", gyro)
        self.assertIn("timeout -k 5s 30s xvfb-run", gyro)
        self.assertIn("ref: c6793d8f7230a311c4bc2a3101d9f1a8bc0aa01b", gyro)
        for subtree in ("robots/adept/pioneer3", "objects/backgrounds", "objects/floors", "objects/apartment_structure", "objects/solids", "appearances", "default"):
            self.assertIn("projects/" + subtree, gyro)
        self.assertNotIn("sparse-checkout: projects\n", gyro)
        self.assertIn("python3 tools/ci/check_gyro_gps_assets.py .ci-webots-r2025a", gyro)
        self.assertIn("Prepare offline historical Gyro GPS world", gyro)
        self.assertIn("/workspace/worlds/.ci-boxChallenge-gyro-gps-local.wbt", gyro)
        self.assertIn("--network none", gyro)
        self.assertIn("/usr/local/webots/projects:ro", gyro)

    def test_light_sensor_historical_runtime_is_offline(self) -> None:
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        light = suite.split("\n  light-sensor-historical:\n", 1)[1].split(
            "\n  sensor-probing-historical:\n", 1
        )[0]
        self.assertIn("Prepare offline historical world", light)
        self.assertIn("/workspace/worlds/.ci-lightSensorBoxChallenge-local.wbt", light)
        self.assertIn("--network none", light)
        self.assertIn("/usr/local/webots/projects:ro", light)
        self.assertIn("neutralize_wheel_sound(projects)", light)

    def test_sensor_probing_historical_runtime_is_offline(self) -> None:
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        sensor = suite.split("\n  sensor-probing-historical:\n", 1)[1].split(
            "\n  robot-window-roundtrip:\n", 1
        )[0]
        self.assertIn(
            "Prepare offline historical sensor-probing world",
            sensor,
        )
        self.assertIn(
            "/workspace/worlds/.ci-empty-sensor-probing-local.wbt",
            sensor,
        )
        self.assertIn("--network none", sensor)
        self.assertIn("/usr/local/webots/projects:ro", sensor)

    def test_robot_window_smoke_scope_preserves_historical_subjects(self) -> None:
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        step = suite.split("      - name: Validate Robot Window JavaScript\n", 1)[1].split(
            "\n      - name:", 1)[0]
        modes = {
            "PIONEER_XML_MODE": "mode",
            "V1_STRATEGY_MODE": "strategy_timing_mode",
            "V1_WWI_MODE": "runtime_wwi_mode",
            "V1_PARAMETRIC_MODE": "parametric_mode",
            "V1_TIMED_UX_MODE": "timed_ux_mode",
        }
        for var, output in modes.items():
            self.assertIn(f"{var}: ${{{{ needs.pioneer-archive-scope.outputs.{output} }}}}", step)
        script = textwrap.dedent(step.split("        run: |\n", 1)[1])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = root / "plugins/robot_windows/blockly/main.js"
            modern = root / "plugins/robot_windows/blockly_v2/main.js"
            for path in (legacy, modern):
                path.parent.mkdir(parents=True)
            env = {**os.environ, **dict.fromkeys(modes, "archive_only")}

            def run(success, overrides=None):
                result = subprocess.run(
                    ["bash", "-c", script], cwd=root,
                    env={**env, **(overrides or {})}, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)

            modern.write_text("const modern = true;\n", encoding="utf-8")
            run(True)
            for name in modes:
                with self.subTest(historical=name):
                    run(False, {name: "historical"})
                with self.subTest(invalid=name):
                    run(False, {name: ""})
            legacy.write_text("const historical = true;\n", encoding="utf-8")
            modern.write_text("invalid javascript !\n", encoding="utf-8")
            run(True)
            run(True, {name: "historical" for name in modes})
            legacy.write_text("webots.window();\n", encoding="utf-8")
            run(False)
            legacy.unlink()
            run(False)

    def test_webots_smoke_runtime_is_offline(self) -> None:
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        smoke = suite.split("\n  webots-smoke:\n", 1)[1]
        self.assertIn("Prepare offline smoke worlds", smoke)
        self.assertIn("Checkout pinned Webots R2025a projects", smoke)
        self.assertIn("/workspace/worlds/.ci-empty-local.wbt", smoke)
        self.assertIn("/workspace/worlds/.ci-boxChallenge-local.wbt", smoke)
        self.assertEqual(smoke.count("--network none"), 3)
        self.assertEqual(smoke.count("/usr/local/webots/projects:ro"), 3)

    def test_restart_smoke_fixture_without_legacy_inputs(self) -> None:
        source = ROOT / "controllers" / "ci_restart_supervisor" / "restart_smoke.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            helper = root / "controllers" / "ci_restart_supervisor" / source.name
            helper.parent.mkdir(parents=True)
            helper.write_bytes(source.read_bytes())
            (root / "worlds").mkdir()
            world = root / "worlds" / "ci_restart_smoke.wbt"
            target = root / "controllers" / "ci_restart_target" / "ci_restart_target.py"

            def run(action, success=True):
                result = subprocess.run(
                    [sys.executable, str(helper), action],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode == 0, success, result.stderr)

            run("restore")
            run("prepare")
            self.assertFalse((root / "controllers" / "my_controller").exists())
            self.assertFalse((root / "worlds" / ".ci-empty-local.wbt").exists())
            content = world.read_text(encoding="utf-8")
            self.assertIn("basicTimeStep 32", content)
            self.assertIn('controller "ci_restart_supervisor"', content)
            self.assertIn('controller "ci_restart_target"', content)
            self.assertIn("DEF ROBOT Robot", content)
            self.assertNotIn("EXTERNPROTO", content)
            self.assertNotIn("window ", content)
            initial = target.read_text(encoding="utf-8")
            self.assertIn("WEBEEBLOCKS_CI_RESTART_INITIAL", initial)
            run("prepare", success=False)
            self.assertEqual(target.read_text(encoding="utf-8"), initial)
            target.write_text(
                initial.replace("WEBEEBLOCKS_CI_RESTART_INITIAL",
                                "WEBEEBLOCKS_CI_RESTARTED_CONTROLLER"),
                encoding="utf-8",
            )
            run("restore")
            self.assertFalse(world.exists())
            self.assertFalse(target.parent.exists())
            run("restore")

            run("prepare")
            target.write_text("foreign evidence", encoding="utf-8")
            run("restore", success=False)
            self.assertEqual(target.read_text(encoding="utf-8"), "foreign evidence")
            self.assertTrue(world.exists())

    def test_physical_checkpoint_support_is_fully_locked(self) -> None:
        lock = (ROOT / "tools" / "physical" / "reference_probe_lock.txt").read_text(encoding="utf-8")
        expected = {
            "pyusb==1.2.1|pyusb-1.2.1-py3-none-any.whl|2b4c7cb86dbadf044dfb9d3a4ff69fd217013dbe78a792177a3feb172449ea36",
            "libusb-package==1.0.26.3|libusb_package-1.0.26.3-cp310-cp310-manylinux_2_17_x86_64.manylinux2014_x86_64.whl|433e89dd1f9f9a4149b975247cf1d493170454945fec54b4db9fe61c9e6b861f",
            "importlib-resources==6.5.2|importlib_resources-6.5.2-py3-none-any.whl|789cfdc3ed28c78b67a06acb8126751ced69a3d5f79c095a98298cd8a760ccec",
            "numpy==2.2.6|numpy-2.2.6-cp310-cp310-manylinux_2_17_x86_64.manylinux2014_x86_64.whl|fc7b73d02efb0e18c000e9ad8b83480dfcd5dfd11065997ed4c6747470ae8915",
        }
        actual = {line for line in lock.splitlines() if line and not line.startswith("#")}
        self.assertEqual(actual, expected)

        workflow = (WORKFLOWS / "human-checkpoint.yml").read_text(encoding="utf-8")
        for required in (
            "45fdb784c9d13074c42835f3b5ac1d12133bf873",
            "a78cf78d2b4aba51a0fa2b03de0260664b523401",
            "750e850390753de14019f0e1f55d4fbc44317699",
            "--no-deps --only-binary=:all:",
            "--platform manylinux2014_x86_64",
            "--implementation cp --python-version 310 --abi cp310",
            "test \"$(find \"$wheelhouse\" -maxdepth 1 -type f -name '*.whl' | wc -l)\" -eq 4",
            "sha256sum -c \"$expected\"",
        ):
            self.assertIn(required, workflow)
        self.assertNotIn("pip wheel", workflow)

        runner = (ROOT / "tools" / "physical" / "run_reference_probe.sh").read_text(encoding="utf-8")
        for required in (
            "sha256sum -c SHA256SUMS",
            "--no-index --no-deps --ignore-installed",
            'PYTHONPATH="$HERE/cflib-source:$ISOLATED_SITE"',
            "PYTHONNOUSERSITE=1",
            "python3 -S",
            "exact four-wheel runtime closure required",
            "executionAuthority must remain false",
        ):
            self.assertIn(required, runner)

    def test_c_world_z_retained_results_are_ci_bound(self) -> None:
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        lab = suite.split("  c-world-z-research:", 1)[1].split(
            "  s3-surface-offset-build:", 1
        )[0]
        self.assertIn("    if: github.workflow == 'CI Gate'\n", lab)
        self.assertTrue((WORKFLOWS / "ci.yml").read_text(encoding="utf-8").startswith("name: CI Gate\n"))
        self.assertEqual(suite.count("    if: github.workflow == 'CI Gate'\n"), 1)
        self.assertIn("Reject stale or tampered retained scientific results", lab)
        self.assertIn(
            "cmp -- experiments/crazyflie-c-world-z/results.json", lab
        )
        self.assertIn("ci-artifacts/c-world-z/results.json", lab)
        self.assertLess(lab.index("Recompute archived and synthetic scientific evidence"),
                        lab.index("Reject stale or tampered retained scientific results"))
        self.assertLess(lab.index("Reject stale or tampered retained scientific results"),
                        lab.index("Publish host-only research evidence"))

    def test_c_world_z_ci_comparison_rejects_material_evidence_mutation(self):
        suite = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        comparison = suite.split("Reject stale or tampered retained scientific results", 1)[1]
        command = re.search(r"run: >-\n((?:          .+\n)+)", comparison)
        self.assertIsNotNone(command)
        argv = shlex.split(command.group(1))
        retained_path = "experiments/crazyflie-c-world-z/results.json"
        generated_path = "ci-artifacts/c-world-z/results.json"
        retained = (ROOT / retained_path).read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in (retained_path, generated_path):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(retained)
            self.assertEqual(subprocess.run(argv, cwd=root, capture_output=True).returncode, 0)
            mutated = json.loads(retained)
            mutated["archive"]["continuous_slow_from_50s"]["max_z_m"] = 0.005
            (root / retained_path).write_text(json.dumps(mutated), encoding="utf-8")
            self.assertNotEqual(subprocess.run(argv, cwd=root, capture_output=True).returncode, 0)

    def test_c_feasibility_oracle_runs_in_mandatory_select_job(self) -> None:
        # Scientific evidence is mandatory in the existing selector-contract
        # step, without editing ci.yml or triggering unrelated X3 firmware builds.
        ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        required = ci.split("- name: Verify selector and repository contracts", 1)[1]
        required = required.split("- name: Select required suites", 1)[0]
        self.assertIn("python3 tools/ci/test_workflow_contract.py", required)
        subprocess.run(
            [sys.executable, str(ROOT / "tools/ci/test_c_feasibility.py")],
            cwd=ROOT, check=True, timeout=120,
        )

    def test_event_collector_http_contract_preflight(self) -> None:
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools/ci/test_runtime_v2_wwi_event_server.py")],
            cwd=ROOT, capture_output=True, text=True, timeout=60)
        print(result.stdout + result.stderr, flush=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_runtime_v2_outcome_assets_preflight(self) -> None:
        # Run the existing deterministic preparation/launcher contract before
        # expensive native fan-out. Keep its original native-runner invocation.
        # Like the C feasibility host oracle above, use this existing mandatory
        # repository-contract owner; no unrelated X3 firmware build is needed.
        subprocess.run(
            [sys.executable, str(ROOT / "tools/ci/test_runtime_v2_outcome_assets.py")],
            cwd=ROOT, check=True, timeout=30,
        )

    def test_strategy_timing_retires_the_owned_webots_group(self):
        webots = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        strategy = webots.split("  strategy-timing:", 1)[1].split("\n  historical-blockly-ui:", 1)[0]
        self.assertIn("source /workspace/tools/ci/stop_webots_group.sh", strategy)
        self.assertIn("setsid xvfb-run -a webots", strategy)
        self.assertIn("--port=1234", strategy)
        self.assertEqual(strategy.count('stop_webots_group "$webots_pid"'), 2)
        self.assertNotIn('kill "$webots_pid"', strategy)
        subprocess.run([sys.executable, str(ROOT / "tools/ci/test_webots_group_cleanup.py")],
                       cwd=ROOT, check=True, timeout=20)

    def test_selected_x3_diagnostic_has_independent_required_owner(self):
        ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        selector, remaining = ci.split("\n  x3:\n", 1)
        x3, _ = remaining.split("\n  runtime:\n", 1)
        header = x3.split("\n    steps:", 1)[0]
        self.assertIn("x3: ${{ steps.x3-scope.outputs.run }}", selector)
        self.assertNotIn("Build isolated X3 observer diagnostic", selector)
        self.assertIn("needs: select", header)
        self.assertIn("if: ${{ needs.select.outputs.x3 == 'true' }}", header)
        self.assertIn("ref: ${{ github.event.pull_request.head.sha || github.sha }}", x3)
        self.assertIn("ref: 54f31e243a0b28b67efef5ba20dbb6d9890a5478", x3)
        self.assertIn("python3 tools/ci/test_x3_reset_firmware_semantics.py .x3-crazyflie-firmware", x3)
        self.assertIn("bash experiments/crazyflie-ukf-surface-range/run_x3_prelpf_build_oracle.sh .x3-crazyflie-firmware", x3)
        self.assertIn("set -o pipefail", x3)
        self.assertIn("name: x3-prelpf-observer-build-evidence-2026-08", x3)
        self.assertEqual(x3.count("if: ${{ always() }}"), 2)
        self.assertIn("if-no-files-found: error", x3)
        gate = ci.split("\n  gate:\n", 1)[1]
        self.assertIn("needs: [select, runtime, webots, x3]", gate)
        self.assertIn('"x3":"${{ needs.select.outputs.x3 }}"', gate)
        self.assertIn('"x3":{"result":"${{ needs.x3.result }}"}', gate)

    def test_x3_selection_requires_complete_diff(self):
        ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        step = ci.split("      - name: Select bounded X3 observer diagnostic\n", 1)[1]
        step = step.split("\n  x3:\n", 1)[0]
        script = textwrap.dedent(step.split("        run: |\n", 1)[1])
        script = (script.replace("${{ github.event_name }}", "pull_request")
                  .replace("${{ github.event.pull_request.base.sha }}", "base")
                  .replace("${{ github.event.pull_request.head.sha }}", "head"))
        stub = 'git() { printf "%s" "$STUB_PATHS"; return "$STUB_STATUS"; }\n'
        cases = (
            ("", "0", "false"),
            ("README.md\n", "0", "false"),
            (".github/workflows/ci.yml\n", "0", "true"),
            ("experiments/crazyflie-ukf-surface-range/apply_x3_prelpf_timing_observer.py\n", "0", "true"),
            ("", "128", None),
            ("README.md\n", "128", None),
            (".github/workflows/ci.yml\n", "128", None),
        )
        for paths, status, expected in cases:
            with self.subTest(paths=paths, status=status), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "output"
                output.touch()
                result = subprocess.run(
                    ["bash", "-c", stub + script],
                    env=dict(os.environ, GITHUB_OUTPUT=str(output),
                             STUB_PATHS=paths, STUB_STATUS=status),
                    capture_output=True, text=True,
                )
                if expected is None:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(output.read_text(), "")
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(output.read_text(), f"run={expected}\n")


    def test_first_collision_refuses_fatal_retirement(self):
        import contextlib
        import io
        from types import SimpleNamespace
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            import run_crazyflie_first_obstacle as subject

        cases = (
            (0, "Terminating", 0, "Terminating", True, True, 2),
            (2, "Terminating", 0, "Terminating", True, True, 2),
            (2, "WARNING: controller crashed", 0, "Terminating", True, True, 2),
            (139, "Segmentation fault (core dumped)", 0, "Terminating", True, False, 1),
            (139, "Terminating", 0, "Terminating", True, False, 1),
            (0, "Segmentation fault", 0, "Terminating", True, False, 1),
            (2, 'Bus error "$webots_home/bin/webots-bin" "$@"', 0, "Terminating", True, False, 1),
            (124, "Terminating", 0, "Terminating", True, False, 1),
            (137, "Terminating", 0, "Terminating", True, False, 1),
            (2, "Terminating", 0, "Segmentation fault", True, False, 2),
            (2, "Terminating", 139, "Terminating", True, False, 2),
            (2, "Terminating", 0, "Terminating", False, False, 1),
        )
        for direct_code, direct_log, detour_code, detour_log, contact, accepted, launches in cases:
            with self.subTest(direct_code=direct_code, direct_log=direct_log,
                              detour_code=detour_code, detour_log=detour_log,
                              contact=contact), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                calls = []
                worlds = root / "worlds"
                worlds.mkdir()
                for name in ("crazyflie_obstacle_direct.wbt", "crazyflie_obstacle_detour.wbt"):
                    (worlds / name).write_bytes((ROOT / "worlds" / name).read_bytes())

                def prepare_assets(directory, world, evidence):
                    self.assertEqual(world, worlds / "crazyflie_obstacle_direct.wbt")
                    directory.mkdir()
                    projects = directory / "projects"
                    projects.mkdir()
                    localized = directory / "local.wbt"
                    localized.write_text(world.read_text().replace(
                        "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/", "webots://"))
                    return localized, projects

                def run(command, **_kwargs):
                    calls.append(command)
                    self.assertEqual(command[command.index("--network") + 1], "none")
                    self.assertTrue(any(arg.endswith(":/usr/local/webots/projects:ro") for arg in command))
                    self.assertEqual(_kwargs["timeout"], 105)
                    self.assertIn("timeout -k 5s 90s", command[-1])
                    name = "crazyflie_obstacle_direct.wbt" if "obstacle_direct" in command[-1] else "crazyflie_obstacle_detour.wbt"
                    mount = next(arg for arg in command if arg.endswith(f":/workspace/worlds/{name}:ro"))
                    localized = Path(mount.split(":", 1)[0]).read_text()
                    self.assertEqual(localized.replace("webots://", "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/"),
                                     (worlds / name).read_text())
                    if "obstacle_direct" in command[-1]:
                        if contact:
                            (root / subject.CONTACT_RESULT).write_text(
                                "WEBEEBLOCKS_OBSTACLE_RESULT status=COLLISION time=14.592 "
                                "x=1.228855 y=0 z=1.032631 node_id=33\n", encoding="utf-8")
                        return SimpleNamespace(returncode=direct_code, stdout=direct_log)
                    self.assertIn("obstacle_detour", command[-1])
                    (root / subject.L_RESULT).write_text(
                        "WEBEEBLOCKS_CF_L_RESULT status=success gates=2 endpoint_error_xy=0.006519 "
                        "yaw_error_deg=0.699400 total_s=26.144\n", encoding="utf-8")
                    return SimpleNamespace(returncode=detour_code, stdout=detour_log)

                with patch.object(subject, "__file__", str(root / "tools/ci/run_crazyflie_first_obstacle.py")), \
                     patch.object(subject, "prepare", side_effect=prepare_assets) as preparation, \
                     patch.object(subject.subprocess, "run", side_effect=run), \
                     contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    status = subject.main()
                preparation.assert_called_once()
                artifacts = root / "ci-artifacts/crazyflie-first-obstacle"
                self.assertEqual(status == 0, accepted)
                self.assertEqual(len(calls), launches)
                self.assertEqual((artifacts / "direct.log").read_text(encoding="utf-8"), direct_log)
                self.assertEqual((artifacts / "summary.json").exists(), accepted)
                self.assertEqual((artifacts / "failure.txt").exists(), not accepted)
                if accepted:
                    summary = json.loads((artifacts / "summary.json").read_text(encoding="utf-8"))
                    self.assertEqual(summary["direct"]["webots_exit"], direct_code)
                    self.assertEqual(summary["detour"]["webots_exit"], 0)

    def test_historical_static_crazyflie_assets_fail_closed(self):
        workflow = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        for job, world in (("crazyflie-square-position", "crazyflie_square_position.wbt"),
                           ("crazyflie-square", "crazyflie_square.wbt"),
                           ("stop-vs-chain", "crazyflie_handoff_course.wbt")):
            section = workflow.split(f"\n  {job}:\n", 1)[1]
            section = re.split(r"\n  [\w-]+:\n", section, maxsplit=1)[0]
            self.assertIn("uses: actions/cache@v4", section)
            self.assertIn('docker run --rm "${asset_args[@]}"', section)
            preparation = section.split("          asset_args=()\n", 1)[1].split(
                "          fi\n", 1)[0] + "          fi\n"
            script = "asset_args=()\n" + textwrap.dedent(preparation) + 'printf "%s\\n" "${asset_args[@]}"\n'
            for event, present, failure, accepted in (
                    ("pull_request", True, False, True),
                    ("pull_request", True, True, False),
                    ("pull_request", False, False, False),
                    ("workflow_dispatch", False, False, True)):
                with self.subTest(job=job, event=event, present=present, failure=failure), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    if present:
                        (root / "tools/ci").mkdir(parents=True)
                        for filename in ("runtime_v2_outcome_assets.py", "runtime_v2_outcome_assets.lock.json"):
                            (root / "tools/ci" / filename).touch()
                    stub = "python3() { return " + ("1" if failure else "0") + "; }\n"
                    completed = subprocess.run(["bash", "-e", "-c", stub + script], cwd=root,
                                               env={**os.environ, "GITHUB_EVENT_NAME": event},
                                               capture_output=True, text=True)
                    self.assertEqual(completed.returncode == 0, accepted, completed.stderr)
                    if accepted and present:
                        self.assertIn("--network\nnone\n", completed.stdout)
                        self.assertIn(":/usr/local/webots/projects:ro", completed.stdout)
                        self.assertIn(f":/workspace/worlds/{world}:ro", completed.stdout)
                    else:
                        self.assertNotIn("--network", completed.stdout)

    def test_ab_matrix_offline_preparation_fails_closed(self):
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            import run_crazyflie_ab_matrix as ab
            import run_crazyflie_b_edge_matrix as edge
            import run_crazyflie_first_obstacle as obstacle

        workflow = (WORKFLOWS / "ci-webots.yml").read_text(encoding="utf-8")
        for job, subject, entry, artifacts, launch_name in (
                ("crazyflie-ab-matrix", ab, "run_crazyflie_ab_matrix", "crazyflie-ab-matrix", "run_case"),
                ("crazyflie-b-edges", edge, "run_crazyflie_b_edge_matrix", "crazyflie-b-edge-matrix", "run_case"),
                ("first-collision-obstacle", obstacle, "run_crazyflie_first_obstacle", "crazyflie-first-obstacle", "run_world")):
            section = workflow.split(f"\n  {job}:\n", 1)[1]
            section = re.split(r"\n  [\w-]+:\n", section, maxsplit=1)[0]
            self.assertIn("key: r2025a-outcome-${{ runner.os }}-${{ hashFiles('tools/ci/runtime_v2_outcome_assets.lock.json') }}-v1", section)
            self.assertIn("WEBEEBLOCKS_OUTCOME_ASSET_CACHE: ${{ github.workspace }}/.ci-r2025a-outcome-assets", section)
            self.assertLess(section.index("uses: actions/cache@v4"), section.index(f"python3 tools/ci/{entry}.py"))
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                with patch.object(subject, "__file__", str(root / f"tools/ci/{entry}.py")), \
                        patch.object(subject, "prepare", side_effect=ValueError("asset integrity failure")) as preparation, \
                        patch.object(subject, launch_name) as launch:
                    self.assertEqual(subject.main(), 1)
                preparation.assert_called_once()
                launch.assert_not_called()
                self.assertIn("asset integrity failure", (root / "ci-artifacts" / artifacts / "failure.txt").read_text())

    def test_native_matrix_refuses_fatal_retirement(self):
        import shutil
        from types import SimpleNamespace
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]):
            import run_crazyflie_ab_matrix as ab
            import run_crazyflie_b_edge_matrix as edge
            import run_crazyflie_primitive_matrix as primitive

        square = ("WEBEEBLOCKS_CF_SQUARE_RESULT status=success legs=4 "
                  "error_xy=0.274758 yaw_error_deg=29.097133 altitude_min=-0.021244 "
                  "altitude_max=1.740371 total_s=34.816\n")
        forward = ("WEBEEBLOCKS_CF_PRIMITIVE_B status=success kind=forward command=0.50 "
                   "yaw_error_deg=0 primitive_s=4.352 residual_speed=0.025897 "
                   "residual_yaw_rate=0 residual_vz=-0.005049 residual_altitude_error=0.000275 "
                   "final_x=0.466593 final_y=0 final_z=1.014705 final_yaw=0 "
                   "longitudinal_error=-0.033407 lateral_error=0\n")
        arms = (
            (ab, "A-nominal", ab.BACKENDS["A"]["result"], square,
             lambda root, out: ab.run_case(root, out, root / "projects", "A", "nominal", 0.0, 0.0)),
            (ab, "B-yaw_plus_5", ab.BACKENDS["B"]["result"],
             square.replace("WEBEEBLOCKS_CF_SQUARE_RESULT", "WEBEEBLOCKS_CF_POSITION_RESULT"),
             lambda root, out: ab.run_case(root, out, root / "projects", "B", "yaw_plus_5", 0.0, 0.08726646259971647)),
            (edge, "F-0.50", edge.RESULT, forward,
             lambda root, out: edge.run_case(root, out, root / "projects", "F-0.50", "forward", "0.50")),
            (primitive, "A-S-ref", primitive.BACKENDS["A"]["square_result"], square,
             lambda root, out: primitive.run_case(root, out, root / "projects", "A", "S-ref", None, None)),
            (primitive, "B-T-short", primitive.BACKENDS["B"]["primitive_result"], forward,
             lambda root, out: primitive.run_case(root, out, root / "projects", "B", "T-short", "forward", "0.50")),
        )
        cases = (
            (0, "Terminating", True, True),
            (0, "WARNING: controller crashed", True, True),
            (0, "Segmentation fault", True, False),
            (0, 'Bus error "$webots_home/bin/webots-bin" "$@"', True, False),
            (139, "Terminating", True, False),
            (124, "Terminating", True, False),
            (0, "Terminating", False, False),
        )
        for subject, label, relative_result, line, execute in arms:
            for code, output, fresh, accepted in cases:
                with self.subTest(subject=subject.__name__, label=label, code=code,
                                  output=output, fresh=fresh), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    (root / "worlds").mkdir()
                    for world in ("crazyflie_square.wbt", "crazyflie_square_position.wbt"):
                        shutil.copyfile(ROOT / "worlds" / world, root / "worlds" / world)
                    out = root / "logs"
                    out.mkdir()
                    result = root / relative_result
                    result.parent.mkdir()
                    result.write_text(line, encoding="utf-8")  # Must not reuse stale success.

                    def run(command, **_kwargs):
                        self.assertEqual(command[0], "docker")
                        if subject in (ab, edge):
                            self.assertEqual(command[command.index("--network") + 1], "none")
                            self.assertIn(f"{root / 'projects'}:/usr/local/webots/projects:ro", command)
                            self.assertEqual(_kwargs["timeout"], 105)
                            self.assertIn("timeout -k 5s 90s", command[-1])
                        if subject is edge:
                            source = (root / edge.WORLD).read_text(encoding="utf-8")
                            generated = (root / "worlds" / f".ci-b-edge-{label}.wbt").read_text(encoding="utf-8")
                            self.assertEqual(generated.replace("webots://", "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/"),
                                             edge.render_world(source, "forward", "0.50", label))
                        if subject is ab:
                            backend = label[0]
                            initial_yaw = 0.0 if backend == "A" else 0.08726646259971647
                            source = (root / ab.BACKENDS[backend]["world"]).read_text(encoding="utf-8")
                            generated = (root / "worlds" / f".ci-ab-{label}.wbt").read_text(encoding="utf-8")
                            self.assertEqual(
                                generated.replace("webots://", "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/"),
                                ab.render_world(source, 0.0, initial_yaw, label.replace("-", " ", 1)),
                            )
                        self.assertFalse(result.exists())
                        if fresh:
                            result.write_text(line, encoding="utf-8")
                        return SimpleNamespace(returncode=code, stdout=output)

                    with patch.object(subject.subprocess, "run", side_effect=run) as launch:
                        if subject is edge:
                            row = execute(root, out)
                            self.assertEqual(row["termination"] == "SUCCESS", accepted)
                            if code == 0 and fresh and not accepted:
                                self.assertIn("native crash reported", row["detail"])
                        elif accepted:
                            self.assertIsInstance(execute(root, out), dict)
                        else:
                            with self.assertRaises(RuntimeError) as failure:
                                execute(root, out)
                            if code == 0 and fresh:
                                self.assertIn("native crash reported", str(failure.exception))
                        self.assertEqual(launch.call_count, 1)
                    self.assertEqual((out / (label + ".log")).read_text(encoding="utf-8"), output)


    def test_static_native_probes_refuse_fatal_retirement(self):
        # Actual runner admissions, not a second implementation of native
        # geometry/flight. Synthetic acquisition isolates the closed-log veto.
        import contextlib
        import io
        import shutil
        from types import SimpleNamespace
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), str(ROOT), *sys.path]):
            import test_grand_prix_u_pose as pose_fixture
            from tools.ci import run_grand_prix_u_deadline_native as deadline
            from tools.ci import run_grand_prix_u_geometry as geometry
            from tools.ci import run_grand_prix_v2_h_native as h
            from tools.ci import run_grand_prix_v2_contact_native as contact
            from tools.ci import run_grand_prix_v2_l_native as l
            from tools.ci import run_grand_prix_v2_matrix_native as matrix
            from tools.grand_prix.route_courses_v2 import reference_course

        self.assertIn("tools/ci/grand_prix_u_log_capture.py", matrix.MATRIX_INPUTS)
        layout = SimpleNamespace(identifier="synthetic", gates=[0])
        course = reference_course(0)
        route = dict(claim="native-cross-robot-range-transport-no-admission",
                     webots="R2025a", configuration=reference_course(5).identifier,
                     cases=[dict(phase=phase) for phase in
                            ("far", "near", "shifted", "invalid", "stale", "reset", "new-epoch")])
        geometry_record = dict(configuration=layout.identifier, claim="static-native-perception-only",
                               gates=[0], terminal=[0, 0, 0], timestep_ms=8)
        cases = (
            (0, "", True, True),
            (0, "WARNING: controller crashed\n", True, True),
            (0, "Segmentation fault\n", True, False),
            (0, 'Bus error "$webots_home/bin/webots-bin" "$@"\n', True, False),
            (0, "malloc(): corrupted top size\n", True, False),
            (139, "", True, False),
            (0, "ERROR: synthetic\n", True, False),
            (0, "", False, False),
        )
        for arm in ("deadline", "route", "pose", "geometry", "geometry-tcp", "H", "contact", "L"):
            for code, tail, fresh, accepted in cases:
                with self.subTest(arm=arm, code=code, tail=tail, fresh=fresh), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    (root / "worlds").mkdir()
                    shutil.copyfile(ROOT / "worlds/crazyflie_runtime_v2.wbt",
                                    root / "worlds/crazyflie_runtime_v2.wbt")
                    (root / "resources").mkdir()
                    (root / "resources/version.txt").write_text("R2025a\n")
                    (root / "bin").mkdir()
                    (root / "bin/webots-bin").write_bytes(b"synthetic executable")
                    (root / "webots").touch()
                    (root / "webots").chmod(0o755)
                    out = root / "out"
                    out.mkdir()

                    def evidence(env, stream, *, injected=tail):
                        if "GP_U_DEADLINE_OUT" in env:
                            path = Path(env["GP_U_DEADLINE_OUT"])
                            case = int(path.name.split("-")[1])
                            data = (f"GP_U_NATIVE_DEADLINE case={case} triggers={int(case != 0)} "
                                    f"trigger_ms={-1 if case == 0 else 210000} claim=time-fields-only")
                            text = data + "\n"
                        elif "GP_ROUTE_SAMPLE_OUT" in env:
                            path = Path(env["GP_ROUTE_SAMPLE_OUT"])
                            data = json.dumps(route, sort_keys=True)
                            text = "GP_ROUTE_SAMPLE_NATIVE " + data + "\n"
                        elif "GP_U_POSE_OUT" in env:
                            path = Path(env["GP_U_POSE_OUT"])
                            data = "GP_U_POSE_PASS case=land restores=1 reset_ok=1 claim=controlled-pose-composition"
                            text = "GP_U_DEADLINE time_ms=212048 command=LAND\n" + data + "\n"
                        elif "GP_U_GEOMETRY_OUT" in env:
                            path = Path(env["GP_U_GEOMETRY_OUT"])
                            data = json.dumps(geometry_record, sort_keys=True)
                            text = "GP_U_GEOMETRY " + data + "\n"
                        else:
                            key, prefix = next((key, prefix) for key, prefix in (
                                ("GP_V2_H_NATIVE_OUT", "GP_V2_H_NATIVE "),
                                ("GP_V2_CONTACT_OUT", "GP_V2_CONTACT_NATIVE "),
                                ("GP_V2_L_NATIVE_OUT", "GP_V2_L_NATIVE ")) if key in env)
                            path = Path(env[key])
                            data = json.dumps({"configuration": course.identifier}, sort_keys=True)
                            text = prefix + data + "\n"
                        if fresh:
                            path.write_text(data + "\n")
                        os.write(stream.fileno(), (text + injected).encode())

                    def run(command, **kwargs):
                        if command[0] == "make":
                            return SimpleNamespace(returncode=0)
                        evidence(kwargs["env"], kwargs["stdout"])
                        if code and kwargs.get("check"):
                            raise subprocess.CalledProcessError(code, command)
                        return SimpleNamespace(returncode=code)

                    class Process:
                        def __init__(self, _command, **kwargs):
                            self.returncode = None
                            if arm == "geometry-tcp":
                                os.write(kwargs["stdout"].fileno(), b"Waiting for local or remote connection\n")
                                # Preserve the existing narrow --tcp listener exception.
                                os.write(kwargs["stdout"].fileno(), b"ERROR: Cannot listen to the local server (server name = test QLocalServer::listen: Unknown error 1\n")
                            else:
                                evidence(kwargs["env"], kwargs["stdout"])
                        def poll(self):
                            return self.returncode
                        def wait(self, timeout=None):
                            self.returncode = code
                            return code
                        def kill(self):
                            self.returncode = -9
                        def terminate(self):
                            self.returncode = -15

                    with contextlib.ExitStack() as stack:
                        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                        for subject in (deadline, geometry, h, contact, l):
                            stack.enter_context(patch.object(subject, "ROOT", root))
                            stack.enter_context(patch.object(subject, "OUT", out))
                        stack.enter_context(patch.object(subprocess, "run", side_effect=run))
                        stack.enter_context(patch.object(subprocess, "Popen", side_effect=Process))
                        stack.enter_context(patch.object(deadline, "route_observation_scene", return_value="synthetic"))
                        stack.enter_context(patch.object(pose_fixture, "instrument"))
                        stack.enter_context(patch.object(pose_fixture, "CASES", ("land",)))
                        stack.enter_context(patch.object(pose_fixture, "FILE_PROBES", ()))
                        stack.enter_context(patch.object(geometry, "cases", return_value=[0]))
                        stack.enter_context(patch.object(geometry, "generate", return_value=layout))
                        stack.enter_context(patch.object(geometry, "world_text", return_value="synthetic"))
                        for subject in (h, contact, l):
                            stack.enter_context(patch.object(subject, "probe_scene", return_value="synthetic"))
                            stack.enter_context(patch.object(subject, "check_native"))
                        stack.enter_context(patch.object(h, "check_contacts"))
                        if arm == "deadline":
                            stack.enter_context(patch.object(deadline, "run_pose_native"))
                            stack.enter_context(patch.object(deadline, "run_route_observation_native"))
                            execute = lambda: deadline.run_native(root)
                        elif arm == "route":
                            execute = lambda: deadline.run_route_observation_native(root, {})
                        elif arm == "pose":
                            execute = lambda: deadline.run_pose_native(root, {})
                        elif arm.startswith("geometry"):
                            stack.enter_context(patch.object(h, "native_run"))
                            execute = lambda: geometry.run_native(root, tcp=arm == "geometry-tcp")
                        else:
                            subject = {"H": h, "contact": contact, "L": l}[arm]
                            execute = lambda: subject.native_run(root, [0])
                        if accepted:
                            execute()
                        else:
                            with self.assertRaises((RuntimeError, subprocess.CalledProcessError)) as failure:
                                execute()
                            if code == 0 and fresh and not tail.startswith("ERROR:"):
                                self.assertIn("native crash reported", str(failure.exception))
                    if arm in ("H", "contact", "L", "geometry", "geometry-tcp"):
                        self.assertEqual(bool(list(out.rglob("summary.json"))), accepted)


    def test_static_native_log_requires_inherited_writer_eof(self):
        # The direct launcher can exit 0 while a descendant retains stdout.
        # Release only after observing that exit; no timing race is required.
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from tools.ci.grand_prix_u_log_capture import NativeLogCapture, sealed_native_log
        import time
        launcher = """
import os, sys, time
from pathlib import Path
release = Path(sys.argv[1])
if os.fork() != 0:
    print("valid native record", flush=True)
    sys.exit(0)
deadline = time.monotonic() + 5
while not release.exists() and time.monotonic() < deadline:
    time.sleep(.01)
if release.exists():
    print(sys.argv[2], flush=True)
os._exit(0)
"""
        for tail in ("ordinary warning", "Segmentation fault", None):
            with self.subTest(tail=tail), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                log = root / "native.log"
                release = root / "release"
                capture = None
                original_finish = NativeLogCapture.finish

                def acquire():
                    nonlocal capture
                    with sealed_native_log(log) as capture:
                        subprocess.run([sys.executable, "-c", launcher, str(release),
                                        tail or "ordinary warning"], stdout=capture,
                                       stderr=subprocess.STDOUT, check=True, timeout=3)
                        self.assertFalse(release.exists())
                        if tail is not None:
                            release.touch()

                try:
                    if tail is None:
                        # Keep the actual EOF predicate; shorten only its test wait.
                        with patch.object(NativeLogCapture, "finish",
                                          lambda subject: original_finish(subject, timeout=.1)):
                            with self.assertRaisesRegex(RuntimeError, "descendants still hold pipe"):
                                acquire()
                    elif tail == "Segmentation fault":
                        with self.assertRaisesRegex(RuntimeError, "native crash reported"):
                            acquire()
                    else:
                        acquire()
                        self.assertIn(tail, log.read_text())
                finally:
                    release.touch()
                    if capture is not None:
                        original_finish(capture, timeout=5)

    def test_progression_native_retirement_requires_complete_matching_terminal_evidence(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from tools.ci.run_progression_sequence_mission import (
                native_completion, require_native_retirement, SEQUENCE_RETIREMENT_CONTROLLERS,
            )
        with patch.object(sys, "path", [str(ROOT / "tools/ci"), *sys.path]), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            events = root / "browser-events.jsonl"
            seal = root / "native-retirement.json"
            done = {"event": "PRECISE_MISSION_TEST_COMPLETE", "wall_ms": 42}
            row = json.dumps(done) + "\n"
            valid = dict(completion_event=done["event"], completion_wall_ms=42,
                         launcher_exit=0, owned_group_absent=True, stdout_eof=True,
                         no_escalation=True, claim="retirement-only-not-mission-pass")
            self.assertIsNone(native_completion(events))
            for pending in (row.rstrip(), row + '{"event":'):
                events.write_text(pending)
                self.assertIsNone(native_completion(events))
            for bad in (row + row, row + '{"event":"LATE"}\n',
                        '{"event":"ERROR"}\n' + row):
                events.write_text(bad)
                with self.assertRaises(RuntimeError):
                    native_completion(events)
            events.write_text(row)
            self.assertEqual(native_completion(events), done)
            with self.assertRaises(FileNotFoundError):
                require_native_retirement(root)
            seal.write_text(json.dumps(valid))
            with self.assertRaises(FileNotFoundError):
                require_native_retirement(root)
            log = root / "native-retirement.log"
            roles = ("crazyflie_classroom_v2", "crazyflie_runtime_v2", "progression_sequence_3d")
            self.assertEqual(SEQUENCE_RETIREMENT_CONTROLLERS, roles)
            nominal = "\n".join(f"INFO: {role}: Terminating." for role in roles)
            for control in (nominal, nominal + "\nWARNING: controller crashed.",
                            nominal + "\nWARNING: 'unrelated_controller' controller exited with status: 2."):
                log.write_text(control, encoding="utf-8")
                require_native_retirement(root)
            for role in roles:
                for status in (1, 2, 139):
                    with self.subTest(role=role, status=status):
                        log.write_text(nominal.replace(
                            f"INFO: {role}: Terminating.",
                            f"WARNING: '{role}' controller exited with status: {status}."
                        ), encoding="utf-8")
                        with self.assertRaisesRegex(RuntimeError, "unexpected native controller exit"):
                            require_native_retirement(root)
            log.write_text(nominal, encoding="utf-8")
            for key, bad in (("launcher_exit", 124), ("launcher_exit", False),
                             ("completion_wall_ms", 43), ("owned_group_absent", False),
                             ("stdout_eof", False), ("no_escalation", False),
                             ("claim", "mission-pass")):
                with self.subTest(key=key, bad=bad):
                    seal.write_text(json.dumps({**valid, key: bad}))
                    with self.assertRaises(RuntimeError):
                        require_native_retirement(root)

    def test_altitude_smoke_retirement_preserves_intended_native_refusal(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from tools.ci.run_progression_sequence_mission import (
                ALT_SMOKE_READY, ALT_SMOKE_FLIGHT, ALT_SMOKE_REFUSAL,
                ALT_SMOKE_EXIT2, altitude_smoke_observed, validate_altitude_smoke,
            )
        positive = "\n".join((ALT_SMOKE_READY, ALT_SMOKE_FLIGHT,
                              "WEBEEBLOCKS_ALTITUDE_ATTEMPT attempt=1"))
        negative = "\n".join((ALT_SMOKE_REFUSAL, "WARNING: " + ALT_SMOKE_EXIT2, ALT_SMOKE_FLIGHT))
        self.assertTrue(altitude_smoke_observed(positive, False))
        self.assertTrue(altitude_smoke_observed(negative, True))
        validate_altitude_smoke(positive, False)
        validate_altitude_smoke(negative, True)
        for transcript, is_negative in (
            (positive.replace(ALT_SMOKE_READY, ""), False),
            (positive.replace("WEBEEBLOCKS_ALTITUDE_ATTEMPT attempt=1", ""), False),
            (negative.replace(ALT_SMOKE_EXIT2, ""), True),
            (negative + ALT_SMOKE_READY, True),
            (negative + ALT_SMOKE_REFUSAL, True),
            (positive + "WEBEEBLOCKS_RUNTIME_V2 FATAL", False),
            (negative + "WEBEEBLOCKS_RUNTIME_V2 ERROR", True),
            (positive + "WEBEEBLOCKS_ALTITUDE_ERROR", False),
            (negative + "XIO:  fatal IO error", True),
            (negative + "\nWARNING: " + ALT_SMOKE_EXIT2, True),
            (negative + "\nWARNING: 'progression_altitude_v1' controller exited with status: 139.", True),
            (positive + "\nWARNING: 'progression_altitude_v1' controller exited with status: 139.", False),
            (negative + "\nWARNING: 'crazyflie_classroom_v2' controller exited with status: 139.", True),
            (positive + "\nWARNING: 'crazyflie_classroom_v2' controller exited with status: 139.", False),
            (negative + "\nWEBEEBLOCKS_ALTITUDE_FATAL other failure", True),
            (negative + "\nWEBEEBLOCKS_ALTITUDE_ATTEMPT attempt=1", True),
        ):
            with self.subTest(transcript=transcript, negative=is_negative):
                with self.assertRaises(RuntimeError):
                    validate_altitude_smoke(transcript, is_negative)

    def test_no_post_merge_push_trigger(self):
        for path in workflow_files():
            self.assertNotIn("  push:\n", path.read_text(encoding="utf-8"), path.name)

if __name__ == "__main__":
    unittest.main()
