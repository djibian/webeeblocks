#!/usr/bin/env python3
"""Keep CI-only LAND diagnostics valid on every independently repeated request."""
from pathlib import Path
import hashlib
import unittest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.ci.run_progression_sequence_mission import ROOT, instrument_position, native_context, prepare_progression_world, WEBOTS_IMAGE

SOURCE = ROOT / "controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c"


class LandInstrumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = SOURCE.read_text(encoding="utf-8")
        cls.instrumented = instrument_position(cls.original)

    def test_request_bound_sample_clock(self):
        # Global declaration plus per-LAND reset: every new LAND logs its first
        # commanded motor sample, including subsequent runs after RESET.
        self.assertEqual(self.instrumented.count("sequence_ci_land_samples = 0;"), 2)
        self.assertIn("sequence_ci_land_samples % 16 == 0", self.instrumented)
        self.assertIn("++sequence_ci_land_samples;", self.instrumented)
        self.assertEqual(self.instrumented.count("sequence_ci_land_step_samples = 0;"), 2)
        self.assertIn(
            "command = CMD_LAND;\n"
            "        sequence_ci_land_samples = 0;\n"
            "        sequence_ci_land_step_samples = 0;\n"
            "        stable_since = -1.0;",
            self.instrumented,
        )

    def test_observation_after_all_four_unchanged_motor_calls(self):
        p = self.instrumented
        self.assertLess(p.index("wb_motor_set_velocity(m4, motor_power(power.m4));"),
                        p.index("WEBEEBLOCKS_SEQUENCE_CI_LAND id="))
        self.assertIn("motor1=%.9f motor2=%.9f motor3=%.9f motor4=%.9f", p)
        self.assertIn("if (command == CMD_LAND &&", p)
        self.assertIn('sequence_ci_position("land-stop"', p)

    def test_native_supervisor_contact_observations_are_request_bound(self):
        p = self.instrumented
        self.assertIn(
            "WbContactPoint *points = wb_supervisor_node_get_contact_points(self, true, &contact_count);",
            p,
        )
        self.assertIn("wb_supervisor_node_get_velocity(self)", p)
        self.assertIn("double velocity[6] = {NAN, NAN, NAN, NAN, NAN, NAN};", p)
        self.assertLess(
            p.index("velocity[i] = observed_velocity[i];"),
            p.index("WbContactPoint *points = wb_supervisor_node_get_contact_points(self"),
        )
        self.assertIn("isfinite(points[i].point[axis])", p)
        self.assertIn("contact_count < 6 ? contact_count : 6", p)
        self.assertIn("status=%s contacts=%d shown=%d", p)
        self.assertEqual(p.count("sequence_ci_native_land(active_id, now, self_node);"), 1)
        self.assertIn(
            "sequence_ci_native_land(active_id, now, self_node);\n"
            '        printf("WEBEEBLOCKS_SEQUENCE_CI_LAND_POST_CONTACT id=%d t=%.9f',
            p,
        )
        self.assertLess(
            p.index("sequence_ci_native_land(active_id, now, self_node);"),
            p.index("WEBEEBLOCKS_SEQUENCE_CI_LAND_POST_CONTACT id="),
        )
        self.assertLess(
            p.index("WEBEEBLOCKS_SEQUENCE_CI_LAND_POST_CONTACT id="),
            p.index("      if (command == CMD_LAND)\n"
                    "        ++sequence_ci_land_samples;"),
        )
        self.assertLess(
            p.index("wb_motor_set_velocity(m4, motor_power(power.m4));"),
            p.index("sequence_ci_native_land(active_id, now, self_node);"),
        )
        helper = p.split("static void sequence_ci_native_land(", 1)[1].split(
            "int main(void) {", 1
        )[0]
        for forbidden in ("wb_robot_step(", "wb_motor_set_velocity(", "wb_supervisor_node_set_"):
            self.assertNotIn(forbidden, helper)

    def test_ci_move_dual_clock_observation(self):
        # Wall-clock and simulated progress must be recorded for the same
        # native request, without changing the student's action timeout.
        p = self.instrumented
        self.assertIn("#include <sys/time.h>", p)
        self.assertIn("gettimeofday(&tv, NULL)", p)
        self.assertIn("WEBEEBLOCKS_SEQUENCE_CI_MOVE id=%d sim=%.9f elapsed_sim=%.9f wall_ms=%lld", p)
        self.assertIn("sequence_ci_move_samples++ % 128 == 0", p)
        self.assertIn("sequence_ci_move_samples = 0;", p)
        self.assertEqual(p.count("WEBEEBLOCKS_SEQUENCE_CI_MOVE id="), 1)
        self.assertLess(
            p.index("WEBEEBLOCKS_SEQUENCE_CI_MOVE id="),
            p.index("if (command != CMD_IDLE && command != CMD_RESET &&"),
        )
        self.assertIn("now - action_start, sequence_ci_wall_ms()", p)
        self.assertNotIn("WEBEEBLOCKS_SEQUENCE_CI_MOVE", self.original)
        self.assertEqual(self.original.count("#define ACTION_TIMEOUT 25.0"), 1)
        self.assertEqual(p.count("#define ACTION_TIMEOUT 25.0"), 1)

    def test_move_monotonic_observation_discriminates_clock_adjustment(self):
        # Supplemental native source observation only: both clocks are sampled
        # in the same existing MOVE logging branch; deadlines are unchanged.
        p = self.instrumented
        self.assertIn("#include <time.h>", p)
        self.assertEqual(p.count("clock_gettime(CLOCK_MONOTONIC, &ts)"), 1)
        self.assertIn("static long long sequence_ci_monotonic_ms(void)", p)
        self.assertIn("return -1;  // Unavailable observation", p)
        self.assertIn(
            "WEBEEBLOCKS_SEQUENCE_CI_MOVE id=%d sim=%.9f elapsed_sim=%.9f "
            "wall_ms=%lld monotonic_ms=%lld x=%.9f", p,
        )
        self.assertEqual(p.count("WEBEEBLOCKS_SEQUENCE_CI_MOVE id="), 1)
        self.assertIn(
            "active_id, now, now - action_start, sequence_ci_wall_ms(), "
            "sequence_ci_monotonic_ms(), x, y, z,", p,
        )
        # A second monotonic sample explicitly witnesses the first native
        # Webots step *after* a LAND contact read, not a new timeout.
        self.assertEqual(p.count("sequence_ci_monotonic_ms()"), 2)
        self.assertEqual(p.count("sequence_ci_move_samples++ % 128 == 0"), 1)
        self.assertNotIn("sequence_ci_monotonic_ms", self.original)
        self.assertEqual(p.count("#define ACTION_TIMEOUT 25.0"), 1)
        self.assertEqual(self.original.count("#define ACTION_TIMEOUT 25.0"), 1)

    def test_land_contact_vs_step_witness_is_bounded_and_read_only(self):
        p = self.instrumented
        self.assertEqual(p.count("WEBEEBLOCKS_SEQUENCE_CI_LAND_POST_CONTACT id="), 1)
        self.assertEqual(p.count("WEBEEBLOCKS_SEQUENCE_CI_LAND_NEXT_STEP id="), 1)
        self.assertIn("sequence_ci_land_step_samples++ % 32 == 0", p)
        self.assertIn("if (command == CMD_LAND && sequence_ci_land_step_samples++", p)
        self.assertIn("active_id, now, sequence_ci_wall_ms(), sequence_ci_monotonic_ms()", p)
        self.assertLess(
            p.index("WEBEEBLOCKS_SEQUENCE_CI_LAND_NEXT_STEP id="),
            p.index("if (command != CMD_IDLE && command != CMD_RESET &&"),
        )
        self.assertNotIn("WEBEEBLOCKS_SEQUENCE_CI_LAND_POST_CONTACT", self.original)
        self.assertNotIn("WEBEEBLOCKS_SEQUENCE_CI_LAND_NEXT_STEP", self.original)
        self.assertEqual(p.count("#define ACTION_TIMEOUT 25.0"), 1)
        self.assertEqual(p.count("#define RESET_TIMEOUT 5.0"), 1)

    def test_move_probe_guard_fails_closed(self):
        # Exercise both exact native entry forms, not only the old raw anchor.
        route_entry = "        command = CMD_MOVE;\n#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n        printf(\"GP_HORIZONTAL_START id=%d t=%.9f x=%.9f y=%.9f gx=%.9f gy=%.9f yaw=%.9f speed=%.9f vx=%.9f vy=%.9f\\n\",\n               active_id, now, x, y, target_x, target_y, yaw, move_speed_limit, vx_global, vy_global);\n        fflush(stdout);\n#endif\n        stable_since = -1.0;"
        legacy_entry = "        command = CMD_MOVE;\n        stable_since = -1.0;"
        self.assertEqual(self.original.count(route_entry), 1)
        legacy = self.original.replace(route_entry, legacy_entry, 1)
        expected = "        sequence_ci_move_samples = 0;\n        stable_since = -1.0;"
        self.assertIn(route_entry.replace("        stable_since = -1.0;", expected),
                      self.instrumented)
        self.assertIn(legacy_entry.replace("        stable_since = -1.0;", expected),
                      instrument_position(legacy))
        mutations = (
            self.original.replace(route_entry, route_entry.replace("stable_since = -1.0;", "stable_since = 1.0;"), 1),
            self.original.replace(route_entry, route_entry.replace("WEBEEBLOCKS_GP_ROUTE_COMPOSITION", "UNKNOWN_ROUTE"), 1),
            self.original.replace(route_entry, route_entry.replace("GP_HORIZONTAL_START", "GP_HORIZONTAL_CHANGED"), 1),
            self.original + "\n        command = CMD_MOVE;\n",
            self.original + "\n" + legacy_entry,
            self.original + "\n" + route_entry,
            legacy.replace(legacy_entry, legacy_entry.replace("stable_since = -1.0;", "stable_since = 1.0;"), 1),
        )
        for changed in mutations:
            self.assertNotEqual(changed, self.original)
            with self.assertRaisesRegex(ValueError, "ambiguous sequence position instrumentation"):
                instrument_position(changed)
        with self.assertRaisesRegex(ValueError, "sequence position instrumentation already present"):
            instrument_position(self.instrumented)

    def test_guard_fails_closed_if_land_entry_changes(self):
        changed = self.original.replace(
            "        command = CMD_LAND;\n        stable_since = -1.0;",
            "        command = CMD_LAND;\n        stable_since = 0.0;",
            1,
        )
        self.assertNotEqual(changed, self.original)
        with self.assertRaisesRegex(ValueError, "ambiguous sequence position instrumentation"):
            instrument_position(changed)

    def test_optional_real_sequence_step_timing_preserves_existing_mission(self):
        from tools.ci.run_progression_sequence_mission import instrument_sequence_step
        import importlib.util

        existing = self.instrumented
        self.assertEqual(instrument_sequence_step(existing, selected="0"), existing)
        timed = instrument_sequence_step(existing, selected="1")
        self.assertEqual(timed.count("while (reset_ci_timed_robot_step(step) != -1)"), 1)
        self.assertEqual(timed.count("while (wb_robot_step(step) != -1 &&"), 1)
        self.assertEqual(timed.count("wb_robot_step(step_ms);"), 1)
        self.assertIn("CLOCK_MONOTONIC", timed)
        self.assertIn("WEBEEBLOCKS_RESET_CI_SLOW_STEP", timed)
        self.assertIn("WEBEEBLOCKS_RESET_CI_STEP_BATCH", timed)
        self.assertNotIn("RESET_PHASE_SAMPLE", timed)
        self.assertNotIn("RESET_PHASE_BEGIN", timed)
        for deadline in ("#define ACTION_TIMEOUT 25.0", "#define RESET_TIMEOUT 5.0",
                         "#define RESET_WINDOW 0.25"):
            self.assertEqual(timed.count(deadline), existing.count(deadline))
        self.assertEqual(self.original, SOURCE.read_text(encoding="utf-8"))
        with self.assertRaisesRegex(ValueError, "invalid native sequence step timing"):
            instrument_sequence_step(existing, selected="true")
        with self.assertRaisesRegex(ValueError, "unrecognized native step call"):
            instrument_sequence_step(timed, selected="1")

        # The existing full autonomous instrument must retain its RESET logs.
        path = ROOT / "experiments/runtime-reset-phase/instrument.py"
        spec = importlib.util.spec_from_file_location("step_and_reset_probe", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        both = module.instrument(self.original)
        self.assertIn("RESET_PHASE_SAMPLE", both)
        self.assertIn("WEBEEBLOCKS_RESET_CI_STEP_BATCH", both)

    def test_diagnostic_is_not_a_source_mutation(self):
        self.assertEqual(self.original, SOURCE.read_text(encoding="utf-8"))
        self.assertEqual(self.original.count("WEBEEBLOCKS_SEQUENCE_CI_LAND"), 0)


class SharedNativeRegressionTests(unittest.TestCase):
    def test_shell_commands_keep_all_cases_and_propagate_first_failure(self):
        import subprocess
        from tools.ci.run_progression_sequence_mission import shared_native_regression_commands

        commands = shared_native_regression_commands(None)
        stub = 'python3() { printf "%s\\n" "$*"; return "${STUB_EXIT:-0}"; }\n'
        successful = subprocess.run(["bash", "-ec", stub + commands],
                                    text=True, capture_output=True, check=True)
        lines = successful.stdout.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("/land-contact-regression", lines[0])
        self.assertIn("--case airborne-idle", lines[1])
        self.assertIn("--case idle-stop", lines[2])
        for line in lines:
            self.assertIn("run_land_contact_regression.py --home", line.replace(
                "--case airborne-idle ", "").replace("--case idle-stop ", ""))
        failed = subprocess.run(["bash", "-ec", "STUB_EXIT=17\n" + stub + commands],
                                text=True, capture_output=True)
        self.assertEqual(failed.returncode, 17)
        self.assertEqual(len(failed.stdout.splitlines()), 1)
        sha = "a" * 40
        delegated = subprocess.run(["bash", "-ec", stub + shared_native_regression_commands(sha)],
                                   text=True, capture_output=True, check=True)
        self.assertEqual(delegated.stdout.splitlines(), [
            "DELEGATED, NOT_EXECUTED: shared native LAND, airborne-idle, idle-stop; required shard 0; " + sha
        ])
        with self.assertRaises(ValueError):
            shared_native_regression_commands("invalid")


class NativeContextTests(unittest.TestCase):
    """Inputs are reproducible; identical contact dynamics are not asserted."""

    def setUp(self):
        self.source = (
            'EXTERNPROTO "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/projects/robots/bitcraze/crazyflie/protos/Crazyflie.proto"\n'
            'EXTERNPROTO "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/projects/objects/backgrounds/protos/TexturedBackground.proto"\n'
            'EXTERNPROTO "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/projects/objects/backgrounds/protos/TexturedBackgroundLight.proto"\n'
            'EXTERNPROTO "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/projects/objects/floors/protos/Floor.proto"\n'
            'WorldInfo { basicTimeStep 8 }\n'
            'Robot { window "blockly_v2" }\n'
            'Robot {\n'
            '  name "Crazyflie WebeeBlocks"\n'
            '  controller "crazyflie_runtime_v2"\n'
            '}\n'
        )

    def test_neutral_world_source_and_prepared_digests_are_distinct(self):
        prepared = prepare_progression_world(self.source, neutral=True)
        context = native_context('crazyflie_classroom_start.wbt', self.source, prepared, neutral=True)
        sha = lambda s: hashlib.sha256(s.encode('utf-8')).hexdigest()
        self.assertEqual(context['world_source_sha256'], sha(self.source))
        self.assertEqual(context['prepared_world_sha256'], sha(prepared))
        self.assertNotEqual(context['world_source_sha256'], context['prepared_world_sha256'])
        self.assertEqual(context['world_source_path'], 'worlds/crazyflie_classroom_start.wbt')
        self.assertEqual(context['webots_container_image'], WEBOTS_IMAGE)
        self.assertIn('not-reproducible-contact-physics', context['claim'])
        self.assertIn('ODE-contact-solver-initial-state', context['unattested'])

    def test_legacy_and_neutral_modes_cannot_be_mislabelled(self):
        legacy = self.source.replace('window "blockly_v2"', 'window "sequence_probe"').replace(
            "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/", "webots://")
        context = native_context('crazyflie_runtime_v2.wbt', self.source, legacy, neutral=False)
        self.assertFalse(context['neutral_start'])
        with self.assertRaises(ValueError):
            native_context('crazyflie_runtime_v2.wbt', self.source, legacy, neutral=True)
        with self.assertRaises(ValueError):
            native_context('missing.wbt', self.source, legacy, neutral=False)

    def test_source_mutation_or_unrelated_prepared_world_fails_closed(self):
        neutral = prepare_progression_world(self.source, neutral=True)
        with self.assertRaises(ValueError):
            native_context('crazyflie_classroom_start.wbt', self.source, neutral+'changed', neutral=True)
        with self.assertRaises(ValueError):
            native_context('crazyflie_classroom_start.wbt', self.source.replace(
                'window "blockly_v2"', 'window "sequence_probe"'), neutral, neutral=True)
        with self.assertRaises(ValueError):
            native_context('crazyflie_classroom_start.wbt', self.source, self.source, neutral=True)

    def test_school_role_is_exact_and_native_manifest_cannot_lie(self):
        neutral = prepare_progression_world(self.source, neutral=True)
        self.assertEqual(neutral.count('controller "crazyflie_classroom_v2"'), 1)
        self.assertEqual(neutral.count('controller "crazyflie_runtime_v2"'), 0)
        self.assertIn('window "sequence_neutral_probe"', neutral)
        legacy = prepare_progression_world(self.source, neutral=False)
        self.assertEqual(legacy.count('controller "crazyflie_runtime_v2"'), 1)
        self.assertEqual(legacy.count('controller "crazyflie_classroom_v2"'), 0)
        self.assertIn('window "sequence_probe"', legacy)
        with self.assertRaisesRegex(ValueError, "expected exactly one pupil Crazyflie"):
            prepare_progression_world(self.source.replace(
                'controller "crazyflie_runtime_v2"', 'controller "malformed"', 1),
                neutral=True)
        with self.assertRaisesRegex(ValueError, "prepared progression world"):
            native_context('crazyflie_classroom_start.wbt', self.source,
                           neutral.replace('crazyflie_classroom_v2',
                                           'crazyflie_runtime_v2'),
                           neutral=True)
        with self.assertRaisesRegex(ValueError, "expected exactly one pupil Crazyflie"):
            prepare_progression_world(
                self.source + 'Robot {\n  name "Crazyflie WebeeBlocks"\n'
                '  controller "crazyflie_runtime_v2"\n}\n',
                neutral=True)

    def test_both_real_worlds_localize_only_the_locked_prefix_and_roles(self):
        import json
        remote = "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/"
        locked = {item["path"] for item in json.loads(
            (ROOT / "tools/ci/runtime_v2_outcome_assets.lock.json").read_text(encoding="utf-8")
        )["assets"]}
        for name, neutral in (("crazyflie_runtime_v2.wbt", False),
                              ("crazyflie_classroom_start.wbt", True)):
            with self.subTest(world=name):
                source = (ROOT / "worlds" / name).read_text(encoding="utf-8")
                world = prepare_progression_world(source, neutral=neutral)
                refs = [line.split('"')[1][len("webots://"):]
                        for line in world.splitlines() if line.startswith('EXTERNPROTO "webots://')]
                self.assertEqual(len(refs), 4)
                self.assertTrue(set(refs) <= locked)
                self.assertNotIn(remote, world)
                restored = world.replace("webots://", remote).replace(
                    'window "sequence_neutral_probe"' if neutral else 'window "sequence_probe"',
                    'window "blockly_v2"')
                if neutral:
                    restored = restored.replace('controller "crazyflie_classroom_v2"',
                                                'controller "crazyflie_runtime_v2"')
                self.assertEqual(restored, source)
                with self.assertRaises(ValueError):
                    prepare_progression_world(source.replace(remote, "webots://", 1), neutral=neutral)
                with self.assertRaises(ValueError):
                    prepare_progression_world(source.replace("/R2025a/", "/master/", 1), neutral=neutral)

    def test_runner_writes_manifest_before_docker_launch(self):
        source = (ROOT / 'tools/ci/run_progression_sequence_mission.py').read_text(encoding='utf-8')
        self.assertIn("json.dumps(native_context(world_name, source_world, prepared_world, neutral=NEUTRAL_START)", source)
        self.assertLess(source.index("(ARTIFACT_ROOT / 'native-context.json').write_text("),
                        source.index('pull = run(["docker", "pull", WEBOTS_IMAGE]'))


if __name__ == "__main__":
    unittest.main()
