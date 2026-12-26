"""Verify the host's world/Robot Window binding and project lifetime."""
import hashlib
from pathlib import Path
import subprocess
import shlex
import tempfile
import unittest
from unittest.mock import patch

from tools.grand_prix import launch_progression_linux as launcher
from tools.grand_prix import package_windows_progression as delivery
from tools.grand_prix.course_active_world_v2 import active_course_world
from tools.grand_prix.progression_courses import progression_course
from tools.grand_prix.route_courses_v2 import reference_course


class ProgressionLaunchTests(unittest.TestCase):
    def test_each_active_lesson_binds_its_scene_to_the_shared_page(self):
        for activity in launcher.active_progression_activities():
            with self.subTest(activity=activity), tempfile.TemporaryDirectory() as temp:
                project = Path(temp)
                world = launcher.prepare_lesson_project(project, activity)
                self.assertEqual(world.relative_to(project).as_posix(),
                                 'worlds/grand_prix_route_v2.wbt' if activity == 8 else
                                 f'worlds/grand_prix_progression_a{activity}.wbt')
                self.assertEqual(world.read_text(), launcher.render_route(
                    reference_course(0) if activity == 8 else progression_course(activity)))
                self.assertTrue(world.with_name('.' + world.stem + '.wbproj').is_file())
                windows = project / 'plugins/robot_windows'
                selected = windows / launcher.ROBOT_WINDOW
                page = (selected / (launcher.ROBOT_WINDOW + '.html')).read_text()
                revision = hashlib.sha256((selected / 'setup.js').read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                src = f'src="setup.js?rev={revision}"'
                if activity == 8:
                    self.assertNotIn('data-progression-activity', page)
                    self.assertIn(f'<script {src}></script>', page)
                else:
                    self.assertEqual(page.count(f'data-progression-activity="{activity}"'), 1)
                self.assertEqual(page.count(f'<script src="../{launcher.PROFILES}"></script>'), 1)
                self.assertLess(page.index(launcher.PROFILES), page.index(src))
                self.assertTrue((windows / launcher.PROFILES).is_file())
                # The selected student page must keep the existing shared
                # edit, native execution, failure, stop/reset and file controls.
                # These are binding checks, not a GUI or physical PASS.
                for button in ('projectActivity', 'projectOpen', 'projectSaveAs',
                               'projectSave', 'resetSimulation', 'submit',
                               'stepMode', 'stepNext', 'stepContinue',
                               'runtimeState', 'runtimeDetail'):
                    with self.subTest(activity=activity, button=button):
                        self.assertIn(f'id="{button}"', page)
                self.assertIn('../blockly_v2/project_ui.js', page)
                self.assertIn('../blockly/webeeblocks/runtime_outcome.js', page)
                self.assertEqual((selected / 'setup.js').resolve(),
                                 launcher.ROOT / 'plugins/robot_windows' / launcher.ROBOT_WINDOW / 'setup.js')
                self.assertIn('DEF GP_ROUTE_EVALUATOR Robot', world.read_text())

    def test_variants_share_one_profile_and_project_identity_per_lesson(self):
        for activity, count in ((4, 3), (5, 5), (6, 5), (7, 7), (8, 12)):
            first_page = None
            for variant in range(1, count + 1):
                with self.subTest(activity=activity, variant=variant), tempfile.TemporaryDirectory() as temp:
                    project = Path(temp)
                    if variant not in launcher.admitted_variants(activity):
                        with self.assertRaises(ValueError):
                            launcher.prepare_lesson_project(project, activity, variant)
                        self.assertEqual(list(project.iterdir()), [])
                        continue
                    world = launcher.prepare_lesson_project(project, activity, variant)
                    self.assertEqual(world.name, 'grand_prix_route_v2.wbt' if activity == 8 else
                                     f'grand_prix_progression_a{activity}.wbt')
                    course = reference_course(variant - 1) if activity == 8 else progression_course(activity, variant)
                    self.assertEqual(world.read_text(), launcher.render_route(course))
                    selected = project / 'plugins/robot_windows' / launcher.ROBOT_WINDOW
                    page_bytes = (selected / (launcher.ROBOT_WINDOW + '.html')).read_bytes()
                    if first_page is None:
                        first_page = page_bytes
                    self.assertEqual(page_bytes, first_page)

    def test_menu_inventory_matches_all_native_admitted_variants(self):
        self.assertEqual(launcher.active_progression_activities()[:3], (1, 2, 3))
        self.assertEqual(tuple(count for _, count in launcher.LESSON_MENU),
                         (1, 1, 1, 3, 5, 5, 7, 12))
        for activity, (_, count) in enumerate(launcher.LESSON_MENU, 1):
            for variant in range(1, count + 1):
                with self.subTest(activity=activity, variant=variant):
                    name = (reference_course(variant - 1).identifier if activity == 8 else
                            f'gp-progression-v1-a{activity}-v{variant}')
                    if variant in launcher.admitted_variants(activity):
                        self.assertEqual(launcher.active_course_from_identifier(name).identifier, name)
                    else:
                        with self.assertRaises(ValueError):
                            launcher.active_course_from_identifier(name)
            with self.assertRaises(ValueError):
                launcher.selected_course(activity, count + 1)

    def test_menu_launches_only_selected_world_and_cancel_is_noop(self):
        selections = []
        original = launcher.prepare_lesson_project

        def prepare(project, activity, variant):
            selections.append((activity, variant))
            return original(project, activity, variant)

        home = Path('/webots/R2025a')
        with (patch.object(launcher, 'choose_lesson', return_value=(1, 1)),
              patch.object(launcher, 'prepare_lesson_project', side_effect=prepare),
              patch.object(launcher, 'webots_home', return_value=home),
              patch.object(launcher, 'prepare_route_native', return_value={'WEBOTS_HOME': str(home)})):
            self.assertEqual(launcher.main(['--menu', '--preflight-only']), 0)
        self.assertEqual(selections, [(1, 1)])

        with (patch.object(launcher, 'choose_lesson', return_value=None),
              patch.object(launcher, 'prepare_lesson_project',
                           side_effect=AssertionError('no project after cancellation'))):
            self.assertEqual(launcher.main(['--menu', '--preflight-only']), 0)

    def test_all_integrated_variants_preflight_and_bind_the_native_scene(self):
        # All 35 admitted variants, independently of GUI/native-flight PASS.
        expected = [(activity, variant) for activity, count in
                    enumerate(delivery.ALL_COUNTS, 1)
                    for variant in range(1, count + 1)]
        self.assertEqual([launcher.admitted_variants(a) for a in range(1, 9)],
                         [tuple(range(1, count + 1)) for count in delivery.ALL_COUNTS])
        seen = []
        original = launcher.prepare_lesson_project

        def inspect(project, activity, variant):
            world = original(project, activity, variant)
            scene = world.read_text(encoding='utf-8')
            identifier = (reference_course(variant - 1) if activity == 8 else
                          progression_course(activity, variant)).identifier
            self.assertIn('basicTimeStep 8', scene)
            self.assertEqual(scene.count(f'controllerArgs [ "{identifier}" ]'), 2)
            self.assertIn('DEF GP_ROUTE_EVALUATOR Robot', scene)
            self.assertIn('window "grand_prix_route_v2"', scene)
            seen.append((activity, variant))
            return world

        home = Path('/webots/R2025a')
        with (patch.object(launcher, 'prepare_lesson_project', side_effect=inspect),
              patch.object(launcher, 'webots_home', return_value=home),
              patch.object(launcher, 'prepare_route_native',
                           return_value={'WEBOTS_HOME': str(home)})):
            for activity, variant in expected:
                with self.subTest(activity=activity, variant=variant):
                    self.assertEqual(launcher.main(['--activity', str(activity),
                        '--variant', str(variant), '--preflight-only']), 0)
        self.assertEqual(seen, expected)

    def test_unified_cli_keeps_exact_target_workflow_invocation_without_old_package(self):
        # The same reusable workflow is invoked for current and older exact
        # target checkouts. Exercise the actual command, not a copied flag list.
        workflow = (delivery.ROOT / '.github/workflows/ci-runtime.yml').read_text(encoding='utf-8')
        marker = 'tools/grand_prix/package_windows_progression.py --include-a8 '
        commands = [line.split(marker, 1)[1] for line in workflow.splitlines()
                    if marker in line]
        self.assertEqual(len(commands), 1)
        argv = ['--include-a8', *shlex.split(commands[0])]
        self.assertIn('--classroom', argv, 'prior exact-target interface must remain callable')
        with tempfile.TemporaryDirectory() as temp:
            absent = Path(temp) / 'intentionally-absent-classroom'
            argv[argv.index('--classroom') + 1] = str(absent)
            argv[argv.index('--webots-home') + 1] = str(Path(temp) / 'Webots')
            expected = tuple(Path(argv[argv.index(flag) + 1]) for flag in (
                '--python-support', '--webots-home', '--webots-source', '--output'))
            direct = argv[:]
            start = direct.index('--classroom')
            del direct[start:start + 2]
            for args in (argv, direct):
                with (self.subTest(args=args),
                    patch.object(delivery.sys, 'argv', ['package_windows_progression.py', *args]),
                    patch.object(delivery, 'compose_unified', return_value=Path('fake.zip')) as compose,
                    patch.object(delivery, 'compose') as legacy,
                    patch.object(delivery, 'digest', return_value='fixture-digest')
                ):
                    delivery.main()
                    compose.assert_called_once_with(*expected)
                    legacy.assert_not_called()
            self.assertFalse(absent.exists())
            # The compatibility option does not accept a wrong delivery mode
            # or allow an unrecognized interface to reach either assembler.
            for args in (['--source', str(absent), '--classroom', str(absent),
                          '--output', 'unused'],
                         [*direct, '--unknown-interface'],
                         [*direct, '--source', str(absent)]):
                with (self.subTest(refused=args),
                    patch.object(delivery.sys, 'argv', ['package_windows_progression.py', *args]),
                    patch.object(delivery, 'compose_unified') as compose,
                    patch.object(delivery, 'compose') as legacy
                ):
                    with self.assertRaises(SystemExit) as failure:
                        delivery.main()
                    self.assertEqual(failure.exception.code, 2)
                    compose.assert_not_called()
                    legacy.assert_not_called()

    def test_unified_python_uses_raw_archive_without_legacy_evaluator_tree(self):
        import hashlib
        import json
        import zipfile
        from tools.grand_prix import package_windows_route as route
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            lock_path = root / "packaging/windows/grand_prix_python_lock.json"
            lock_path.parent.mkdir(parents=True)
            archive = root / "python-embed.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("python.exe", b"fixture-executable-never-run")
                zf.writestr("python312.dll", b"fixture-dll-never-loaded")
                zf.writestr("python312._pth", b"old isolation")
            raw = archive.read_bytes()
            pin = hashlib.sha256(raw).hexdigest()
            lock_path.write_text(json.dumps({"filename": archive.name, "size": len(raw), "sha256": pin}))
            absent = root / "WebeeBlocks-Grand-Prix-Evaluator-Windows-R2025a"
            with patch.object(route, "ROOT", root):
                direct = route.pinned_python_payload(archive)
                compatible = route.pinned_python_payload(absent)
                self.assertEqual(direct, compatible)
                self.assertFalse(absent.exists())
                self.assertEqual(direct, ({
                    "webeeblocks-gp-python.exe": b"fixture-executable-never-run",
                    "python312.dll": b"fixture-dll-never-loaded",
                    "python312._pth": b"python312.zip\n.\n",
                }, pin))
                archive.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
                with self.assertRaisesRegex(ValueError, "checksum/size mismatch"):
                    route.pinned_python_payload(absent)
                self.assertFalse(absent.exists())

    def test_windows_zip_requires_updated_a6_pad_distance(self):
        from dataclasses import replace
        delivery.require_approved_a6()
        for obsolete in (.70, .30):
            with self.subTest(pad_distance=obsolete), patch.object(
                    delivery, 'progression_course',
                    side_effect=lambda a, v: replace(progression_course(a, v),
                                                     pad_distance_from_h=obsolete)):
                with self.assertRaisesRegex(ValueError, 'owner-approved'):
                    delivery.require_approved_a6()

    def test_windows_zip_refuses_obsolete_geometry_before_copy(self):
        from dataclasses import replace
        delivery.require_approved_geometry()
        for activity, variant, old_distance in ((1, 1, .70), (5, 1, .17), (7, 7, .70)):
            def stale(a, v):
                course = progression_course(a, v)
                return replace(course, pad_distance_from_h=old_distance) if (a, v) == (activity, variant) else course
            with self.subTest(activity=activity), patch.object(delivery, 'progression_course', side_effect=stale):
                with tempfile.TemporaryDirectory() as temp:
                    destination = Path(temp) / 'forbidden-output'
                    unused = Path(temp) / 'unused'
                    with self.assertRaisesRegex(ValueError, 'owner-approved'):
                        delivery.compose_unified(unused, unused, unused, destination)
                    self.assertFalse(destination.exists())
        with patch.object(delivery, 'reference_course',
                          side_effect=lambda i: replace(reference_course(i), pad_distance_from_h=.70)):
            with self.assertRaisesRegex(ValueError, 'owner-approved'):
                delivery.require_approved_geometry()

    def test_windows_zip_refuses_missing_admission_before_copy(self):
        self.assertEqual(sum(len(launcher.admitted_variants(a)) for a in range(1, 8)), 23)
        delivery.require_approved_a6()
        delivery.require_native_admission()
        original = delivery.active_course_from_identifier

        def missing_last(identifier):
            if identifier == 'gp-progression-v1-a7-v7':
                raise ValueError('not admitted')
            return original(identifier)

        with patch.object(delivery, 'active_course_from_identifier',
                          side_effect=missing_last):
            with self.assertRaisesRegex(ValueError, 'not yet admitted'):
                delivery.require_native_admission()
            with tempfile.TemporaryDirectory() as temp:
                destination = Path(temp) / 'forbidden-output'
                with self.assertRaisesRegex(ValueError, 'not yet admitted'):
                    delivery.compose(Path(temp) / 'no-a8-source', destination)
                self.assertFalse(destination.exists(), 'a partial ZIP tree was created')
                self.assertFalse(destination.with_suffix('.zip').exists())

    def test_python_admission_cannot_bypass_cpp_pilot_whitelist(self):
        # Keep the real Python catalogue at 23. Withdraw one C++ acceptance
        # in a separate source fixture; packaging must fail before copying.
        source = (delivery.ROOT / 'controllers/grand_prix_u_flight/'
                  'grand_prix_u_deadline.cpp').read_text(encoding='utf-8')
        entry = 'std::strcmp(raw,"gp-progression-v1-a7-v7")'
        self.assertIn(entry, source)
        with tempfile.TemporaryDirectory() as temp:
            fake_root = Path(temp)
            pilot = fake_root / 'controllers/grand_prix_u_flight/grand_prix_u_deadline.cpp'
            pilot.parent.mkdir(parents=True)
            pilot.write_text(source.replace(entry, 'std::strcmp(raw,"gp-progression-v1-a7-v8")', 1),
                             encoding='utf-8')
            with patch.object(delivery, 'ROOT', fake_root):
                with self.assertRaisesRegex(ValueError, r'native C\+\+ pilot'):
                    delivery.require_native_admission()

    def test_unknown_activity_refuses_before_writing_a_project(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            for selection in ((9, 1), (0, 1), (1, 2), (4, 4), (7, 8), (8, 13), (8, 0)):
                with self.subTest(selection=selection), self.assertRaises(ValueError):
                    launcher.prepare_lesson_project(project, *selection)
            self.assertEqual(list(project.iterdir()), [])

    def test_integrated_start_stages_free_flight_and_all_admitted_contexts(self):
        import html
        import json
        import re
        from tools.grand_prix.classroom_context import FREE_INDEX, START_WORLD, world_name
        from tools.grand_prix.free_flight import FREE_FLIGHT_IDENTIFIER
        from tools.grand_prix.course_active_world_v2 import free_flight_world
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            home = launcher.prepare_classroom_project(project)
            self.assertEqual(home.name, START_WORLD)
            self.assertEqual(home.read_text(), free_flight_world())
            self.assertIn('robotWindow:', home.with_name('.'+home.stem+'.wbproj').read_text())
            page = project / 'plugins/robot_windows' / launcher.ROBOT_WINDOW / (launcher.ROBOT_WINDOW+'.html')
            offered = json.loads(html.unescape(re.search(r'data-classroom-contexts="([^"]+)"', page.read_text())[1]))
            expected = [(a, v) for a in launcher.active_progression_activities()
                        for v in launcher.admitted_variants(a)]
            self.assertEqual(len(expected), 35)
            self.assertEqual([(o['activity'], o['variant']) for o in offered], expected + [(0, 1)])
            self.assertEqual(offered[-1], dict(activity=0, variant=1, index=FREE_INDEX, course=FREE_FLIGHT_IDENTIFIER))
            # The startup perspective is one-shot. Every offered LOAD target,
            # including free flight, must be free of auto-open instructions.
            self.assertEqual(len(list(home.parent.glob('*.wbt'))), 37)
            free = home.parent / world_name(FREE_INDEX)
            self.assertEqual(free.read_bytes(), home.read_bytes())
            self.assertNotIn('robotWindow:', free.with_name('.'+free.stem+'.wbproj').read_text())
            for item in offered[:-1]:
                course = launcher.selected_course(item['activity'], item['variant'])
                world = home.parent / world_name(item['index'])
                self.assertEqual(item['course'], course.identifier)
                self.assertEqual(world.read_text(), launcher.render_route(course))
                self.assertNotIn('robotWindow:', world.with_name('.'+world.stem+'.wbproj').read_text())

    def test_integrated_staging_refuses_missing_or_misidentified_free_flight(self):
        from tools.grand_prix.classroom_context import stage_contexts, FREE_INDEX, world_name
        from tools.grand_prix.free_flight import FREE_FLIGHT_IDENTIFIER
        from tools.grand_prix.course_active_world_v2 import free_flight_world
        perspective = launcher.classroom_perspective(launcher.ROOT)
        for choices in ([], [(1, 1, FREE_INDEX, FREE_FLIGHT_IDENTIFIER, free_flight_world(), perspective)],
                        [(0, 1, 0, FREE_FLIGHT_IDENTIFIER, free_flight_world(), perspective)],
                        [(0, 1, FREE_INDEX, 'unknown', free_flight_world(), perspective)]):
            with tempfile.TemporaryDirectory() as temp, self.assertRaises(ValueError):
                stage_contexts(Path(temp), choices, auto_open_free=False)
        with self.assertRaises(ValueError):
            world_name(FREE_INDEX + 1)

    def test_normal_entry_point_opens_and_retires_its_project(self):
        launched = []
        home = Path('/webots/R2025a')

        def read_at_launch(prepared_home, world, env, *, mode):
            self.assertEqual((prepared_home, mode), (home, 'realtime'))
            self.assertEqual(env, {'WEBOTS_HOME': str(home)})
            self.assertTrue(world.is_file())
            launched.append(world)
            return subprocess.CompletedProcess([], 0)

        with (patch.dict(launcher.os.environ, {'DISPLAY': ':0'}),
              patch.object(launcher, 'webots_home', return_value=home),
              patch.object(launcher, 'prepare_route_native', return_value={'WEBOTS_HOME': str(home)}),
              patch.object(launcher, 'launch_graphical', side_effect=read_at_launch)):
            last_activity = launcher.active_progression_activities()[-1]
            last_variant = launcher.admitted_variants(last_activity)[-1]
            self.assertEqual(launcher.main(['--activity', str(last_activity),
                                            '--variant', str(last_variant)]), 0)
        self.assertEqual(len(launched), 1)
        self.assertFalse(launched[0].parents[1].exists())


if __name__ == '__main__':
    unittest.main()
