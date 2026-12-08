#!/usr/bin/env python3
"""Check exact historical Python materialization and observer equivalence.

Synthetic bytes exercise error paths only; the real six-program browser oracle
and native Box witness remain separate mandatory steps in the same CI job.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import export_historical_blockly_program as exporter
import run_historical_blockly_oracle as oracle


class HistoricalPythonExportTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.codes = {
            name: "" if name == "myFile.xml" else f"print({name!r})\n"
            for name in oracle.PROGRAMS
        }
        self.digests = {
            name: hashlib.sha256(code.encode("utf-8")).hexdigest()
            for name, code in self.codes.items()
        }
        self.result = {
            "ok": True,
            "programs": {
                name: {"code": code, "topBlocks": int(bool(code))}
                for name, code in self.codes.items()
            },
        }
        patches = (
            mock.patch.dict(oracle.EXPECTED_PYTHON_SHA256, self.digests, clear=True),
            mock.patch.object(oracle, "ROBOT_WINDOW_DIR", self.root),
            mock.patch.object(exporter, "ROBOT_WINDOW_DIR", self.root),
            mock.patch.object(oracle, "build_harness", return_value="<html></html>"),
            mock.patch.object(exporter, "build_harness", return_value="<html></html>"),
        )
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def invoke_oracle(self, directory, result):
        with mock.patch.object(sys, "argv", ["oracle", "--export-directory", str(directory)]), \
                mock.patch.object(oracle, "run_browser", return_value=result) as browser, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            status = oracle.main()
            browser.assert_called_once()
            return status

    def invoke_exporter(self, name, output, source=None):
        args = ["exporter", name, str(output)]
        if source is not None:
            args += ["--source-file", str(source)]
        with mock.patch.object(sys, "argv", args), \
                mock.patch.object(exporter, "run_browser", return_value=self.result) as browser, \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                status = exporter.main()
            finally:
                if source is None:
                    browser.assert_called_once()
                else:
                    browser.assert_not_called()
            return status

    def test_exact_bytes_and_all_six_observer_outputs(self):
        directory = self.root / "verified"
        self.assertEqual(self.invoke_oracle(directory, self.result), 0)
        self.assertEqual({p.name for p in directory.iterdir()},
                         {Path(name).with_suffix(".py").name for name in oracle.PROGRAMS})
        for name, code in self.codes.items():
            with self.subTest(program=name):
                source = directory / Path(name).with_suffix(".py").name
                self.assertEqual(source.read_bytes(), code.encode("utf-8"))
                expected = self.root / "browser.py"
                actual = self.root / "file.py"
                self.assertEqual(self.invoke_exporter(name, expected), 0)
                self.assertEqual(self.invoke_exporter(name, actual, source), 0)
                self.assertEqual(actual.read_bytes(), expected.read_bytes())

    def test_oracle_never_materializes_invalid_result(self):
        for kind in ("missing", "extra", "drift", "invalid-type", "browser-error"):
            with self.subTest(kind=kind):
                programs = {name: dict(value) for name, value in self.result["programs"].items()}
                result = {"ok": True, "programs": programs}
                if kind == "missing":
                    del programs["myFile.xml"]
                elif kind == "extra":
                    programs["foreign.xml"] = {"code": ""}
                elif kind == "drift":
                    programs["BoxWithDistSensor.xml"]["code"] += "# drift\n"
                elif kind == "invalid-type":
                    programs["BoxWithDistSensor.xml"]["code"] = None
                else:
                    result["ok"] = False
                directory = self.root / kind
                self.assertEqual(self.invoke_oracle(directory, result), 1)
                self.assertFalse(directory.exists())

    def test_existing_directory_refused(self):
        directory = self.root / "stale"
        directory.mkdir()
        (directory / "sentinel").write_bytes(b"old")
        with self.assertRaises(FileExistsError):
            self.invoke_oracle(directory, self.result)
        self.assertEqual(list(directory.iterdir()), [directory / "sentinel"])
        self.assertEqual((directory / "sentinel").read_bytes(), b"old")

    def test_explicit_source_refuses_without_browser_fallback_or_output_mutation(self):
        name = "BoxWithDistSensor.xml"
        output = self.root / "controller.py"
        output.write_bytes(b"sentinel")
        source = self.root / "source.py"
        for kind, data, error in (
            ("missing", None, FileNotFoundError),
            ("different", b"print('other')\n", RuntimeError),
            ("wrong-program", self.codes["sensorProbing.xml"].encode(), RuntimeError),
            ("crlf", self.codes[name].replace("\n", "\r\n").encode(), RuntimeError),
            ("invalid-utf8", b"\xff", UnicodeDecodeError),
        ):
            with self.subTest(kind=kind):
                if data is None:
                    source.unlink(missing_ok=True)
                else:
                    source.write_bytes(data)
                with self.assertRaises(error):
                    self.invoke_exporter(name, output, source)
                self.assertEqual(output.read_bytes(), b"sentinel")


if __name__ == "__main__":
    unittest.main()
