"""Geometric counterexamples, independent of any reference solution."""
import dataclasses
import math
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.grand_prix.layout_u import generate, world_text, local, RADIUS
from tools.ci.test_grand_prix_route_v2 import VariableRouteTests  # include pure route matrix in CI
from tools.ci.test_grand_prix_corridor_sweep_v2 import VariableCorridorSweepTests  # exact 2D sweep in CI
# Run the Linux entry-point's pure prereq/scene tests with the existing GP geometry suite.
from tools.grand_prix.test_launch_linux import (
    LinuxGrandPrixLauncherTests, ActiveVariableLinuxLauncherTests,
)  # noqa: F401
from tools.ci.test_grand_prix_terminal_v2 import VariableTerminalTests  # noqa: F401
from tools.ci.test_grand_prix_terminal_dwell_v2 import VariableTerminalDwellTests  # noqa: F401
from tools.ci.test_grand_prix_course_footprint_v2 import CompleteCourseFootprintTests  # noqa: F401
# Both full-course composers already have 324-case regression suites; select
# them in the required native geometry CI job, not just as dormant test files.
from tools.ci.test_grand_prix_course_static_world_v2 import StaticCourseWorldTests  # noqa: F401
from tools.ci.test_grand_prix_course_active_world_v2 import ActiveCourseWorldTests  # noqa: F401
from tools.ci.test_grand_prix_attempt_v2 import PureVariableAttemptTests  # noqa: F401
from tools.ci.test_grand_prix_v2_l_native_probe import NativeLProbePreparationTests  # noqa: F401
from tools.ci.test_grand_prix_v2_h_required import RequiredNativeHRayTests  # noqa: F401
from tools.ci.test_grand_prix_route_admission import VariableNativeAdmissionTests  # noqa: F401
from tools.ci.test_grand_prix_native_field_lookup_v2 import NativeFieldLookupTests  # noqa: F401
from tools.ci.test_grand_prix_route_observation import FlightObservationTests  # noqa: F401
from tools.ci.test_grand_prix_route_evaluator_data_v2 import NativeRouteDataTests  # noqa: F401
from tools.ci.test_grand_prix_evaluator_publisher_v2 import NativePublisherTests, NativePublisherEvidenceTests  # noqa: F401
from tools.ci.test_grand_prix_route_native_observation_v2 import NativeCourseObservationTests  # noqa: F401
from tools.ci.test_grand_prix_evaluator_wire_v2 import VariableEvaluatorWireTests  # noqa: F401
from tools.ci.test_grand_prix_evaluator_native_contacts_v2 import NativeRouteContactReadbackTests  # noqa: F401
from tools.ci.test_grand_prix_evaluator_scene_identity_v2 import NativeEvaluatorSceneIdentityTests  # noqa: F401


def gap(p, b):
    return math.sqrt(sum(max(abs(x-c)-s/2, 0)**2 for x,c,s in
                         zip(p, (b.x,b.y,b.z), (b.sx,b.sy,b.sz))))


class Tests(unittest.TestCase):
    def test_configurations_preserve_fixed_geometry_and_have_no_low_obstacle(self):
        first = generate(0)
        seen = set()
        for seed in range(1024):
            layout = generate(seed)
            self.assertEqual(layout.walls, first.walls)
            self.assertEqual(layout.walls, ())
            self.assertAlmostEqual(layout.width, .60)
            self.assertAlmostEqual(layout.polygon[0][1], -layout.width/2)
            self.assertAlmostEqual(layout.polygon[-1][1], layout.width/2)
            self.assertEqual(layout.polygon, first.polygon)
            self.assertEqual(layout.final_gates, first.final_gates)
            self.assertTrue(1 <= len(layout.gates) <= 3)
            self.assertEqual(len({g.side for g in layout.gates}), len(layout.gates))
            seen.add(len(layout.gates))
            # All pre-terminal colliders retain their full upper envelope;
            # only the deliberately visible terminal H crossbar ends lower.
            for b in layout.boxes[:-4]:
                self.assertAlmostEqual(b.z+b.sz/2, 1.3)
            for b in (layout.gate_boxes[-4], layout.gate_boxes[-3],
                      layout.gate_boxes[-1]):
                self.assertAlmostEqual(b.z+b.sz/2, 1.3)
            self.assertAlmostEqual(layout.gate_boxes[-2].z+layout.gate_boxes[-2].sz/2, .81)
            text = world_text(layout)
            self.assertEqual(text.count('DEF GP_U_BAND_'), 16*len(layout.gates))
            red_dashes = [line for line in text.splitlines()
                           if line.startswith('DEF GP_U_BOUNDARY_')]
            self.assertGreater(len(red_dashes), 30)
            self.assertTrue(all(' Pose {' in line and
                                'boundingObject' not in line and
                                'baseColor .95 .06 .06' in line
                                for line in red_dashes))
            self.assertEqual(text.count('DEF GP_U_BOX_'), len(layout.gate_boxes))
            self.assertNotIn('candidate_points', text)
        self.assertEqual(seen, {1,2,3})

    def test_u_guide_and_dashed_low_flight_bands_are_noncolliding(self):
        for seed in (0, 1, 2, 5, 65535):
            layout = generate(seed)
            text = world_text(layout)
            lines = text.splitlines()
            guides = [line for line in lines if line.startswith('DEF GP_U_GUIDE_')]
            self.assertEqual(len(guides), 3)
            self.assertEqual({line.split()[1] for line in guides},
                             {'GP_U_GUIDE_0', 'GP_U_GUIDE_1', 'GP_U_GUIDE_2'})
            self.assertTrue(all('boundingObject' not in line for line in guides))
            self.assertTrue(all('baseColor .96 .96 .96' in line for line in guides))
            for i, gate in enumerate(layout.gates):
                for kind in ('BEFORE', 'AFTER'):
                    dashes = [line for line in lines
                              if line.startswith(f'DEF GP_U_BAND_{i}_{kind}_')]
                    self.assertEqual(len(dashes), 8)
                    self.assertEqual({line.split()[1] for line in dashes},
                                     {f'GP_U_BAND_{i}_{kind}_{n}' for n in range(8)})
                    self.assertTrue(all('boundingObject' not in line for line in dashes))
                    self.assertTrue(all('baseColor .98 .85 .1' in line for line in dashes))
            self.assertEqual(len(layout.boxes), len(generate(seed).boxes))

    def test_checkered_landing_targets_are_distinct_noncolliding_visuals(self):
        # Three 25 cm 4x4 checkerboards remain within the existing 28 cm
        # green landing targets, leaving a 15 mm border on every side.
        for seed in (0, 1, 2, 5, 65535):
            layout = generate(seed)
            text = world_text(layout)
            lines = text.splitlines()
            all_cells = [line for line in lines if '_CELL_' in line]
            self.assertEqual(len(all_cells), 48)
            self.assertEqual(len({line.split()[1] for line in all_cells}), 48)
            for count in (1, 2, 3):
                x, y = layout.landing_target(count)
                self.assertIn(
                    f'DEF GP_U_TARGET_{count} Pose {{ translation {x:.6f} {y:.6f} .002',
                    text)
                cells = [line for line in lines
                         if line.startswith(f'DEF GP_U_TARGET_{count}_CELL_')]
                self.assertEqual(len(cells), 16)
                self.assertEqual(sum('baseColor .06 .06 .06' in line for line in cells), 8)
                self.assertEqual(sum('baseColor .96 .96 .96' in line for line in cells), 8)
                self.assertTrue(all('boundingObject' not in line for line in cells))
                self.assertTrue(all('size .0625 .0625 .0002' in line for line in cells))
                for col in range(4):
                    for row in range(4):
                        tile = next(line for line in cells
                                    if line.startswith(f'DEF GP_U_TARGET_{count}_CELL_{col}_{row} '))
                        tx = x - .125 + (col + .5) * .0625
                        ty = y - .125 + (row + .5) * .0625
                        self.assertIn(f'translation {tx:.6f} {ty:.6f} .0042', tile)
            self.assertEqual(layout.boxes, generate(seed).boxes)

    def test_viewpoint_tracks_the_crazyflie_without_authority(self):
        # Native Viewpoint fields exist in the pinned Webots R2025a contract;
        # the tracked name is the one already required by the native evaluator.
        for seed in (0, 1, 5):
            text = world_text(generate(seed))
            view = [line for line in text.splitlines()
                    if line.startswith('Viewpoint {')]
            self.assertEqual(len(view), 1)
            self.assertIn('follow "Crazyflie WebeeBlocks"', view[0])
            self.assertIn('followType "Tracking Shot"', view[0])
            self.assertIn('followSmoothness 0.20', view[0])
            self.assertEqual(text.count('Viewpoint {'), 1)
            self.assertNotIn('supervisor TRUE', view[0])
        # Nothing in layout generation or the independent mission oracle
        # derives steering, success or gate counts from this camera setting.

    def test_low_gate_envelope_and_high_collision_are_discriminated(self):
        for seed in range(32):
            layout = generate(seed)
            for g in layout.gates:
                self.assertGreater(min(gap((g.x,g.y,.4), b) for b in layout.boxes), RADIUS)
                self.assertLess(min(gap((g.x,g.y,.8), b) for b in layout.boxes), RADIUS)
                self.assertEqual(local(g, (g.x,g.y,.4)), (0.,0.))

    def test_terminal_targets_fit_and_closed_barrier_cannot_be_bypassed(self):
        layout = generate(0)
        for count in (1,2,3):
            x,y = layout.landing_target(count)
            self.assertGreater(min(gap((x,y,.4),b) for b in layout.boxes), RADIUS)
        terminal = layout.gate_boxes[-4:]
        self.assertEqual(len(terminal), 4)
        self.assertEqual([round(b.y-layout.side,2) for b in terminal],
                         [-.87,.87,0.,0.])
        # Whole-width closure remains physical at low, normal and high flight
        # altitudes: making an H silhouette must never open a bypass.
        for z in (.10, .40, .75, 1.20):
            for y_mm in range(1100,2901,10):
                self.assertLess(min(gap((0.,y_mm/1000,z),b) for b in terminal),
                                RADIUS)
        world = world_text(layout)
        boxes = [line for line in world.splitlines()
                 if line.startswith('DEF GP_U_BOX_')]
        self.assertEqual(len(boxes), len(layout.boxes))
        self.assertTrue(all('boundingObject Box' in line for line in boxes))
        self.assertEqual(sum('transparency .65' in line for line in boxes), 1)
        self.assertIn('transparency .65', boxes[-1])
        self.assertEqual(layout.landing_target(2), (.7,1.5))
        self.assertEqual(layout.landing_target(3), (.7,2.5))

    def test_common_units_have_one_host_owner_and_remain_required_in_native_modes(self):
        import os
        from unittest.mock import call, patch
        from tools.ci import run_grand_prix_u_geometry as entry
        modes = [[], ['--evaluator-only'], ['--full-matrix-only']]
        modes += [['--progression-activity', str(n)] for n in range(1, 6)]
        units = [call([sys.executable, str(entry.ROOT / 'tools/ci' / name)], check=True)
                 for name in ('test_grand_prix_u_geometry.py', 'test_grand_prix_route_solid_v2.py')]
        # Mock the expensive subprocesses, not argument parsing or dispatch.
        for mode in modes:
            with self.subTest(mode=mode), patch.object(sys, 'argv', ['runner', *mode]), \
                    patch.object(entry.subprocess, 'run') as run, \
                    patch.object(entry.shutil, 'which', return_value=None):
                with self.assertRaisesRegex(RuntimeError, 'Docker absent'):
                    entry.main()
                self.assertEqual([c for c in run.call_args_list if c in units],
                                 units if not mode else [])
            # A unit failure still vetoes even an explicitly selected native
            # campaign, before dispatch can start Webots. No engine is mocked
            # into a successful result.
            for failure in range(len(units)):
                with self.subTest(native=mode, failure=failure), \
                        patch.object(sys, 'argv', ['runner', '--native', *mode]), \
                        patch.dict(os.environ, {'WEBEEBLOCKS_GEOMETRY_COMMON_UNIT_OWNERS': ''}), \
                        patch.object(entry.subprocess, 'run', side_effect=[None] * failure +
                                     [RuntimeError('unit failure')]) as run:
                    with self.assertRaisesRegex(RuntimeError, 'unit failure'):
                        entry.main()
                    self.assertEqual(run.call_args_list, units[:failure + 1])

    def test_common_unit_delegation_has_two_owners_and_preserves_native_dispatch(self):
        import os
        import tempfile
        from unittest.mock import DEFAULT, call, patch
        from tools.ci import run_grand_prix_u_geometry as entry
        marker = 'WEBEEBLOCKS_GEOMETRY_COMMON_UNIT_OWNERS'
        modes = [([], 'run_native', False),
                 (['--evaluator-only'], 'run_evaluator_native_only', True),
                 (['--full-matrix-only'], 'run_full_route_matrix_native', True)]
        modes += [(['--progression-activity', str(n)], 'run_progression_native_only', n < 5)
                  for n in range(1, 6)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.ci-grand-prix-u-webots').mkdir()
            node = root / 'node/bin/node'
            node.parent.mkdir(parents=True)
            node.touch()
            units = [call([sys.executable, str(root / 'tools/ci' / name)], check=True)
                     for name in ('test_grand_prix_u_geometry.py', 'test_grand_prix_route_solid_v2.py')]
            with patch.object(entry, 'ROOT', root), patch.object(entry, 'OUT', root / 'out'), \
                    patch.multiple(entry, **{name: DEFAULT for _, name, _ in modes}) as dispatch:
                for runner in dispatch.values():
                    runner.side_effect = RuntimeError('native boundary')
                for value in ('', 'unknown', 'U_A5'):
                    for mode, name, optional in modes:
                        delegated = value == 'U_A5' and optional
                        with self.subTest(value=value, mode=mode), \
                                patch.dict(os.environ, {marker: value, 'WEBOTS_HOME': '/not-used'}), \
                                patch.object(sys, 'argv', ['runner', '--native', *mode]), \
                                patch.object(entry.subprocess, 'run') as run:
                            for runner in dispatch.values():
                                runner.reset_mock()
                            with self.assertRaisesRegex(RuntimeError, 'native boundary'):
                                entry.main()
                            dispatch[name].assert_called_once()
                            self.assertEqual(sum(r.call_count for r in dispatch.values()), 1)
                            self.assertEqual(run.call_args_list, [] if delegated else units)
                        # Exercise the actual outer dispatcher through its Docker argv.
                        # No real engine or successful native outcome is simulated.
                        with self.subTest(value=value, host_mode=mode), \
                                patch.dict(os.environ, {marker: value}), \
                                patch.object(sys, 'argv', ['runner', *mode]), \
                                patch.object(entry.subprocess, 'run') as run, \
                                patch.object(entry.subprocess, 'check_output', side_effect=
                                    lambda argv, **_: ('' if 'status' in argv else entry.SOURCE)
                                    if argv[0] == 'git' else 'v22.23.5'), \
                                patch.object(entry, 'materialize_matrix_project',
                                             return_value={'source_sha': 'fixture', 'inputs': {}}) as project, \
                                patch.object(entry, 'verify_matrix_project') as verify, \
                                patch.object(entry.shutil, 'which', side_effect=
                                    lambda exe: str(node) if exe == 'node' else '/usr/bin/docker'):
                            entry.main()
                            docker = [c.args[0] for c in run.call_args_list
                                      if c.args and c.args[0][:2] == ['docker', 'run']]
                            self.assertEqual(len(docker), 1)
                            self.assertEqual(marker + '=U_A5' in docker[0], delegated)
                            isolated = delegated and name == 'run_full_route_matrix_native'
                            self.assertEqual(project.call_count, int(isolated))
                            self.assertEqual(verify.call_count, int(isolated))
                            self.assertEqual('--network' in docker[0], isolated)
                            self.assertEqual(':/workspace:ro' in ' '.join(docker[0]), isolated)
                            if isolated:
                                self.assertIn('none', docker[0])
                                self.assertIn(':/workspace/worlds/crazyflie_runtime_v2.wbt:ro',
                                              ' '.join(docker[0]))
                                self.assertIn(':/workspace/ci-artifacts/grand-prix-u-geometry',
                                              ' '.join(docker[0]))
                                self.assertIn('run_grand_prix_v2_matrix_native.py', docker[0][-1])
                                self.assertNotIn(f'{root}:/workspace', docker[0])
                            elif name == 'run_full_route_matrix_native':
                                self.assertIn('--native --full-matrix-only', docker[0][-1])
                            self.assertEqual('/opt/ci-node:ro' in ' '.join(docker[0]),
                                             name == 'run_progression_native_only')
                            self.assertEqual([c for c in run.call_args_list if c in units],
                                             units if not mode else [])
                # The two owners and explicit TCP still refuse either failed unit,
                # even if a caller accidentally supplies the delegation marker.
                for mode, name in (([], 'run_native'),
                                   (['--progression-activity', '5'], 'run_progression_native_only'),
                                   (['--tcp'], 'run_native')):
                    for failure in range(len(units)):
                        with self.subTest(owner=mode, failure=failure), \
                                patch.dict(os.environ, {marker: 'U_A5', 'WEBOTS_HOME': '/not-used'}), \
                                patch.object(sys, 'argv', ['runner', '--native', *mode]), \
                                patch.object(entry.subprocess, 'run', side_effect=
                                    [None] * failure + [RuntimeError('unit failure')]) as run:
                            for runner in dispatch.values():
                                runner.reset_mock()
                            with self.assertRaisesRegex(RuntimeError, 'unit failure'):
                                entry.main()
                            self.assertEqual(sum(r.call_count for r in dispatch.values()), 0)
                            self.assertEqual(run.call_args_list, units[:failure + 1])
                for invalid in (['--native', '--evaluator-only', '--full-matrix-only'],
                                ['--tcp'], ['--native', '--tcp', '--progression-activity', '1']):
                    with patch.dict(os.environ, {marker: 'U_A5'}), \
                            patch.object(sys, 'argv', ['runner', *invalid]), \
                            patch.object(entry.subprocess, 'run') as run:
                        with self.assertRaises(ValueError):
                            entry.main()
                        run.assert_not_called()

    def test_current_evaluator_campaign_preserves_native_static_obligations(self):
        # The old A/B comparison is archived, not converted to a PASS.
        # Keep the existing per-case and campaign bounds, and make the
        # active dispatch inventory explicit on the actual Python AST.
        import ast
        root = Path(__file__).resolve().parents[2]
        entry = (root / "tools/ci/run_grand_prix_u_geometry.py").read_text()
        runner = (root / "tools/ci/run_grand_prix_route_evaluator_native.py").read_text()
        self.assertIn(
            "timeout -k 5s 1350s xvfb-run -a python3 -u "
            "tools/ci/run_grand_prix_u_geometry.py --native --evaluator-only", entry)
        self.assertIn(
            "subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1400)",
            entry)
        self.assertIn(
            "process.wait(timeout=420 if mode in "
            "('flight-reset', 'flight-window', 'flight-course-negative', 'flight-vertical-preflight') else 120)",
            runner)
        native = next(node for node in ast.parse(runner).body
                      if isinstance(node, ast.FunctionDef) and node.name == "run_native")
        cases = {}
        for call in ast.walk(native):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id == "run_case"):
                mode = ast.literal_eval(call.args[2])
                free = [kw for kw in call.keywords if kw.arg == "free_flight"]
                if free:
                    self.assertEqual(mode, "flight-reset")
                    self.assertEqual(len(call.args), 3)
                    self.assertEqual({kw.arg: ast.literal_eval(kw.value)
                                      for kw in call.keywords}, {"free_flight": True})
                    mode = "free-flight-reset"
                self.assertNotIn(mode, cases)
                cases[mode] = call
        self.assertEqual(set(cases), {
            "idle", "flight-reset", "free-flight-reset", "classroom-startup", "classroom-switch",
            "classroom-switch-invalid", "classroom-invalid", "session-benchmark",
            "flight-course-negative", "flight-vertical-preflight", "flight-window",
        })
        for mode in ("session-benchmark", "flight-window"):
            call = cases[mode]
            self.assertEqual(ast.literal_eval(call.args[3]), 5)
            self.assertEqual({kw.arg: ast.literal_eval(kw.value) for kw in call.keywords},
                             {"profile_policy": "classroom-static-v1"})
        self.assertIn("for index in range(12):", runner)
        self.assertIn("for index in (0, 5, 11):", runner)

    def test_bad_inputs_and_nonrepresentable_deadline_step(self):
        for seed in (-1,65536,True,1.5):
            with self.assertRaises(ValueError): generate(seed)
        for length in (1.99,6.1,True,math.nan,2.0001):
            with self.assertRaises(ValueError): generate(0,length)
        self.assertNotEqual(210000 % 32, 0)
        self.assertEqual(210000 % 8, 0)
        self.assertIn('basicTimeStep 8',world_text(generate(0)))


# Additive pure rotated low-flight tests; historical U checks remain unchanged.
from tools.ci.test_grand_prix_low_v2 import VariableLowZoneTests  # noqa: F401


if __name__ == '__main__': unittest.main()
