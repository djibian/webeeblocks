#!/usr/bin/env python3
"""Exercise the actual workflow parser's LAND token boundary and stop check."""
from pathlib import Path
import ast
import re
import sys
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def parse(log):
    workflow = (ROOT / ".github/workflows/ci-runtime.yml").read_text()
    section = workflow.split("      - name: Prove pre-READY gate, pinned Blockly runtime and dynamic STOP actions", 1)[1]
    block = section.split("          python3 - <<'PY'\n", 1)[1].split("\n          PY", 1)[0]
    code = textwrap.dedent(block)
    # Execute the real command parser, leaving the complete ordered mission
    # oracle in the workflow intact. Missing terminal LAND remains observable.
    code = code[code.index("trace = []"):code.index("expected = ")]
    values = {"log": log, "re": re}
    exec(compile(code, "actual-runtime-workflow-parser", "exec"), values)
    return values["trace"]


class LandTraceTests(unittest.TestCase):
    def test_diagnostic_is_not_a_terminal_response(self):
        diagnostic = "WEBEEBLOCKS_RUNTIME_V2 TRACE LAND_TOUCHDOWN time=13.472\n"
        self.assertEqual(parse(diagnostic), [])
        self.assertEqual(parse(diagnostic + "WEBEEBLOCKS_RUNTIME_V2 TRACE LAND stop=1\n"), ["LAND"])
        self.assertEqual(parse(diagnostic + diagnostic), [])

    def test_stop_and_command_order_are_preserved(self):
        with self.assertRaises(AssertionError):
            parse("WEBEEBLOCKS_RUNTIME_V2 TRACE LAND stop=0\n")
        self.assertEqual(parse("WEBEEBLOCKS_RUNTIME_V2 TRACE LAND_INVALID stop=1\n"), [])
        self.assertEqual(parse("WEBEEBLOCKS_RUNTIME_V2 TRACE TAKEOFF stop=1\n"
                               "WEBEEBLOCKS_RUNTIME_V2 TRACE LAND stop=1\n"), ["TAKEOFF", "LAND"])


class ReadyDelayInstrumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        harness = ROOT / "tools/ci/prepare_runtime_v2_webots.py"
        nodes = [node for node in ast.parse(harness.read_text()).body
                 if isinstance(node, ast.FunctionDef) and node.name == "instrument_ready_delay"]
        if len(nodes) != 1:
            raise AssertionError("expected exactly one READY instrumenter")
        namespace = {}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(harness), "exec"), namespace)
        cls.instrument = staticmethod(namespace["instrument_ready_delay"])
        cls.source = (ROOT / "controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c").read_text()

    def test_delay_precedes_native_check_and_single_ready(self):
        from tools.ci.runtime_v2_supervisor_scope import _project
        result = self.instrument(self.source)
        begin = result.index('  printf(PREFIX " CI READY_DELAY_BEGIN')
        end = result.index('  send_text(PREFIX " READY");')
        guard = result.index('#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n'
                             '  if (wb_gps_get_sampling_period(gps) != step ||', begin)
        self.assertLess(result.index('CI READY_DELAY_END', begin), guard)
        self.assertLess(guard, result.index('GP_ROUTE_CONTROL_TIMING', guard))
        self.assertLess(result.index('GP_ROUTE_CONTROL_TIMING', guard), end)
        self.assertEqual(result[:begin] + result[guard:], self.source)
        for gp, route in ((False, False), (True, False), (True, True)):
            projected = _project(result, gp, route)
            self.assertEqual(projected.count('CI READY_DELAY_BEGIN'), 1)
            self.assertEqual(projected.count('CI READY_DELAY_END'), 1)
            self.assertEqual(projected.count('  send_text(PREFIX " READY");'), 1)
            self.assertEqual(projected.count('GP_ROUTE_CONTROL_TIMING'), int(route))
            self.assertEqual(projected.count('GP_ROUTE_CONTROL_PERIOD_MISMATCH'), int(route))

    def test_refuses_missing_drift_duplicate_or_reordered_check(self):
        ready = '  send_text(PREFIX " READY");\n'
        start = '#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n  if (wb_gps_get_sampling_period(gps) != step ||'
        i = self.source.index(start)
        j = self.source.index(ready, i)
        guard = self.source[i:j]
        mutations = (
            self.source.replace(guard, '', 1),
            self.source.replace(start, start.replace('GP_ROUTE_COMPOSITION', 'GP_U_COMPOSITION'), 1),
            self.source.replace('wb_gyro_get_sampling_period(gyro) != step',
                                'wb_gyro_get_sampling_period(gyro) == step', 1),
            self.source.replace(guard + ready, ready + guard, 1),
            self.source + ready,
            self.source + guard,
            self.instrument(self.source),
        )
        for changed in mutations:
            self.assertNotEqual(changed, self.source)
            with self.assertRaisesRegex(SystemExit, "READY instrumentation point not unique"):
                self.instrument(changed)


class TurnStartInstrumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Execute the real pure helper, without mutating the checkout or HTML.
        harness = ROOT / "tools/ci/prepare_runtime_v2_webots.py"
        nodes = [node for node in ast.parse(harness.read_text()).body
                 if isinstance(node, ast.FunctionDef) and node.name == "instrument_turn_start"]
        if len(nodes) != 1:
            raise AssertionError("expected exactly one TURN instrumenter")
        namespace = {}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(harness), "exec"), namespace)
        cls.instrument = staticmethod(namespace["instrument_turn_start"])
        cls.source = (ROOT / "controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c").read_text()
        cls.prefix = '''        target_x = x;
        target_y = y;
        target_z = z;
        target_yaw = wrap_angle(yaw + request.value * PI / 180.0);
'''
        cls.command = "        command = CMD_TURN;"
        cls.capture = '''#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        gp_turn_start_yaw = yaw;
#endif
'''
        cls.route = cls.prefix + cls.capture + cls.command
        cls.legacy = cls.prefix + cls.command
        cls.trace = r'''        printf(PREFIX " CI TURN_START angle_deg=%.9f x=%.9f y=%.9f z=%.9f yaw=%.9f target_yaw=%.9f\n",
               request.value, x, y, z, yaw, target_yaw);
        fflush(stdout);
'''

    def test_exact_native_and_legacy_forms(self):
        self.assertEqual(self.source.count(self.route), 1)
        legacy = self.source.replace(self.route, self.legacy, 1)
        for source, entry in ((self.source, self.route), (legacy, self.legacy)):
            with self.subTest(entry=entry):
                result = self.instrument(source)
                self.assertEqual(result, source.replace(entry, self.prefix + self.trace +
                                                       entry[len(self.prefix):], 1))
                self.assertEqual(result.count("CI TURN_START"), 1)

    def test_rejects_drift_ambiguity_and_duplicate_instrumentation(self):
        mutations = (
            self.source.replace(self.route, self.route.replace("gp_turn_start_yaw = yaw;",
                                                              "gp_turn_start_yaw = target_yaw;"), 1),
            self.source.replace(self.route, self.route.replace("WEBEEBLOCKS_GP_ROUTE_COMPOSITION",
                                                              "UNKNOWN_ROUTE"), 1),
            self.source + "\n" + self.command,
            self.source + "\n" + self.legacy,
            self.source + "\n" + self.route,
            self.instrument(self.source),
        )
        for changed in mutations:
            with self.subTest(changed=changed[-100:]):
                self.assertNotEqual(changed, self.source)
                with self.assertRaisesRegex(SystemExit, "TURN start instrumentation point not unique"):
                    self.instrument(changed)


class HeadingStartInstrumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        harness = ROOT / "tools/ci/prepare_runtime_v2_webots.py"
        nodes = [node for node in ast.parse(harness.read_text()).body
                 if isinstance(node, ast.FunctionDef) and node.name == "instrument_heading_starts"]
        if len(nodes) != 1:
            raise AssertionError("expected exactly one heading instrumenter")
        namespace = {}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(harness), "exec"), namespace)
        cls.instrument = staticmethod(namespace["instrument_heading_starts"])
        cls.source = (ROOT / "controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c").read_text()
        capture = "        target_yaw = yaw;\n"
        native_capture = "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n        /* Keep the commanded heading; XY/Z start from observation. */\n#else\n        target_yaw = yaw;\n#endif\n"
        directions = '''        if (strcmp(request.direction, "forward") == 0) {
          target_x = x + cos(yaw) * request.value;
          target_y = y + sin(yaw) * request.value;
        } else if (strcmp(request.direction, "back") == 0) {
          target_x = x - cos(yaw) * request.value;
          target_y = y - sin(yaw) * request.value;
        } else if (strcmp(request.direction, "left") == 0) {
          target_x = x - sin(yaw) * request.value;
          target_y = y + cos(yaw) * request.value;
        } else {
          target_x = x + sin(yaw) * request.value;
          target_y = y - cos(yaw) * request.value;
        }
'''
        native_directions = ("#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n" +
                             directions.replace("cos(yaw)", "cos(target_yaw)").replace("sin(yaw)", "sin(target_yaw)") +
                             "#else\n" + directions + "#endif\n")
        entries = (
            ("MOVE", capture + directions,
             native_capture + native_directions,
             r'''        printf(PREFIX " CI MOVE_START %s x=%.9f y=%.9f yaw=%.9f sim_time=%.9f speed_limit=%.9f\n",
               request.direction, x, y, yaw, now, move_speed_limit);
        fflush(stdout);
'''),
            ("VERTICAL", "        target_x = x;\n        target_y = y;\n" + capture + "        target_z = next_target_z;\n        command = CMD_VERTICAL;",
             "        target_x = x;\n        target_y = y;\n" + native_capture + "        target_z = next_target_z;\n        command = CMD_VERTICAL;",
             r'''        printf(PREFIX " CI VERTICAL_START %s x=%.9f y=%.9f z=%.9f yaw=%.9f target_z=%.9f\n",
               request.direction, x, y, z, yaw, target_z);
        fflush(stdout);
'''),
            ("WAIT", "        target_x = x;\n        target_y = y;\n        target_z = z;\n" + capture + "        command = CMD_WAIT;",
             "        target_x = x;\n        target_y = y;\n        target_z = z;\n" + native_capture + "        command = CMD_WAIT;",
             r'''        printf(PREFIX " CI WAIT_START seconds=%.9f sim_time=%.9f x=%.9f y=%.9f z=%.9f yaw=%.9f\n",
               request.value, now, x, y, z, yaw);
        fflush(stdout);
'''),
        )
        cls.forms = []
        for kind, old, native, trace in entries:
            if kind == "MOVE":
                old_out = capture + trace + directions
                new_out = native_capture + trace + native_directions
            else:
                command = f"        command = CMD_{kind};"
                old_out = old.replace(command, trace + command, 1)
                new_out = native.replace(command, trace + command, 1)
            cls.forms.append((kind, old, native, old_out, new_out))

    def test_exact_native_and_legacy_forms(self):
        for native in (False, True):
            source = self.source
            expected = self.source
            for kind, old, new, old_out, new_out in self.forms:
                self.assertEqual(source.count(new), 1)
                if native:
                    expected = expected.replace(new, new_out, 1)
                else:
                    source = source.replace(new, old, 1)
                    expected = expected.replace(new, old_out, 1)
            result = self.instrument(source)
            self.assertEqual(result, expected)
            for kind, *_ in self.forms:
                self.assertEqual(result.count(f"CI {kind}_START"), 1)

    def test_rejects_drift_ambiguity_and_duplicate_instrumentation(self):
        for kind, old, new, _, _ in self.forms:
            changes = (
                self.source.replace(new, new.replace("WEBEEBLOCKS_GP_ROUTE_COMPOSITION", "UNKNOWN_ROUTE"), 1),
                self.source + "\n" + old,
                self.source + "\n" + new,
                self.source + "\n" + f"        command = CMD_{kind};",
            )
            for changed in changes:
                with self.subTest(kind=kind, changed=changed[-100:]):
                    self.assertNotEqual(changed, self.source)
                    with self.assertRaisesRegex(SystemExit, "start instrumentation point not unique"):
                        self.instrument(changed)
        with self.assertRaisesRegex(SystemExit, "start instrumentation point not unique"):
            self.instrument(self.instrument(self.source))
        altered = self.source.replace("target_x = x + cos(target_yaw) * request.value;",
                                      "target_x = x - cos(target_yaw) * request.value;", 1)
        self.assertNotEqual(altered, self.source)
        with self.assertRaisesRegex(SystemExit, "MOVE start instrumentation point not unique"):
            self.instrument(altered)


if __name__ == "__main__":
    unittest.main()
