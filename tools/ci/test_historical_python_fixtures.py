#!/usr/bin/env python3
"""Check exact pinned historical native inputs without a browser or Webots."""
import ast
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import export_historical_blockly_program as exporter
import historical_python_fixtures as fixtures


class HistoricalPythonFixturesTest(unittest.TestCase):
    def test_exact_inventory_digests_and_compilation(self):
        names = {Path(program).with_suffix(".py").name for program in fixtures.EXPECTED_PYTHON_SHA256}
        self.assertEqual({p.name for p in fixtures.FIXTURE_DIR.glob("*.py")}, names)
        for program, digest in fixtures.EXPECTED_PYTHON_SHA256.items():
            with self.subTest(program=program):
                path = fixtures.FIXTURE_DIR / Path(program).with_suffix(".py").name
                raw = path.read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)
                self.assertEqual(fixtures.read_verified_source(program).encode("utf-8"), raw)
                compile(raw, program, "exec")
        self.assertEqual((fixtures.FIXTURE_DIR / "myFile.py").read_bytes(), b"")

    def test_real_exporter_preserves_exact_source_in_original_observer(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "controller.py"
            for program in fixtures.EXPECTED_PYTHON_SHA256:
                with self.subTest(program=program):
                    subprocess.run(
                        [sys.executable, str(Path(exporter.__file__)), program, str(output)],
                        check=True, capture_output=True,
                    )
                    raw = output.read_bytes()
                    source = fixtures.read_verified_source(program)
                    if program == "myFile.xml":
                        self.assertEqual(raw, b"")
                        continue
                    tree = ast.parse(raw)
                    assignments = [
                        n.value for n in tree.body if isinstance(n, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == "_WEBEEBLOCKS_CI_GENERATED_SOURCE"
                                for t in n.targets)
                    ]
                    self.assertEqual(len(assignments), 1)
                    self.assertEqual(ast.literal_eval(assignments[0]), source)
                    if program in exporter.PRINT_OBSERVER_MARKERS:
                        expected = exporter.instrument_print_observer(
                            source, program, exporter.PRINT_OBSERVER_MARKERS[program])
                    elif program in exporter.COMPLETION_OBSERVER_MARKERS:
                        expected = exporter.instrument_completion_observer(
                            source, program, exporter.COMPLETION_OBSERVER_MARKERS[program])
                    else:
                        marker, prefixes = exporter.SENSOR_PROBE_OBSERVER[program]
                        expected = exporter.instrument_sensor_probe_observer(source, program, marker, prefixes)
                    self.assertEqual(raw, expected.encode("utf-8"))
                    compile(raw, program, "exec")

    def test_missing_corrupt_wrong_program_and_crlf_fail_before_output(self):
        program = "BoxWithDistSensor.xml"
        source = fixtures.read_verified_source(program).encode("utf-8")
        wrong = fixtures.read_verified_source("sensorProbing.xml").encode("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "BoxWithDistSensor.py"
            output = root / "controller.py"
            output.write_bytes(b"sentinel")
            for kind, data, error in (
                ("missing", None, FileNotFoundError),
                ("changed", source + b"# drift\n", RuntimeError),
                ("wrong-program", wrong, RuntimeError),
                ("crlf", source.replace(b"\n", b"\r\n"), RuntimeError),
                ("invalid-utf8", b"\xff", RuntimeError),
            ):
                with self.subTest(kind=kind):
                    if data is None:
                        target.unlink(missing_ok=True)
                    else:
                        target.write_bytes(data)
                    with mock.patch.object(fixtures, "FIXTURE_DIR", root), \
                            mock.patch.object(sys, "argv", ["exporter", program, str(output)]):
                        with self.assertRaises(error):
                            exporter.main()
                    self.assertEqual(output.read_bytes(), b"sentinel")


if __name__ == "__main__":
    unittest.main()
