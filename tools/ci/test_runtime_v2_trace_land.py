#!/usr/bin/env python3
"""Exercise the actual workflow parser's LAND token boundary and stop check."""
from pathlib import Path
import ast
import re
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[2]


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


if __name__ == "__main__":
    unittest.main()
