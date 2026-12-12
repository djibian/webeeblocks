"""Adversarial flight-channel parsing and real composition, not native flight."""
import contextlib
import io
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.grand_prix.route_evaluator_wire_v2 import Challenge, Start
from tools.grand_prix.route_flight_observation_v2 import parse_flight_observation
from tools.grand_prix.prepare_u_runtime import prepare
from tools.ci.runtime_v2_supervisor_scope import SOURCE, _project, project_generated

CONFIG = 'gp-route-v2-L2000-2500-3000-TGD-s17-H2'
EPOCH = 'ab' * 16
EVENT = Challenge(1, CONFIG, EPOCH)
RAW = (f'GP_ROUTE_SAMPLE_V1 attempt=1 config={CONFIG} epoch={EPOCH} '
       'time_ms=2112 period_ms=32 ground=1 ranges_um=0,200000,1234567,2000000,2001000')


class FlightObservationTests(unittest.TestCase):
    def test_reading_freshness_and_active_context_are_separate_from_authority(self):
        for delay in (0, 8, 16, 24, 32):
            value = parse_flight_observation(RAW, EVENT, 2112 + delay)
            self.assertEqual(value.time_ms, 2112)  # receipt does not refresh it
            self.assertEqual(value.ranges_m, (0., .2, 1.234567, 2., 2.001))
            self.assertTrue(value.ground_confirmed)
        shifted = parse_flight_observation(RAW.replace('time_ms=2112', 'time_ms=2128'), EVENT, 2136)
        self.assertEqual(shifted.time_ms, 2128)
        self.assertEqual(shifted.sensor_period_ms, 32)
        value = parse_flight_observation(RAW, Start(EVENT, 2112, 'admitted'), 2120)
        self.assertEqual(value.challenge, EVENT)
        self.assertFalse(hasattr(value, 'ready'))
        self.assertFalse(hasattr(value, 'native_validated'))
        self.assertFalse(parse_flight_observation(
            RAW.replace('ground=1', 'ground=0'), EVENT, 2112).ground_confirmed)

    def test_absent_stale_future_alias_and_overflow_are_refused(self):
        for raw in (None, b'', '', 'x' * 384, RAW + '\n', RAW + ' ',
                    RAW.replace('attempt=1', 'attempt=01'),
                    RAW.replace('attempt=1', 'attempt=18446744073709551616'),
                    RAW.replace('time_ms=2112', 'time_ms=+2112'),
                    RAW.replace('time_ms=2112', 'time_ms=02112'),
                    RAW.replace('time_ms=2112', 'time_ms=2113'),
                    RAW.replace('time_ms=2112', 'time_ms=1000000000000032'),
                    RAW.replace('ground=1', 'ground=true'),
                    RAW.replace('ground=1', 'ground=2'),
                    RAW.replace('period_ms=32', 'period_ms=16'),
                    RAW.replace('period_ms=32', 'period_ms=032'),
                    RAW.replace('200000,', '-1,'), RAW.replace('200000,', 'nan,'),
                    RAW.replace('200000,', 'inf,'), RAW.replace('200000,', '0200000,'),
                    RAW.replace('2001000', '2001001'), RAW.replace(',2001000', '')):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_flight_observation(raw, EVENT, 2112)
        for now in (2111, 2145, -1, True, 2112., math.nan, 10**15 + 1):
            with self.subTest(now=now), self.assertRaises(ValueError):
                parse_flight_observation(RAW, EVENT, now)

    def test_reset_configuration_and_terminal_context_cannot_reuse_a_packet(self):
        for event in (None, False, Challenge(2, CONFIG, EPOCH),
                      Challenge(1, CONFIG, 'cd' * 16),
                      Challenge(1, CONFIG.replace('TGD', 'TDG'), EPOCH),
                      Challenge(True, CONFIG, EPOCH),
                      Start(EVENT, 2144, 'admitted'), Start(EVENT, 2112, 'failed'),
                      Start(EVENT, 2112, 'deadline')):
            with self.subTest(event=event), self.assertRaises(ValueError):
                parse_flight_observation(RAW, event, 2144)

    def test_native_bench_uses_exact_student_range_up_extension(self):
        from tools.ci import run_grand_prix_u_deadline_native as runner
        template = (runner.ROOT/'worlds/crazyflie_runtime_v2.wbt').read_text()
        drone = template[template.index('Crazyflie {'):
                         template.index('# WEBEEBLOCKS_SEQUENCE_EVALUATOR_V1_BEGIN')]
        slot = drone[drone.index('  extensionSlot ['):]
        scene = runner.route_observation_scene()
        self.assertIn(slot, scene)
        self.assertEqual(scene.count('DEF GP_SAMPLE_VEHICLE Crazyflie {'), 1)
        self.assertIn('controller "grand_prix_route_observation_probe"', scene)
        self.assertIn('name "range_up"', scene)
        self.assertNotIn('controller "crazyflie_runtime_v2"', scene)
        self.assertEqual(scene.count('DEF GP_ROUTE_EVALUATOR Robot {'), 1)

    def test_native_bench_refuses_missing_range_up_extension(self):
        from tools.ci import run_grand_prix_u_deadline_native as runner
        template = (runner.ROOT/'worlds/crazyflie_runtime_v2.wbt').read_text()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'worlds').mkdir()
            (root/'worlds/crazyflie_runtime_v2.wbt').write_text(
                template.replace('name "range_up"', 'name "miswired_up"'))
            with patch.object(runner, 'ROOT', root), self.assertRaisesRegex(
                    RuntimeError, 'missing or ambiguous native student sensor deck'):
                runner.route_observation_scene()

    def test_native_bench_refuses_exit_zero_without_native_evidence(self):
        from tools.ci import run_grand_prix_u_deadline_native as runner
        source_scene = runner.route_observation_scene()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'worlds').mkdir()
            out = root / 'out'
            out.mkdir()
            with patch.object(runner, 'ROOT', root), patch.object(runner, 'OUT', out), patch.object(
                    runner, 'route_observation_scene', return_value=source_scene), patch.object(
                    runner.subprocess, 'run'):
                with self.assertRaisesRegex(RuntimeError, 'native route sample evidence failed'):
                    runner.run_route_observation_native(root / 'webots', {})
            self.assertEqual(list((root / 'worlds').iterdir()), [])
            self.assertFalse(list(out.glob('*native.json')))

    def test_native_reader_retires_stdout_before_normal_quit(self):
        # Host-only contract assertion: only R2025a can prove actual output
        # forwarding; an exit=0 with missing stdout must still be refused.
        source = (Path(__file__).resolve().parents[2] /
                  'controllers/grand_prix_route_observation_reader/'
                  'grand_prix_route_observation_reader.py').read_text()
        marker = "print('GP_ROUTE_SAMPLE_NATIVE '"
        retirement = "if robot.step(8) == -1:"
        quit_call = 'robot.simulationQuit(0)'
        self.assertEqual(source.count(marker), 1)
        self.assertEqual(source.count(retirement), 1)
        self.assertEqual(source.count(quit_call), 1)
        self.assertLess(source.index(marker), source.index(retirement))
        self.assertLess(source.index(retirement), source.index(quit_call))
        self.assertIn("raise RuntimeError('native sample evidence stdout not retired')",
                      source)
        runner = (Path(__file__).resolve().parents[2] /
                  'tools/ci/run_grand_prix_u_deadline_native.py').read_text()
        self.assertIn('markers!=[data]', runner)
        self.assertIn('timeout=45,check=True', runner)

    def test_real_preparer_samples_own_devices_before_admission_only_in_route(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            root = Path(directory)
            prepare(root / 'u', legacy_worlds=False)
            prepare(root / 'route', legacy_worlds=False, route_observations=True)
            raw_u = (root / 'u/runtime_u.c').read_text()
            raw_route = (root / 'route/runtime_u.c').read_text()
            normal = project_generated(raw_u, route=False)
            route = project_generated(raw_route, route=True)
            shared = SOURCE.read_text()
            # Native selectors, not Python rewrites, own the single observation site.
            for raw in (shared, raw_u, raw_route):
                self.assertEqual(raw.count('gp_route_observe_native('), 1)
                self.assertEqual(raw.count('const double gp_route_ranges[5]'), 1)
            self.assertNotIn('gp_route_observe_native(', _project(shared, False))
            self.assertNotIn('gp_route_observe_native(', _project(shared, True))
            self.assertEqual(_project(shared, True, True).count('gp_route_observe_native('), 1)
            self.assertNotIn('gp_route_observe_native', normal)
            self.assertIn('const int step = 32;', normal)
            self.assertNotIn('range_step', normal)
            self.assertIn('const int step = 8;', route)
            self.assertIn('const int range_step = 32;', route)
            for raw in (shared, raw_u, raw_route):
                for declaration in ('const int step = 8;', 'const int step = 32;',
                                    'const int step = (int)wb_robot_get_basic_time_step();',
                                    'const int range_step = 32;'):
                    self.assertEqual(raw.count(declaration), 1)
            for effective, expected in ((_project(shared, False), 'const int step = (int)wb_robot_get_basic_time_step();'),
                                        (normal, 'const int step = 32;'), (route, 'const int step = 8;')):
                self.assertEqual(effective.count('const int step = '), 1)
                self.assertIn(expected, effective)
                self.assertEqual(effective.count('const int range_step = 32;'), int(effective == route))
            for device, kind in (('gps', 'gps'), ('imu', 'inertial_unit'), ('gyro', 'gyro')):
                self.assertIn(f'wb_{kind}_enable({device}, step);', route)
                self.assertIn(f'wb_{kind}_get_sampling_period({device}) == step', route)
            self.assertIn('dt <= 0.008001', route)
            common_sample = (
                '      isfinite(x) && isfinite(y) && isfinite(z) && isfinite(origin_z) &&\n'
                '      isfinite(vx_global) && isfinite(vy_global) && isfinite(vz) &&\n'
                '      isfinite(rpy[0]) && isfinite(rpy[1]) && isfinite(rpy[2]) &&\n'
                '      isfinite(gyro_values[0]) && isfinite(gyro_values[1]) && isfinite(gyro_values[2]);'
            )
            sample_head = '    const int gp_control_sample = isfinite(now) && isfinite(dt) && '
            periods = (
                '      wb_gps_get_sampling_period(gps) == step &&\n'
                '      wb_inertial_unit_get_sampling_period(imu) == step &&\n'
                '      wb_gyro_get_sampling_period(gyro) == step &&\n'
            )
            for raw in (shared, raw_u, raw_route):
                self.assertEqual(raw.count(sample_head), 2)
                self.assertEqual(raw.count(common_sample), 1)
                self.assertEqual(raw.count(periods), 1)
            for effective, expected in (
                (normal, sample_head + 'dt <= 0.032001 &&\n' + common_sample),
                (route, sample_head + 'dt <= 0.008001 &&\n' + periods + common_sample),
            ):
                self.assertEqual(effective.count(sample_head), 1)
                self.assertEqual(effective.count(expected), 1)
                self.assertLess(effective.index(expected), effective.index('const int gp_ground_sample'))
            self.assertNotIn(periods, normal)
            self.assertNotIn('dt <= 0.008001', normal)
            self.assertNotIn('dt <= 0.032001', route)
            self.assertNotIn(sample_head, _project(shared, False))
            self.assertNotIn(periods, _project(shared, False))
            self.assertIn('GP_ROUTE_CONTROL_TIMING', route)
            ready = '  send_text(PREFIX " READY");'
            for source in (normal, route):
                self.assertEqual(source.count(ready), 1)
            for raw in (shared, raw_u, raw_route):
                self.assertEqual(raw.count('GP_ROUTE_CONTROL_TIMING'), 1)
                self.assertEqual(raw.count('GP_ROUTE_CONTROL_PERIOD_MISMATCH'), 1)
            self.assertNotIn('GP_ROUTE_CONTROL_TIMING', normal)
            self.assertNotIn('GP_ROUTE_CONTROL_PERIOD_MISMATCH', normal)
            self.assertNotIn('GP_ROUTE_CONTROL_TIMING', _project(shared, False))
            self.assertLess(route.index('GP_ROUTE_CONTROL_PERIOD_MISMATCH'),
                            route.index('GP_ROUTE_CONTROL_TIMING'))
            self.assertLess(route.index('GP_ROUTE_CONTROL_TIMING'), route.index(ready))
            gate = route.index('if (command == CMD_TAKEOFF && gp_route_waiting_for_first_alive())')
            release = route.index('if (command == CMD_TAKEOFF) {', gate)
            self.assertIn('stop_motors(m1, m2, m3, m4);', route[gate:release])
            self.assertIn('continue;', route[gate:release])
            self.assertLess(release, route.index('gp_route_takeoff_next', release))
            self.assertNotIn('gp_route_waiting_for_first_alive', normal)
            reset_window = '    if (command != CMD_LAND) gp_land_contact_since = -1.0;'
            first_alive = '    if (command == CMD_TAKEOFF && gp_route_waiting_for_first_alive()) {'
            for raw in (shared, raw_u, raw_route):
                self.assertEqual(raw.count(reset_window), 1)
                self.assertEqual(raw.count(first_alive), 1)
                self.assertIn(reset_window + '\n' + first_alive, raw)
            for source in (_project(shared, False), normal):
                self.assertNotIn(reset_window, source)
                self.assertNotIn(first_alive, source)
            self.assertEqual(route.count(reset_window), 1)
            self.assertEqual(route.count(first_alive), 1)
            self.assertIn(reset_window + '\n' + first_alive, route)
            self.assertLess(route.index(reset_window), gate)
            self.assertIn('previous_time = now; previous_x = x; previous_y = y; previous_z = z;',
                          route[gate:release])
            legacy = _project(shared, False)
            sides = ('front', 'back', 'left', 'right', 'up')
            for side in sides:
                route_enable = f'wb_distance_sensor_enable(range_{side}, range_step);'
                ordinary_enable = f'wb_distance_sensor_enable(range_{side}, step);'
                self.assertIn(f'wb_distance_sensor_enable(range_{side}, range_step);', route)
                self.assertEqual(route.count(route_enable), 1)
                self.assertNotIn(ordinary_enable, route)
                for source in (legacy, normal):
                    self.assertEqual(source.count(ordinary_enable), 1)
                    self.assertNotIn(route_enable, source)
                for raw in (shared, raw_u, raw_route):
                    self.assertEqual(raw.count(route_enable), 1)
                    self.assertEqual(raw.count(ordinary_enable), 1)
            for source, period in ((legacy, 'step'), (normal, 'step'), (route, 'range_step')):
                activation = ('  wb_gyro_enable(gyro, step);\n' + ''.join(
                    f'  wb_distance_sensor_enable(range_{side}, {period});\n' for side in sides
                ) + '  wb_led_set(color_led, 0);')
                self.assertEqual(source.count(activation), 1)
                self.assertLess(source.index(activation), source.index('while (wb_robot_step(step) != -1 && wb_robot_get_time() < 2.0)'))
            begin = route.index('const double gp_route_ranges[5]')
            end = route.index('    if (gp_u_deadline(now, gp_pose_confirmed))', begin)
            native = route[begin:end]
            for side in ('front', 'back', 'left', 'right', 'up'):
                self.assertIn(f'wb_distance_sensor_get_value(range_{side}) / 1000.0', native)
                period = f'wb_distance_sensor_get_sampling_period(range_{side}) == range_step'
                self.assertIn(period, native)
                self.assertEqual(route.count(period), 1)
                self.assertNotIn(period, normal)
                for raw in (shared, raw_u, raw_route):
                    self.assertEqual(raw.count(period), 1)
            self.assertIn('gp_control_sample && gp_route_periods_valid', native)
            self.assertIn('gp_pose_confirmed, gp_route_ranges', native)
            self.assertLess(route.index('const int gp_pose_confirmed ='), begin)
            self.assertLess(route.index('while (wb_robot_step(gp_u_next_step(step))'), begin)
            self.assertLess(end, route.index('if (!gp_u_start(now))'))
            # The actual selected compiler paths retain distinct grammars
            # and the same per-message guard. Compiled broker tests exercise
            # their positive/negative outcomes; the old string edit is gone.
            from tools.ci.test_runtime_mission_broker import broker_projection
            original_broker = broker_projection("-DWEBEEBLOCKS_GP_BROKER_FILTER")
            route_broker = broker_projection("-DWEBEEBLOCKS_GP_BROKER_FILTER",
                                             "-DWEBEEBLOCKS_GP_ROUTE_MODE")
            self.assertNotIn("bool parseActivityOutcome(", original_broker)
            self.assertIn("bool parseActivityOutcome(", route_broker)
            for broker in (original_broker, route_broker):
                self.assertEqual(broker.count("if (!gp_u_filter_raw(message)) continue;"), 1)
            for reason in ("envelope-contact", "course-boundary", "altitude",
                           "low-outside-zone", "wrong-landing", "time-limit"):
                self.assertIn('reason != "' + reason + '"', route_broker)
            self.assertNotIn('oracle == "progression-sequence-3d-v1"', route_broker)


if __name__ == '__main__':
    unittest.main()
