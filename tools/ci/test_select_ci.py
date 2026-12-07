#!/usr/bin/env python3

import ast
from importlib.util import resolve_name
from pathlib import Path
import re
import unittest
from unittest import mock

from select_ci import git_changed_paths, select


ROOT = Path(__file__).resolve().parents[2]
REPO_REFERENCE = re.compile(
    r"\b(?:activities|controllers|docs|packaging|plugins|tools|worlds)/[a-zA-Z0-9_./-]+"
)


def windows_qualification_references(file: Path, text: str) -> set[Path]:
    """Collect repository inputs from the script forms used by the Windows jobs."""
    paths = {ROOT / ref for ref in REPO_REFERENCE.findall(text.replace('\\', "/"))}
    if file.suffix == ".ps1":
        paths.update(file.parent / name.replace('\\', "/") for name in re.findall(
            r"""Join-Path \$PSScriptRoot ['"]([^'"]+)['"]""", text, re.IGNORECASE
        ))
    if file.suffix == ".js":
        paths.update(file.parent / (name if Path(name).suffix else name + ".js")
                     for name in re.findall(r"""require\(['"](\.{1,2}/[^'"]+)['"]\)""", text))
    if file.suffix == ".py":
        package = ".".join(file.relative_to(ROOT).parent.parts)
        for node in ast.walk(ast.parse(text, filename=str(file))):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                module = resolve_name("." * node.level + (node.module or ""), package)
                modules = [module] + [f"{module}.{alias.name}" for alias in node.names]
            else:
                continue
            paths.update(ROOT / (module.replace(".", "/") + ".py") for module in modules)
    return {path.resolve() for path in paths
            if path.is_file() and path.resolve().is_relative_to(ROOT)}


class SelectCiTests(unittest.TestCase):
    def test_windows_qualification_commands_select_the_full_owner(self) -> None:
        workflow_path = ROOT / ".github/workflows/ci-runtime.yml"
        workflow = workflow_path.read_text(encoding="utf-8")
        for job in ("runtime-v2-windows-assets", "runtime-v2-windows-release"):
            section = workflow.split(f"\n  {job}:\n", 1)[1]
            section = re.split(r"\n  [a-z0-9-]+:\n", section, maxsplit=1)[0]
            pending = windows_qualification_references(workflow_path, section)
            self.assertTrue(pending, job)
            visited = set()
            while pending:
                file = pending.pop()
                if file in visited:
                    continue
                visited.add(file)
                path = file.relative_to(ROOT).as_posix()
                with self.subTest(job=job, path=path):
                    self.assertTrue(select([path]).full)
                if path.startswith("tools/") and file.suffix in (".ps1", ".py", ".js"):
                    pending.update(windows_qualification_references(
                        file, file.read_text(encoding="utf-8-sig")
                    ))

    def test_packaged_windows_sources_select_the_full_owner(self) -> None:
        for path in (
            "tools/grand_prix/step_wall_probe.py",
            "tools/classroom/compose_a4_outcome_broker.py",
            "controllers/grand_prix_route_evaluator/grand_prix_route_evaluator.py",
            "controllers/progression_altitude_v1/altitude_core.h",
            "plugins/robot_windows/blockly/webeeblocks/wwi_backend.js",
            "plugins/robot_windows/blockly/webeeblocks/future_copied_contract.js",
            "plugins/robot_windows/blockly_v2/main.css",
            "plugins/robot_windows/grand_prix_route_v2/fps_settings.js",
            "plugins/robot_windows/grand_prix_u/setup.js",
            "worlds/.crazyflie_runtime_v2.wbproj",
            "worlds/scenes/sequence-v1.wbo",
            "activities/grand-prix/02-grand-prix-u.wbb",
            "docs/GRAND_PRIX_A1_A8_WINDOWS_ACCEPTANCE.md",
            "packaging/windows/progression_launcher.c",
            "tools/ci/test_progression_native_launcher.py",
            "tools/ci/test_grand_prix_route_fps_ui.js",
            "tools/ci/grand_prix_route_windows_node_probe.js",
            "tools/ci/grand_prix_u_node_probe.js",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertTrue(selection.full)

    def test_shared_historical_sprites_select_full_product_owner(self) -> None:
        # The old SVG/PNG feed the modern generated vendor and the full-only
        # Windows release. Do not select Webots alone for a single-asset edit.
        for path in (
            "plugins/robot_windows/blockly/google-blockly-31ee4ea/media/sprites.svg",
            "plugins/robot_windows/blockly/google-blockly-31ee4ea/media/sprites.png",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertTrue(selection.full)
        # No wildcard expansion to the unrelated historical generator.
        historical = select([
            "plugins/robot_windows/blockly/google-blockly-31ee4ea/generators/python/camera.js"
        ])
        self.assertFalse(historical.runtime)
        self.assertTrue(historical.webots)
        self.assertFalse(historical.full)

    def test_generated_blockly_vendor_inputs_select_installed_windows_owner(self) -> None:
        # The release rebuilds the exact vendor before packaging it. A change
        # of any individual generator input must not skip the full-only job.
        for path in (
            "plugins/robot_windows/blockly_v2/package.json",
            "plugins/robot_windows/blockly_v2/package-lock.json",
            "plugins/robot_windows/blockly_v2/prepare_blockly_vendor.js",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertTrue(selection.full)
        # The project UI is copied by the classroom build; its README is not.
        self.assertTrue(select(["plugins/robot_windows/blockly_v2/project_ui.js"]).full)
        self.assertFalse(select(["plugins/robot_windows/blockly_v2/README.md"]).full)

    def test_native_pause_wwi_inputs_keep_the_runtime_owner(self) -> None:
        for path in (
            "controllers/ci_webots_pause_wwi/ci_webots_pause_wwi.py",
            "worlds/ci_webots_pause_wwi.wbt",
            "plugins/robot_windows/ci_webots_pause_wwi/ci_webots_pause_wwi.html",
            "tools/ci/run_webots_pause_wwi_probe.py",
            "tools/ci/pause_wwi_evidence.py",
            "tools/ci/test_pause_wwi_evidence.py",
        ):
            with self.subTest(path=path):
                result = select([path])
                self.assertTrue(result.runtime, "native PAUSE/WWI owner skipped")
                self.assertTrue(result.webots, "historical coverage lost")
                self.assertFalse(result.full)
        self.assertFalse(select(["controllers/unrelated_probe/probe.py"]).runtime)

    def test_documentation_only(self) -> None:
        result = select(["docs/DEVELOPMENT.md", "README.md"])
        self.assertFalse(result.runtime)
        self.assertFalse(result.webots)
        self.assertFalse(result.full)

    def test_runtime_only(self) -> None:
        result = select(["tools/ci/test_runtime_v2_trace_land.py"])
        self.assertTrue(result.runtime)
        self.assertFalse(result.webots)
        self.assertFalse(result.full)

    def test_moved_product_definitions_keep_both_owning_suites(self) -> None:
        selection = select(["plugins/robot_windows/blockly/webeeblocks/crazyflie_v2.js"])
        self.assertTrue(selection.runtime)  # actual Blockly registration and UI
        self.assertTrue(selection.webots)  # preserve historical Webots coverage
        self.assertTrue(selection.full)  # also packaged in the Windows classroom archive

    def test_physical_host_activation_regression_routes_to_runtime(self) -> None:
        result = select(["tools/ci/test_physical_host_activation.py"])
        self.assertTrue(result.runtime)
        self.assertFalse(result.webots)
        self.assertFalse(result.full)

    def test_physical_test_and_fixture_edits_keep_prior_suites_and_run_their_oracles(self) -> None:
        for path in (
            "tools/ci/test_physical_fail_554.py",
            "tools/ci/fixtures/physical_fail_554_ast.json",
            "tools/ci/test_dynamic_physical_run.py",
            "tools/ci/test_production_takeoff_run.py",
            "tools/ci/test_teacher_run_authorization.py",
        ):
            with self.subTest(path=path):
                result = select([path])
                self.assertTrue(result.runtime)
                self.assertTrue(result.webots)  # retain the previous selection too

    def test_sequence_land_diagnostic_selects_its_runtime_shards(self) -> None:
        for path in (
            "tools/ci/run_progression_sequence_mission.py",
            "tools/ci/test_progression_land_instrumentation.py",
            "plugins/robot_windows/sequence_probe/sequence_probe.js",
            "tools/ci/test_progression_sequence_contract.js",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)  # preserve prior coverage
                self.assertFalse(selection.full)

    def test_land_contact_native_inputs_keep_the_runtime_oracle(self) -> None:
        # The regression is run inside the Runtime progression/neutral-start
        # jobs, not the historical Webots-only jobs. Each dependency can be
        # edited by itself, without an accompanying runtime_v2* source change.
        for path in (
            "tools/ci/run_land_contact_regression.py",
            "tools/ci/fixtures/land_contact_driver.c",
            "worlds/protos/QualificationCrazyflieR2025a.proto",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime, "native LAND owner skipped")
                self.assertTrue(selection.webots, "existing Webots coverage lost")
                self.assertFalse(selection.full, "unnecessary full gate")
        # The shared PID also enters all three packaged flight pilots.
        for extension in ("c", "h"):
            self.assertTrue(select([f"controllers/crazyflie_square/pid_controller.{extension}"]).full)
        # Preserve scoped CI for the unrelated original legacy controller.
        legacy = select(["controllers/crazyflie_square/crazyflie_square.c"])
        self.assertFalse(legacy.runtime)
        self.assertTrue(legacy.webots)
        self.assertFalse(legacy.full)

    def test_land_contact_forensics_selects_own_runtime_preflight(self) -> None:
        paths = (
            "tools/ci/land_contact_summary.py",
            "tools/ci/test_land_contact_summary.py",
        )
        for path in paths:
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)  # preserve prior coverage
                self.assertFalse(selection.full)

        combined = select(list(paths))
        self.assertEqual(combined.outputs()["runtime"], "true")
        self.assertEqual(combined.outputs()["webots"], "true")

    def test_activity6_native_inputs_run_own_runtime_progression_shard(self) -> None:
        # Shard 4 runs the native combined-decisions Activity 6 mission.
        # Each changed source or regression test must select that real oracle.
        paths = (
            "tools/ci/run_progression_combined_decisions_mission.py",
            "tools/ci/test_progression_combined_decisions_contract.js",
            "tools/ci/test_activity6_setup_phase.py",
        )
        for path in paths:
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertFalse(selection.full)

        # Exact proposed #693 diff must not produce a Webots-only green Gate.
        combined = select([
            "tools/ci/run_progression_combined_decisions_mission.py",
            "tools/ci/test_activity6_setup_phase.py",
        ])
        self.assertTrue(combined.runtime)
        self.assertTrue(combined.webots)

    def test_native_progression_edits_run_the_real_runtime_oracles(self) -> None:
        # The Webots-only legacy match must not silently skip shard 1/2/3/4
        # or the activity-outcome oracle executed by Runtime's core harness.
        paths = (
            "tools/ci/run_classroom_neutral_start.py",
            "tools/ci/run_classroom_decision_h_pupil.py",
            "tools/ci/run_classroom_decision_h_blind.py",
            "tools/ci/run_progression_repeat_mission.py",
            "tools/ci/run_progression_simple_decision_mission.py",
            "tools/ci/run_progression_reactive_mission.py",
            "tools/ci/run_progression_memory_mission.py",
            "tools/ci/run_progression_memory_overwrite.py",
            "tools/ci/test_runtime_activity_outcome.js",
        )
        for path in paths:
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertFalse(selection.full)

        # A newly added progression runner/contract must retain its native
        # coverage without manually adding a selector exception.
        for path in (
            "tools/ci/run_progression_new_mission.py",
            "tools/ci/test_progression_new_contract.js",
        ):
            with self.subTest(future_path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertFalse(selection.full)

        combined = select(["docs/DEVELOPMENT.md", *paths])
        self.assertTrue(combined.runtime)
        self.assertTrue(combined.webots)
        self.assertFalse(combined.full)

        # Increasing native coverage must not turn documentation-only or
        # unrelated legacy Webots-only changes into mandatory Runtime.
        self.assertFalse(select(["docs/DEVELOPMENT.md"]).runtime)
        self.assertFalse(select(["controllers/crazyflie_square/crazyflie_square.c"]).runtime)

    def test_shared_wwi_event_server_edits_run_own_runtime_jobs(self) -> None:
        # Directly invoked by ci-runtime.yml's native browser/observability
        # jobs, not just by ci-webots.yml. Editing it alone must run Runtime.
        selection = select(["tools/ci/runtime_wwi_event_server.py"])
        self.assertTrue(selection.runtime)
        self.assertTrue(selection.webots)
        self.assertFalse(selection.full)

    def test_native_file_broker_protocol_oracles_select_their_runtime_owner(self) -> None:
        for path in (
            "tools/ci/test_firefox_file_broker.cpp",
            "tools/ci/test_runtime_v2_file_broker_native.py",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime, "native file parser probe skipped")
                self.assertTrue(selection.webots, "historical Webots coverage lost")
                self.assertFalse(selection.full, "native Qt-free parser has a scoped owner")

    def test_outcome_startup_observer_selects_its_runtime_preflight(self) -> None:
        for path in (
            "tools/ci/observe_outcome_startup.py",
            "tools/ci/test_outcome_startup_observer.py",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertFalse(selection.full)

    def test_autonomous_reset_probe_changes_select_the_real_runtime_oracle(self) -> None:
        for path in (
            "tools/ci/run_progression_autonomous_mission.py",
            "tools/ci/test_progression_autonomous_contract.js",
            "tools/ci/fixtures/autonomous_reset_observer.py",
            "tools/ci/reset_native_summary.py",
            "tools/ci/test_reset_native_summary.py",
            "tools/ci/reset_post_teleport.py",
            "tools/ci/test_reset_post_teleport.py",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)  # existing Webots evidence retained
                self.assertFalse(selection.full)

    def test_grand_prix_runtime_inputs_keep_both_suites(self) -> None:
        # The actual native grand-prix-prototype job is defined in ci-runtime.yml.
        # Generic tools/ci patterns previously ran Webots only and skipped it.
        for path in (
            "tools/ci/run_grand_prix_u_prototype.py",
            "tools/ci/webots_startup_diagnostics.py",
            "tools/ci/test_webots_startup_diagnostics.py",
            "tools/ci/test_grand_prix_u_timeout_probe.py",
            "tools/ci/test_grand_prix_evaluator_bootstrap.py",
            "controllers/grand_prix_route_observation_probe/grand_prix_route_observation_probe.cpp",
            "controllers/grand_prix_route_observation_reader/grand_prix_route_observation_reader.py",
            "controllers/grand_prix_v2_contact_probe/grand_prix_v2_contact_probe.py",
            "controllers/grand_prix_route_publisher_probe/grand_prix_route_publisher_probe.cpp",
            "tools/ci/fixtures/gp_route_evaluator_probe.py",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertFalse(selection.full)

    def test_grand_prix_u_controller_and_evaluator_require_full_windows_gate(self) -> None:
        # These sources are compiled/consumed by ci-runtime.yml's native
        # grand-prix-prototype. The Windows release/composition job is
        # additionally gated by inputs.full; Webots-only is insufficient.
        for path in (
            "controllers/grand_prix_u_flight/Makefile",
            "controllers/grand_prix_u_flight/grand_prix_u_deadline.cpp",
            "controllers/grand_prix_u_flight/new_native_probe.c",
            "controllers/grand_prix_route_flight/Makefile",
            "controllers/grand_prix_route_flight/runtime.ini",
            "controllers/grand_prix_u_evaluator/grand_prix_u_evaluator.py",
            "controllers/grand_prix_u_evaluator/new_oracle.py",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertTrue(selection.full)

        # Keep the existing scoped path for the native test scripts and do
        # not expand unrelated historical controllers into full CI.
        scoped = select(["tools/ci/test_grand_prix_u_timeout_probe.py"])
        self.assertTrue(scoped.runtime)
        self.assertTrue(scoped.webots)
        self.assertFalse(scoped.full)
        legacy = select(["controllers/crazyflie_square/crazyflie_square.c"])
        self.assertFalse(legacy.runtime)
        self.assertTrue(legacy.webots)
        self.assertFalse(legacy.full)

    def test_windows_u_cleanup_runner_and_tests_cannot_skip_installed_campaign(self) -> None:
        # Installed Windows U campaign is behind inputs.full in ci-runtime.yml.
        # A single-script edit must still exercise that full owner.
        for path in (
            "tools/ci/run_grand_prix_windows_native.py",
            "tools/ci/test_grand_prix_windows_native.py",
        ):
            with self.subTest(path=path):
                selected = select([path])
                self.assertTrue(selected.runtime)
                self.assertTrue(selected.webots)
                self.assertTrue(selected.full, "Windows U native job would be skipped")
                self.assertEqual(selected.outputs()["full"], "true")

        # No blanket escalation of unrelated Grand Prix tests or documentation.
        for path in ("tools/ci/test_grand_prix_u_timeout_probe.py",
                     "docs/ROADMAP.md"):
            self.assertFalse(select([path]).full)

    def test_native_windows_gp_u_fixtures_require_full_release_validation(self) -> None:
        # The Windows-only composed C/C++ test lives behind inputs.full.
        # Running just the partial Runtime suite silently skips that job.
        for path in (
            "tools/ci/fixtures/gp_u_pose_driver.cpp",
            "tools/ci/fixtures/gp_u_pose_webots.h",
            "tools/ci/fixtures/gp_u_file_provider.hpp",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertTrue(selection.full)

    def test_visual_inputs_select_runtime(self) -> None:
        # Their native validators live in ci-runtime.yml.
        for path in (
            "controllers/color_led_visual_probe/color_led_visual_probe.py",
            "tools/ci/prepare_color_led_visual_render.py",
            "tools/ci/check_color_led_visual_render.py",
            "tools/ci/test_color_led_deck_visual.py",
        ):
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertFalse(selection.full)

    def test_shared_runtime_backend(self) -> None:
        result = select(["controllers/crazyflie_runtime_v2/controller.c"])
        self.assertTrue(result.runtime)
        self.assertTrue(result.webots)
        self.assertTrue(result.full)

    def test_product_blockly_definition_test_keeps_its_runtime_owner(self) -> None:
        # #721 introduced this test in Runtime student-ui. A generic tools/ci/**
        # edit previously selected Webots alone and skipped the actual oracle.
        result = select(["tools/ci/test_blockly_v2_product_definitions.js"])
        self.assertTrue(result.runtime)
        self.assertTrue(result.webots)  # preserve existing Webots coverage
        self.assertFalse(result.full)

    def test_runtime_core_transitive_oracles_keep_their_owner(self) -> None:
        # These tests are consumed through nested subprocess/require calls of
        # run_runtime_v2_core_harness.py. An edit must still run Runtime core,
        # in addition to the Webots selection they had before this fix.
        paths = (
            "tools/ci/test_runtime_mission_failure.js",
            "tools/ci/test_runtime_outcome_settling.js",
            "tools/ci/test_runtime_mission_broker.py",
            "tools/ci/test_simulation_clock.py",
            "tools/ci/test_teacher_decision_channel.py",
            "tools/ci/test_post_reset_teacher_decision.py",
            "tools/ci/test_post_reset_capability_bridge.py",
            "tools/ci/test_front_range_diagnostic.py",
        )
        for path in paths:
            with self.subTest(path=path):
                selection = select([path])
                self.assertTrue(selection.runtime)
                self.assertTrue(selection.webots)
                self.assertFalse(selection.full)
        unrelated = select(["tools/ci/an_unrelated_probe.py"])
        self.assertFalse(unrelated.runtime)
        self.assertTrue(unrelated.webots)
        self.assertFalse(unrelated.full)

    def test_runtime_v2_student_ui_experiment_routes_to_runtime(self) -> None:
        result = select(["experiments/runtime-v2-student-ui/probe.py"])
        self.assertTrue(result.runtime)
        self.assertTrue(result.webots)
        self.assertFalse(result.full)

    def test_windows_packaging_change_is_full(self) -> None:
        result = select(["packaging/windows/Launch-WebeeBlocks.ps1"])
        self.assertTrue(result.runtime)
        self.assertTrue(result.webots)
        self.assertTrue(result.full)

    def test_legacy_webots_only(self) -> None:
        result = select(["controllers/crazyflie_square/crazyflie_square.c"])
        self.assertFalse(result.runtime)
        self.assertTrue(result.webots)

    def test_workflow_change_is_full(self) -> None:
        result = select([".github/workflows/ci.yml"])
        self.assertTrue(result.runtime)
        self.assertTrue(result.webots)
        self.assertTrue(result.full)

    def test_repository_hygiene_contract_change_is_full(self) -> None:
        result = select(["tools/ci/test_repository_hygiene.py"])
        self.assertTrue(result.runtime)
        self.assertTrue(result.webots)
        self.assertTrue(result.full)

    def test_windows_release_contract_change_is_full(self) -> None:
        result = select(["tools/ci/test_windows_release_contract.py"])
        self.assertTrue(result.runtime)
        self.assertTrue(result.webots)
        self.assertTrue(result.full)

    def test_unknown_is_fail_safe_full(self) -> None:
        result = select(["activities/new_activity.json"])
        self.assertTrue(result.runtime)
        self.assertTrue(result.webots)
        self.assertTrue(result.full)

    def test_empty_diff_is_full(self) -> None:
        result = select([])
        self.assertTrue(result.full)

    def test_explicit_full_is_full(self) -> None:
        result = select(["README.md"], force_full=True)
        self.assertTrue(result.runtime)
        self.assertTrue(result.webots)
        self.assertTrue(result.full)

    @mock.patch("select_ci.subprocess.run")
    def test_git_diff_keeps_deletion_and_both_rename_sides(
        self, run: mock.Mock
    ) -> None:
        run.return_value.stdout = (
            "controllers/removed_controller.c\n"
            "plugins/robot_windows/blockly_v2/moved_controller.c\n"
        )

        paths = git_changed_paths("base-sha", "head-sha")
        self.assertEqual(
            paths,
            [
                "controllers/removed_controller.c",
                "plugins/robot_windows/blockly_v2/moved_controller.c",
            ],
        )
        selection = select(paths)
        self.assertTrue(selection.runtime)
        self.assertTrue(selection.webots)
        run.assert_called_once_with(
            [
                "git",
                "diff",
                "--name-only",
                "--no-renames",
                "base-sha...head-sha",
            ],
            check=True,
            capture_output=True,
            text=True,
        )


if __name__ == "__main__":
    unittest.main()
