"""Read-only composition checks for the minimal Grand Prix pilot candidate.

These tests do NOT assert a physical simulation PASS or authorize CI Gate.
All real dynamic claims require native R2025a and independent V5 review.
"""
from __future__ import annotations
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import unittest

from tools.grand_prix.prepare_u_runtime import prepare
from tools.ci.runtime_v2_supervisor_scope import _project, project_generated, validate


ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c"


def margin(vz: float, upward_m: float) -> float:
    positive = max(0.0, vz)
    return (0.095 + 0.30 * upward_m if upward_m > 0 else 0.080) + (
        0.064 * positive + positive ** 2 / 0.50)


def validate_native_route_contract(source: str) -> None:
    """Retain the former edit preconditions as read-only qualification."""
    definition = "static double gp_route_upward_headroom(double measured_vz, double requested_up) {"
    if source.count(definition) != 1 or source.count("gp_route_upward_headroom(") != 3:
        raise ValueError("route-only native ceiling helper drift")
    if source.count("GP_CEILING_PREFLIGHT_V1 command=") != 2:
        raise ValueError("route-only native preflight marker drift")
    required = (
        '#include "../gp_route_takeoff_profile.h"',
        "gp_route_takeoff_next(&gp_route_takeoff,",
        "gp_route_takeoff_begin(&gp_route_takeoff, z)",
        "gp_route_takeoff_profile_t gp_route_takeoff = {origin_z, 0.0};",
        "gp_route_upward_headroom(vz, 0.0)",
        "gp_route_upward_headroom(vz, request.value)",
        "GP_CEILING_PREFLIGHT_V1 command=TAKEOFF",
        "GP_CEILING_PREFLIGHT_V1 command=VERTICAL",
        "gp_route_observe_native(",
        "gp_u_deadline(now, gp_pose_confirmed)",
        "gp_u_reset_complete()",
        "const double corrected_u = 55.368085898",
        "  double gp_land_contact_since = -1.0;",
        "  double gp_a6_recovery_speed = 0.0;",
        "  double gp_a7_recovery_speed = 0.0;",
        "const int gp_land_contact_sampled = command == CMD_LAND;",
        "const int gp_land_contact_before_requests = gp_land_contact_sampled && land_has_ground_contact(z, origin_z);",
        "const int gp_contact_now = gp_land_contact_sampled ? gp_land_contact_before_requests : land_has_ground_contact(z, origin_z);",
        "land_touchdown = 0; /* Qualified RESET only. */",
        "land_touchdown = 0; /* New admitted TAKEOFF only. */",
        "if (active_id >= 1 && now - stable_since >= STOP_WINDOW",
        "land_touchdown && gp_land_contact_since >= 0.0 && now - gp_land_contact_since >= STOP_WINDOW",
        "if (active_id >= 1) gp_route_stop_land();",
        "if (land_touchdown) {\n#else",
        "gp_route_a6_envelope_contact(now)",
        "gp_route_a7_retreat(now)",
    )
    for marker in required:
        if source.count(marker) != 1:
            raise ValueError("route-only native safety/composition marker drift: " + marker)
    # Retain exact request boundaries; preflight order is checked on the
    # effective native source by the qualification tests.
    for boundary in ("      if (request.kind == REQUEST_TAKEOFF) {",
                     "      if (request.kind == REQUEST_MOVE) {",
                     "      if (request.kind == REQUEST_VERTICAL) {",
                     "      if (request.kind == REQUEST_TURN) {"):
        if source.count(boundary) != 1:
            raise ValueError("native request boundary changed: " + boundary)
    validate(source)
    route = _project(source, True, True)
    for must in (
        "if (command == CMD_LAND && land_touchdown)",
        "stop_motors(m1, m2, m3, m4)",
        "gp_u_deadline(now, gp_pose_confirmed)",
        "gp_route_observe_native(",
        "gp_route_upward_headroom(vz, request.value)",
        "GP_CEILING_PREFLIGHT_V1 command=TAKEOFF",
        "GP_CEILING_PREFLIGHT_V1 command=VERTICAL",
    ):
        if must not in route:
            raise ValueError("mandatory native guard or pilot instrumentation missing: " + must)


class RouteVerticalProductTests(unittest.TestCase):
    def test_direct_broker_selection_and_remaining_c_dependencies(self):
        # Exercise the actual Make variables and remaining generation graph
        # for both platforms. SDK recipes are not executed in this fast test;
        # real native and Windows CI compile these same profiles.
        import os
        import subprocess
        from tools.ci.run_grand_prix_route_evaluator_native import (
            broker_configuration, BROKER_SELECTORS)
        profiles = {
            "grand_prix_route_flight": BROKER_SELECTORS[:2],
            "grand_prix_u_flight": BROKER_SELECTORS[:1],
            "grand_prix_route_publisher_probe": BROKER_SELECTORS[:2],
            "crazyflie_classroom_v2": BROKER_SELECTORS[2:],
            "crazyflie_runtime_v2": (),
        }
        generated = tuple(name for name in profiles if name.startswith("grand_prix"))
        shared_broker = "controllers/crazyflie_runtime_v2/file_broker_runtime.cpp"
        shared_c = "controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c"
        deadline = "controllers/grand_prix_u_flight/grand_prix_u_deadline.cpp"
        route_script = "tools/grand_prix/prepare_route_runtime.py"
        u_script = "tools/grand_prix/prepare_u_runtime.py"
        probe_script = "tools/ci/prepare_grand_prix_route_publisher_probe.py"
        header = "controllers/grand_prix_route_flight/gp_route_takeoff_profile.h"
        inputs = (shared_broker, shared_c, deadline, route_script, u_script,
                  probe_script, header, "webots/resources/Makefile.include")
        env = {key: value for key, value in os.environ.items()
               if key not in ("MAKEFLAGS", "MFLAGS", "GNUMAKEFLAGS", "MAKEFILES")}
        with TemporaryDirectory(prefix="wb-broker-deps-") as tmp:
            root = Path(tmp)
            for name in inputs:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"")
                os.utime(path, (1000000000, 1000000000))
            for profile in profiles:
                directory = root / "controllers" / profile
                (directory / "build").mkdir(parents=True, exist_ok=True)
                (directory / "Makefile").write_bytes(
                    (ROOT / "controllers" / profile / "Makefile").read_bytes())
                if profile in generated:
                    path = directory / "build/runtime_u.c"
                    path.write_bytes(b"")
                    os.utime(path, (1000000100, 1000000100))

            for system in ("Linux", "Windows_NT"):
                for profile, selectors in profiles.items():
                    with self.subTest(system=system, profile=profile):
                        actual = broker_configuration(root / "controllers" / profile,
                            dict(env, OS=system, WEBOTS_HOME_PATH="../../webots"))
                        self.assertEqual(actual, ((root / shared_broker).resolve(), selectors))

            def check(changed, stale_profiles):
                if changed is not None:
                    os.utime(root / changed, (1000000200, 1000000200))
                for system in ("Linux", "Windows_NT"):
                    for profile in generated:
                        with self.subTest(changed=changed, system=system, profile=profile):
                            result = subprocess.run(
                                ["make", "-rR", "-q", "OS=" + system,
                                 "WEBOTS_HOME_PATH=../../webots", "build/runtime_u.c"],
                                cwd=root / "controllers" / profile, env=env,
                                capture_output=True, text=True, timeout=15)
                            self.assertEqual(result.returncode, int(profile in stale_profiles),
                                             result.stdout + result.stderr)
                if changed is not None:
                    os.utime(root / changed, (1000000000, 1000000000))

            check(None, ())
            check(route_script, ("grand_prix_route_flight",))
            check(probe_script, ("grand_prix_route_publisher_probe",))
            check(header, ("grand_prix_route_publisher_probe",))
            check(u_script, generated)
            check(shared_c, generated)
            # Direct C++ compilation no longer regenerates the C translation
            # unit on broker/deadline changes.
            check(shared_broker, ())
            check(deadline, ())

    def test_only_route_generated_composition(self):
        original_sha = hashlib.sha256(SHARED.read_bytes()).hexdigest()
        with TemporaryDirectory() as temp:
            route = Path(temp) / "route"
            legacy = Path(temp) / "legacy"
            prepare(output_dir=route, legacy_worlds=False, route_observations=True)
            prepare(output_dir=legacy, legacy_worlds=False, route_observations=False)
            raw_flight = (route / "runtime_u.c").read_text()
            raw_u = (legacy / "runtime_u.c").read_text()
            shared = SHARED.read_text()
            u_prefix = "#define WEBEEBLOCKS_GP_U_COMPOSITION 1\n"
            route_prefix = "#define WEBEEBLOCKS_GP_ROUTE_COMPOSITION 1\n"
            self.assertEqual(raw_u, u_prefix + shared)
            self.assertEqual(raw_flight, route_prefix + u_prefix + shared)
            prepare(output_dir=route, legacy_worlds=False, route_observations=True)
            self.assertEqual((route / "runtime_u.c").read_text(), raw_flight)
            validate_native_route_contract(shared)
            flight = project_generated(raw_flight, route=True)
            unchanged = project_generated(raw_u, route=False)
        definition = "static double gp_route_upward_headroom(double measured_vz, double requested_up) {"
        for raw in (raw_flight, raw_u, SHARED.read_text()):
            self.assertEqual(raw.count(definition), 1)
            self.assertEqual(raw.count("gp_route_upward_headroom("), 3)
            for marker in ("gp_route_upward_headroom(vz, 0.0)",
                           "gp_route_upward_headroom(vz, request.value)",
                           "GP_CEILING_PREFLIGHT_V1 command=TAKEOFF",
                           "GP_CEILING_PREFLIGHT_V1 command=VERTICAL"):
                self.assertEqual(raw.count(marker), 1)
            self.assertEqual(raw.count("static void gp_multirate_pid("), 1)
        self.assertNotIn("gp_route_upward_headroom(", _project(SHARED.read_text(), False))
        self.assertNotIn("GP_CEILING_PREFLIGHT_V1", _project(SHARED.read_text(), False))
        self.assertEqual(hashlib.sha256(SHARED.read_bytes()).hexdigest(),
                         original_sha, "shared original C must not be changed")
        self.assertNotIn("GP_CEILING_PREFLIGHT_V1", unchanged)
        self.assertNotIn("gp_route_upward_headroom(", unchanged)
        self.assertNotIn("gp_land_contact_since", unchanged)
        for marker in ("gp_land_contact_since", "gp_land_contact_sampled",
                       "gp_land_contact_before_requests", "gp_a6_recovery_speed",
                       "gp_a7_recovery_speed"):
            self.assertNotIn(marker, _project(SHARED.read_text(), False))
            self.assertNotIn(marker, unchanged)
        for marker in ("  double gp_land_contact_since = -1.0;",
                       "  double gp_a6_recovery_speed = 0.0;",
                       "  double gp_a7_recovery_speed = 0.0;",
                       "const int gp_land_contact_sampled = command == CMD_LAND;",
                       "land_touchdown = 0; /* Qualified RESET only. */",
                       "land_touchdown = 0; /* New admitted TAKEOFF only. */",
                       "if (active_id >= 1) gp_route_stop_land();",
                       "gp_route_a6_envelope_contact(now)", "gp_route_a7_retreat(now)"):
            for raw in (raw_flight, raw_u, SHARED.read_text(), flight):
                self.assertEqual(raw.count(marker), 1)
        for marker in ("GP_PRODUCT_SAMPLE", "land_touchdown && gp_land_contact_since",
                       "GP_CEILING_PREFLIGHT_V1 command=VERTICAL",
                       "GP_CEILING_PREFLIGHT_V1 command=TAKEOFF",
                       "gp_route_takeoff_next(&gp_route_takeoff,", "gp_route_observe_native("):
            self.assertIn(marker, flight)
            self.assertNotIn(marker, unchanged)
            self.assertNotIn(marker, _project(shared, False))
        self.assertIn("gp_u_deadline(now, gp_pose_confirmed)", unchanged)
        self.assertNotIn("gp_u_deadline(now, gp_pose_confirmed)", _project(shared, False))
        self.assertIn("land_touchdown && gp_land_contact_since >= 0.0", flight)
        self.assertIn("now - gp_land_contact_since >= STOP_WINDOW", flight)
        self.assertIn("if (!gp_contact_now) gp_land_contact_since = -1.0", flight)
        for marker in (
            "GP_CEILING_PREFLIGHT_V1 command=TAKEOFF",
            "GP_CEILING_PREFLIGHT_V1 command=VERTICAL",
            "gp_route_upward_headroom(vz, request.value)",
            "gp_route_takeoff_next(&gp_route_takeoff,",
            "gp_u_deadline(now, gp_pose_confirmed)",
            "gp_route_observe_native(",
            "if (command == CMD_LAND && land_touchdown)",
        ):
            self.assertIn(marker, flight)
        self.assertEqual(flight.count('const double corrected_u = 55.368085898'), 1)
        self.assertNotIn("all_active_vertical_up_governed", flight)
        self.assertEqual(flight.count('GP_CEILING_PREFLIGHT_V1 command='), 2)
        # Shared PID is invoked once on every powered 8-ms tick. G1's
        # held horizontal output is no longer part of the route controller.
        self.assertEqual(unchanged.count('pid_velocity_fixed_height_controller(actual,'), 1)
        self.assertNotIn('gp_multirate_pid(', unchanged)
        self.assertEqual(flight.count('pid_velocity_fixed_height_controller(actual,'), 1)
        self.assertEqual(flight.count('gp_multirate_pid(&gp_xy, actual, &desired, gains, dt, &power);'), 1)
        self.assertNotIn('elapsed >= 0.015999', flight)
        self.assertNotIn('desired->roll = s->roll', flight)
        self.assertIn('++s->ticks;\n  ++s->updates;', flight)
        legacy_effective = _project(SHARED.read_text(), False)
        markers = (
            'gp_multirate_t gp_xy = {0};',
            'gp_reference_cache_t gp_ref = {0};',
            'memset(&gp_xy, 0, sizeof(gp_xy));',
            'memset(&gp_ref, 0, sizeof(gp_ref));',
            'gp_multirate_pid(&gp_xy, actual, &desired, gains, dt, &power);',
            'GP_ROUTE_MULTIRATE ticks=',
            'GP_ROUTE_REFERENCE calls=',
            'const double corrected_u = 55.368085898',
        )
        for marker in markers:
            for raw in (raw_flight, raw_u, SHARED.read_text()):
                self.assertEqual(raw.count(marker), 1)
            self.assertEqual(flight.count(marker), 1)
            self.assertNotIn(marker, unchanged)
            self.assertNotIn(marker, legacy_effective)
        for raw in (raw_flight, raw_u, SHARED.read_text()):
            self.assertEqual(raw.count('gp_reference_cached(&gp_ref,'), 2)
        self.assertEqual(flight.count('gp_reference_cached(&gp_ref,'), 2)
        self.assertNotIn('gp_reference_cached(&gp_ref,', unchanged)
        self.assertNotIn('gp_reference_cached(&gp_ref,', legacy_effective)
        # Compare actual order through RESET, PID diagnostics, trim and motor
        # application. The original controller call remains exclusive to non-Route.
        reset = flight.index('        init_pid_attitude_fixed_height_controller();')
        self.assertLess(reset, flight.index('memset(&gp_xy,', reset))
        self.assertLess(flight.index('memset(&gp_xy,', reset), flight.index('memset(&gp_ref,', reset))
        self.assertLess(flight.index('memset(&gp_ref,', reset), flight.index('        command = CMD_RESET;', reset))
        pid = flight.index('gp_multirate_pid(&gp_xy,')
        self.assertLess(flight.index('if (land_touchdown) {\n      // Latch through loss of contact'), pid)
        self.assertLess(pid, flight.index('GP_ROUTE_MULTIRATE ticks=', pid))
        self.assertLess(flight.index('GP_ROUTE_MULTIRATE ticks=', pid),
                        flight.index('GP_ROUTE_REFERENCE calls=', pid))
        self.assertLess(flight.index('GP_ROUTE_REFERENCE calls=', pid),
                        flight.index('const double corrected_u = 55.368085898', pid))
        self.assertLess(flight.index('power.m4 += trim;', pid),
                        flight.index('wb_motor_set_velocity(m1, -motor_power(power.m1));', pid))
        # The TAKEOFF refusal must be truly side-effect-free, not the late
        # experimental refusal after active_id had already been assigned.
        takeoff = flight.split("if (request.kind == REQUEST_TAKEOFF) {", 1)[1].split(
            "if (request.kind == REQUEST_MOVE) {", 1)[0]
        self.assertLess(takeoff.index('code=INVALID_TAKEOFF'),
                        takeoff.index("active_id = request.id;"))
        vertical = flight.split("if (request.kind == REQUEST_VERTICAL) {", 1)[1].split(
            "if (request.kind == REQUEST_TURN) {", 1)[0]
        self.assertLess(vertical.index('const double next_target_z = z +'),
                        vertical.index('gp_route_upward_headroom(vz, request.value)'))
        self.assertLess(vertical.index('code=VERTICAL_LIMIT'),
                        vertical.index("active_id = request.id;"))
        self.assertLess(vertical.index('code=VERTICAL_LIMIT'),
                        vertical.index('if (next_target_z < origin_z + 0.2'))
        self.assertTrue('CMD_LAND' in flight and 'land_touchdown' in flight)
        # Inspect the complete generated control ordering, not a hand-written
        # approximation of the route state machine.
        early = flight.index('if (gp_land_contact_before_requests && !land_touchdown)')
        self.assertLess(early, flight.index('if (gp_u_deadline(now, gp_pose_confirmed))'))
        self.assertLess(early, flight.index('if (request.kind == REQUEST_STOP)'))
        self.assertIn('if (land_touchdown) {\n      // Latch through loss of contact', flight)
        self.assertIn('if (active_id >= 1 && now - stable_since >= STOP_WINDOW', flight)
        self.assertIn('if (command == CMD_LAND && active_id != 2147483646)', flight)
        self.assertIn('if (active_id >= 1) gp_route_stop_land();', flight)
        self.assertEqual(flight.count('land_touchdown = 0;'), 3)
        self.assertIn('land_touchdown = 0; /* Qualified RESET only. */', flight)
        self.assertIn('land_touchdown = 0; /* New admitted TAKEOFF only. */', flight)
        self.assertNotIn('gp_route_stop_land(', unchanged)
        self.assertNotIn('if (land_touchdown) {\n      // Latch through loss of contact', unchanged)

    def test_fail_closed_on_changed_source(self):
        with self.assertRaises(ValueError):
            validate_native_route_contract("fake arbitrary C")
        source = SHARED.read_text()
        with self.assertRaises(ValueError):
            validate_native_route_contract(source + "\nGP_PRODUCT_SAMPLE t=")

    def test_native_helper_precondition(self):
        source = SHARED.read_text()
        validate_native_route_contract(source)
        definition = "static double gp_route_upward_headroom(double measured_vz, double requested_up) {"
        self.assertEqual(source.count(definition), 1)
        for mutation in (
            source.replace(definition, "static double missing_headroom(double measured_vz, double requested_up) {", 1),
            source + "\n" + definition,
            source + "\n" + "gp_route_upward_headroom(0, 0);",
            source.replace("const double corrected_u = 55.368085898", "const double missing_trim = 55.368085898", 1),
            source + "\nconst double corrected_u = 55.368085898;",
            source.replace("gp_route_upward_headroom(vz, 0.0)", "0.0", 1),
            source.replace("gp_route_upward_headroom(vz, request.value)", "0.0", 1),
            source.replace("GP_CEILING_PREFLIGHT_V1 command=TAKEOFF",
                           "GP_CEILING_PREFLIGHT_V1 command=VERTICAL", 1),
            source + "\nGP_CEILING_PREFLIGHT_V1 command=TAKEOFF",
            source + "\nGP_CEILING_PREFLIGHT_V1 command=OTHER",
            source + "\n  double gp_land_contact_since = -1.0;",
            source.replace("  double gp_land_contact_since = -1.0;", "  double missing_contact = -1.0;", 1),
            source.replace("gp_route_a6_envelope_contact(now)", "0", 1),
            source.replace("gp_route_a7_retreat(now)", "0", 1),
            source.replace("land_touchdown = 0; /* Qualified RESET only. */", "/* missing clear */", 1),
            source.replace("land_touchdown = 0; /* New admitted TAKEOFF only. */", "/* missing clear */", 1),
            source.replace("if (active_id >= 1 && now - stable_since >= STOP_WINDOW",
                           "if (now - stable_since >= STOP_WINDOW", 1),
            source.replace("gp_land_contact_sampled && land_has_ground_contact(z, origin_z)",
                           "land_has_ground_contact(z, origin_z)", 1),
            source.replace("if (active_id >= 1) gp_route_stop_land();", "/* missing cancellation */", 1),
            source + "\nGP_PRODUCT_SAMPLE t=",
            source.replace("gp_route_takeoff_begin(&gp_route_takeoff, z)", "missing_begin()", 1),
            source.replace('if (request.kind == REQUEST_TURN) {', 'if (false) {', 1),
        ):
            self.assertNotEqual(source, mutation)
            with self.assertRaises(ValueError):
                validate_native_route_contract(mutation)

    def test_margin_is_monotone_and_preserves_takeoff(self):
        for amplitude in (0.1, 0.2, 0.3, 0.5):
            values = [margin(v, amplitude) for v in (-.10, 0, .04, .10, .14)]
            self.assertEqual(values, sorted(values))
        for vz in (-.1, 0, .08, .13):
            values = [margin(vz, dz) for dz in (.1, .2, .3, .5)]
            self.assertEqual(values, sorted(values))
        self.assertAlmostEqual(margin(0, 0), .080)
        self.assertAlmostEqual(margin(0, .1), .125)
        self.assertAlmostEqual(margin(0, .3), .185)
        self.assertAlmostEqual(margin(.1, .1), .1514)
        self.assertAlmostEqual(margin(.2, .1), .2178)
        self.assertTrue(1.056789215 + .1 > 1.164995095 - margin(-.03378, .1))
        self.assertTrue(.837186283 + .3 > 1.164995095 - margin(-.04979, .3))


if __name__ == "__main__":
    unittest.main()
